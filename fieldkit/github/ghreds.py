"""fk gh reds: every red CI job in a window, sorted into failure classes by signature (G12.11).

The question it answers: which kinds of red keep coming back, does each kind have a preflight gate that would have
caught it on this computer first, and which reds no signature recognises yet (a signature to write, then a gate).

    fk gh reds --repo OWNER/NAME --since 180d [--json]

Cheap and long-horizon safe: a finished job's log never changes, so its class is stored once on disk
(state/ghnow/reds/JOB.json, a few hundred bytes, never the log) and a second pass over six months costs only the run
lists. A refused or failing GitHub call stops the pass and says so; what was not read is NOT MEASURED, never guessed.
Read-only: it cancels, re-runs and deletes nothing.
"""
from __future__ import annotations

import json
import sys

from fieldkit.github import ghcore
from fieldkit.github.ghnow import iso, ts

UNRECOGNISED = "UNRECOGNISED"
NO_LOG = "NO-LOG"


def gates_of_signatures():
    """{signature id: gate or None} over every log signature set."""
    from fieldkit.build import triage
    return {s["id"]: s.get("gate") for s in triage.load_signatures("auto") if s.get("id")}


def classify_log(text):
    """(class, first error line): the first matching signature id, else UNRECOGNISED."""
    from fieldkit.build import triage
    r = triage.triage_text(text or "", "auto")
    first = (r.get("errors") or [{}])[0].get("line", "")[:160]
    if r.get("matches"):
        return r["matches"][0]["id"], first
    return UNRECOGNISED, first


def failed_runs(gh, repo, since, pages):
    out, err = [], ""
    for page in range(1, pages + 1):
        d, e = gh.json("api", "-X", "GET", f"repos/{repo}/actions/runs", "-f", f"created=>={iso(since)}",
                       "-f", "status=failure", "-f", "per_page=100", "-f", f"page={page}")
        if d is None:
            err = e or "GitHub did not list the runs"
            break
        rows = d.get("workflow_runs") or []
        out += [{"id": r.get("id"), "workflow": r.get("name") or "", "branch": r.get("head_branch") or "",
                 "created": ts(r.get("created_at")), "url": r.get("html_url") or ""} for r in rows]
        if len(rows) < 100:
            break
    return out, err


def _cached(job_id):
    f = ghcore.state_dir() / "reds" / f"{job_id}.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _store(job_id, rec):
    f = ghcore.state_dir() / "reds" / f"{job_id}.json"
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(rec), encoding="utf-8")
    except OSError:
        pass


def classify_run(gh, repo, run, pages=50):
    """[{job, class, first}] for each failed job of one run, every page (a matrix run has more than 100 jobs);
    None when GitHub would not list the jobs. The log is read by ghpr.fetch_log, the one log reader."""
    from fieldkit.github.ghpr import fetch_log
    out = []
    for page in range(1, pages + 1):
        d, _ = gh.json("api", f"repos/{repo}/actions/runs/{run['id']}/jobs?per_page=100&filter=latest&page={page}")
        if d is None:
            return None
        jobs = d.get("jobs") or []
        for j in jobs:
            if j.get("conclusion") != "failure":
                continue
            jid = j.get("id")
            rec = _cached(jid)
            if rec is None:
                text, why = fetch_log(gh, repo, jid)
                if why:
                    rec = {"class": NO_LOG, "first": why[:160]}      # not stored: a later pass may read it
                else:
                    cls, first = classify_log(text)
                    rec = {"class": cls, "first": first}
                    _store(jid, rec)
            out.append({"job": j.get("name") or "", "url": j.get("html_url") or run["url"]} | rec)
        if len(jobs) < 100:
            break
    return out


def reds_view(repo, since_s, gh=None, now=None, pages=60):
    import time
    gh = gh or ghcore.reader()
    now = now or time.time()
    runs, err = failed_runs(gh, repo, now - since_s, pages)
    gates = gates_of_signatures()
    classes, unread = {}, 0
    for run in runs:
        jobs = classify_run(gh, repo, run)
        if jobs is None:
            unread += 1
            continue
        for j in jobs:
            c = classes.setdefault(j["class"], {"class": j["class"], "count": 0, "gate": gates.get(j["class"]),
                                                "example": j["url"], "first": j["first"]})
            c["count"] += 1
    rows = sorted(classes.values(), key=lambda c: (-c["count"], c["class"]))
    no_gate = [c["class"] for c in rows if c["class"] not in (UNRECOGNISED, NO_LOG) and not c["gate"]]
    return {"repo": repo, "since_s": since_s, "runs": len(runs), "runs_unread": unread, "stopped": err,
            "classes": rows, "no_gate": no_gate,
            "unrecognised": sum(c["count"] for c in rows if c["class"] == UNRECOGNISED)}


def render(res):
    days = res["since_s"] // 86400
    lines = [f"RED CI, {res['repo']}, last {days} days: {res['runs']} failed runs"]
    if res["stopped"]:
        lines.append(f"  STOPPED EARLY: {res['stopped']} - runs after that are NOT MEASURED")
    if res["runs_unread"]:
        lines.append(f"  {res['runs_unread']} runs: jobs not readable - NOT MEASURED")
    for c in res["classes"]:
        gate = c["gate"] or ("write a signature" if c["class"] == UNRECOGNISED else
                             "read later" if c["class"] == NO_LOG else "NO GATE")
        lines.append(f"  {c['count']:>5}  {c['class']:<40} gate: {gate}")
        if c["class"] == UNRECOGNISED and c["first"]:
            lines.append(f"         first error: {c['first']}  ({c['example']})")
    if res["no_gate"]:
        lines.append("Classes with no gate (add `gate:` to the signature): " + ", ".join(res["no_gate"]))
    lines.append("Read-only: nothing was cancelled or re-run.")
    nxt = "fk triage --show" if res["unrecognised"] else ("fk preflight-audit" if res["no_gate"] else "fk gh runs")
    lines.append("NEXT: " + nxt)
    return "\n".join(lines)


def usage():
    return ("fk gh reds --repo OWNER/NAME [--since 180d] [--json]   every red CI job sorted by failure signature,\n"
            "                             with the preflight gate that catches each kind; UNRECOGNISED = write a signature\n"
            "Read-only. A finished job is classified once and kept on disk; NOT MEASURED when GitHub does not answer.")


def main(argv=None):
    import argparse
    from fieldkit.github.ghhist import parse_since
    ap = argparse.ArgumentParser(prog="fieldkit gh reds", add_help=False)
    ap.add_argument("--repo")
    ap.add_argument("--since", default="180d")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("-h", "--help", action="store_true")
    a, rest = ap.parse_known_args(argv if argv is not None else sys.argv[1:])
    since_s = parse_since(a.since)
    if a.help or rest or since_s is None or not a.repo:
        print(usage())
        print("NEXT: fk gh reds --repo OWNER/NAME --since 180d" if not a.help else "NEXT: fk gh reds --help")
        return 0 if a.help else 2
    res = reds_view(a.repo, since_s)
    print(json.dumps(res, indent=1) if a.json else render(res))
    return 3 if (res["unrecognised"] or res["no_gate"]) else (1 if res["stopped"] else 0)
