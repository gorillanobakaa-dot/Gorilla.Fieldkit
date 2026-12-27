# Version: 1.1.0 · updated 26-10-26
"""The resource watchdog: memory hogs, leaks, idle local models, orphans, pile-ups, pinned CPU, heat, disk. Deterministic.

    fieldkit hog check [--json]           one pass: the findings, one summary line; exit 0 OK, 1 WARN, 2 ACT
    fieldkit hog check also prints: top CPU and RAM processes with their fieldkit command, listeners per station
                                          (duplicates flagged), and whether the installed copy is behind main
    fieldkit hog act [--dry-run]          one pass, then the safe actions (unload idle models, stop registered orphans)
    fieldkit hog watch                    what the schedule runs every 5 minutes: sample, act, log, exit
    fieldkit hog preflight                the ONE preflight's checks now (every guarded run does this first; exit 2 = stop)
    fieldkit hog register PID [--cap 3h] [--why TEXT]   a process this harness started (stopped only if its session ends)
    fieldkit hog log [N]                  the last N actions
    fieldkit hog doctor                   psutil, lms, the schedule, the room hook, the state folder
    fieldkit hog install [--apply]        the schedule: Windows task (5 min, as you), systemd user timer, launchd agent

WHY (owner, 2026-10-26 01:3x)
    LM Studio's llama-server held 43 GB for hours (Qwen3.6-35B-A3B loaded by a release session, IDLE, nobody using
    it): RAM 58.6/63.7 GB, the fans screamed and the owner woke up. Unloading it brought RAM to 15.3 GB. "We can't
    afford to burn this computer down ... Speed is crucial here." A slow machine makes every session slower, and
    sessions are paid by the hour.

THE RULES (numbers in thresholds.json; override in state/hog/thresholds.json; see rules.py)
    ram        used >= 80% warn, >= 90% act (used = total - available); commit charge 85% / 95%; top processes
    limits     desktop heap (visible windows 300 / 600), USER or GDI objects of one process 7000 / 9000 (quota
               10000), handles of one process 50k / 150k, processes 700 / 1200, copies of one program 100 / 250,
               pagefile thrashing 1000 / 4000 pages/s. Born 2026-11-23: 802 terminal windows froze the laptop
               (desktop heap) while RAM looked fine. Any of them at warn makes the preflight refuse heavy jobs.
    model      LM Studio (lms ps) or Ollama (/api/ps on loopback) model idle > 15 min (5 min when RAM is at the act
               line) -> unload. Idle = no request in LM Studio's server log (lms's own questions do not count) /
               Ollama's expires_at unmoved across samples. No log evidence = no unload. Reversible: it reloads.
    leak       working set never dropped across >= 6 samples over 30 min and grew >= 1 GB -> reported with its curve
    cpu        >= 95% of a core in every interval over 10 min -> reported (TextInputHost's loop)
    temp       >= 85 C warn, >= 95 C act (reported; fieldkit thermal monitor is what caps the CPU)
    disk       free < 10% warn, < 5% act (reported with the fieldkit size command that shows where it went)
    orphan     a REGISTERED process (pid and creation time both match) whose session process is gone -> stopped, with
               its own children. Older than its cap: reported only, age alone stops nothing. Nothing outside the
               registry is ever stopped, never by name (registry.py).
    service    a registered process of a service class (the link listener, the relay: they outlive the session that
               started them) is never stopped as an orphan; a dead one is reported with its restart line. Born
               2026-10-28: the hog stopped the L15's link listener when its session ended; the cable was deaf 54 min.
    pileup     a live parent holding > 20 children of one class (conhost, bash, python, node, powershell, cmd), or
               >= 10 of them started > 12 h before its newest one -> reported with its own parent, the count, their
               working set and the fix. Never stopped. Born 2026-10-26: Claude Desktop's NodeService held 33 consoles
               it never closed (61 conhost in Task Manager).

Every action: state/hog/actions.jsonl (what, why, numbers before/after) and one ROOM line (verb stop), which every
session, the command post included, sees on its next hook. The room hook also prints ONE line at a prompt when the
last watch found something (hook_line). Local only: nothing leaves the machine (probe.py).
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

from . import rules
from ..core import heldfile

HERE = Path(__file__).resolve().parent
DEFAULTS = HERE / "thresholds.json"


def state_dir():
    from .registry import state_dir as d
    return d()


def config():
    cfg = json.loads(DEFAULTS.read_text(encoding="utf-8"))
    local = state_dir() / "thresholds.json"
    if local.is_file():
        cfg.update(json.loads(local.read_text(encoding="utf-8")))
    return cfg


def history(cfg, now):
    p = state_dir() / "samples.jsonl"
    if not p.is_file():
        return []
    out = []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            h = json.loads(line)
        except ValueError:
            continue
        if now - h.get("t", 0) <= cfg["sample_keep_min"] * 60:
            out.append(h)
    return out


def save_sample(facts, hist, cfg):
    slim = {"t": facts["t"], "procs": [[p["pid"], p["ctime"], p["name"], p["rss"], p["cpu_s"]] for p in facts["procs"]],
            "ollama": {m["name"]: m.get("expires_at") for m in (facts.get("ollama") or {}).get("models") or []}}
    keep = [h for h in hist if facts["t"] - h["t"] <= cfg["sample_keep_min"] * 60] + [slim]
    p = state_dir() / "samples.jsonl"
    tmp = p.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(h) + "\n" for h in keep), encoding="utf-8")
    heldfile.replace_quiet(tmp, p)


def _hook_server_lives():
    """G18.98: a hook server that ends after every call (every hook pays a cold start)."""
    try:
        from ..hookd import switch as hookd_switch
        return hookd_switch.hog_findings()
    except Exception:  # noqa: BLE001 - one look that fails never hides the others
        return []


def helpers_missing_once(cfg=None):
    """G19.135: say ONCE which helper programs are missing or wait for a license, with the one install line; the next
    run says nothing until the list changes. -> a finding list (severity ok: information, never an alarm)."""
    from ..who import answers
    res = answers.tools(cfg)
    gone = sorted(r["tool"] for r in res["tools"] if r["state"] != "ready")
    seen = state_dir() / "helpers-told.json"
    try:
        told = json.loads(seen.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        told = None
    if not gone or told == gone:
        return []
    seen.write_text(json.dumps(gone), encoding="utf-8")
    nxt = (res["next"] or ["fieldkit who tools"])[0]
    return [rules._f("helpers_missing", "ok", f"helper programs missing or waiting for a license: {', '.join(gone)}. {nxt}",
                     {"tools": gone})]


def _helpers_told():
    try:                            # G19.135: the missing helper programs, told once
        return helpers_missing_once()
    except Exception:  # noqa: BLE001 - one look that fails never hides the others
        return []


def check(cfg=None, facts=None, hist=None, reg=None, sample=False, watch_pass=None):
    from . import probe, registry
    cfg = cfg or config()
    reg = registry.load() if reg is None else reg
    live = facts is None
    if facts is None:
        facts = probe.gather(cfg, keep={(e["pid"], e["ctime"]) for e in reg})
    hist = history(cfg, facts["t"]) if hist is None else hist
    if live:
        facts["loops"] = registry.loops()
    found = registry.mark("look", rules.evaluate(facts, hist, reg, cfg))
    if live:                        # stale scratch jobs: reported with the orphans, never deleted by the hog
        try:
            from .. import scratch
            found += registry.mark("scratch", scratch.hog_findings())
        except Exception:
            pass
        try:                        # idle agent sessions and the RAM they hold: reported, archived by the command post
            from ..lifecycle import sweep
            found += registry.mark("sessions", sweep.hog_findings())
        except Exception:
            pass
        found += _hook_server_lives()
        found += _helpers_told()
        try:                        # process leaks (P28): console hosts, duplicate singletons, orphans, zombies
            from . import leaks
            result = registry.mark("leaks", leaks.sweep(act=False, cfg=cfg))
            found += result["findings"]
            if watch_pass is not None:
                watch_pass["leaks"] = result
        except Exception:
            pass
        try:                        # P28 A: deaf stations with a waiting note
            from ..peers import ear_wake
            zero, waiting = registry.mark("ears", ear_wake.scan())
            found += ear_wake.hog_findings(waiting)
            if watch_pass is not None and zero:
                watch_pass["waiting"] = bool(waiting)
        except Exception:
            pass
    if sample:
        save_sample(facts, hist, cfg)
        reg = registry.prune(facts["alive"])
    last = {"t": facts["t"], "severity": rules.worst(found), "summary": rules.summary(found), "findings": found,
            "ram": facts.get("ram"), "lms": {k: v for k, v in (facts.get("lms") or {}).items() if k != "activity"}}
    (state_dir() / "last.json").write_text(json.dumps(last, indent=1), encoding="utf-8")
    return facts, found


# ---- actions -----------------------------------------------------------------------------------------------------
def _ram_used():
    import psutil
    v = psutil.virtual_memory()
    return v.total - v.available


def unload_lms(a, facts, run=None):
    import subprocess
    from fieldkit import proc as fkproc
    run = run or fkproc.run
    exe = (facts.get("lms") or {}).get("exe")
    if not exe:
        return False, "no lms CLI"
    r = run([exe, "unload", a["id"]], capture_output=True, text=True, timeout=120)
    if r.returncode == 0:
        _journal_command(f"you unloaded the model {a['id']} (undo loads it again)", [exe, "load", a["id"]])
    return r.returncode == 0, (r.stdout + r.stderr).strip()[:200]


def _journal_command(words, inverse):
    """The hog is automatic: a failure to journal never stops it."""
    try:
        from ..method import undo
        undo.record_command("setting", words, inverse)
    except Exception:  # noqa: BLE001
        pass


def unload_ollama(a, facts, cfg, opener=None):
    import urllib.request
    from .probe import loopback
    req = urllib.request.Request(loopback(cfg["ollama_url"]) + "/api/generate", method="POST",
                                 data=json.dumps({"model": a["name"], "keep_alive": 0}).encode(),
                                 headers={"Content-Type": "application/json"})
    with (opener or urllib.request.urlopen)(req, timeout=30) as r:
        ok = 200 <= r.status < 300
        if ok:
            _journal_command(f"you unloaded the model {a['name']} (undo loads it again)",
                             [sys.executable, "-m", "fieldkit.method.relaunch", "ollama", loopback(cfg["ollama_url"]), a["name"]])
        return ok, f"HTTP {r.status}"


def kill(a):
    """Stop a registered process and its children, only if pid AND creation time still match."""
    import psutil
    from .probe import ct
    try:
        p = psutil.Process(a["pid"])
        if ct(p.create_time()) != a["ctime"]:
            return False, "creation time differs: the PID was reused, not ours, left alone"
        from fieldkit import proc as fkproc
        procs = fkproc.tree(p.pid)[::-1]
        try:
            from ..method import relaunch
            relaunch.journal_stopped("a process", relaunch.capture(p))   # undo starts it again; its unsaved work is gone
        except Exception:  # noqa: BLE001 - the hog never stops on its journal
            pass
        for x in procs:
            try:
                x.terminate()
            except psutil.Error:
                pass
        # G19.277 (W29): no kill on the clock. Survivors are reported once and left running; the person decides.
        _gone, alive = psutil.wait_procs(procs, timeout=5)
        return True, f"stopped {len(procs)} process(es)" + (
            f", {len(alive)} still running after terminate (left alone, not killed)" if alive else "")
    except psutil.NoSuchProcess:
        return True, "already gone"
    except psutil.Error as e:
        return False, str(e)[:200]


def allowed(a, cfg):
    if a["kind"] in ("unload_lms", "unload_ollama"):
        return cfg["act_unload_idle_models"]
    if a["kind"] == "kill":
        return cfg["act_kill_orphans"]
    return False


def log_action(rec):
    with open(state_dir() / "actions.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")
    try:
        from ..autopilot import room
        obj = f"pid={rec['action'].get('pid')}" if rec["action"]["kind"] == "kill" else \
            f"model={rec['action'].get('id') or rec['action'].get('name')}"
        room.append(room.line_for("fieldkit-hog", "", "stop", obj,
                                  f"hog {rec['action']['kind']} {'OK' if rec['ok'] else 'FAILED'}: {rec['why']} | RAM "
                                  f"{rec['ram_before'] / 2**30:.1f} -> {rec['ram_after'] / 2**30:.1f} GB | {rec['result']}"))
    except Exception:
        pass


def act(cfg=None, facts=None, found=None, dry=False, settle=3.0, do=None):
    cfg = cfg or config()
    if facts is None or found is None:
        facts, found = check(cfg, sample=True)
    done = []
    for f in found:
        a = f.get("action")
        if not a or not allowed(a, cfg):
            continue
        if dry:
            done.append({"action": a, "why": f["line"], "ok": None, "result": "dry run"})
            continue
        before = _ram_used()
        try:
            if do:
                ok, res = do(a)
            elif a["kind"] == "unload_lms":
                ok, res = unload_lms(a, facts)
            elif a["kind"] == "unload_ollama":
                ok, res = unload_ollama(a, facts, cfg)
            else:
                ok, res = kill(a)
        except Exception as e:
            ok, res = False, str(e)[:200]
        time.sleep(settle)
        rec = {"t": time.time(), "at": rules.stamp(), "action": a, "why": f["line"], "numbers": f["numbers"],
               "ok": ok, "result": res, "ram_before": before, "ram_after": _ram_used()}
        log_action(rec)
        done.append(rec)
    return done


def _watch_leaks(watch_pass):
    """Reuse an empty action set. Fetch fresh process identities and socket owners before any action."""
    from . import leaks
    result = (watch_pass or {}).get("leaks")
    if result is not None:
        k = result["k"]
        if not k["console_hosts"]["empty"] and not any(d["spare"] for d in k["duplicates"].values()):
            return result
    return leaks.sweep(act=True, cfg=config())


def _liveness(watch, watch_pass=None):
    """The scheduled pass also runs `fieldkit liveness check --act`: the harness's own orphans and overdue steps
    (registered in liveness beacons, by PID + creation time) are stopped here, headless. -> its summary line."""
    if not watch:
        return ""
    try:
        from ..core import liveness, procs
        from . import consoles, leaks
        from .registry import mark
        mark("sample and actions")
        return (mark("liveness", liveness.summary(liveness.check(act=True)))
                + " | " + mark("procs", procs.pass_line(act=True))
                + " | " + mark("leaks again", leaks.line(_watch_leaks(watch_pass)))
                + " | " + mark("floods", consoles.flood_line(consoles.reap_floods(act=True)))
                + " | " + mark("shells", consoles.shell_line(consoles.reap_orphan_shells(act=True)))
                + mark("ear wake", _ear_wake(watch_pass)) + mark("roadmap", _roadmap_pages()))
    except Exception as e:  # noqa: BLE001 - the hog's own pass never fails on it
        return f"liveness: error {type(e).__name__}: {e}"


def _roadmap_pages():
    """G17.34: the 5-minute watch also refreshes each roadmap page that is due (every 15 min at most; a stat call when none is),
    so a page never waits on the keeper's round. Reads only. -> ' | roadmap: N page(s) refreshed' or ''."""
    try:
        from ..roadmap import cli as roadmap
        n = sum(1 for r in roadmap.tick() if r["refreshed"])
        return f" | roadmap: {n} page(s) refreshed" if n else ""
    except Exception:  # noqa: BLE001 - the watch never fails on a page
        return ""


def _ear_wake(watch_pass=None):
    """P28 A: the 5-minute watch also runs the ear supervisor (notes waiting on a deaf station -> WAKE to Zero), so
    a wake goes out even when no ear runs anywhere. -> ' | ears: N wake(s) sent' or ''."""
    try:
        # No candidate means no action this round. Revalidate positive or failed scans before sending.
        if (watch_pass or {}).get("waiting") is False:
            return ""
        from ..peers import ear_wake
        n = len(ear_wake.run())
        return f" | ears: {n} wake(s) sent to Zero" if n else ""
    except Exception:  # noqa: BLE001
        return ""


def preflight_check(ctx=None, cfg=None, facts=None, ram_fn=None, do=None):
    """The hog's check in the ONE preflight (fieldkit/core/preflight.py STEPS) before every guarded run: one pass
    without the temperature (the run guard samples it), the safe actions (idle models unloaded, dead sessions'
    orphans stopped), then the free-RAM floor. -> (status, one line); "stop" only when free RAM is still under
    preflight_min_free_pct AFTER reclaiming. Raising is left to the preflight, which turns it into a WARN."""
    from . import probe, registry
    cfg = cfg or config()
    live = facts is None
    if live:
        reg = registry.load()
        facts = probe.gather(cfg, keep={(e["pid"], e["ctime"]) for e in reg}, with_temp=False)
    facts, found = check(cfg, facts=facts, sample=True)
    done = act(cfg, facts, found, settle=1.0, do=do)
    leak = _leaks_act(cfg) if live else None      # P28: empty console hosts and spare singletons before the run
    if leak:
        found = found + leak["findings"]
    used, total = (ram_fn or _ram_now)()
    free_pct = (total - used) * 100.0 / total
    freed = sum(max(0, d["ram_before"] - d["ram_after"]) for d in done if d.get("ok"))
    line = f"hog: RAM {used / 2**30:.1f}/{total / 2**30:.1f} GB ({100 - free_pct:.0f}%)"
    if done:
        line += f", {len(done)} action(s), reclaimed {freed / 2**30:.1f} GB"
    if leak and leak["stopped"]:
        line += f", {len(leak['stopped'])} leaked process(es) stopped"
    if free_pct < cfg["preflight_min_free_pct"]:
        top = ", ".join(rules._top(facts.get("procs", []), 3))
        return "stop", (f"{line}: {free_pct:.0f}% free is under the floor of {cfg['preflight_min_free_pct']}% "
                        f"after reclaiming what is safe; top: {top}")
    rest = [f for f in found if f["check"] not in ("ram", "commit") and not f.get("action")]
    if rules.worst(rest) or any(f["severity"] != "ok" for f in found if f["check"] in ("ram", "commit")):
        return "warn", line + "; " + rules.summary(found)[len("hog: "):]
    return "ok", line


def _leaks_act(cfg=None):
    """One acting leaks pass (fieldkit/hog/leaks.py). -> its result, or None on any error (never raises)."""
    try:
        from . import leaks
        return leaks.sweep(act=True, cfg=cfg or config())
    except Exception:  # noqa: BLE001
        return None


LEAKS_STALE_MARK = "leaks-stale.json"


def stale_leaks_pass(last_t, now, cfg, run=None):
    """The schedule-stale check (P28): when the 5-minute watch has not written last.json for 3x hook_fresh_min (the
    scheduled task is missing, disabled or blocked), the prompt hook runs the acting leaks pass itself, at most once
    per hook_fresh_min. -> one line when it found or stopped something, else ""."""
    window = cfg["hook_fresh_min"] * 60
    if now - (last_t or 0) <= 3 * window:
        return ""
    mark = state_dir() / LEAKS_STALE_MARK
    try:
        if now - json.loads(mark.read_text(encoding="utf-8")).get("t", 0) < window:
            return ""
    except (OSError, ValueError, AttributeError):
        pass
    try:
        mark.write_text(json.dumps({"t": now}), encoding="utf-8")
    except OSError:
        return ""
    res = (run or _leaks_act)(cfg)
    if not res or not (res["findings"] or res["stopped"]):
        return ""
    from . import leaks
    return "hog watch stale: " + leaks.line(res)


# ---- the prompt hook's one line ----------------------------------------------------------------------------------
def hook_line(now=None, ram_fn=None):
    """-> one line when something is wrong, else "". Reads the last watch's result (written <= 15 min ago) and the
    live RAM; measures nothing slow (it runs on every prompt)."""
    try:
        now = now or time.time()
        cfg = config()
        parts = []
        try:
            last = json.loads((state_dir() / "last.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            last = None
        if last and now - last.get("t", 0) <= cfg["hook_fresh_min"] * 60 and last.get("severity", 0) > 0:
            parts.append(last["summary"])
        stale = stale_leaks_pass((last or {}).get("t", 0), now, cfg)
        if stale:
            parts.append(stale)
        used, total = (ram_fn or _ram_now)()
        pct = used * 100.0 / total
        if pct >= cfg["ram_warn_pct"] and not parts:
            parts.append(f"hog: RAM {used / 2**30:.1f}/{total / 2**30:.1f} GB ({pct:.0f}%) now; fieldkit hog check")
        return (" | ".join(parts))[:400]
    except Exception:
        return ""


def _ram_now():
    import psutil
    v = psutil.virtual_memory()
    return v.total - v.available, v.total


# ---- the CLI -----------------------------------------------------------------------------------------------------
def _dur(s):
    s = str(s).strip().lower()
    mult = {"s": 1, "m": 60, "h": 3600, "d": 86400}
    return int(float(s[:-1]) * mult[s[-1]]) if s[-1] in mult else int(s)


def _say_pass(as_json, found, done, live):
    if as_json:
        print(json.dumps({"summary": rules.summary(found), "actions": done, "liveness": live}, indent=1))
        return
    print(rules.summary(found, shown=True))
    for d in done:
        print(f"  {d['action']['kind']}: {d['result']} ({'OK' if d['ok'] else 'dry run' if d['ok'] is None else 'FAILED'})")
    if live:
        print(live)


def main(argv=None, prog="fieldkit hog"):
    raw = sys.argv[1:] if argv is None else list(argv)
    if raw[:1] == ["procs"]:
        from ..core import procs
        return procs.main(raw[1:])
    if raw[:1] == ["liveness"]:
        from ..core import liveness
        return liveness.main(raw[1:])
    if raw[:1] == ["hung"]:
        from .. import hung
        return hung.main(raw[1:])
    if raw[:1] == ["who"]:
        from .. import who
        return who.main(raw[1:])
    ap = argparse.ArgumentParser(prog=prog, description="\n\n".join(__doc__.split("\n\n")[:2]),
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("check", help="one pass: report what hogs the machine")
    c.add_argument("--json", action="store_true")
    a = sub.add_parser("act", help="one pass, then the safe fixes")
    a.add_argument("--dry-run", action="store_true")
    a.add_argument("--json", action="store_true")
    sub.add_parser("watch", help="what the schedule runs: sample, act, log")
    lk = sub.add_parser("leaks", help="process leaks: console hosts, duplicate singletons, orphans, zombies")
    lk.add_argument("--act", action="store_true", help="stop the empty console hosts and the spare singletons")
    lk.add_argument("--json", action="store_true")
    lk.add_argument("--check", action="store_true",
                    help="exit 1 on any empty console host, hosts over the warn line or a spare singleton "
                         "(with --act: after the stop)")
    from . import churn as _churn
    _churn.add_parser(sub)
    bg = sub.add_parser("budget", help="every hook and loop against its 4 GB memory/time budget (budget.yaml)")
    bg.add_argument("rest", nargs="*", help="check (default) | show | measure NAME")
    bg.add_argument("--json", action="store_true")
    co = sub.add_parser("consoles", help="console hosts by owner and visible terminal windows; exit 1 if a "
                                         "fieldkit process owns one or 20+ terminal windows are open")
    co.add_argument("--reap", action="store_true", help="stop, by PID, empty console hosts, idle orphan shells, "
                                                        "and any terminal holding 20+ windows with no live program")
    co.add_argument("--scan-repo", default=None, help="run the cross-language static no-console gate on REPO")
    co.add_argument("--changed", default=None, metavar="LIST",
                    help="with --scan-repo: read only the files named in LIST, one a line (the push gate gives it)")
    co.add_argument("--flash", nargs="?", type=float, const=20.0, default=None, metavar="SECS",
                    help="windows open and close by themselves: watch SECS (20), name the program, the cause and the fix")
    co.add_argument("--json", action="store_true")
    sub.add_parser("preflight", help="the checks every guarded run does first")
    r = sub.add_parser("register", help="record a process this harness started")
    r.add_argument("pid", type=int)
    r.add_argument("--cap", default=None, help="e.g. 90m, 3h: report it after that long (a process is never stopped by age)")
    r.add_argument("--why", default="")
    lg = sub.add_parser("log", help="show what the watcher saw and did")
    lg.add_argument("n", nargs="?", type=int, default=20)
    sub.add_parser("doctor", help="what the watcher needs and whether it is there")
    i = sub.add_parser("install", help="install the watcher schedule")
    i.add_argument("--apply", action="store_true")
    i.add_argument("--remove", action="store_true")
    sub.add_parser("procs", add_help=False, help="every process tree Fieldkit started (same as fieldkit procs)")
    sub.add_parser("liveness", add_help=False, help="process liveness: STALLED / ORPHAN / OK (same as fieldkit liveness)")
    sub.add_parser("hung", add_help=False, help="programs stuck waiting for a key (same as fieldkit hung)")
    sub.add_parser("who", add_help=False, help="who started this program, when and why (same as fieldkit who)")
    ns = ap.parse_args(argv)
    cmd = ns.cmd or "check"

    if cmd == "check":
        facts, found = check()
        if getattr(ns, "json", False):
            print(json.dumps({"summary": rules.summary(found), "severity": rules.worst(found), "findings": found,
                              "ram": facts["ram"], "commit": facts["commit"], "temp": facts["temp"],
                              "lms": {k: v for k, v in facts["lms"].items() if k != "activity"},
                              "ollama": facts["ollama"], "disks": facts["disks"],
                              "top": rules._top(facts["procs"], config()["top_n"])}, indent=1))
        else:
            print(rules.summary(found, shown=True))
            from . import glance
            for ln in glance.lines():
                print(ln)
            from ..core import procs
            line = procs.pass_line(False)           # every process tree Fieldkit started (zombies, orphans, HOG)
            if not line.startswith("procs: OK"):
                print(line)
        return rules.worst(found)
    if cmd in ("act", "watch"):
        cfg = config()
        watch_pass = {} if cmd == "watch" else None
        if cmd == "watch":
            from . import probe, registry as registry_
            left = registry_.rest_left("hog watch")
            if left:                                   # the last look used its share of the processor
                print(f"hog watch: resting {left} s more, the last look cost more than its share of the processor")
                return 0
            registry_.count_children()                 # the look pays for every program it starts
            probe.share(True)                          # one process-table scan for the whole pass
        facts, found = check(cfg, sample=True, watch_pass=watch_pass)
        done = act(cfg, facts, found, dry=getattr(ns, "dry_run", False))
        live = _liveness(cmd == "watch", watch_pass)
        _say_pass(getattr(ns, "json", False), found, done, live)
        if cmd == "watch":
            registry_.note_loop("hog watch")           # what this run cost: `hog check` counts it like any process
            return 3 if rules.worst(found) else 0      # a timer runs it: 1 would read as "the timer does no work"
        return rules.worst(found)
    if cmd == "leaks":
        from ..core import uilang
        from . import leaks
        res = leaks.sweep(act=ns.act, cfg=config())
        if ns.json:
            print(json.dumps({"summary": leaks.line(res), "findings": res["findings"], "stopped": res["stopped"],
                              "counts": leaks.counts(res["k"])}, indent=1))
        else:
            print("\n".join(leaks.screen_lines(res, ns.act, uilang.screen())))
        if getattr(ns, "check", False):
            snap = res
            if ns.act and res["stopped"]:
                snap = leaks.sweep(act=False, cfg=config())
            lang = "en" if ns.json else uilang.screen()          # --json: every line of the run stays English
            bad = leaks.check_failed(snap, config(), lang)
            print(leaks.check_line(bad, lang))
            if bad:
                return 1
        return 3 if res["findings"] else 0
    if cmd == "consoles":
        if ns.flash is not None:
            from . import flash
            return flash.main(ns.flash, as_json=ns.json)
        from . import consoles
        return consoles.main(ns)
    if cmd == "budget":
        from . import budget
        return budget.main(list(ns.rest) + (["--json"] if ns.json else []))
    if cmd == "churn":
        from . import churn
        return churn.main(ns, config())
    if cmd == "preflight":
        from ..core import preflight
        return preflight.RANK[preflight.run("fieldkit hog preflight", steps=preflight.STEPS)["status"]]
    if cmd == "register":
        import psutil
        from . import registry
        try:
            p = psutil.Process(ns.pid)
        except psutil.Error as e:
            print(f"hog register: {e}")
            return 3
        sess = registry.session_process()
        from .probe import ct
        e = registry.entry(p, rules.orphan_class(p.name(), " ".join(p.cmdline()), config()["orphan_classes"]) or "registered",
                           os.environ.get("CLAUDE_SESSION_ID"),
                           (sess.pid, ct(sess.create_time())) if sess else None,
                           _dur(ns.cap) if ns.cap else None, "register", ns.why)
        added = registry.add([e])
        print(f"hog: registered {e['name']} {e['pid']}" + (" (already registered)" if not added else "")
              + (f", cap {e['cap_s'] / 3600:.1f} h" if e["cap_s"] else ", no cap: its age alone never stops it"))
        return 0
    if cmd == "log":
        p = state_dir() / "actions.jsonl"
        for line in (p.read_text(encoding="utf-8").splitlines()[-ns.n:] if p.is_file() else []):
            d = json.loads(line)
            print(f"{d['at']}  {d['action']['kind']:<13} {'OK ' if d['ok'] else 'BAD'}  {d['why'][:110]}  "
                  f"RAM {d['ram_before'] / 2**30:.1f}->{d['ram_after'] / 2**30:.1f} GB")
        return 0
    from . import install
    if cmd == "doctor":
        ok, lines = install.doctor()
        print("\n".join(lines))
        return 0 if ok else 1
    if cmd == "install":
        return install.main(apply=ns.apply, remove=ns.remove)
    return 3


if __name__ == "__main__":
    sys.exit(main())
