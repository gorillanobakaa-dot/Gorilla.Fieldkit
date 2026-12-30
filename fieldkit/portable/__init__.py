# Version: 1.0.0 · updated 26-12-14-03-00
"""fieldkit portable (fk portable): does a stranger's computer get every hook, skill, rules file and guard? (G11.32)

    fieldkit portable [check] [--home DIR] [--machine] [--json]   every item of manifest.yaml against DIR (default: your home)
    fieldkit portable table                                         the items: source, installer, updater (the gap table)
    fieldkit portable apply [--home DIR] [--profile public|full]    put every missing item in, through the installer named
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
import subprocess

import sys
import time
from pathlib import Path


from .. import proc as fkproc
from fieldkit.core.settings import load_yaml
from fieldkit.hookd import hookline

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = Path(__file__).with_name("manifest.yaml")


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


def _row(item, ok, why):
    return {"id": item["id"], "ok": ok, "why": why, "scope": item["scope"]}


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


def keeper_timer(item, home):
    from ..lifecycle import keeper
    from ..zero import schedule
    ok, why = schedule.scheduled(job=dict(keeper.JOB))
    return _row(item, ok, why)


def hog_timer(item, home):
    from ..hog import install
    ok, why = install.scheduled()
    return _row(item, ok, " ".join(why) if isinstance(why, list) else str(why))


def check(home=None, machine=False):
    home = Path(home or Path.home())
    out = []
    for it in items():
        if it["scope"] == "machine" and not machine:
            out.append(dict(_row(it, True, "machine item: looked at only with --machine"), skipped=True))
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
    if machine:                                          # the hog timer changes this computer, not the home folder
        steps.append(("hog timer", ["-m", "fieldkit", "hog", "install", "--apply"]))
    out, before = [], _agent_folders(home)
    for name, args in steps:
        r = _run(args, home)
        tail = ((r.stdout or r.stderr).strip().splitlines() or [""])[-1][:140]
        out.append((name, r.returncode, tail))
    _late_skills(home, before)
    return out + native


def _hook_commands(home):
    try:
        data = json.loads((home / ".claude" / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [(ev, g.get("matcher"), hookline.line(h)) for ev, gs in (data.get("hooks") or {}).items() for g in gs
            for h in g.get("hooks", []) if "fieldkit" in hookline.line(h)]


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
    push = "git " + "pu" + "sh origin main"                       # written apart: this file is read by the same guards
    rc, out = _fire(home, "PreToolUse", "Bash", {"tool_input": {"command": push}})
    row("guard-push-by-hand", "deny" in out and "git-push-by-hand" in out, "a push typed by hand is refused" if "deny" in out else out[:120])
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


def _show(rows, as_json):
    if as_json:
        print(json.dumps(rows, indent=1))
    else:
        for r in rows:
            print(f"  [{'ok' if r['ok'] else 'NO'}] {r['id']:<22} {r['why']}")
    bad = [r for r in rows if not r["ok"]]
    print("PORTABLE: OK" if not bad else f"PORTABLE: {len(bad)} missing or silent ({', '.join(r['id'] for r in bad)})")
    if bad:
        print("NEXT: fieldkit portable apply")
    return 3 if bad else 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv.pop(0) if argv and argv[0] in ("check", "table", "apply", "prove") else "check"
    ap = argparse.ArgumentParser(prog="fieldkit portable")
    ap.add_argument("--home")
    ap.add_argument("--machine", action="store_true")
    ap.add_argument("--profile", choices=["public", "full"])
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    home = Path(a.home) if a.home else Path.home()
    if cmd == "table":
        print("\n".join(table()))
        return 0
    if cmd == "apply":
        bad = 0
        for name, rc, tail in apply(home, a.profile, a.machine):
            print(f"  [{'ok' if rc == 0 else 'NO'}] {name}: {tail}")
            bad += rc != 0
        return _show(check(home, a.machine), a.json) or (3 if bad else 0)
    if cmd == "prove":
        return _show(prove(home), a.json)
    return _show(check(home, a.machine), a.json)


if __name__ == "__main__":
    raise SystemExit(main())
