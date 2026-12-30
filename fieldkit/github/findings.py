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
from fieldkit.core.settings import load_yaml

DATA = Path(__file__).with_name("findings.yaml")
STATUSES = ("open", "rule", "tool", "verified", "kept")
KINDS = ("github", "limit", "timer", "rule", "setting", "tool", "repeat", "idle")
MAX_ASKED = 3                      # at most this many owner questions open at once (G15.46). G19.251: right; a queue, the rest wait unasked (Cowan 2001: at most 4 things in mind); not measured
OVERDUE_H = 24


def load(path=DATA):
    """-> the findings. A half-recorded one fails loud: a status is a claim and names what backs it."""
    rows = (load_yaml(Path(path).read_text(encoding="utf-8")) or {}).get("findings") or []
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


def register_file():
    return Path(state_root(ROOT)) / "state" / "github" / "roadblocks.json"


def _read(reg=None):
    f = Path(reg or register_file())
    if not f.is_file():
        return {"rows": [], "marks": {}}
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except ValueError as e:
        raise ValueError(f"{f}: not valid JSON ({e})") from e
    return {"rows": d.get("rows", []), "marks": d.get("marks", {})}


def _save(d, reg=None):
    f = Path(reg or register_file())
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8", newline="\n")


def load_all(path=DATA, reg=None):
    """-> the shipped findings plus the roadblocks added at run time (state/roadblocks.json, never published),
    each with its owner-question marks (asked, answered, kept) laid over it."""
    d = _read(reg)
    rows = [dict(r) for r in load(path) + d["rows"]]
    for r in rows:
        r.update(d["marks"].get(r["id"], {}))
    return rows


def roadblock_id(kind, title):
    import hashlib
    return "R-" + hashlib.sha1(f"{kind}|{' '.join(title.lower().split())}".encode("utf-8")).hexdigest()[:6]


def question(r):
    """The owner question, one line (at most 5 lines allowed)."""
    return (f"Eliminate this roadblock? {r['what']}. It costs {r.get('cost_per_day', '?')} a day. "
            f"YES = {r.get('yes') or 'the fix named in the register (fk gh-findings)'}. "
            f"NO = keep it, because {r.get('no_because') or 'it is worth its cost'}.")


def _wants_ask(r):
    if not r.get("owner_decision") or r["status"] in ("rule", "tool", "verified") or r.get("asked") or r.get("answered") in ("yes", "closed"):
        return False
    if r["status"] == "kept":                  # a NO is asked again only when the cost has doubled
        return float(r.get("cost_per_day") or 0) >= 2 * float(r.get("no_cost") or 0) > 0
    return True


def _open_numbers():
    """-> the numbers of the open inbox items, or None when the inbox could not be read (then nothing is closed)."""
    try:
        from fieldkit.autopilot import inbox
        return {it.get("n") for it in inbox.items("open")}
    except OSError:
        return None


def _inbox_of(add_item, open_numbers):
    """-> (where to file, the open item numbers there). Another inbox than the real one, with no numbers given, says
    None: the real list says nothing about its items."""
    if add_item is not None:
        return add_item, open_numbers
    from fieldkit.autopilot import inbox
    return inbox.add, _open_numbers() if open_numbers is None else open_numbers


def _close_gone(rows, live):
    """G19.306: a question whose inbox item is no longer open (answered, replaced) leaves the count."""
    for r in rows if live is not None else ():
        if isinstance(r.get("asked"), int) and r["asked"] not in live and r["status"] == "open":
            r.update(asked=None, answered="closed")


def ask_owner(rows, add_item=None, open_numbers=None):
    """File inbox items (kind roadblock) for the costliest unasked owner decisions, up to MAX_ASKED open at once.
    -> the ids asked now. Mutates `rows`. The same id is never asked twice while its question is open."""
    add_item, open_numbers = _inbox_of(add_item, open_numbers)
    _close_gone(rows, open_numbers)
    open_now = sum(1 for r in rows if r.get("asked") and r["status"] == "open")
    out = []
    for r in sorted((r for r in rows if _wants_ask(r)), key=lambda r: -float(r.get("cost_per_day") or 0)):
        if open_now >= MAX_ASKED:
            break
        res = add_item(f"Eliminate roadblock {r['id']}?", question(r), kind="roadblock", what=question(r), explain=dict(
            project="Fieldkit", plain=r["what"], approve_effect=r.get("yes") or "The fix named in the register is made.",
            leave_effect="It stays, because " + (r.get("no_because") or "it is worth its cost") + "."))
        if res.get("routed") == "refused":
            r["ask_refused"] = res.get("why", "")
            continue
        r.update(asked=res.get("n") or "ledger", status="open", answered=None)
        r.pop("ask_refused", None)
        open_now += 1
        out.append(r["id"])
    return out


def _marks(rows):
    keys = ("status", "asked", "answered", "no_because", "no_cost", "cost_per_day")
    return {r["id"]: {k: r[k] for k in keys if k in r} for r in rows if r.get("asked") or r.get("answered")}


def add_roadblock(title, proof, cost_per_day, kind, owner_decision=False, yes="", no_because="", path=DATA, reg=None,
                  now=None, add_item=None):
    """Register a roadblock. -> (row, created). The same kind and title is the same roadblock: its cost is updated."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    rid = roadblock_id(kind, title)
    d = _read(reg)
    rows = load_all(path, reg)
    row = next((r for r in rows if r["id"] == rid), None)
    created = row is None
    if created:
        row = {"id": rid, "date": time.strftime("%Y-%m-%d", time.gmtime(now or time.time())), "status": "open",
               "what": title, "evidence": proof, "cause": f"roadblock of kind {kind}", "kind": kind,
               "cost_per_day": float(cost_per_day), "owner_decision": bool(owner_decision),
               "yes": yes, "no_because": no_because}
        d["rows"].append({k: v for k, v in row.items()})
        rows.append(row)
    else:
        row["cost_per_day"] = float(cost_per_day)
        if owner_decision and not row.get("owner_decision"):
            row["owner_decision"] = True
            for r in d["rows"]:
                if r["id"] == rid:
                    r["owner_decision"] = True
    if owner_decision or row.get("owner_decision"):
        ask_owner(rows, add_item)
    d["marks"].update(_marks(rows))
    for r in d["rows"]:
        r["cost_per_day"] = next(x for x in rows if x["id"] == r["id"])["cost_per_day"]
    _save(d, reg)
    return row, created


def answer(rid, yes, reason="", path=DATA, reg=None):
    """The owner's answer. NO keeps the roadblock with the reason and the cost it had; YES leaves it open to fix."""
    d = _read(reg)
    rows = load_all(path, reg)
    r = next((x for x in rows if x["id"] == rid), None)
    if not r:
        raise ValueError(f"no roadblock {rid}")
    if yes:
        r.update(asked=None, answered="yes")
    else:
        if not reason:
            raise ValueError("a NO needs its reason: --because WORDS")
        r.update(status="kept", asked=None, answered="no", no_because=reason, no_cost=float(r.get("cost_per_day") or 0))
    d["marks"][rid] = {k: r[k] for k in ("status", "asked", "answered", "no_because", "no_cost", "cost_per_day") if k in r}
    _save(d, reg)
    return r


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
        with open(f, encoding="utf-8", errors="replace") as fh:     # line by line: a day's log only grows
            for line in fh:
                if '"ship-job"' not in line:                        # most lines are speed samples: no parse
                    continue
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
        doc = load_yaml(text) or {}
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

def verb_main(argv, now=None, path=DATA, reg=None, add_item=None):
    """fk gh-findings add TITLE --proof P --cost-per-day C --kind K [--owner-decision]; yes ID; no ID --because WORDS."""
    import argparse
    ap = argparse.ArgumentParser(prog="fieldkit gh findings", description="register a roadblock, or answer its question")
    ap.add_argument("verb", choices=("add", "yes", "no"))
    ap.add_argument("what", help="add: the title; yes/no: the roadblock id")
    ap.add_argument("--proof", default="")
    ap.add_argument("--cost-per-day", default="0", help="what it costs a day, in one number (minutes, dollars or PRs)")
    ap.add_argument("--kind", default="github", choices=KINDS)
    ap.add_argument("--owner-decision", action="store_true", help="ask the owner one yes/no (at most 3 open at once)")
    ap.add_argument("--yes-change", default="", help="the exact change a YES makes")
    ap.add_argument("--because", default="", help="no: the owner's reason for keeping it")
    a = ap.parse_args(argv)
    try:
        if a.verb == "add":
            if not a.proof:
                print("a roadblock needs its proof: --proof WHAT-YOU-SAW", file=sys.stderr)
                return 2
            r, new = add_roadblock(a.what, a.proof, float(a.cost_per_day), a.kind, a.owner_decision, a.yes_change,
                                   a.because, path=path, reg=reg, now=now, add_item=add_item)
            print(f"{r['id']} {'added' if new else 'already known (cost updated)'}: {r['what']}"
                  + (f"; asked the owner (inbox {r['asked']})" if r.get("asked") else
                     "; waits: 3 questions are open, ranked by cost" if r.get("owner_decision") else ""))
            print("NEXT: fk gh-findings")
        else:
            r = answer(a.what, a.verb == "yes", a.because, path=path, reg=reg)
            print(f"{r['id']}: {'YES, fix it' if a.verb == 'yes' else 'NO kept, asked again only if its cost doubles'}")
            print("NEXT: " + (f"fix {r['id']}" if a.verb == "yes" else "fk gh-findings"))
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


def _keeper_alarm():
    """-> the keeper's standing alarms (empty slots, GitHub unreadable), '' when none."""
    try:
        from fieldkit.lifecycle import keeper
        return "\nALARM: ".join(x for x in (keeper.slots_alarm_text(), keeper.gh_blind_text()) if x)
    except Exception:  # noqa: BLE001 - the alarm files are optional
        return ""


def main(argv=None, now=None, path=DATA):
    import argparse
    ap = argparse.ArgumentParser(prog="fieldkit gh findings", description="findings not yet verified; exit 3 when one "
                                 "is still open after 24 h. Example: fk gh findings --all")
    ap.add_argument("--all", action="store_true", help="also the verified ones")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--check", nargs="?", const=".", metavar="PATH", help="scan the workflows of a checkout (default .) against the rules; exit 3 = a rule is hit")
    ap.add_argument("--ship-jobs", action="store_true", help="what the ship jobs measured: how many, merged, median time to merge, stuck")
    ap.add_argument("--review", metavar="FILE", help="write the plain review copy to FILE")
    argv = list(argv if argv is not None else sys.argv[1:])
    if argv and argv[0] in ("add", "yes", "no"):
        return verb_main(argv, now=now, path=path)
    a = ap.parse_args(argv)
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
    rows = load_all(path) if path == DATA else load(path)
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
    alarm = _keeper_alarm() if path == DATA else ""
    if alarm and not a.json:
        print(f"ALARM: {alarm}")
    return 3 if (late or alarm) else 0
