"""The lesson loop: a CI failure seen twice becomes a gate (lessons-loop G11.23 f; docs/VISION.md "The learning loop").

    fieldkit lessons record --log FILE [--pr N] [--branch B] [--sha S]   count the CI signatures a red log shows
    fieldkit lessons check     exit 3 when a signature seen 2+ times names no gate that exists (the loop is broken)
    fieldkit lessons rate      the repeat-failure rate: reds whose signature already had a gate (target 0)
    fk lessons                 the same, short

Signatures: fieldkit/build/signatures/ci-gates.yaml (every agent reads the same file; nothing lives in one session's
memory). `ship ci-wait` records every red it sees (strikes.count_red). A signature's `gate:` is a gate id in
fieldkit/method/preflight.yaml or a test file; `lessons check` proves it exists.
Sightings are kept per computer in state/lessons-sightings.jsonl, next to the strikes, one line per
(signature, commit), never rewritten.
"""
import json
import os
import sys
import time
from pathlib import Path

SET = "ci-gates"
ROOT = Path(__file__).resolve().parents[2]
PREFLIGHT = Path(__file__).resolve().parent / "preflight.yaml"
REPEAT_TARGET = 0.0


def ledger():
    """Next to the strikes registry (state/parked.json), so a test's FIELDKIT_PARKED_FILE moves both."""
    if os.environ.get("FIELDKIT_LESSONS_DIR"):
        return Path(os.environ["FIELDKIT_LESSONS_DIR"]) / "lessons-sightings.jsonl"
    from . import strikes
    return strikes.path().parent / "lessons-sightings.jsonl"


def signatures():
    from ..build import triage
    return {s["id"]: s for s in triage.load_signatures(SET)}


def gate_ids(path=PREFLIGHT):
    from ..core import settings
    return {g["id"] for g in (settings.read_file(path) or {}).get("gates", []) if isinstance(g, dict) and g.get("id")}


def gate_exists(gate, root=ROOT, gates=None):
    if not gate:
        return False
    if "/" in str(gate) or str(gate).endswith(".py"):
        return (Path(root) / gate).is_file()
    return gate in (gate_ids() if gates is None else gates)


def sightings(path=None):
    p = Path(path or ledger())
    out = []
    try:
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    except OSError:
        pass
    return out


def record(text, pr=None, branch="", sha="", now=time.time, path=None, sigs=None, gates=None):
    """Triage a red log against the CI set; append one sighting per (signature, commit) not seen yet.
    -> {"matched": [ids], "new": [ids], "repeats": [ids whose gate already existed]}"""
    from ..build import triage
    hits = [m["id"] for m in triage.triage_text(text or "", SET)["matches"]]
    sigs = signatures() if sigs is None else sigs
    gates = gate_ids() if gates is None else gates
    p = Path(path or ledger())
    have = {(s.get("sig"), s.get("sha")) for s in sightings(p)} if sha else set()
    new, repeats = [], []
    rows = []
    for sid in hits:
        if sha and (sid, sha) in have:
            continue
        gated = gate_exists((sigs.get(sid) or {}).get("gate"), gates=gates)
        rows.append({"at": round(now()), "sig": sid, "pr": pr, "branch": branch, "sha": sha, "gated": gated})
        new.append(sid)
        if gated:
            repeats.append(sid)
    if rows:
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open("a", encoding="utf-8") as f:
                f.writelines(json.dumps(r) + "\n" for r in rows)
        except OSError:
            pass
    return {"matched": hits, "new": new, "repeats": repeats}


def record_lines(lines, **kw):
    """strikes.count_red's door: never raises (a red is counted whatever the ledger does)."""
    try:
        return record("\n".join(lines or []), **kw)
    except Exception:  # noqa: BLE001
        return {"matched": [], "new": [], "repeats": []}


def check(rows=None, sigs=None, gates=None, root=ROOT):
    """-> findings: signatures seen on 2+ commits whose gate is missing or does not exist."""
    rows = sightings() if rows is None else rows
    sigs = signatures() if sigs is None else sigs
    gates = gate_ids() if gates is None else gates
    seen = {}
    for r in rows:
        seen.setdefault(r.get("sig"), set()).add(r.get("sha") or r.get("at"))
    out = []
    for sid, shas in sorted(seen.items()):
        if len(shas) < 2 or sid not in sigs:
            continue
        gate = sigs[sid].get("gate")
        if not gate_exists(gate, root=root, gates=gates):
            out.append({"sig": sid, "seen": len(shas), "gate": gate,
                        "fix": f"add a gate to fieldkit/method/preflight.yaml or a test, and set `gate:` of {sid} "
                               f"in fieldkit/build/signatures/ci-gates.yaml" if not gate else
                               f"gate {gate!r} of {sid} does not exist: add it or correct the name"})
    return out


def rate(rows=None, days=7, now=time.time):
    """-> {"reds", "repeats", "rate", "target", "days"}: sightings in the window whose signature already had a gate."""
    rows = sightings() if rows is None else rows
    since = now() - days * 86400
    win = [r for r in rows if (r.get("at") or 0) >= since]
    rep = sum(1 for r in win if r.get("gated"))
    return {"reds": len(win), "repeats": rep, "rate": round(rep / len(win), 3) if win else 0.0,
            "target": REPEAT_TARGET, "days": days}


def review_lines(rows=None, now=time.time):
    """One block for `fieldkit review`; never raises."""
    try:
        r = rate(rows, now=now)
        f = check(rows) if rows is None else []
    except Exception:  # noqa: BLE001
        return []
    if not r["reds"] and not f:
        return []
    out = [f"Repeat-failure rate ({r['days']} days): {r['rate']:.0%} - {r['repeats']} of {r['reds']} CI failure(s) "
           f"came back although a gate existed (target 0)."]
    out += [f"    lesson not kept: {x['sig']} seen {x['seen']} times, no gate" for x in f]
    return out


def main(argv=None, prog="fieldkit lessons"):
    import argparse
    ap = argparse.ArgumentParser(prog=prog, description=__doc__.split("\n\n")[0])
    ap.add_argument("action", choices=["record", "check", "rate"])
    ap.add_argument("--log", help="record: the red log file ('-' for stdin)")
    ap.add_argument("--pr", type=int)
    ap.add_argument("--branch", default="")
    ap.add_argument("--sha", default="")
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.action == "record":
        if not a.log:
            ap.error("record needs --log FILE")
        text = sys.stdin.read() if a.log == "-" else Path(a.log).read_text(encoding="utf-8", errors="replace")
        r = record(text, pr=a.pr, branch=a.branch, sha=a.sha)
        print(json.dumps(r) if a.json else
              f"LESSONS: {len(r['matched'])} signature(s) matched, {len(r['new'])} new sighting(s), "
              f"{len(r['repeats'])} repeat(s) past a gate\nNEXT: " +
              ("fieldkit lessons check" if r["new"] else "none"))
        return 0
    if a.action == "check":
        f = check()
        if a.json:
            print(json.dumps({"ok": not f, "findings": f}))
        else:
            for x in f:
                print(f"LESSON NOT KEPT: {x['sig']} seen on {x['seen']} commits; fix: {x['fix']}")
            print(f"{'FAIL' if f else 'PASS'}: {len(f)} signature(s) seen twice without a gate\nNEXT: "
                  + ("add the gate in the same PR as the fix" if f else "none"))
        return 3 if f else 0
    r = rate(days=a.days)
    print(json.dumps(r) if a.json else
          f"REPEAT-FAILURE RATE ({r['days']} days): {r['rate']:.0%} ({r['repeats']} of {r['reds']}; target 0)\n"
          f"NEXT: " + ("fieldkit lessons check" if r["repeats"] else "none"))
    return 3 if r["repeats"] else 0


if __name__ == "__main__":
    sys.exit(main())
