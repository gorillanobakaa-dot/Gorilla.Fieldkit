"""`fieldkit capture on|off|state`: capture runs only while a lesson is being taught (owner, 2026-11-08).

Capturing every tool call of every session filled the store with ~50,000 items of which a few hundred became tools.
Capture is now switched on for one stated lesson and a fixed time, then it stops by itself:

    fieldkit capture on --lesson WHY [--for MINUTES]   hooks in (Claude Code, Gemini), switch.json says until when
    fieldkit capture off                                hooks out, the periodic scan disabled, switch.json says off
    fieldkit capture state [--json]                     on/off/expired, the lesson, the hooks and schedule found

Two layers, so a hook left behind costs nothing: `capture hook` reads switch.json first and records nothing unless
the switch is on and not expired; `off` also removes the hooks so no Python starts on every tool call.
A store with no switch.json behaves as before this file existed (on), so an older install is not silently cut off.
Existing hooks of other tools are never touched; ours are found by the text `capture hook`.
Exit: 0 fine, 1 a settings file could not be changed, 2 bad usage, 3 `state --check` found it on or a hook left.
"""
import json
import os
import shutil
import subprocess
from fieldkit import proc as fkproc
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import agy, store as st
from fieldkit.hookd import hookline

MARK = "capture hook"
MAX_MINUTES = 7 * 24 * 60   # owner 2026-11-10: one week; an extension only when the owner grants it
DEFAULT_MINUTES = 120
EXTEND_WITHIN_H = 12          # P26: under this many hours left, the owner is asked (never extended by a model)
CLAUDE_TOOLS = "Bash|PowerShell|Write|Edit|MultiEdit|NotebookEdit"
OPENCODE_TOOLS = ["bash", "write", "edit", "multiedit", "patch"]
EVENTS = {"claude": {"PostToolUse": CLAUDE_TOOLS, "Stop": None},
          "gemini": {"AfterTool": "run_shell_command|write_file|replace", "SessionEnd": None},
          # Gorilla OpenCode (P26): config.json "hooks" is a LIST of {event, tools, command, timeout_seconds}; an
          # after_tool hook gets the tool, its input (stdin) and result (GORILLA_HOOK_* environment), see capture/hook.py
          "opencode": {"after_tool": OPENCODE_TOOLS}}
WIN_TASK = "FieldkitCaptureScan"
WIN_RUN_KEY = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run"
WIN_RUN_NAME = "FieldkitCaptureCatchup"
LINUX_TIMER = "fieldkit-capture.timer"


def switch_path():
    return st.capture_dir() / "switch.json"


def _now():
    return datetime.now(timezone.utc)


def read():
    p = switch_path()
    if not p.is_file():
        return {"on": True, "legacy": True}
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {"on": False, "error": "switch.json is not an object"}
    except (OSError, ValueError) as exc:
        return {"on": False, "error": f"switch.json unreadable ({exc}): treated as off"}


def is_on(d=None, now=None):
    """True when capture hooks should record. Fails closed: an unreadable switch is off."""
    d = read() if d is None else d
    if not d.get("on"):
        return False
    until = d.get("until")
    if not until:
        return bool(d.get("legacy"))
    try:
        return (now or _now()) < datetime.fromisoformat(until)
    except (TypeError, ValueError):
        return False


def _write(d):
    p = switch_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(p)


# ---- agent settings (JSON) --------------------------------------------------------------------------------------
def settings_file(agent, home):
    if agent == "claude" and Path(home) == Path.home():
        from .scan import claude_root

        return claude_root().parent / "settings.json"
    if agent == "opencode":
        import os
        xdg = os.environ.get("XDG_CONFIG_HOME")
        base = Path(xdg) if xdg and Path(home) == Path.home() else Path(home) / ".config"
        return base / "gorilla-opencode" / "config.json"
    return Path(home) / f".{agent}" / "settings.json"


def python_exe():
    exe = Path(sys.executable)
    if sys.platform.startswith("win") and exe.with_name("pythonw.exe").is_file():
        exe = exe.with_name("pythonw.exe")                    # no console window per tool call
    return str(exe)


def hook_command(agent, py=None):
    if agent == "agy" and py is None:
        py = sys.executable  # Antigravity requires a JSON response on stdout, including on Windows.
    return f'"{py or python_exe()}" -m fieldkit {MARK} --agent {agent}'


def _load(p):
    if not p.is_file():
        return None
    d = json.loads(p.read_text(encoding="utf-8") or "{}")
    if not isinstance(d, dict):
        raise ValueError(f"{p} is not a JSON object")
    return d


def _ours(h):
    return isinstance(h, dict) and MARK in hookline.line(h)


def count_hooks(d):
    if isinstance(d.get("hooks"), list):                      # Gorilla OpenCode
        return sum(1 for h in d["hooks"] if _ours(h))
    return sum(1 for gs in (d.get("hooks") or {}).values() for g in gs or [] if isinstance(g, dict)
               for h in g.get("hooks") or [] if _ours(h))


def strip_hooks(d):
    """Remove our hooks; groups left empty go too. Returns how many were removed."""
    removed = 0
    if isinstance(d.get("hooks"), list):                      # Gorilla OpenCode
        kept = [h for h in d["hooks"] if not _ours(h)]
        removed = len(d["hooks"]) - len(kept)
        d["hooks"] = kept
        return removed
    for ev, gs in list((d.get("hooks") or {}).items()):
        kept = []
        for g in gs or []:
            if not isinstance(g, dict):
                kept.append(g)
                continue
            hs = [h for h in g.get("hooks") or [] if not _ours(h)]
            removed += len(g.get("hooks") or []) - len(hs)
            if hs:
                kept.append({**g, "hooks": hs})
        d["hooks"][ev] = kept
    return removed


def add_hooks(d, agent, py=None):
    """Add our hooks (idempotent). Returns how many were added."""
    if count_hooks(d):
        return 0
    if agent == "opencode":
        d["hooks"] = list(d.get("hooks") or []) + [
            {"event": ev, "tools": list(tools), "command": hook_command(agent, py), "timeout_seconds": 20}
            for ev, tools in EVENTS[agent].items()]
        return len(EVENTS[agent])
    hooks = d.setdefault("hooks", {})
    for ev, matcher in EVENTS[agent].items():
        g = {"hooks": [{"type": "command", "command": hook_command(agent, py), "timeout": 20}]}
        if matcher:
            g["matcher"] = matcher
        hooks.setdefault(ev, []).append(g)
    return len(EVENTS[agent])


def edit_settings(home, fn, agents=None):
    """Apply fn(dict, agent) -> n to every agent's settings that exists; {agent: n or error}."""
    out = {}
    for agent in EVENTS if agents is None else agents:
        p = settings_file(agent, home)
        try:
            d = _load(p)
            if d is None:
                out[agent] = "no settings file"
                continue
            n = fn(d, agent)
            if n:
                tmp = p.with_suffix(".json.fieldkit-tmp")
                tmp.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                tmp.replace(p)
            out[agent] = n
        except (OSError, ValueError) as exc:
            out[agent] = f"ERROR {exc}"
    return out


def check_routes(agents, home=None):
    """Preflight the selected agent's installed hook route without changing settings."""
    from ..peers import agentfind
    from . import retention

    home = home or Path.home()
    errors = {}
    for agent in agents:
        if agent == "codex":  # The selected rollout is checked by scan.verify_sessions before the cleanup gate.
            continue
        if agent not in EVENTS and agent != "agy":
            errors[agent] = "no verified capture adapter"
            continue
        stem = "gorilla-opencode" if agent == "opencode" else agent
        if not (shutil.which(stem) or agentfind.find_path(stem)):
            errors[agent] = "agent executable was not found"
            continue
        try:
            if agent == "agy":
                config = agy.load(home)
                if agy.NAME in config and not agy.owned(config[agy.NAME]):
                    errors[agent] = "Antigravity hook name is already in use"
                continue
            path = settings_file(agent, home)
            retention.check_root(path.parent.absolute())
            if not path.is_file() or retention.link(path.lstat()) or _load(path) is None:
                errors[agent] = "agent settings are missing or linked"
        except (OSError, ValueError):
            errors[agent] = "agent settings are unreadable"
    return errors


def _scoped_specs(agent):
    specs = dict(EVENTS[agent])
    if agent == "claude":
        specs["PostToolUseFailure"] = CLAUDE_TOOLS
    command = hook_command(agent)
    if agent == "opencode":
        return [{"event": ev, "tools": tools, "command": command, "timeout_seconds": 20}
                for ev, tools in specs.items()]
    return {ev: {"hooks": [{"type": "command", "command": command, "timeout": 20}],
                 **({"matcher": tools} if tools else {})} for ev, tools in specs.items()}


def _add_scoped(settings, agent):
    strip_hooks(settings)
    expected = _scoped_specs(agent)
    if agent == "opencode":
        settings.setdefault("hooks", []).extend(expected)
    else:
        hooks = settings.setdefault("hooks", {})
        for event, group in expected.items():
            hooks.setdefault(event, []).append(group)
    return len(expected)


def remove_routes(agents, home=None):
    home = home or Path.home()
    results = edit_settings(home, lambda settings, _agent: strip_hooks(settings),
                            [agent for agent in agents if agent in EVENTS])
    if "agy" in agents:
        try:
            results["agy"] = agy.edit(home)
        except (OSError, ValueError) as exc:
            results["agy"] = f"ERROR {exc}"
    return results


def prepare_routes(agents, home=None):
    home = home or Path.home()
    installed = [agent for agent in agents if agent in EVENTS]
    results = edit_settings(home, _add_scoped, installed)
    errors = {}
    for agent in installed:
        try:
            cfg = _load(settings_file(agent, home))
            expected = _scoped_specs(agent)
            hooks = cfg.get("hooks", {}) if cfg else {}
            ok = (all(row in hooks for row in expected) if agent == "opencode"
                  else all(row in hooks.get(event, []) for event, row in expected.items()))
            if not isinstance(results.get(agent), int) or not ok:
                errors[agent] = "required hook settings could not be installed and read back"
        except (OSError, ValueError, TypeError, AttributeError):
            errors[agent] = "required hook settings are unreadable"
    if not errors and "agy" in agents:
        try:
            command = hook_command("agy")
            agy.edit(home, command)
            if agy.load(home).get(agy.NAME) != agy.spec(command):
                errors["agy"] = "required hook settings could not be read back"
        except (OSError, ValueError) as exc:
            errors["agy"] = str(exc)
    if errors:
        remove_routes(agents, home)
    return errors


# ---- the periodic scan (installed by `capture install`, if ever) ------------------------------------------------
def _run(argv):
    try:
        r = fkproc.run(argv, capture_output=True, text=True, timeout=30)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)


SCAN_EVERY_MIN = 30
CAPTURE_JOB = {"task": WIN_TASK, "unit": LINUX_TIMER.removesuffix(".timer"), "label": "com.fieldkit.capture-scan",
               "args": ["-m", "fieldkit", "capture", "scan", "--scheduled"], "every": SCAN_EVERY_MIN,
               "what": "fieldkit capture scan: journal the work calls of agent transcripts that no hook captured"}


def _no_timers(own=False):
    """-> why the timers of this computer are left alone, or "". A store of its own (FIELDKIT_CAPTURE_DIR: a self-test, a
    test) never sets or clears them: on 2026-12-24 one `capture self-test` switched the real scan timer on again ten minutes
    after it was switched off. `own`: the caller brought its own runner, so nothing real is touched."""
    name = "FIELDKIT_CAPTURE_NO_SCHEDULE" if os.environ.get("FIELDKIT_CAPTURE_NO_SCHEDULE") else \
        "FIELDKIT_CAPTURE_DIR" if os.environ.get("FIELDKIT_CAPTURE_DIR") and not own else ""
    return f"skipped ({name})" if name else ""


def schedule_on(system=None, python=None, root=None, home=None, apply_fn=None):
    """P26: the periodic `capture scan`, only while capture is on (turn_off removes it, the scan itself does nothing
    when the switch is off). Same mechanism as the net check and the hog watch: a systemd user timer, a Task Scheduler
    task, a LaunchAgent (fieldkit/zero/schedule.py). -> "installed" | "ERROR ..."."""
    if _no_timers(own=apply_fn):
        return _no_timers(own=apply_fn)
    try:
        from ..core import settings
        from ..zero import schedule
        steps = schedule.plan(platform=system, python=python or python_exe(), root=root or settings.state_root(),
                              home=home, job=CAPTURE_JOB)
        if not steps:
            return "not-this-platform"
        return "installed" if (apply_fn or (lambda x: schedule.apply(x, say=lambda *_: None)))(steps) == 0 else "ERROR install failed"
    except Exception as exc:  # noqa: BLE001 - a schedule problem never stops capture from switching on
        return f"ERROR {type(exc).__name__}: {str(exc)[:100]}"


def schedule_off(run=_run, system=None):
    """Disable the periodic scan and the log-on catch-up where they exist. Returns {what: result}."""
    if _no_timers(own=run is not _run):
        return {"schedule": _no_timers(own=run is not _run)}
    system = system or sys.platform
    out = {}
    if system.startswith("win"):
        rc, _ = run(["schtasks", "/query", "/tn", WIN_TASK])
        out["task"] = "absent" if rc else ("disabled" if run(["schtasks", "/change", "/tn", WIN_TASK, "/disable"])[0] == 0
                                           else "ERROR could not disable")
        rc, _ = run(["reg", "query", WIN_RUN_KEY, "/v", WIN_RUN_NAME])
        out["logon"] = "absent" if rc else ("removed" if run(["reg", "delete", WIN_RUN_KEY, "/v", WIN_RUN_NAME, "/f"])[0] == 0
                                            else "ERROR could not remove")
    elif system.startswith("linux"):
        rc, _ = run(["systemctl", "--user", "is-enabled", LINUX_TIMER])
        out["timer"] = "absent" if rc else ("disabled" if run(["systemctl", "--user", "disable", "--now", LINUX_TIMER])[0] == 0
                                            else "ERROR could not disable")
    else:
        out["schedule"] = "not-this-platform"
    return out


def schedule_state(run=_run, system=None):
    if _no_timers(own=run is not _run):
        return {"schedule": _no_timers(own=run is not _run)}
    system = system or sys.platform
    if system.startswith("win"):
        rc, txt = run(["schtasks", "/query", "/tn", WIN_TASK, "/fo", "csv", "/nh"])
        task = "absent" if rc else ("disabled" if "Disabled" in txt else "enabled")
        logon = "absent" if run(["reg", "query", WIN_RUN_KEY, "/v", WIN_RUN_NAME])[0] else "present"
        return {"task": task, "logon": logon}
    if system.startswith("linux"):
        rc, txt = run(["systemctl", "--user", "is-enabled", LINUX_TIMER])
        return {"timer": txt.strip() if rc == 0 else "absent"}
    return {"schedule": "not-this-platform"}


# ---- commands -------------------------------------------------------------------------------------------------------
HEAL_EVERY_S = 3600


def ensure_schedule(now=None, run=_run, system=None, install=None):
    """While capture is on, put the scan timer back when it is missing; at most once an hour (a stamp file), so the
    capture hook can call it on every event at the cost of one stat. 2026-11-15: capture was switched on by the build
    loop and extended without a schedule (only `capture on` installed it); the timer was absent for days and the hooks
    alone missed 2574 calls that `capture scan` later found. -> "off" | "fresh" | "present" | the install answer."""
    if not is_on():
        return "off"
    stamp = st.capture_dir() / "schedule-heal.stamp"
    t = (now or _now()).timestamp()
    try:
        if stamp.is_file() and t - stamp.stat().st_mtime < HEAL_EVERY_S:
            return "fresh"
        stamp.parent.mkdir(parents=True, exist_ok=True)
        stamp.write_text(str(int(t)), encoding="utf-8")
        import os
        os.utime(stamp, (t, t))
    except OSError:
        return "fresh"
    sched = schedule_state(run, system)
    if "absent" not in sched.values():
        return "present"
    return (install or schedule_on)()


def turn_on(lesson, minutes=DEFAULT_MINUTES, home=None, py=None, now=None, owner=None, cap=MAX_MINUTES, schedule=None, project=None, scope=None):
    """owner/cap: a build-scoped capture (fieldkit.capture.loop) names who switched it on and lasts as long as the run;
    a manual lesson keeps the one-week cap (owner 2026-11-10; was 24 h)."""
    if not (lesson or "").strip():
        raise ValueError("--lesson is required: say what the harness is being taught")
    if not 1 <= minutes <= cap:
        raise ValueError(f"--for must be 1..{cap} minutes")
    t = now or _now()
    precision = "microseconds" if scope else "seconds"
    d = {"on": True, "lesson": lesson.strip(), "since": t.isoformat(timespec=precision),
         "until": (t + timedelta(minutes=minutes)).isoformat(timespec=precision)}
    if owner:
        d["owner"] = owner
    if project:                                               # P40: the project tag is the source of truth for distil
        d["project"] = project
    if scope:
        d["scope"] = {**scope, "since": d["since"], "until": d["until"], "lesson": d["lesson"]}
    _write(d)
    d["hooks_added"] = ({agent: "verified" for agent in scope["agents"]} if scope else
                        edit_settings(home or Path.home(), lambda s, a: add_hooks(s, a, py)))
    if schedule:                                              # the CLI passes schedule_on; tests and the build loop pass none
        d["schedule"] = schedule()
    return d


def extend(minutes=MAX_MINUTES, now=None, home=None, py=None, schedule=None):
    """The owner's yes to an extension (`fieldkit capture on --for N` with no --lesson): the same lesson and owner,
    a new end N minutes from now. Only on a switch that is on; hooks are re-added if missing."""
    cur = read()
    t = now or _now()
    if not is_on(cur, t) or cur.get("legacy"):
        raise ValueError("capture is not on: give --lesson WHY to switch it on")
    if not 1 <= minutes <= MAX_MINUTES:
        raise ValueError(f"--for must be 1..{MAX_MINUTES} minutes")
    d = {k: v for k, v in cur.items() if k not in ("until", "asked_until")}
    d["until"] = (t + timedelta(minutes=minutes)).isoformat(timespec="seconds")
    d["extended"] = t.isoformat(timespec="seconds")
    if d.get("scope"):
        errors = prepare_routes(d["scope"]["agents"], home)
        if errors:
            raise ValueError("selected lesson hooks could not be verified")
        d["scope"] = {**d["scope"], "until": d["until"]}
    _write(d)
    d["hooks_added"] = ({agent: "verified" for agent in d["scope"]["agents"]} if d.get("scope") else
                        edit_settings(home or Path.home(), lambda s, a: add_hooks(s, a, py)))
    if schedule:
        d["schedule"] = schedule()
    return d


def extension_due(d=None, now=None):
    """-> hours left when a live capture has under EXTEND_WITHIN_H left, else None."""
    d = read() if d is None else d
    t = now or _now()
    if not is_on(d, t) or not d.get("until"):
        return None
    try:
        left = (datetime.fromisoformat(d["until"]) - t).total_seconds() / 3600
    except ValueError:
        return None
    return left if left < EXTEND_WITHIN_H else None


def job_alive(owner):
    """G18.28/L28: True only on proof: the job `owner` names is in the task ledger, started, and its process is there
    (settle marks a gone process `died`). Anything else (no such job, not a task id, an error) is False: ask."""
    try:
        from ..lifecycle import tasks
        t = tasks.find(str(owner))
        if not t:
            return False
        tasks.settle({t.get("id", owner): t})
        return t.get("status") == "started"
    except Exception:  # noqa: BLE001 - no proof means the owner is asked, as before
        return False


def ask_extension(now=None, add=None, alive=None):
    """P26: a capture about to lapse is never extended or dropped silently. Under EXTEND_WITHIN_H h left, ONE owner
    inbox item (kind hardline, the only kind that reaches the owner) names the job and the owner's yes; asked once
    per end time (`asked_until` in switch.json). -> the hook line ("" when nothing is due). Never raises."""
    try:
        d = read()
        left = extension_due(d, now)
        if left is None:
            return ""
        job = d.get("owner") or d.get("lesson") or "a capture"
        until = d["until"]
        if d.get("owner") and (alive or job_alive)(d["owner"]):
            # L28: a job proven alive keeps its recording; nobody is asked, one ledger line says so
            t = now or _now()                            # the hooks are already in place: only the end moves
            d = {k: v for k, v in d.items() if k not in ("until", "asked_until")}
            d["until"] = (t + timedelta(minutes=MAX_MINUTES)).isoformat(timespec="seconds")
            d["auto_extended"] = f"{t.isoformat(timespec='seconds')} job {d['owner']} alive"
            _write(d)
            return ""
        line = (f"CAPTURE: {job} ends {until} ({left:.0f} h left); the owner decides an extension: "
                f"`fieldkit capture on --for {MAX_MINUTES}` (never extend it yourself).")
        if d.get("asked_until") != until:
            if add is None:
                from ..autopilot import inbox
                add = inbox.add
            add(f"Extend capture for {job}?",
                f"Capture for {job} (lesson: {d.get('lesson')}) stops at {until}, {left:.0f} h from now, and the job is still "
                "running. Without a yes the lessons after that time are not recorded.",
                f"fieldkit capture on --for {MAX_MINUTES}", kind="hardline", plan="P26",
                what=f"The recording of {job} runs out in {left:.0f} hours.",
                if_approve="Capture runs another week from the moment you run the command.",
                if_leave="Capture stops at the end time; later procedures, errors and fixes of this job are not learned.",
                explain=dict(project="Fieldkit", plain=f"The recording of {job} runs out in {left:.0f} hours.",
                             approve_effect="Capture runs another week.", leave_effect="Capture stops at the end time."))
            d["asked_until"] = until
            _write(d)
        return line
    except Exception as exc:  # noqa: BLE001 - a courtesy line must never break the session's hook
        try:                                              # ...but a failed inbox add is written down, not lost (B031-19)
            st.Store().log_error("switch.ask_extension", exc)
        except Exception:  # noqa: BLE001
            pass
        return ""


def turn_off(home=None, run=_run, system=None, now=None):
    prev = read()
    d = {"on": False, "since": (now or _now()).isoformat(timespec="seconds"),
         "last_lesson": prev.get("lesson") or prev.get("last_lesson"),
         "last_project": prev.get("project") or prev.get("last_project")}
    if prev.get("scope"):
        d["scope"] = prev["scope"]
        if prev.get("on"):
            ended = (now or _now()).isoformat(timespec="microseconds")
            d["scope"] = {**d["scope"], "until": min(d["scope"]["until"], ended)}
    _write(d)
    d["hooks_removed"] = remove_routes([*EVENTS, *(d.get("scope") or {}).get("agents", ())], home)
    d["schedule"] = schedule_off(run, system)
    return d


def state(home=None, run=_run, system=None, now=None):
    d = read()
    hooks = {}
    for agent in EVENTS:
        try:
            s = _load(settings_file(agent, home or Path.home()))
            hooks[agent] = count_hooks(s) if s is not None else "no settings file"
        except (OSError, ValueError) as exc:
            hooks[agent] = f"ERROR {exc}"
    try:
        hooks["agy"] = int(agy.owned(agy.load(home or Path.home()).get(agy.NAME)))
    except (OSError, ValueError) as exc:
        hooks["agy"] = f"ERROR {exc}"
    on = is_on(d, now)
    word = "on" if on else ("expired" if d.get("on") else "off")
    return {"capture": word, "extension_due_h": extension_due(d, now), "switch": d, "hooks": hooks, "schedule": schedule_state(run, system)}


def _print(a, data, lines, nxt):
    data["next"] = nxt
    if a.json:
        print(json.dumps(data, indent=1, ensure_ascii=False))
    else:
        print("\n".join(lines))
        print(f"NEXT: {nxt}")


def _errors(res):
    return [f"{k}: {v}" for k, v in res.items() if isinstance(v, str) and v.startswith("ERROR")]


def cmd_on(a):
    try:
        current = read()
        if current.get("scope") and a.lesson:
            raise ValueError("use fieldkit capture start for a new lesson after a scoped capture")
        if not a.lesson and current.get("on") and not current.get("legacy"):
            d = extend(a.minutes, schedule=schedule_on)    # the owner's yes to an extension: same lesson, new end
            d["lesson"] = d.get("lesson")
        else:
            d = turn_on(a.lesson, a.minutes, schedule=schedule_on)
    except ValueError as exc:
        print(f"capture on: {exc}", file=sys.stderr)
        return 2
    errs = _errors(d["hooks_added"]) + _errors({"scan timer": d.get("schedule", "")})
    lines = [f"capture ON until {d['until']} for lesson: {d['lesson']}",
             "hooks added: " + ", ".join(f"{k} {v}" for k, v in d["hooks_added"].items()),
             f"scan timer: {d.get('schedule', 'not installed')} (every {SCAN_EVERY_MIN} min while capture is on)"] + errs
    if d.get("extended"):
        lines[0] = f"capture EXTENDED until {d['until']} for lesson: {d['lesson']}"
    _print(a, d, lines, "new sessions capture; an open session picks the hooks up at its next start. "
                        "`fieldkit capture off` when the lesson is done")
    return 1 if errs else 0


def _offer_lesson(d, r, prev, every):
    """G19.551 step 14: a lesson that was distilled (an episode, a candidate or an adopted tool) is offered to the learning
    harness: its project, and every harness when --every-project. No model, no network."""
    lesson = prev.get("lesson") or prev.get("last_lesson")
    if not lesson or not (r.get("episodes") or r.get("candidates") or r.get("adopted")):
        return []
    from ..method import lessonwire
    e = lessonwire.offer_captured(lesson, prev.get("project") or d.get("last_project"), every)
    d["lesson_offer"] = e
    return [f"lesson offered to the learning harness: {e['id']} (for {', '.join(e['every_project']) or 'no project'}); see `fieldkit lessons wire`"]


def cmd_off(a):
    from . import scan

    prev = read()
    scope = prev.get("scope")
    since = (scope.get("retrospective_since") or scope["since"]) if scope else prev.get("since")
    d = turn_off()
    errs = _errors(d["hooks_removed"]) + _errors(d["schedule"])
    lines = ["capture OFF", "hooks removed: " + ", ".join(f"{k} {v}" for k, v in d["hooks_removed"].items()),
             "schedule: " + ", ".join(f"{k} {v}" for k, v in d["schedule"].items())] + errs
    nxt = "nothing to do" if not errs else "fix the ERROR lines above"
    if scope:
        try:
            catchup = scan.scan(scope=d["scope"])
        except (OSError, ValueError) as exc:
            d["catchup_error"] = f"{exc}"
            _print(a, d, [*lines, f"lesson catch-up ERROR: {exc}"], "restore the selected transcripts and repeat capture off")
            return 1
        d["catchup"] = catchup
        lines.append(f"lesson catch-up: {catchup['calls']} additional call(s)")
    if getattr(a, "distill", False):
        from . import loop
        r = loop.distil(since, "manual", project=d.get("last_project"), scope=scope)
        d["distil"] = r
        lines.append(f"distil: {r['episodes']} episode(s), {len(r['candidates'])} candidate tool(s), {len(r['ledger'])} ledger line(s)")
        lines += _offer_lesson(d, r, prev, getattr(a, "every_project", False))
        nxt = "candidates in state/capture/candidates/ (fieldkit mutate, then fieldkit adopt); ledger lines in state/capture/agent-ledger.jsonl"
    _print(a, d, lines, nxt)
    return 1 if errs else 0


def cmd_state(a):
    d = state()
    left = sum(v for v in d["hooks"].values() if isinstance(v, int))
    sw = d["switch"]
    lines = [f"capture {d['capture'].upper()}" + (f" until {sw['until']} - lesson: {sw.get('lesson')}" if sw.get("until") else "")
             + (" (no switch.json: legacy, records as before)" if sw.get("legacy") else ""),
             "hooks: " + ", ".join(f"{k} {v}" for k, v in d["hooks"].items()),
             "schedule: " + ", ".join(f"{k} {v}" for k, v in d["schedule"].items())]
    if d.get("extension_due_h") is not None:
        lines.append(ask_extension())
    nxt = ("nothing to do" if d["capture"] == "off" and not left else
           "`fieldkit capture off` (expired, hooks still in)" if d["capture"] == "expired" else
           "`fieldkit capture off` when the lesson is done" if d["capture"] == "on" else
           "`fieldkit capture off` to remove the hooks left behind")
    _print(a, d, lines, nxt)
    return 3 if a.check and (d["capture"] != "off" or left) else 0
