"""fieldkit rules lint --second-opinion: a second opinion from the official tool, where one exists (G13.10, I-106).

Plain words: our checks mark their own homework. For each kind of file (rules, python, powershell, workflows, shell)
fieldkit/second_opinion.yaml names the vendor's own checker. This runs it and prints its verdict next to ours. A tool
that is not installed prints NOT RUN and how to get it: it is never counted as a pass. Nothing is installed here.
Each step prints how long it took; the run has no kill timer (long horizon): a slow tool is waited for.

  python -m fieldkit.second_opinion KIND     run the tools of one kind (exit 3 when one reports findings)
"""
import shutil
from . import proc
import sys
import time
from pathlib import Path
from fieldkit.core.settings import load_yaml

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(__file__).with_name("second_opinion.yaml")


def kinds():
    return load_yaml(DATA.read_text(encoding="utf-8")) or {}


def plan(kind, data=None):
    """-> [{name, what, argv, found}]: each tool of a kind with its command line and whether it is on PATH."""
    spec = (data if data is not None else kinds()).get(kind)
    if not spec:
        raise KeyError(kind)
    files = spec.get("files") or []
    out = []
    for t in spec.get("tools") or []:
        argv = []
        for w in t["argv"]:
            argv += files if w == "{files}" else [w.replace("{files}", " ".join(files))]
        head = argv[0]
        out.append({"name": t["name"], "what": t.get("what", ""), "argv": argv,
                    "found": head == "fieldkit" or shutil.which(head) is not None})
    return out


def run(kind, data=None, runner=proc.run, say=print, clock=time.time, cwd=None):
    """-> [{name, verdict}] with verdict OK | FINDINGS | NOT RUN."""
    res = []
    for t in plan(kind, data):
        if not t["found"]:
            say(f"  {t['name']}: NOT RUN (not installed: {t['argv'][0]}); it is not a pass")
            res.append({"name": t["name"], "verdict": "NOT RUN"})
            continue
        argv = [sys.executable, "-m", "fieldkit", *t["argv"][1:]] if t["argv"][0] == "fieldkit" else t["argv"]
        t0 = clock()
        say(f"  {t['name']}: running ({t['what']})")
        p = runner(argv, cwd=str(cwd or ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace")
        verdict = "OK" if p.returncode == 0 else "FINDINGS"
        tail = [x for x in (p.stdout or "").splitlines() if x.strip()][-12:]
        say("\n".join("    " + x for x in tail))
        say(f"  {t['name']}: {verdict}, exit {p.returncode}, {clock() - t0:.1f} s")
        res.append({"name": t["name"], "verdict": verdict})
    return res


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    kind = argv[0] if argv else "rules"
    try:
        res = run(kind)
    except KeyError:
        print(f"no such kind: {kind} (one of: {', '.join(kinds())})\nNEXT: fieldkit rules lint --second-opinion")
        return 2
    bad = [r for r in res if r["verdict"] == "FINDINGS"]
    print(f"{len(res)} tool(s), {len(bad)} with findings, {sum(r['verdict'] == 'NOT RUN' for r in res)} not run\n"
          "NEXT: " + ("read the findings above" if bad else "nothing"))
    return 3 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
