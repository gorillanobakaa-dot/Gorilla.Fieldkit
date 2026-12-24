# Version: 1.0.0 · updated 26-12-19-23-00
"""Run what a tester is given, as a fresh install would, and refuse to hand it over until nothing leaves a question.

    fieldkit tester-path "fk next" "fieldkit size find" ...   run each command from an empty home folder
    fieldkit tester-path --file COMMANDS.txt                  one command per line
    fieldkit tester-path --sweep [--shard I/N]                every short name of `fk`, with no arguments

Each command runs with HOME and the working folder set to a new empty folder outside any repository. Its output is
judged by fieldkit/ui/message.py problems(): a traceback, a bare path with "missing", a cut word, a count shown as
"?", "more to come", an internal code, or a failure with no word on what is lost and no next step.
Exit 0: all pass, and the commands are printed as "HAND OVER". Exit 3: offenders listed with their exact output
(Zero sends nothing to the owner to test until this passes). Commands in fieldkit/desk/tester_skip.yaml act on
real state even with no arguments and are named there with the reason; the sweep says how many it skipped.
Rules are data: fieldkit/ui/message_rules.yaml (owner 2026-12-19, plan item E10).
"""
import argparse
import contextlib
import json
import os
import subprocess
import uuid
from fieldkit import proc as fkproc
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


from . import split_command
from fieldkit.core.settings import load_yaml

ROOT = Path(__file__).resolve().parents[2]
SKIP = ROOT / "fieldkit" / "desk" / "tester_skip.yaml"
LAUNCH = "import sys;from fieldkit import aliases;sys.exit(aliases.main(sys.argv[1:]))"


def skipped():
    return (load_yaml(SKIP.read_text(encoding="utf-8")) or {}).get("verbs", {})


STAYS_OPEN_S = 20            # a command of the stays_open list is closed after this long without a new line


def idle_of(name):
    """The idle window of one command in the sweep: short for one that is known to stay open, None = the usual one."""
    return STAYS_OPEN_S if name in ((load_yaml(SKIP.read_text(encoding="utf-8")) or {}).get("stays_open") or {}) else None


def argv_for(command):
    """'fk NAME ...' or 'fieldkit VERB ...' -> the argv that runs it with this Python."""
    words = split_command(command)
    if words and words[0] == "fk":
        return [sys.executable, "-c", LAUNCH, *words[1:]]
    if words and words[0] == "fieldkit":
        words = words[1:]
    return [sys.executable, "-m", "fieldkit", *words]


def note(text):
    """One line in a file CI keeps with the test log (tests.yml uploads fieldkit-pytest-*.log), at once: a shard that is
    stopped still says which command it was running. pytest hides what a running test prints."""
    box = os.environ.get("RUNNER_TEMP")
    if box and os.environ.get("CI"):
        with open(Path(box) / f"fieldkit-pytest-sweep-{os.getpid()}.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%H:%M:%S')} {text}\n")


@contextlib.contextmanager
def own_copy(source=ROOT):
    """A clone of this checkout for the sweep, gone when it ends. The commands keep their state and change their files
    in the checkout they run from (2026-12-22: `fk hold` of the sweep held the pushes of the tests beside it, and a proof
    rewrote fieldkit/method/weaken.py while another test read it)."""
    with tempfile.TemporaryDirectory(prefix="fk-sweep-", ignore_cleanup_errors=True) as box:
        to = Path(box) / "Fieldkit"
        fkproc.run(["git", "clone", "--quiet", "--shared", str(source), str(to)], check=True, capture_output=True, text=True)
        url = fkproc.run(["git", "remote", "get-url", "origin"], cwd=source, capture_output=True, text=True).stdout.strip()
        if url:                                              # a command that reads the repository's name still finds it
            fkproc.run(["git", "remote", "set-url", "origin", url], cwd=to, check=True, capture_output=True)
        yield to


def reap(mark):
    """Stop, by process id, every program still alive that carries this run's mark in its environment: a command of the
    sweep that started a program and ended (`fk hub-start`) must not leave it behind (G18.42). -> the ids stopped."""
    try:
        import psutil
    except ImportError:
        return []
    me, stopped = os.getpid(), []
    for p in psutil.process_iter():
        try:
            if p.pid != me and p.environ().get("FIELDKIT_SWEEP_MARK") == mark:
                stopped.append(p.pid)
                fkproc.kill_tree(p.pid)
        except (psutil.Error, OSError):
            continue
    return stopped


def run_fresh(command, idle=None, root=ROOT):
    """-> (exit code, output) of one command from an empty home folder, as a fresh install would. `root` is the checkout
    it runs from: its state and its files are there."""
    with tempfile.TemporaryDirectory(prefix="fk-tester-", ignore_cleanup_errors=True) as home:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST", "FIELDKIT"))}
        mark = uuid.uuid4().hex
        env.update(HOME=home, USERPROFILE=home, PYTHONPATH=str(root), PYTHONIOENCODING="utf-8", NO_COLOR="1",
                   FIELDKIT_HUB_NOAUTO="1", FIELDKIT_SWEEP_MARK=mark)               # a hook it runs must not leave the agents' room running
        note(f"start {command}")
        try:
            r = fkproc.run_idle(argv_for(command), idle=idle, cwd=home, env=env, stdin=subprocess.DEVNULL, screen=True,
                                quiet=lambda _: note(f"still works and has shown nothing yet: {command}"))
        except subprocess.TimeoutExpired as e:
            return 124, "stopped: no progress for %d s (no CPU, no disk) and no output a reader can use" % e.timeout
        finally:
            reap(mark)
            note(f"end {command}")
        return 0 if r.returncode is fkproc.STAYS_OPEN else r.returncode, (r.stdout + r.stderr).strip()


def judge(command, idle=None, root=ROOT):
    from fieldkit.ui import message
    code, out = run_fresh(command, idle, root)
    shown = message.rules().get("content", {}).get(command.removeprefix("fk "), {})
    found = [p for p in message.problems(out, code=code) if p.split(":")[0] not in shown]
    return {"command": command, "exit": code, "problems": found,
            "output": out if len(out) <= 600 else out[:300] + "\n[...]\n" + out[-300:]}


def names(shard=None):
    from fieldkit import aliases
    all_names = sorted(aliases.load_all(local="/nonexistent")[0])
    skip = skipped()
    kept = [n for n in all_names if n not in skip]
    if shard:
        i, n = shard
        kept = kept[i::n]
    return kept, len(all_names) - len([n for n in all_names if n not in skip])


def sweep(shard=None, workers=3, idle=None):
    if not os.environ.get("CI"):       # 2026-12-22: on a person's laptop it opened windows and changed settings
        raise SystemExit("Not started, and nothing was changed: this runs every fk command, also the ones that change the "
                         "computer, so it runs only on a throwaway test machine.\nNEXT: fk tester-path \"fk next\"")
    kept, skipped_n = names(shard)
    with own_copy() as root, ThreadPoolExecutor(max_workers=workers) as ex:
        results = list(ex.map(lambda n: judge("fk " + n, idle or idle_of(n), root), kept))
    return {"ran": len(results), "skipped": skipped_n, "offenders": [r for r in results if r["problems"]]}


def told(offenders):
    return "\n".join(f"{o['command']}: (exit {o['exit']}) {'; '.join(o['problems'])}\n   {o['output']}" for o in offenders)


def main(argv=None, prog="fieldkit tester-path"):
    ap = argparse.ArgumentParser(prog=prog, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("commands", nargs="*", help="commands a tester is given, each as one string")
    ap.add_argument("--file", help="a file with one command per line")
    ap.add_argument("--sweep", action="store_true", help="every short name of fk, with no arguments")
    ap.add_argument("--shard", help="I/N: run every Nth short name, starting at I")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    cmds = list(a.commands)
    if a.file:
        cmds += [l.strip() for l in Path(a.file).read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
    if a.sweep:
        shard = tuple(int(x) for x in a.shard.split("/")) if a.shard else None
        res = sweep(shard)
    elif cmds:
        judged = [judge(c) for c in cmds]
        from fieldkit.autopilot import inbox
        for r in judged:
            if not r["problems"]:
                inbox.mark_tested(r["command"].removeprefix("fk "))      # G17.10: an owner test may now be sent
        bad = [r for r in judged if r["problems"]]
        res = {"ran": len(cmds), "skipped": 0, "offenders": bad}
    else:
        ap.print_usage()
        print("Nothing was run. Nothing is lost. Type: fieldkit tester-path \"fk next\"  (or --sweep for every short name).")
        return 2
    if a.json:
        print(json.dumps(res, indent=1, ensure_ascii=False))
    else:
        for o in res["offenders"]:
            print(f"OFFENDER {o['command']} (exit {o['exit']}): " + "; ".join(o["problems"]))
            print("   output: " + o["output"].replace("\n", "\n           "))
        print(f"{res['ran']} run, {res['skipped']} skipped (named in fieldkit/desk/tester_skip.yaml), "
              f"{len(res['offenders'])} leave a question.")
        if cmds and not res["offenders"] and not a.sweep:
            print("HAND OVER: " + " | ".join(cmds))
    return 3 if res["offenders"] else 0


if __name__ == "__main__":
    sys.exit(main())
