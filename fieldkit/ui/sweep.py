# Version: 1.0.0 · updated 26-12-19-20-30
"""The sweep: run every short name in `fk` with no arguments, from an empty HOME outside any repository, as a fresh
install would, and fail on any output that leaves a reader with an open question (plan row E10).

    python -m fieldkit.ui.sweep [--jobs N] [--only WORDS] [--write-baseline]   the sweep (CI: Windows and Linux)
    python -m fieldkit.ui.sweep commands CMD ...                                 the same check on named fk commands

Offenders already known are in fieldkit/ui/plainmsg_offenders.yaml with their exact output (each has a plan row); the
sweep fails on a NEW offender and on a listed one that is now clean (remove it: the list only shrinks). Names that
change things when run bare are in plainmsg_skip.yaml with the reason, and the report counts them.
"""
import argparse
import concurrent.futures as cf
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

from fieldkit import proc as fkproc

from fieldkit import aliases as A
from fieldkit.ui import plainmsg

HERE = Path(__file__).parent
OFFENDERS = HERE / "plainmsg_offenders.yaml"
SKIP = HERE / "plainmsg_skip.yaml"
TIMEOUT = 60


def names():
    return sorted(A.load_all(local="/nonexistent")[0])


def skipped(name, entry, skip):
    """-> why a name is not run bare, or ''. Matches whole words of the full command, and whole names."""
    if name in skip.get("names", {}):
        return skip["names"][name]
    words = set(str(entry.get("run", "")).replace("-", " ").split()) | set(str(entry.get("run", "")).split())
    for w, why in skip.get("words", {}).items():
        if w in words:
            return why
    return ""


def clean_env(home):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("FIELDKIT_", "GH_", "GITHUB_TOKEN"))}
    for k in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME"):
        env[k] = home
    env["PYTHONIOENCODING"] = "utf-8"
    env["NO_COLOR"] = "1"
    env["PYTHONPATH"] = str(A.ROOT)              # the code under test, not a copy installed elsewhere
    return env


def run_one(argv, home):
    """-> (exit code or None on timeout, output) of `fk ARGV` in an empty folder with an empty HOME."""
    try:
        p = fkproc.run([sys.executable, "-m", "fieldkit.aliases", *argv], cwd=home, env=clean_env(home),
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return None, ""
    return p.returncode, (p.stdout + b"\n" + p.stderr).decode("utf-8", "replace").strip()


def judge(argv, home):
    code, out = run_one(argv, home)
    if code is None:
        return [("hung", f"no answer in {TIMEOUT} s with nothing to type")], ""
    return plainmsg.check(out, failed=code not in (0,)), out


def sweep(only="", jobs=None):
    skip = yaml.safe_load(SKIP.read_text(encoding="utf-8")) if SKIP.is_file() else {}
    skip = skip or {}
    al = A.load_all(local="/nonexistent")[0]
    todo, left = [], {}
    for n in names():
        if only and only not in n:
            continue
        why = skipped(n, al[n], skip)
        (left.__setitem__(n, why) if why else todo.append(n))
    found = {}
    with tempfile.TemporaryDirectory(prefix="fk-sweep-", ignore_cleanup_errors=True) as home:      # one empty HOME, outside any repository
        with cf.ThreadPoolExecutor(jobs or min(4, os.cpu_count() or 2)) as ex:
            for n, (probs, out) in zip(todo, ex.map(lambda n: judge([n], home), todo)):
                if probs:
                    found[n] = {"problems": [f"{k}: {x}" for k, x in probs], "output": out[:600]}
    return found, left, len(todo)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fieldkit.ui.sweep", description=__doc__.split("\n")[0])
    ap.add_argument("--jobs", type=int)
    ap.add_argument("--only", default="")
    ap.add_argument("--write-baseline", action="store_true", help="record today's offenders (the first run only)")
    ap.add_argument("rest", nargs="*")
    a = ap.parse_args(argv)
    if a.rest[:1] == ["commands"]:
        bad = 0
        with tempfile.TemporaryDirectory(prefix="fk-sweep-", ignore_cleanup_errors=True) as home:
            for c in a.rest[1:]:
                probs, out = judge(c.split(), home)
                if not probs:
                    from fieldkit.autopilot import inbox
                    inbox.mark_tested(c)                # G17.10: an owner test may now be sent
                if probs:
                    bad += 1
                    print(f"NOT READY: fk {c}: " + "; ".join(f"{k} ({x})" for k, x in probs))
        print("every command reads clearly: nothing to do" if not bad else
              f"{bad} command(s) would leave a reader wondering. Nothing is lost. Next: fix the message, then run this again.")
        return 3 if bad else 0
    found, left, ran = sweep(a.only, a.jobs)
    known = (yaml.safe_load(OFFENDERS.read_text(encoding="utf-8")) or {}) if OFFENDERS.is_file() else {}
    if a.write_baseline:
        OFFENDERS.write_text("# Known offenders of the sweep (E10): each has its own plan row; the list only shrinks.\n" +
                             yaml.safe_dump(found, allow_unicode=True, sort_keys=True, width=120), encoding="utf-8")
        print(f"wrote {len(found)} offenders of {ran} names run ({len(left)} skipped)")
        return 0
    if not OFFENDERS.is_file() and not a.only:
        # The first run on the CI machines lists every offender (E10): report-only until that list is committed.
        Path("sweep-report.yaml").write_text(yaml.safe_dump(found, allow_unicode=True, sort_keys=True, width=120), encoding="utf-8")
        for n in sorted(found):
            print(f"OFFENDER fk {n}: " + "; ".join(found[n]["problems"]))
        print(f"sweep: {ran} names run, {len(left)} skipped, {len(found)} offenders listed in sweep-report.yaml. "
              "No baseline file yet, so this run only reports. Nothing is lost. Next: commit the report as "
              "fieldkit/ui/plainmsg_offenders.yaml, then the sweep enforces.")
        return 0
    new = sorted(set(found) - set(known))
    fixed = [] if a.only else sorted(set(known) - set(found) - set(left))
    print(f"sweep: {ran} names run, {len(left)} skipped (they change things when run bare), {len(found)} offenders, "
          f"{len(known)} known")
    for n in new:
        print(f"NEW OFFENDER fk {n}: " + "; ".join(found[n]["problems"]) + "\n    output: " + found[n]["output"][:300].replace("\n", " | "))
    for n in fixed:
        print(f"NOW CLEAN fk {n}: remove it from fieldkit/ui/plainmsg_offenders.yaml (the list only shrinks)")
    if new or fixed:
        print("Nothing is lost. Next: fix the message with fieldkit.ui.plainmsg.say(), or give it a plan row and list it.")
        return 3
    print("every short name answers in plain words: nothing to do")
    return 0


if __name__ == "__main__":
    sys.exit(main())
