"""G19.484 stage 1: find the one slow GitHub machine of a batch's test run and say so in plain words.

A part is slow when it has run for more than FACTOR times the middle value of its finished sisters (same commit).
Pure functions: the caller passes the check runs (name, started_at, completed_at, ISO times) and the clock.
Stage 2: `batch.progress_wait` starts one second copy per slow part (`GH.start_copy`); nothing here cancels or starts anything.
"""
import re
from datetime import datetime
from statistics import median

FACTOR = 3
MIN_SISTERS = 3          # fewer finished sisters say nothing about what is normal


def _t(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def slow_parts(checks, now_ts, factor=FACTOR):
    """-> [{"name", "running_s", "median_s"}] for each unfinished part past `factor` x the median of finished sisters."""
    done = [_t(c["completed_at"]) - _t(c["started_at"]) for c in checks if c.get("completed_at") and c.get("started_at")]
    if len(done) < MIN_SISTERS:
        return []
    mid = median(done)
    out = []
    for c in checks:
        if c.get("completed_at") or not c.get("started_at"):
            continue
        run = now_ts - _t(c["started_at"])
        if run > factor * mid:
            out.append({"name": c["name"], "running_s": int(run), "median_s": int(mid)})
    return out


def wait_line(part):
    """The plain sentence for one slow part (G19.484 step 3)."""
    return (f"{part['name']} is on a slow machine ({part['running_s'] // 60} min against a middle of "
            f"{part['median_s'] // 60} min for its sisters); a second copy runs")


def part_spec(name):
    """'shard (windows-latest, 2)' -> 'windows:2' (the tests.yml only_part input); any other name -> None."""
    m = re.fullmatch(r"shard \((windows|ubuntu)-latest, (\d+)\)", name or "")
    return f"{m.group(1)}:{m.group(2)}" if m else None
