"""Mistake to barrier (G15.4, owner 2026-12-19): one YAML registry every repeated mistake goes through.

    fieldkit lessons check            also runs mistakes.check(): the registry fieldkit/method/mistakes.yaml
    fieldkit lessons mistake ID       = fk mistake ID: copy the blank template under ID, fill the date, print STEP 1-3

The check fails when: an entry seen twice has a blank barrier (a written "n/a: WHY" is a reason; "pending: WHO"
is allowed only while status is open); status barrier-built/released/verified has a pending barrier; released
needs a PR URL and a tag in ships_in; an entry is empty. Same loop as the CI signatures, one check.
"""
import re
import time
from pathlib import Path

DATA = Path(__file__).resolve().parent / "mistakes.yaml"
BARRIERS = ("in_command", "hook", "fail_fast", "ci_test", "mutation", "signature")
STATUSES = ("open", "barrier-built", "released", "verified")
WHY = ("no-check", "check-after-cost", "rule-only-in-text", "tool-missing", "other")
PR_URL = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+")
TAG = re.compile(r"\bv?\d+\.\d+\.\d+\S*")
ID = re.compile(r"^[a-z0-9][a-z0-9-]*(\.[a-z0-9][a-z0-9-]*)+$")
STEPS = ("STEP 1. Is there a written way to do it? no: write the procedure first (cookbook or docs/METHODS.md).",
         "STEP 2. Can it still happen when someone ignores the text? yes: build the barriers (text alone is never a fix).",
         "STEP 3. Fill EVERY barrier, or write 'n/a: WHY'. Then: fieldkit lessons check")

def load(path=None):
    from ..core import settings
    return settings.read_file(Path(path or DATA)) or {}

def check(data=None, today=None):
    """-> findings [{"id", "why"}]; empty means the registry is sound."""
    data = load() if data is None else data
    out, seen_ids = [], set()
    for e in data.get("entries") or []:
        i = str(e.get("id") or "")
        def bad(why):
            out.append({"id": i or "(no id)", "why": why})
        if not ID.match(i):
            bad("id must be dotted, e.g. release.bypassed-procedure")
        elif i in seen_ids:
            bad("duplicate id")
        seen_ids.add(i)
        if not str(e.get("what_happened") or "").strip() or not e.get("seen"):
            bad("empty entry: what_happened and seen are required")
            continue
        status = e.get("status")
        if status not in STATUSES:
            bad(f"status must be one of {', '.join(STATUSES)}")
        if e.get("why_it_was_skipped") not in WHY:
            bad(f"why_it_was_skipped must be one of {', '.join(WHY)}")
        b = e.get("barriers") or {}
        for k in BARRIERS:
            v = str(b.get(k) or "").strip()
            if not v and len(e.get("seen") or []) >= 2:
                bad(f"seen twice, barrier {k} is blank (fill it or write 'n/a: WHY')")
            elif v.lower().startswith("pending:") and status != "open":
                bad(f"status {status} but barrier {k} is still pending")
        if status in ("released", "verified"):
            s = str(e.get("ships_in") or "")
            if not (PR_URL.search(s) and TAG.search(s)):
                bad("released needs ships_in with a PR URL and a tag")
        if status == "verified" and _seen_within(e, VERIFY_DAYS, today):
            bad(f"verified needs {VERIFY_DAYS} days without the mistake: a seen date is newer")
    return out

VERIFY_DAYS = 30
DATE = re.compile(r"\b(\d{4}-\d{2}-\d{2})")

def _seen_within(e, days, today=None):
    now = time.mktime(time.strptime(today, "%Y-%m-%d")) if today else time.time()
    for s in e.get("seen") or []:
        m = DATE.search(str(s))
        if m and now - time.mktime(time.strptime(m.group(1), "%Y-%m-%d")) < days * 86400:
            return True
    return False

def waiting(data=None):
    """Entries not yet verified (what fk review shows): -> [(id, status)]."""
    data = load() if data is None else data
    return [(str(e.get("id")), str(e.get("status"))) for e in data.get("entries") or [] if e.get("status") != "verified"]

def new(mid, path=None, today=None):
    """Append the blank template as entry MID; -> the entry. ValueError for a bad or taken id."""
    from ..core import settings
    import yaml
    if not ID.match(mid or ""):
        raise ValueError("the id is a dotted name, e.g. release.bypassed-procedure")
    p = Path(path or DATA)
    data = load(p)
    if any(e.get("id") == mid for e in data.get("entries") or []):
        raise ValueError(f"{mid} is already recorded: add today's evidence to its seen list")
    day = today or time.strftime("%Y-%m-%d %H:%M")
    entry = {"id": mid, "seen": [f"{day} EVIDENCE: job id, PR or log line"], "what_happened": "", "cost": "",
             "rule_that_existed": "", "why_it_was_skipped": "other", "barriers": {k: "" for k in BARRIERS},
             "every_project": ["fieldkit"], "ships_in": "", "status": "open"}
    text = re.sub(r"^entries:\s*\[\]\s*$", "entries:", p.read_text(encoding="utf-8"), flags=re.M)
    block = yaml.safe_dump([entry], sort_keys=False, allow_unicode=True, width=120)
    block = "".join("  " + ln if ln.strip() else ln for ln in block.splitlines(True))
    p.write_text(text.rstrip("\n") + "\n" + block, encoding="utf-8", newline="\n")
    return entry

def report(findings, json_out=False):
    import json
    if json_out:
        return json.dumps({"ok": not findings, "findings": findings})
    lines = [f"MISTAKE NOT BARRIERED: {f['id']}: {f['why']}" for f in findings]
    lines.append(f"{'FAIL' if findings else 'PASS'}: {len(findings)} mistake entr{'y' if len(findings) == 1 else 'ies'} "
                 "with a gap\nNEXT: " + ("fill the barrier in fieldkit/method/mistakes.yaml" if findings else "none"))
    return "\n".join(lines)
