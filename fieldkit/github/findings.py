"""`fk gh findings`: what was measured and not yet turned into a gate (master plan G12.10).

Owner 2026-12-13: measuring without logging, acting and building it into the harness "is useless". The findings are data
(findings.yaml). Every `fk gh speed` sample is appended to state/github/measure/YYYY-MM-DD.jsonl, so no measurement is
lost. A finding left `open` for more than 24 h makes the command exit 3, so it cannot sit unseen.
"""
from __future__ import annotations

import calendar
import json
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


def review(rows):
    """-> the review copy in Markdown, regenerated from the data."""
    cell = lambda t: str(t).replace("|", "/")
    L = ["# GitHub and speed findings", "", "Made by `fk gh findings --review`. Do not edit: change findings.yaml.", "",
         "| # | What we found | Proof | State |", "|---|---|---|---|"]
    L += [f"| {r['id']} | {cell(r['what'])} | {cell(r['evidence'])} | {r['status']}"
          + (f" ({cell(r['by'])})" if r.get("by") else "") + " |" for r in rows]
    return "\n".join(L) + "\n"


def main(argv=None, now=None, path=DATA):
    import argparse
    ap = argparse.ArgumentParser(prog="fieldkit gh findings", description="findings not yet verified; exit 3 when one "
                                 "is still open after 24 h. Example: fk gh findings --all")
    ap.add_argument("--all", action="store_true", help="also the verified ones")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--review", metavar="FILE", help="write the plain review copy to FILE")
    a = ap.parse_args(argv if argv is not None else sys.argv[1:])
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
