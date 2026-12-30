"""G19.484 stage 1: find the one slow GitHub machine of a batch's test run and say so in plain words.

A part is slow when it has run for more than FACTOR times the middle value of its finished sisters (same commit).
Pure functions: the caller passes the check runs (name, started_at, completed_at, ISO times) and the clock.
Stage 2: `batch.progress_wait` starts one second copy per slow part (`GH.start_copy`); nothing here cancels or starts anything.
"""
import re
from datetime import datetime


def median(values):
    # statistics.median imports fractions and decimal (13 ms, ~2 MB) for a list of a few numbers
    v = sorted(values)
    n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2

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


GOOD = ("success", "skipped", "neutral")


def _one_name(rows):
    """The rows of one part name (the first copy and a second one): -> (rows that count, True when a copy decided)."""
    open_ = [x for x in rows if x["status"] != "completed"]
    good = [x for x in rows if x["status"] == "completed" and x["conclusion"] in GOOD]
    if len(rows) > 1 and (good or open_):                # a red copy counts only when the other ended too
        return [(good or open_)[0]], bool(good and open_)
    return rows, False


def settle(runs, workflows):
    """G19.484 step 2: the first copy of a part to end with a result is the result. -> (one row per part name, workflow
    runs without the by-hand copy that still runs once its sister gave the result)."""
    by, out, settled = {}, [], False
    for x in runs:
        by.setdefault(x["name"], []).append(x)
    for rows in by.values():
        got, done = _one_name(rows)
        out += got
        settled = settled or done
    if settled:
        workflows = [w for w in workflows or () if w.get("event") != "workflow_dispatch"]
    return out, workflows
