"""How long will a PR's CI take? Predicted from the tests it touches and from per-job history (plan G11.31, part 2).

    python -m fieldkit.method.duration predict [--repo .] [--base origin/main] [FILE ...]   seconds, shards, slots
    python -m fieldkit.method.duration history [--json]                                     per-job medians it uses

The dispatcher (fieldkit dispatch) groups PRs whose predicted CI times are close, so a batch finishes together:
short PRs with short ones, long with long. The prediction is plain arithmetic, the same every time:

    tests     = testcost.plan(files)                 the test files that cover the change ("unmapped" = every test)
    work(os)  = sum of each test file's seconds      (.github/test_durations.json, else the learned ledger, else a
                                                      default per file) scaled to that OS by the shard history
    shards    = work / target_shard_s, 1 .. shard_cap   shards follow the work (lessons-loop G11.28)
    shard(os) = setup(os) + work(os) / shards        the slowest shard is about the mean, the split is balanced
    wall      = selection + max over OS of max(shard(os), e2e(os))

History, newest data wins: (1) the dispatcher's own ledger (~/.fieldkit/dispatch/jobs.jsonl: every finished batch's
jobs, started and completed), (2) the GitHub cache of the analytics client (~/.fieldkit/gh-cache/http: job lists
with started_at and completed_at), (3) state/analytics records that carry both times. A job name with fewer than 3
samples keeps the default from dispatch.yaml. Nothing here calls GitHub.
"""
import argparse
import datetime as dt
import glob
import json
import math
import os
import re
import statistics
import sys
from pathlib import Path

POLICY = Path(__file__).with_name("dispatch.yaml")
OSES = ("windows", "linux")
MIN_SAMPLES = 3


def policy(path=None):
    import yaml
    return (yaml.safe_load(Path(path or POLICY).read_text(encoding="utf-8")) or {}).get("duration") or {}


def ledger_dir():
    return Path(os.environ.get("FIELDKIT_DISPATCH_DIR") or Path.home() / ".fieldkit" / "dispatch")


def _secs(a, b):
    try:
        t = lambda s: dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        d = (t(b) - t(a)).total_seconds()
    except (TypeError, ValueError):
        return None
    return d if 0 < d < 6 * 3600 else None


def os_of(job_name):
    """'shard (windows-latest, 3)' -> 'windows'; 'e2e / e2e-ci-linux' -> 'linux'; else ''."""
    n = job_name.lower()
    if "windows" in n:
        return "windows"
    if "ubuntu" in n or "linux" in n:
        return "linux"
    return ""


def kind_of(job_name):
    n = job_name.lower()
    if n.startswith("shard"):
        return "shard"
    if "e2e" in n:
        return "e2e"
    return re.sub(r"\s*\(.*\)$", "", n).strip()


def samples(cache=None, ledger=None, analytics=None):
    """-> {job name: [seconds, ...]} from every history source (see the module text)."""
    out = {}

    def add(name, a, b):
        s = _secs(a, b)
        if name and s:
            out.setdefault(name, []).append(s)

    lp = Path(ledger) if ledger else ledger_dir() / "jobs.jsonl"
    if lp.is_file():
        for line in lp.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            add(r.get("name"), r.get("started"), r.get("completed"))
    cdir = Path(cache) if cache else Path(os.environ.get("FIELDKIT_GH_CACHE") or Path.home() / ".fieldkit" / "gh-cache") / "http"
    for f in sorted(glob.glob(str(cdir / "*.json"))):
        try:
            d = json.loads(Path(f).read_text(encoding="utf-8"))
            if "/jobs" not in d.get("url", ""):
                continue
            body = json.loads(d.get("body") or "{}")
        except (ValueError, OSError):
            continue
        for j in body.get("jobs") or []:
            add(j.get("name"), j.get("started_at"), j.get("completed_at"))
    if analytics and Path(analytics).is_file():
        for line in Path(analytics).read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            add(r.get("job_name"), r.get("started"), r.get("completed"))
    return out


def history(pol=None, data=None):
    """-> the model's numbers: dispatch.yaml defaults, replaced by medians where 3+ samples exist."""
    pol = dict(pol or policy())
    data = samples() if data is None else data
    h = {k: (dict(v) if isinstance(v, dict) else v) for k, v in pol.items()}
    used = {}
    for o in OSES:
        shard = [s for n, ss in data.items() if kind_of(n) == "shard" and os_of(n) == o for s in ss]
        e2e = [s for n, ss in data.items() if kind_of(n) == "e2e" and os_of(n) == o for s in ss]
        if len(shard) >= MIN_SAMPLES:
            h["shard_full_s"][o] = round(statistics.median(shard), 1)
            used[f"shard_{o}"] = len(shard)
        if len(e2e) >= MIN_SAMPLES:          # the e2e jobs run in parallel: the slow tail decides, not the median
            e2e.sort()
            h["e2e_s"][o] = round(e2e[min(len(e2e) - 1, int(len(e2e) * 0.9))], 1)
            used[f"e2e_{o}"] = len(e2e)
    sel = data.get("selection") or []
    if len(sel) >= MIN_SAMPLES:
        h["selection_s"] = round(statistics.median(sel), 1)
        used["selection"] = len(sel)
    h["samples"] = used
    return h


def test_seconds(tests, durations, default_s):
    return sum(float(durations.get(t.replace("\\", "/"), default_s)) for t in tests)


def predict(tests, all_tests, h, durations=None):
    """-> {"wall_s", "shards", "slots": {os: n}, "per_os": {os: s}}. Deterministic: same input, same answer.

    `tests` are the selected test files, `all_tests` every test file (the full-suite work the shard history measured).
    A PR that selects no test still costs the selection and e2e jobs."""
    durations = durations or {}
    d = float(h.get("test_default_s", 4.0))
    full = max(test_seconds(all_tests, durations, d), 1.0)
    mine = min(test_seconds(tests, durations, d), full)
    frac = mine / full
    out = {"per_os": {}, "slots": {}, "shards": {}, "tests": len(tests)}
    for o in OSES:
        setup = float(h["setup_s"][o])
        whole = max(float(h["shard_full_s"][o]) - setup, 1.0) * int(h.get("shard_full_count", 16))
        work = whole * frac
        n = 0 if not tests else max(1, min(int(h.get("shard_cap", 16)), math.ceil(work / float(h["target_shard_s"]))))
        shard = setup + work / n if n else 0.0
        out["shards"][o] = n
        out["per_os"][o] = round(max(shard, float(h["e2e_s"][o])), 1)
        out["slots"][o] = n + int((h.get("e2e_jobs") or {}).get(o, 0))
    out["wall_s"] = round(float(h["selection_s"]) + max(out["per_os"].values()), 1)
    return out


def durations_file(repo="."):
    from .shard import DURATIONS, load
    p = Path(repo) / DURATIONS
    if p.is_file():
        return load(p)
    q = ledger_dir() / "test_durations.json"
    return load(q) if q.is_file() else {}


def for_files(repo, files, h=None, base=None):
    """-> predict() for a PR's changed files, through testcost.plan (an unmapped file means every test)."""
    from fieldkit import testcost
    repo = Path(repo)
    every = sorted(str(p.relative_to(repo)).replace("\\", "/") for p in (repo / "tests").rglob("test_*.py"))
    p = testcost.plan(repo, base=base, paths=list(files))
    tests = every if p.get("unmapped") else sorted(
        str(Path(t).resolve().relative_to(repo.resolve())).replace("\\", "/") for t in p.get("tests") or [])
    r = predict(tests, every, h or history(), durations_file(repo))
    r["unmapped"] = list(p.get("unmapped") or [])
    return r


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fieldkit.method.duration", description=__doc__.split("\n")[0])
    ap.add_argument("action", choices=["predict", "history"])
    ap.add_argument("files", nargs="*")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--base", default=None)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    h = history()
    if a.action == "history":
        print(json.dumps(h, indent=2, sort_keys=True))
        return 0
    r = for_files(a.repo, a.files, h, a.base)
    if a.json:
        print(json.dumps(r, sort_keys=True))
    else:
        print(f"predicted CI: {r['wall_s'] / 60:.1f} min, {r['tests']} test file(s), shards {r['shards']}, "
              f"runner slots {r['slots']}" + (f"; unmapped (every test): {', '.join(r['unmapped'][:3])}" if r["unmapped"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
