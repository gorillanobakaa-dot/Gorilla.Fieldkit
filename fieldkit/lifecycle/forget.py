"""What the keeper forgets: the marks about things that have ended.

The state file of the keeper holds one mark for each thing it did once: a red commit it counted, a job it started again,
an update it said. Nothing removed them. On 2026-12-30 the file held 6,611 marks and 2,953 job notes from three weeks,
1.6 MB, and every round read, held and wrote all of them. A mark goes only when nothing can ask for it any more: its
job is in no list, or its commit is the head of no open pull request.
"""
import re
import time

from ..core import stamp

_JOB = re.compile(r"T-\d{8}-\d{6}-[0-9a-f]+")
_HEAD = re.compile(r":([0-9a-f]{40})$")
DAY = 86400
HEAD_DAYS = 1       # not measured: GitHub can leave a request out of one answer; the proof is the list, not the day
OWN_DAYS = 2        # not measured: twice the 24 hours the daily limit of self-started jobs looks back
TARGET_DAYS = 7     # not measured: main never goes back to an old commit, so a mark about one is asked for only while it is new
_TARGETS = ("installed:", "stale_checkout:")


def _older(value, days, now):
    """True when the mark's own time is known and older than `days`; a mark with no time is kept."""
    if isinstance(value, dict):
        value = value.get("at")
    if isinstance(value, str):
        try:
            value = stamp.seconds(value[:19])
        except ValueError:
            return False
    return isinstance(value, (int, float)) and now - value > days * DAY


def _gone(key, value, led, heads, now):
    job, head = _JOB.search(key), _HEAD.search(key)
    if job:
        return bool(led) and job[0] not in led
    if head:
        return heads is not None and head[1] not in heads and _older(value, HEAD_DAYS, now)
    return key.startswith(_TARGETS) and _older(value, TARGET_DAYS, now)


def ended(st, led, prs, now, unread=()):
    """Take the marks of ended things out of the state `st`. A list that was not read whole (`unread` names why) proves
    nothing about a commit, and an empty job list proves nothing about a job. `led` was read when the round began, so a job
    this round started is not in it: its mark in `own` stays, the daily limit counts it (30 to 31 December 2026: it did not)."""
    heads = None if any(unread) else {pr.get("headRefOid") for pr in prs}
    for part in ("done", "own", "truth_settled", "woken", "conflict_tries"):
        marks = st.get(part)
        for key in [k for k, v in (marks or {}).items() if _gone(k, v, led, heads, now) and (part != "own" or _older(v, OWN_DAYS, now))]:
            del marks[key]
