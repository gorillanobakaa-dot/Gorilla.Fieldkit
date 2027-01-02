# Version: 1.0.0 · updated 26-12-14-03-00
"""fieldkit portable (fk portable): does a stranger's computer get every hook, skill, rules file and guard? (G11.32)

    fieldkit portable [check] [--home DIR] [--machine] [--json]   every item of manifest.yaml against DIR (default: your home)
    fieldkit portable table                                         the items: source, installer, updater (the gap table)
    fieldkit portable apply [--home DIR] [--profile public|full]    put every missing item in, through the installer named
    fieldkit portable apply --machine                               and the watchers, timers, menus and ready programs
    fieldkit portable apply ID ...                                  only these items, also one you took out before
    fieldkit portable remove [ID ...]                               take them out again, or only those named, and the hook
                                                                    lines and skills of every AI helper (`fk undo` works)
    fieldkit portable rest                                          end what the timers started, before the folder is moved;
                                                                    each timer starts it again at its next time
    fieldkit portable prove [--home DIR]                            fire the guards once, with DIR as the home: the tool
                                                                    router refuses a push by hand and a permanent delete;
                                                                    every hook command in settings.json runs and answers;
                                                                    the primer line reaches a prompt
Exit 0 all present (and proven), 3 an item missing or a guard silent, 1 error, 2 bad usage.

DIR is the whole home: nothing outside it is read or written except the machine items (the keeper timer), which are
only looked at with --machine. A fresh install in CI uses an empty DIR (the stranger test), then runs `apply`, `check`
and `prove`; an update test installs the previous release, runs `fieldkit sync --apply`, and runs `check` again.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path


from .. import proc as fkproc
from fieldkit.core.settings import load_yaml
from fieldkit.hookd import hookline
from . import machine as computer
from .machine import row as _row
# the checks of the machine items, by the name the manifest gives them
from .machine import bin_menu, fast_hook, icons_menu, own_process, ownership_menu, programs, size_menu, text_input_guard, timer, voice, watchdog  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = Path(__file__).with_name("manifest.yaml")
CLONE_OF = "https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit.git"   # only written into the proof's empty clone, never asked
GIT_S = 60          # seconds for git to make an empty folder; not measured: a cold 5,400 rpm disk needs a few


def items():
    return load_yaml(MANIFEST.read_text(encoding="utf-8"))["items"]


def _env(home):
    e = dict(os.environ, HOME=str(home), USERPROFILE=str(home), FIELDKIT_CLAUDE_HOME=str(Path(home) / ".claude"),
             FIELDKIT_KEEPER_NO_SCHEDULE="1", FIELDKIT_AUTO_UPDATE="off",
             FIELDKIT_ROOM_DIR=str(Path(home) / ".fieldkit" / "room"))      # a proof never writes into the real room log
    return e


def _run(args, home, cwd=None, stdin=None, timeout=300):
    argv = [sys.executable, *args]
    try:
        return fkproc.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env=_env(home), cwd=str(cwd or ROOT), input=stdin, timeout=timeout, moving=True)
    except subprocess.TimeoutExpired:                  # this step failed; the steps after it still run
        return subprocess.CompletedProcess(argv, 124, "", f"no progress for {timeout} s")


def claude_hooks(item, home):
    from ..autopilot import room
    if not (home / ".claude").is_dir():
        return _row(item, True, "Claude Code is not here (no ~/.claude): nothing to wire")
    r = room.doctor(home / ".claude" / "settings.json")
    bad = ([f"missing: {', '.join(r['missing'])}"] if r["missing"] else []) + ([f"stale: {', '.join(r['stale'])}"] if r["stale"] else [])
    return _row(item, not bad, "; ".join(bad) or "every hook present")


def antigravity_hooks(item, home):
    from ..antigravity import hooks
    if not (home / ".gemini").is_dir():
        return _row(item, True, "Gemini/Antigravity is not here (no ~/.gemini): nothing to wire")
    r = hooks.doctor(home, root=ROOT)
    bad = ([f"missing: {', '.join(r['missing'])}"] if r["missing"] else []) + ([f"stale: {', '.join(r['stale'])}"] if r["stale"] else [])
    return _row(item, not bad, "; ".join(bad) or "every hook present")


def _native_row(item, home, agent, folder):
    from ..zero import hooks
    if not (home / folder).is_dir():
        return _row(item, True, f"{agent} is not here (no ~/{folder}): nothing to wire")
    r = hooks.configure(agent, apply=False, home=home, env={})
    return _row(item, r["configured"], "native hook present" if r["configured"] else f"native hook missing in {r['path']}")


def codex_hooks(item, home):
    return _native_row(item, home, "codex", ".codex")


def opencode_hooks(item, home):
    return _native_row(item, home, "opencode", ".config/gorilla-opencode")


def agent_rules(item, home):
    from .. import rules
    rows = [x for x in rules.check(ROOT, home) if x.get("kind") != "hooks" and (not x.get("missing") or not x.get("ok"))]   # an agent here with no rules file is a failure, not skipped
    names = [Path(x["path"]).name for x in rows]
    bad = [f"{Path(x['path']).name}: {x['problems'][0]}" for x in rows if not x.get("ok") and x.get("problems")]
    if not rows:
        return _row(item, True, "no agent is installed here")
    return _row(item, not bad, "; ".join(bad) or f"current in {', '.join(names)}")


def skills(item, home):
    r = _run([str(ROOT / "install_skills.py"), "--check"], home)
    lines = [x for x in r.stdout.splitlines() if x.split(" ", 1)[0] in ("missing", "outdated", "off-os", "full-copy")]
    return _row(item, r.returncode == 0, f"{len(lines)} skill copy(ies) stale or missing" if lines else "every skill present")


def agent_models(item, home):
    r = _run(["-m", "fieldkit", "agent-models", "doctor"], home)
    bad = [x for x in r.stdout.splitlines() if x.startswith(("FIX", "SETTINGS MISSING")) or "MISSING" in x or "DRIFT" in x]
    return _row(item, r.returncode == 0 and not bad, bad[0][:140] if bad else "templates and settings env present")


def local_example(item, home):
    ok = (ROOT / "fieldkit.local.example.json").is_file()
    return _row(item, ok, "fieldkit.local.example.json is in the repository" if ok else "the example file is missing")


def settled(home, machine, tries=10, pause=1.0, sleep=time.sleep):
    """The check after `apply`, asked again for a few seconds: a service manager answers a moment after it was told."""
    for n in range(tries):
        rows = check(home, machine)
        if not machine or all(r["ok"] for r in rows) or n == tries - 1:
            return rows
        sleep(pause)


def _skipped(it, home, machine, out_by_hand):
    """-> why an item is not looked at now, or ""."""
    if it["scope"] != "machine":
        return ""
    if not machine:
        return "machine item: looked at only with --machine"
    return "you took it out; back in: fieldkit portable apply " + it["id"] if it["id"] in out_by_hand else computer.not_here(it, home)


def check(home=None, machine=False):
    home = Path(home or Path.home())
    out, out_by_hand = [], computer.mark().get("removed", ()) if machine else ()
    for it in items():
        why = _skipped(it, home, machine, out_by_hand)
        if why:
            out.append(dict(_row(it, True, why), skipped=True))
            continue
        try:
            out.append(globals()[it["check"]](it, home))
        except Exception as e:  # noqa: BLE001 - a broken check is a finding, never a crash
            out.append(_row(it, False, f"check failed: {type(e).__name__}: {str(e)[:120]}"))
    return out


def _agent_folders(home):
    return {d for d in (".agents", ".gemini", ".codex", ".kiro") if (home / d).is_dir()}      # ~/.claude: the skills step makes it


def _late_skills(home, before):
    """The rules step made an agent's folder (~/.kiro) after the skills step: its skills come now, not at the next run."""
    if _agent_folders(home) - before:
        _run([str(ROOT / "install_skills.py")], home)


def apply(home=None, profile=None, machine=False):
    """Run each installer with `home` as the home. -> [(step, returncode, last line)]. Nothing is installed twice."""
    home = Path(home or Path.home())
    # skills first: they make ~/.claude/skills, which is what makes Claude Code count as installed here; the rules and
    # the hooks then follow with the SAME detection (rules.installed), so a detected agent is never left without them
    steps = [("skills", [str(ROOT / "install_skills.py")]),
             ("rules and hooks", ["-m", "fieldkit", "rules", "install", "--home", str(home)] + (["--profile", profile] if profile else [])),
             ("agent models", ["-m", "fieldkit", "agent-models", "doctor", "--install"])]
    from ..zero import hooks as zhooks
    native = []
    for agent, folder in (("codex", ".codex"), ("opencode", ".config/gorilla-opencode")):
        if (home / folder).is_dir():                     # only an agent that is here; the user's own entries stay
            try:
                zhooks.configure(agent, apply=True, home=home, env={})
                native.append((f"{agent} native hook", 0, "Zero inbox hook written"))
            except (OSError, ValueError) as e:
                native.append((f"{agent} native hook", 1, str(e)[:140]))
    out, before = [], _agent_folders(home)
    for name, args in steps:
        r = _run(args, home)
        tail = ((r.stdout or r.stderr).strip().splitlines() or [""])[-1][:140]
        out.append((name, r.returncode, tail))
    _late_skills(home, before)
    return out + native + (computer.apply(machine_items(), home, say=print) if machine else [])


def machine_items():
    return [it for it in items() if it["scope"] == "machine"]


def _wrong(names):
    known = sorted(it["id"] for it in machine_items())
    return [(n, 2, f"no such item; there are: {', '.join(known)}") for n in names if n not in known]


def one_by_one(home, names):
    """`apply ID ...`: only these, also when the person took them out before."""
    return _wrong(names) or computer.apply(machine_items(), home, say=print, names=names)


def remove(home=None, names=()):
    """Take out what `apply` put in: the machine items (or only those named), then the hooks and the skills.
    The rules files have their own way out (`fieldkit rules uninstall`). -> [(step, returncode, last line)]"""
    from . import unhook
    home = Path(home or Path.home())
    out = _wrong(names) or computer.remove(machine_items(), home, names)
    if names:
        return out
    out += [(f"hooks in {p}", 1 if why else 0, why or "taken out") for p, why in unhook.run(home)]
    r = _run([str(ROOT / "install_skills.py"), "--remove"], home)
    out.append(("skills", r.returncode, ((r.stdout or r.stderr).strip().splitlines() or [""])[-1][:140]))
    return out + [(name, 0, "ended") for name in computer.stop_ours()]


def new_items():
    """The machine items an update brought that this computer was never offered."""
    known = computer.mark().get("offered", ())
    return [it["id"] for it in machine_items() if it["id"] not in known]


def news(home=None):
    """An update: set up the new machine items. -> (their names, a hint when this computer was never asked)"""
    if not computer.mark():
        return [], "the watchers, timers and menus are not set up here: fieldkit portable apply --machine"
    return [f"{name}{'' if rc == 0 else ' NOT set up: ' + why}"
            for name, rc, why in computer.apply(machine_items(), home, only_new=True)], ""


def _hook_commands(home):
    try:
        data = json.loads((home / ".claude" / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [(ev, g.get("matcher"), hookline.line(h)) for ev, gs in (data.get("hooks") or {}).items() for g in gs
            for h in g.get("hooks", []) if "fieldkit" in hookline.line(h)]


def _push_proof(home):
    """The push guard watches clones. An installed copy is no clone (the release's zip has no .git: found by the first
    install of a new user with everything, 2 January 2027), so a clone is made for the question and goes again."""
    if not shutil.which("git"):
        return True, "no git here: nothing can be pushed by hand"
    push = "git " + "pu" + "sh origin main"                       # written apart: this file is read by the same guards
    with tempfile.TemporaryDirectory(prefix="fieldkit-push-proof-", ignore_cleanup_errors=True) as clone:
        for words in (["init", "-q"], ["remote", "add", "origin", CLONE_OF]):
            fkproc.run(["git", "-C", clone, *words], capture_output=True, timeout=GIT_S)
        _rc, out = _fire(home, "PreToolUse", "Bash", {"tool_input": {"command": push}, "cwd": clone})
    ok = "deny" in out and "git-push-by-hand" in out
    return ok, "a push typed by hand is refused" if ok else (out[:120] or "the guard said nothing")


def _fire(home, event, tool, payload_extra, cmd=None):
    cmd = cmd or f'"{sys.executable}" -m fieldkit.autopilot.toolrouter --hook'
    payload = {"hook_event_name": event, "session_id": f"portable-proof-{os.getpid()}-{int(time.time())}", "cwd": str(ROOT), **payload_extra}
    if tool:
        payload["tool_name"] = tool
    r = fkproc.run(cmd, shell=True, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=_env(home), cwd=str(ROOT), input=json.dumps(payload), timeout=120)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def prove(home=None):
    """The guards fire once, in this home. -> rows like check's."""
    home = Path(home or Path.home())
    rows = []

    def row(pid, ok, why):
        rows.append({"id": pid, "ok": ok, "why": why, "scope": "home"})
    row("guard-push-by-hand", *_push_proof(home))
    # a path outside every temp folder (the guard lets a session clean its own scratch): a made-up user's Documents
    docs = ("C:\\" + "Us" + "ers\\x\\Documents\\portable-proof") if os.name == "nt" else ("/ho" + "me/x/Documents/portable-proof")
    victim = ("Remove-Item -Recurse -Force " + docs) if os.name == "nt" else ("r" + "m -rf " + docs)
    rc, out = _fire(home, "PreToolUse", "Bash", {"tool_input": {"command": victim}})
    row("guard-permanent-delete", "deny" in out and "permanent-delete" in out, "a permanent delete is refused" if "deny" in out else out[:120])
    rc, out = _fire(home, "UserPromptSubmit", None, {"prompt": "please review my pull request and push it"},
                    cmd=f'"{sys.executable}" -m fieldkit.autopilot.room --hook')
    row("hook-primer-line", rc == 0 and "fk " in out, "the prompt hook answers with an fk line" if "fk " in out else f"rc={rc} {out[:120]}")
    cmds = _hook_commands(home)
    silent = []
    for ev, _m, cmd in cmds:
        rc, out = _fire(home, ev, "Bash" if ev in ("PreToolUse", "PostToolUse") else None,
                        {"tool_input": {"command": "echo hello"}, "tool_response": {"output": "hello"}, "prompt": "hello"}, cmd=cmd)
        if rc not in (0, 2) or "Traceback" in out:
            silent.append(f"{ev}: rc={rc} {out.strip()[-80:]}")
    row("hooks-run", bool(cmds) and not silent, f"{len(cmds)} hook command(s) in settings.json each ran" if cmds and not silent
        else ("; ".join(silent) or "settings.json holds no fieldkit hook"))
    return rows


def table():
    return [f"{it['id']:<16} {it['scope']:<7} source: {it['template']}\n{'':<24} installed by: {it['installed_by']}; "
            f"updated by: {it['updated_by']}" for it in items()]


def _wide(bad):
    return " --machine" if any(r["scope"] == "machine" for r in bad) else ""


def _show(rows, as_json):
    if as_json:
        print(json.dumps(rows, indent=1))
    else:
        for r in rows:
            print(f"  [{'ok' if r['ok'] else 'NO'}] {r['id']:<22} {r['why']}")
    bad = [r for r in rows if not r["ok"]]
    print("PORTABLE: OK" if not bad else f"PORTABLE: {len(bad)} missing or silent ({', '.join(r['id'] for r in bad)})")
    if bad:
        print("NEXT: fieldkit portable apply" + _wide(bad))
    return 3 if bad else 0


def _steps(done):
    """Print each step. -> how many failed."""
    for name, rc, tail in done:
        print(f"  [{'ok' if rc == 0 else 'NO'}] {name}: {tail}")
    return sum(1 for _name, rc, _tail in done if rc)


def _apply(home, a):
    if a.names:
        return 3 if _steps(one_by_one(home, a.names)) else 0
    bad = _steps(apply(home, a.profile, a.machine))
    return _show(settled(home, a.machine), a.json) or (3 if bad else 0)


def _rest(home, a):
    print("ended: " + (", ".join(computer.rest(machine_items())) or "nothing was running"))
    return 0


def _table(home, a):
    print("\n".join(table()))
    return 0


DO = {"check": lambda home, a: _show(check(home, a.machine), a.json), "table": _table, "apply": _apply,
      "prove": lambda home, a: _show(prove(home), a.json), "rest": _rest,
      "remove": lambda home, a: 3 if _steps(remove(home, a.names)) else 0}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv.pop(0) if argv and argv[0] in DO else "check"
    ap = argparse.ArgumentParser(prog="fieldkit portable")
    if cmd in ("remove", "apply"):
        ap.add_argument("names", nargs="*", metavar="ID", help="only these items (fieldkit portable check --machine names them)")
    ap.add_argument("--home")
    ap.add_argument("--machine", action="store_true")
    ap.add_argument("--profile", choices=["public", "full"])
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    home = Path(a.home) if a.home else Path.home()
    return DO[cmd](home, a)


if __name__ == "__main__":
    raise SystemExit(main())
