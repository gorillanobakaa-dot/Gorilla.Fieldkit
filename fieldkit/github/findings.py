"""`fk gh findings`: what was measured and not yet turned into a gate (master plan G12.10).

Owner 2026-12-13: measuring without logging, acting and building it into the harness "is useless". The findings are data
(findings.yaml). Every `fk gh speed` sample is appended to state/github/measure/YYYY-MM-DD.jsonl, so no measurement is
lost. A finding left `open` for more than 24 h makes the command exit 3, so it cannot sit unseen.
"""
from __future__ import annotations

import calendar
import json
import re
import sys
import time
from pathlib import Path

import yaml

from fieldkit.core.settings import ROOT, state_root

DATA = Path(__file__).with_name("findings.yaml")
STATUSES = ("open", "rule", "tool", "verified")
OVERDUE_H = 24


def load(path=DATA):
    """-> the findings. A half-recorded one fails loud: a status is a claim and names what backs it."""
    rows = (yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}).get("findings") or []
    seen = set()
    for r in rows:
        missing = [k for k in ("id", "date", "status", "what", "evidence", "cause") if not r.get(k)]
        if r.get("status") in ("rule", "tool", "verified") and not r.get("by"):
            missing.append("by")
        if r.get("status") == "verified" and not r.get("replay"):
            missing.append("replay")
        if missing or r.get("status") not in STATUSES or r["id"] in seen:
            raise ValueError(f"{path}: finding {r.get('id')}: " + (f"missing {', '.join(missing)}" if missing else
                             "unknown status" if r.get("status") not in STATUSES else "id used twice"))
        seen.add(r["id"])
    return rows


def overdue(rows, now):
    return [r for r in rows if r["status"] == "open"
            and now - calendar.timegm(time.strptime(str(r["date"]), "%Y-%m-%d")) > OVERDUE_H * 3600]


def measure_dir():
    return Path(state_root(ROOT)) / "state" / "github" / "measure"


def log_sample(res, now=None, folder=None):
    """Append one `fk gh speed` result as one line of the day's log. -> the file."""
    now = now or time.time()
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
    f = Path(folder or measure_dir()) / f"{stamp[:10]}.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    with open(f, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"at": stamp, **res}, separators=(",", ":"), default=str) + "\n")
    return f


def ship_job_summary(folder=None):
    """-> {'jobs': n, 'merged': n, 'median_merge_s': s or None, 'stuck': [job, ...]}: what the ship-job lines say (G13.6).
    A job is stuck when its last logged stage is not `merged`; it is only reported, never touched."""
    last, t_merge = {}, []
    for f in sorted(Path(folder or measure_dir()).glob("*.jsonl")):
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("kind") == "ship-job":
                last[(r["repo"], r["job"])] = r["to"]
                if r["to"] == "merged":
                    t_merge.append(r["age_s"])
    t_merge.sort()
    return {"jobs": len(last), "merged": len(t_merge), "median_merge_s": t_merge[len(t_merge) // 2] if t_merge else None,
            "stuck": sorted(j for (_, j), st in last.items() if st != "merged")}


def review(rows):
    """-> the review copy in Markdown, regenerated from the data."""
    cell = lambda t: str(t).replace("|", "/")
    L = ["# GitHub and speed findings", "", "Made by `fk gh findings --review`. Do not edit: change findings.yaml.", "",
         "| # | What we found | Proof | State |", "|---|---|---|---|"]
    L += [f"| {r['id']} | {cell(r['what'])} | {cell(r['evidence'])} | {r['status']}"
          + (f" ({cell(r['by'])})" if r.get("by") else "") + " |" for r in rows]
    return "\n".join(L) + "\n"


# --- the workflow scan: `--check [PATH]` (P59). Each rule id below is the `check:` of a finding row. ---
FULL_MARKERS = ("base=full",)       # a shell line that selects the whole suite for a push


def _on(doc):
    on = doc.get("on", doc.get(True))      # YAML 1.1 reads a bare `on:` key as True
    if isinstance(on, str):
        return {on: None}
    if isinstance(on, list):
        return {k: None for k in on}
    return on or {}


def check_text(name, text):
    """-> [(finding id, plain sentence)] for one workflow file's text."""
    try:
        doc = yaml.safe_load(text) or {}
    except yaml.YAMLError:
        return []
    out = []
    on, jobs = _on(doc), doc.get("jobs") or {}
    push = on.get("push", "absent") if "push" in on else "absent"
    pr = "pull_request" in on
    if push != "absent" and pr and not (isinstance(push, dict) and (push.get("branches") or push.get("tags")
                                                                      or push.get("branches-ignore") or push.get("paths"))):
        out.append(("push-and-pull-request-twice", f"{name}: runs on every push and on pull_request: each PR commit runs twice"))
    if (push != "absent" or pr) and not doc.get("concurrency") and not any(isinstance(j, dict) and j.get("concurrency")
                                                                         for j in jobs.values()):
        out.append(("no-concurrency", f"{name}: no concurrency group: a newer commit never replaces an older run"))
    for jid, j in jobs.items():
        if not isinstance(j, dict) or "uses" in j:
            continue
        if "timeout-minutes" not in j:
            out.append(("job-without-timeout", f"{name}: job {jid} has no timeout-minutes (GitHub default 360)"))
        if (j.get("strategy") or {}).get("matrix"):
            for s in j.get("steps") or []:
                if str(s.get("uses", "")).startswith("actions/checkout") and str((s.get("with") or {}).get("fetch-depth")) == "0":
                    out.append(("full-depth-in-matrix", f"{name}: job {jid} fetches the whole history in every shard"))
                    break
        for s in j.get("steps") or []:
            if re.search(r"\bcargo install\b", str(s.get("run", ""))):
                out.append(("tool-built-every-run", f"{name}: job {jid} builds a tool from source every run: {s.get('name') or 'cargo install'}"))
                break
    if push != "absent" and any(m in text for m in FULL_MARKERS):
        out.append(("full-suite-on-main-push", f"{name}: a push run selects the whole suite ({FULL_MARKERS[0]}): one full run per merge"))
    return out





def check_dir(path):
    base = Path(path)
    wf = base / ".github" / "workflows" if (base / ".github").is_dir() else base
    out = []
    for f in sorted(list(wf.glob("*.yml")) + list(wf.glob("*.yaml"))):
        out += [{"id": i, "text": t} for i, t in check_text(f.name, f.read_text(encoding="utf-8", errors="replace"))]
    return out

def main(argv=None, now=None, path=DATA):
    import argparse
    ap = argparse.ArgumentParser(prog="fieldkit gh findings", description="findings not yet verified; exit 3 when one "
                                 "is still open after 24 h. Example: fk gh findings --all")
    ap.add_argument("--all", action="store_true", help="also the verified ones")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--check", nargs="?", const=".", metavar="PATH", help="scan the workflows of a checkout (default .) against the rules; exit 3 = a rule is hit")
    ap.add_argument("--ship-jobs", action="store_true", help="what the ship jobs measured: how many, merged, median time to merge, stuck")
    ap.add_argument("--review", metavar="FILE", help="write the plain review copy to FILE")
    a = ap.parse_args(argv if argv is not None else sys.argv[1:])
    if a.check is not None:
        hits = check_dir(a.check)
        print(json.dumps(hits, indent=1) if a.json else
              "\n".join(f"  {h['id']}: {h['text']}" for h in hits) or "  no workflow hits a known roadblock rule")
        print("NEXT: " + ("fk gh findings   (what each one costs and the fix)" if hits else "nothing to fix"))
        return 3 if hits else 0
    if a.ship_jobs:
        d = ship_job_summary()
        print(json.dumps(d) if a.json else f"ship jobs: {d['jobs']} seen, {d['merged']} merged, median to merge "
              f"{d['median_merge_s']} s, stuck: {', '.join(d['stuck']) or 'none'}")
        print("NEXT: " + (f"fieldkit ship status {d['stuck'][0]}" if d["stuck"] else "nothing to resume"))
        return 0
    rows = load(path)
    late = overdue(rows, now or time.time())
    if a.review:
        Path(a.review).write_text(review(rows), encoding="utf-8", newline="\n")
    if a.json:
        print(json.dumps({"findings": rows, "overdue": [r["id"] for r in late]}, default=str))
    else:
        shown = [r for r in rows if a.all or r["status"] != "verified"]
        print(f"findings: {len(shown)} not verified, {sum(r['status'] == 'open' for r in rows)} open, {len(late)} over 24 h")
        for r in shown:
            print(f"  {r['id']:4} {r['status']:8} {r['what']}" + (f"  ({r['by']})" if r.get("by") else ""))
        print("NEXT: " + ("turn the oldest open one into a rule or tool" if late else "fk gh speed"))
    return 3 if late else 0
