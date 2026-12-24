"""Where is the limit now, did a change help, and what happened to one merge batch (G18.106).

    fk kpi where [--hours 2]              the numbers of the last hours and the ONE narrowest place
    fk kpi compare --at "2026-12-23 21:30"    the same numbers before and after that moment, side by side
    fk kpi batch [BRANCH]                 one merge batch, step by step, with the minutes of each step

Reads only files of this computer: the merge train's journal, the job ledger, the keeper's journal, the clone's own
merge commits. No GitHub call, no model, no network. Only the end of a journal is read; a window that starts before
the part that was read says so. A number that was not measured is None, never a guess.
"""
from __future__ import annotations

import json
import re
import statistics
import time

TAIL = 4_000_000                       # bytes read from the end of a journal: about three days of December 2026
BATCH_SUBJECT = re.compile(r"Merge pull request #\d+ from \S+/night/batch-")
ENDS = ("merged", "closed-batch", "stopped")


def stamp(text):
    """Local time text of the journals -> seconds, or None."""
    try:
        return time.mktime(time.strptime(str(text)[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S"))
    except ValueError:
        return None


def rows_of(path):
    """-> (rows with their time in `t`, the time the read part starts; 0 when the whole file was read)."""
    from ..core import filecache
    try:
        size = path.stat().st_size
        lines = filecache.tail_text(path, TAIL).splitlines()
    except OSError:
        return [], 0
    out = []
    for line in lines[1 if size > TAIL else 0:]:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        t = stamp(row.get("at", ""))
        if t:
            out.append(dict(row, t=t))
    return out, (out[0]["t"] if out and size > TAIL else 0)


def single_merges(repo, since):
    """The times of merges on main that were no batch: a batch counts by its members, from the journal."""
    from fieldkit import proc as fkproc
    r = fkproc.run(["git", "-C", str(repo), "log", "--first-parent", "--merges", f"--since=@{int(since)}",
                    "--format=%ct %s", "origin/main"], capture_output=True, text=True)
    out = []
    for line in (r.stdout or "").splitlines():
        when, _, subject = line.partition(" ")
        if when.isdigit() and not BATCH_SUBJECT.match(subject):
            out.append(int(when))
    return out


def sources(repo, since):
    from ..lifecycle import tasks
    from ..core import settings
    from ..method import mergeproof as mp
    batch, cut = rows_of(mp.state_dir(repo) / "batch.jsonl")
    keeper, kcut = rows_of(settings.state_root() / "state" / "keeper" / "keeper.jsonl")
    pushes, _ = rows_of(mp.state_dir(repo) / "pushes.jsonl")
    from ..lifecycle import routing
    led = tasks.ledger()
    live = {t["id"] for t in routing.running(led)}      # an old job still marked started holds no place: left out
    d = routing.load()
    return {"batch": batch, "keeper": keeper, "pushes": pushes, "cut": max(cut, kcut), "singles": single_merges(repo, since),
            "jobs": [t for i, t in led.items() if t.get("status") != "started" or i in live],
            "places": int(d["parallel"][routing.choice(d)["mode"]])}


def _median(values):
    return round(statistics.median(values), 1) if values else None


def job_numbers(jobs, a, b, slots):
    """Jobs started and ended in the window, and how full the places were."""
    started = ended = with_pr = 0
    busy, lengths = 0.0, []
    for j in jobs:
        s = stamp(j.get("at", ""))
        e = b if j.get("status") == "started" else stamp(j.get("reported", ""))
        if s is None or e is None:
            continue
        busy += max(0.0, min(e, b) - max(s, a))
        started += a <= s < b
        if a <= e < b and j.get("status") != "started":
            ended += 1
            with_pr += bool(j.get("pr"))
            lengths.append((e - s) / 60)
    return {"jobs_started": started, "jobs_ended": ended, "jobs_with_pr": with_pr, "job_minutes": _median(lengths),
            "places_used": round(min(1.0, busy / ((b - a) * slots)), 2) if slots else None}


def batch_numbers(rows, a, b):
    """What the merge train did in the window, and how many requests stood at its last look."""
    seen = [r for r in rows if a <= r["t"] < b]
    members = sum(len(r.get("members") or []) for r in seen if r["kind"] == "merged")
    return {"batches_merged": sum(r["kind"] == "merged" for r in seen), "members_merged": members,
            "batches_lost": sum(r["kind"] in ("closed-batch", "stopped") for r in seen), "batch_ci_minutes": _median(ci_minutes(rows, seen)),
            "waiting": waiting([r for r in rows if r["t"] < b])}


def ci_minutes(rows, seen):
    built = {r["branch"]: r["t"] for r in rows if r["kind"] == "built" and r.get("branch")}
    return [(r["t"] - built[r["branch"]]) / 60 for r in seen if r["kind"] == "ci" and r.get("branch") in built]


def waiting(rows):
    """Requests in the batch built last, when it did not merge yet, with the ones left out of it. None: no batch."""
    last = next((r for r in reversed(rows) if r["kind"] == "built"), None)
    if last is None:
        return None
    if any(r["kind"] == "merged" and r["t"] >= last["t"] for r in rows):
        return len(last.get("left") or [])
    return len(last.get("members") or []) + len(last.get("left") or [])


def pass_minutes(rows, a, b):
    """The median time from one keeper pass that did something to the next: a long pass blocks the ones after it."""
    at = sorted({r["t"] for r in rows if a <= r["t"] < b})
    return _median([(y - x) / 60 for x, y in zip(at, at[1:])])


def start_seconds(jobs, a, b):
    """The median seconds from a job's order to its running agent (its folder, its brief, its program)."""
    return _median([j["start_s"] for j in jobs if j.get("start_s") is not None and a <= (stamp(j.get("at", "")) or 0) < b])


def measure(src, a, b):
    hours, slots = (b - a) / 3600, src["places"]
    n = {"from": a, "to": b, "hours": round(hours, 1), "places": slots, "whole": a >= src["cut"]}
    n.update(batch_numbers(src["batch"], a, b))
    n.update(job_numbers(src["jobs"], a, b, slots))
    n["merged"] = n.pop("members_merged") + sum(a <= t < b for t in src["singles"])
    n["merged_per_hour"] = round(n["merged"] / hours, 1)
    n["requests_per_hour"] = round(n["jobs_with_pr"] / hours, 1)
    n["pass_minutes"] = pass_minutes(src["keeper"], a, b)
    n["start_seconds"] = start_seconds(src["jobs"], a, b)
    n["push_seconds"] = _median([r["s"] for r in src["pushes"] if a <= r["t"] < b])
    return n


def verdict(n):
    """-> (place, reason). The first place, from the end of the line backwards, that does not keep up."""
    if n["waiting"] and n["waiting"] > 2 * n["merged_per_hour"]:
        why = f"{n['waiting']} finished requests wait and {n['merged_per_hour']} merge in an hour"
        if n["batches_lost"]:
            why += f"; {n['batches_lost']} batch(es) ended without a merge"
        return "merging", why
    if n["places_used"] is not None and n["places_used"] < 0.75:
        return "starting jobs", f"only {n['places_used']:.0%} of the {n['places']} job places were used"
    if n["jobs_ended"]:
        return "job length", f"the places are full and a job takes {n['job_minutes']} minutes"
    return "not measured", "no job ended in this window"


LABELS = (("merged", "changes merged"), ("merged_per_hour", "merged in an hour"), ("waiting", "finished, waiting to merge"),
          ("batches_merged", "batches merged"), ("batches_lost", "batches ended without a merge"),
          ("batch_ci_minutes", "minutes, tests of a batch"), ("jobs_started", "jobs started"), ("jobs_ended", "jobs ended"),
          ("jobs_with_pr", "jobs that brought a request"), ("job_minutes", "minutes, a job"),
          ("places_used", "share of job places used"), ("pass_minutes", "minutes, one keeper pass to the next"),
          ("start_seconds", "seconds, one job start"), ("push_seconds", "seconds, one push with its checks"))


def table(windows):
    """One column per window."""
    head = " " * 38 + "".join(time.strftime("%H:%M", time.localtime(n["from"])) + "-"
                              + time.strftime("%H:%M", time.localtime(n["to"])).ljust(10) for n in windows)
    out = [head]
    for key, label in LABELS:
        out.append(f"  {label:36}" + "".join(str("not measured" if n[key] is None else n[key]).ljust(16) for n in windows))
    if not all(n["whole"] for n in windows):
        out.append("  note: a window starts before the part of the journal that was read; its numbers are too low")
    return out


def step_text(r):
    """One journal row of a batch in words."""
    def many(key):
        return len(r.get(key) or [])

    if r["kind"] == "left-out":
        return f"#{r.get('pr')} left out: {r.get('why')}"
    if r["kind"] == "built":
        return f"built: {many('members')} in, {many('left')} left out"
    if r["kind"] == "ci":
        return f"tests ended: {r.get('state')}" + "".join(f"; {t}" for t in r.get("tests") or [])
    if r["kind"] == "red-twice":
        return "the same test failed twice: " + ", ".join(r.get("tests") or [])
    if r["kind"] == "merged":
        return f"merged: {many('members')}"
    return f"{r['kind']}: {r.get('why') or 'fine'}"


def batch_rows(rows, branch):
    """The rows of one batch: by its branch, and its end by the pull request number of its tests."""
    mine = [r for r in rows if r.get("branch") == branch]
    prs = {r["pr"] for r in mine if r["kind"] == "ci" and r.get("pr")}
    mine += [r for r in rows if r.get("branch") != branch and r["kind"] in ENDS and r.get("pr") in prs]
    return sorted(mine, key=lambda r: r["t"])


def batch_steps(rows, branch=""):
    """The journal of one batch in order -> (branch, [(minutes since the step before, text)], how many joined)."""
    branch = branch or next((r["branch"] for r in reversed(rows) if r["kind"] == "built" and r.get("branch")), "")
    mine = batch_rows(rows, branch) if branch else []
    before, out = (mine[0]["t"] if mine else 0), []
    for r in mine:
        if r["kind"] != "joined":
            out.append((round((r["t"] - before) / 60, 1), step_text(r)[:200]))
            before = r["t"]
    return branch, out, sum(r["kind"] == "joined" for r in mine)


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="fieldkit kpi", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["where", "compare", "batch"])
    ap.add_argument("branch", nargs="?", default="", help="batch: its branch (the last one built)")
    ap.add_argument("--hours", type=float, default=2.0, help="length of a window")
    ap.add_argument("--at", default="", help='compare: the moment of the change, "YYYY-MM-DD HH:MM"')
    ap.add_argument("--repo", default=".")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.what == "batch":
        return show_batch(a)
    return show_windows(a, time.time())


def show_batch(a):
    from ..method import mergeproof as mp
    branch, steps, joined = batch_steps(rows_of(mp.state_dir(a.repo) / "batch.jsonl")[0], a.branch)
    if a.json:
        print(json.dumps({"branch": branch, "joined": joined, "steps": steps}))
    else:
        print("\n".join([f"{branch or 'no batch in the journal'}: {joined} joined"] + [f"  +{m} min  {t}" for m, t in steps]))
    return 0 if steps else 1


def spans(what, moment, span, now):
    """-> the (from, to) of each window; [] when the question has no answer."""
    if span <= 0:
        return []
    if what == "where":
        return [(now - span, now)]
    at = stamp(moment + ":00")
    return [(at - span, at), (at, min(now, at + span))] if at and at < now else []


def show_windows(a, now):
    asked = spans(a.what, a.at, a.hours * 3600, now)
    if not asked:
        print('compare needs a past moment and a window: fk kpi compare --at "2026-12-23 21:30" --hours 2')
        return 2
    src = sources(a.repo, asked[0][0])
    windows = [measure(src, start, end) for start, end in asked]
    place, why = verdict(windows[-1])
    if a.json:
        print(json.dumps({"windows": windows, "limit": place, "why": why}))
    else:
        print("\n".join([f"THE LIMIT NOW: {place}. {why}.", *table(windows), "Source: files of this computer, no GitHub call."]))
    return 0
