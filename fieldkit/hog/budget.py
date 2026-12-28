# Version: 1.0.0 · updated 26-12-17
"""The 4 GB budget for every hook and background loop (G11.38). Data: budget.yaml. Linux and Windows.

    fieldkit hog budget check [--json]     live Fieldkit processes against the budget: OVER, COPIES, TOTAL; exit 3 on any
    fieldkit hog budget show               the limits for THIS machine (scaled from its RAM) and every item

Limits scale down from the machine's RAM: factor = min(1, RAM / base_ram_gb). `fieldkit procs check` prints the same
verdicts in plain words ("over budget").
"""
import json
import os
import sys
import time
from pathlib import Path
from fieldkit.core.settings import load_yaml

try:
    import psutil
except ImportError:  # pragma: no cover
    psutil = None

HERE = Path(__file__).resolve().parent


def load(path=None):
    return load_yaml(Path(path or HERE / "budget.yaml").read_text(encoding="utf-8"))


def ram_bytes():
    return psutil.virtual_memory().total if psutil else 4 << 30


def factor(ram=None, data=None):
    base = (data or load())["base_ram_gb"] * (1 << 30)
    return min(1.0, (ram or ram_bytes()) / base)


def item_mb(it, lim):
    """The memory one program may hold: its own written number (scaled like the rest on a small computer), else its kind's.
    G19.518 step 3b (owner yes, inbox 735): the hook helper needs 51 to 59 MB and ended itself at the 50 of its kind,
    82 starts in ten minutes; it carries its own 80."""
    own = it.get("resident_mb")
    return round(own * lim["factor"], 1) if own else lim["kinds"][it["kind"]]["resident_mb"]


def limits(ram=None, data=None):
    """-> per-kind and total limits for this machine, scaled down on a small one (never up)."""
    d = data or load()
    f = factor(ram, d)
    kinds = {k: {**v, "resident_mb": round(v["resident_mb"] * f, 1)} for k, v in d["kinds"].items()}
    return {"factor": round(f, 3), "kinds": kinds, "total_mb": round(d["total_background_mb"] * f, 1)}


def classify(cmdline, data=None):
    """-> the item whose match words all appear in the command line, else None. Longest match first."""
    d = data or load()
    c = " ".join(cmdline) if isinstance(cmdline, (list, tuple)) else (cmdline or "")
    best = None
    for it in d["items"]:
        if all(w in c for w in it["match"]) and (best is None or len(it["match"]) > len(best["match"])):
            best = it
    return best


def snapshot():
    """-> [(pid, cmdline text, rss_mb, create_time)] of every process that looks like Fieldkit's. Never raises."""
    out = []
    if not psutil:
        return out
    for p in psutil.process_iter(["pid", "cmdline", "memory_info", "create_time"]):
        try:
            i = p.info
            c = " ".join(i.get("cmdline") or [])
            if "fieldkit" in c and i["pid"] != os.getpid() and i.get("memory_info"):
                out.append((i["pid"], c, i["memory_info"].rss / 1048576, i["create_time"]))
        except Exception:  # noqa: BLE001
            continue
    return out


def evaluate(procs, ram=None, data=None):
    """procs: [(pid, cmdline, rss_mb, ctime)] -> {findings: [...], total_mb, limits}. Pure: tests feed it a table.
    A hook is not resident: a live hook process older than its max_secs is OVER. Listeners: rss over the limit is
    OVER; more than max_copies of one item (per station) is COPIES; all background items together over total is TOTAL."""
    d = data or load()
    lim = limits(ram, d)
    now = time.time()
    findings, total, groups = [], 0.0, {}
    for pid, cmd, mb, ct in procs:
        it = classify(cmd, d)
        if not it:
            continue
        k = lim["kinds"][it["kind"]]
        if it["kind"] == "hook":
            if ct and now - ct > k["max_secs"] * 5 + 5:
                findings.append({"verdict": "OVER", "item": it["name"], "pid": pid, "why":
                                 f"hook still running after {now - ct:.0f} s (budget {k['max_secs']} s, nothing resident)"})
            continue
        total += mb
        groups.setdefault(it["name"], []).append(pid)
        cap = item_mb(it, lim)
        if mb > cap:
            findings.append({"verdict": "OVER", "item": it["name"], "pid": pid,
                             "why": f"{mb:.0f} MB resident, budget {cap:.0f} MB"})
    for name, pids in groups.items():
        it = next(i for i in d["items"] if i["name"] == name)
        if it.get("station") != "session" and len(pids) > lim["kinds"][it["kind"]]["max_copies"]:
            findings.append({"verdict": "COPIES", "item": name, "pid": pids[0],
                             "why": f"{len(pids)} copies running, one per station allowed (pids {pids[:6]})"})
    if total > lim["total_mb"]:
        findings.append({"verdict": "TOTAL", "item": "all", "pid": 0, "why":
                         f"background total {total:.0f} MB, budget {lim['total_mb']:.0f} MB"})
    return {"findings": findings, "total_mb": round(total, 1), "limits": lim}


def check(ram=None):
    return {**evaluate(snapshot(), ram), "checked": bool(psutil)}


def plain(res):
    """-> one plain line per finding, for `fieldkit procs check`."""
    if not res.get("checked", True):
        return ["budget: NOT CHECKED (the Python package psutil is missing, so no process could be read)"]
    return [f"over budget: {f['item']} - {f['why']}" for f in res["findings"]]



def _report(res, js):
    if js:
        print(json.dumps(res, indent=1))
    else:
        for line in plain(res) or ["budget: OK (every hook and loop within its limit)"]:
            print(line)
        print("NEXT: " + ("fieldkit procs reap   # stops Fieldkit's own duplicates" if res["findings"] else
                          "carry on" if res["checked"] else "fieldkit doctor   # says how to install what is missing"))
    return 3 if res["findings"] or not res["checked"] else 0


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    js = "--json" in a
    a = [x for x in a if x != "--json"]
    cmd = a[0] if a else "check"
    if cmd == "show":
        d = load()
        print(json.dumps({"limits": limits(), "items": d["items"]}, indent=1))
        return 0
    return _report(check(), js)


if __name__ == "__main__":
    sys.exit(main())
