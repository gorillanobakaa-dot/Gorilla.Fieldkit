"""Mistake to barrier (G15.4, owner 2026-12-19): one YAML registry every repeated mistake goes through.

    fieldkit lessons check            also runs mistakes.check(): the registry fieldkit/method/mistakes.yaml
    fieldkit lessons mistake ID       = fk mistake ID: copy the blank template under ID, fill the date, print STEP 1-3
    fieldkit lessons dont [WORDS]     = fk dont: what NOT to build (hooks, loops, guards, CI, ports) and what works
                                      instead, from fieldkit/method/dont.yaml; the check also reads that list

The check fails when: an entry seen twice has a blank barrier (a written "n/a: WHY" is a reason; "pending: WHO"
is allowed only while status is open); status barrier-built/released/verified has a pending barrier; released
needs a PR URL and a tag in ships_in; an entry is empty. Same loop as the CI signatures, one check.
"""
import re
import time
from pathlib import Path
from fieldkit.core.settings import load_yaml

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

def new(mid, path=None, today=None, what=""):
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
    entry = {"id": mid, "seen": [f"{day} EVIDENCE: job id, PR or log line"], "what_happened": what, "cost": "",
             "rule_that_existed": "", "why_it_was_skipped": "other", "barriers": {k: "" for k in BARRIERS},
             "every_project": ["fieldkit"], "ships_in": "", "status": "open"}
    text = re.sub(r"^entries:\s*\[\]\s*$", "entries:", p.read_text(encoding="utf-8"), flags=re.M)
    block = yaml.safe_dump([entry], sort_keys=False, allow_unicode=True, width=120)
    block = "".join("  " + ln if ln.strip() else ln for ln in block.splitlines(True))
    p.write_text(text.rstrip("\n") + "\n" + block, encoding="utf-8", newline="\n")
    return entry

# ---------------------------------------------------------------- DON'T / DO (owner 2026-12-22): fk dont
DONT = Path(__file__).resolve().parent / "dont.yaml"
DONT_REF = "fieldkit/method/dont.yaml"
AREAS = ("guard", "hook", "loop", "ci", "gate", "data", "message", "rules", "tool", "port", "session", "owner", "code")
#: the front page of each harness; every one names `fk dont` (owner 2026-12-22: "each harness links the common place")
DONT_LINKED = ("AGENTS.md", "docs/METHODS.md", "docs/FIREFOX-COOKBOOK.md", "docs/OPENCODE-COOKBOOK.md",
               "docs/ANTIGRAVITY-BRIDGE.md", "skills/fieldkit-ship/SKILL.md")


def dont_load(path=None):
    from ..core import settings
    return (settings.read_file(Path(path or DONT)) or {}).get("rules") or []


ROW_OPEN, ROW_DONE = "docs/plan/rows/", "docs/plan/done/"


def proof_there(root, proof):
    """-> True when the proof file is there. A plan row named as proof is the same file after the row is done: it only
    moved from docs/plan/rows to docs/plan/done (2026-12-28 12:11: a batch of 16 changes was refused and the merge
    train stopped because one change moved row G19.493 and a rule on main named it; 07:58 the same with G19.205)."""
    p = proof.replace("\\", "/")
    moved = p.replace(ROW_OPEN, ROW_DONE, 1) if p.startswith(ROW_OPEN) else p
    return (Path(root) / p).is_file() or (Path(root) / moved).is_file()


def dont_check(rules=None, root=None, projects=None):
    """-> findings [{"id", "why"}]: a rule with a blank field, an area nobody knows, a proof file that is not there,
    and every project record that does not link the list (the experience must reach every harness)."""
    root = Path(root or Path(__file__).resolve().parent.parent.parent)
    rules = dont_load() if rules is None else rules
    out, seen = [], set()
    for r in rules:
        i = str(r.get("id") or "")
        if not ID.match(i) or i.split(".")[0] not in AREAS:
            out.append({"id": i or "(no id)", "why": "id must be AREA.short-name, AREA one of: " + " ".join(AREAS)})
        if i in seen:
            out.append({"id": i, "why": "duplicate id"})
        seen.add(i)
        for k in ("dont", "cost", "do", "proof"):
            if not str(r.get(k) or "").strip():
                out.append({"id": i, "why": f"{k} is blank: a rule says what not to do, what it cost, what works, and its proof"})
        proof = str(r.get("proof") or "").strip()
        if proof and not proof.lower().startswith("open:") and not proof_there(root, proof):
            out.append({"id": i, "why": f"proof {proof} is not a file here (write 'open: WHAT IS MISSING' until it is)"})
    if projects is None:
        projects = sorted((root / "projects").glob("*/project.yaml"))
        for d in DONT_LINKED:
            if not (root / d).is_file() or "fk dont" not in (root / d).read_text(encoding="utf-8"):
                out.append({"id": d, "why": f"{d} does not name `fk dont`: every harness front page links the list"})
    for f in projects:
        if DONT_REF not in Path(f).read_text(encoding="utf-8"):
            out.append({"id": Path(f).parent.name, "why": f"projects/{Path(f).parent.name}/project.yaml does not link "
                                                          f"{DONT_REF} in its cookbook: list"})
    return out


def entries_gate(root):
    """Push gate: the mistakes library of THIS branch is sound. -> "" or the findings. 2026-12-29, pull request 4253:
    an entry whose id had no area went red in two e2e jobs after the push; this answers before it."""
    f = Path(root) / "fieldkit" / "method" / "mistakes.yaml"
    return "; ".join(f"{x['id']}: {x['why']}" for x in check(load(f))) if f.is_file() else ""


def dont_gate(root):
    """Push gate: the don't list of THIS branch is sound. -> "" or the findings. 2026-12-23, PR 2723: a rule in an area
    that does not exist (`limit.`) went red in CI after 7 minutes; this answers before the push, in 0.2 s."""
    root = Path(root)
    f = root / DONT_REF
    if not f.is_file():
        return ""
    return "; ".join(f"{x['id']}: {x['why']}" for x in dont_check(dont_load(f), root=root) + design_check(f))


def _dont_head(path=None):
    """The small first block of the list (when_editing, when_words), without parsing the rules: the hook's fast path."""
    text = Path(path or DONT).read_text(encoding="utf-8")
    return load_yaml(text.split("\nrules:\n", 1)[0]) or {}


def design(path=None):
    """-> [(group, question, rule id, rule)]: what a new program answers before its first line (`design:` in the list). The rule is
    None when the list names one that is not there."""
    known = {str(r.get("id")): r for r in dont_load(path)}
    return [(g, q, i, known.get(i)) for g, rows in (_dont_head(path).get("design") or {}).items() for q, i in rows]


def design_check(path=None):
    """-> findings: a design question whose rule is not in the list."""
    return [{"id": i, "why": f"the design list asks {q!r} and names a rule that is not there"} for _, q, i, r in design(path) if not r]


def design_lines(path=None, short=False):
    """The design list as a person or a model reads it; `short` for a job's brief."""
    out, last = ["BEFORE YOU DESIGN: answer each question for the old laptop (4 GB, 2 slow cores, a slow disk)"], None
    for g, q, i, r in design(path):
        out += [] if g == last else [g.upper()]
        out += [f"  [ ] {q} ({i})"] + ([] if short or not r else [f"      DO  {r['do']}"])
        last = g
    return out + ["NEXT: write the numbers into the plan or the pull request, then build; one rule in full: fk dont RULE"]


def _dont_block(areas, rules, lead):
    out = [lead]
    for r in rules:
        if str(r.get("id") or "").split(".")[0] in areas:
            out.append(f"- DON'T: {r['dont']} DO: {r['do']} ({r['id']})")
    return "\n".join(out) if len(out) > 1 else ""


def dont_hint(file_path, session="", now=time.time, seen_dir=None, path=None, again=6 * 3600):
    """-> the rules a model must see BEFORE it changes this file ("" for any other file): the areas whose paths the
    file is under, each shown once per session, again after `again` seconds (a compacted session forgot). Never raises:
    a hook that fails must not stop an edit."""
    try:
        f = str(file_path or "").replace("\\", "/")
        block = Path(path or DONT).read_text(encoding="utf-8").split("\nwhen_editing:\n", 1)[-1].split("\n#", 1)[0]
        if not any(x in f for x in re.findall(r'"([^"]+)"', block)):     # nearly every edit: no YAML parsed, under 1 ms
            return ""
        areas = [a for a, paths in (_dont_head(path).get("when_editing") or {}).items() if any(x in f for x in paths)]
        if not areas:
            return ""
        import json
        import os
        if seen_dir is None:
            seen_dir = Path(os.environ.get("FIELDKIT_AUTOPILOT_STATE") or (Path.home() / ".fieldkit" / "autopilot")) / "dont-seen"
        seen_file = Path(seen_dir) / (re.sub(r"[^\w.-]", "_", str(session or "no-session"))[:80] + ".json")
        try:
            seen = json.loads(seen_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            seen = {}
        t = now()
        areas = [a for a in areas if t - float(seen.get(a) or 0) > again]
        if not areas:
            return ""
        text = _dont_block(areas, dont_load(path), "DON'T / DO before you change this file (" + ", ".join(areas) + "; each one was "
                           "measured as a roadblock in this harness; all of it: fk dont " + areas[0] + "):")
        seen.update({a: t for a in areas})
        Path(seen_dir).mkdir(parents=True, exist_ok=True)
        seen_file.write_text(json.dumps(seen), encoding="utf-8")
        return text
    except Exception:  # noqa: BLE001
        return ""


def dont_brief(text, path=None):
    """-> the rules the words of a job's brief (or of a diff's file list) call for, as a block to append; "" when none."""
    low = " " + str(text or "").lower().replace("\\", "/") + " "
    head = _dont_head(path)
    areas = [a for a in AREAS if any(w in low for w in (head.get("when_words") or {}).get(a) or [])
             or any(x.lower() in low for x in (head.get("when_editing") or {}).get(a) or [])]
    block = _dont_block(areas, dont_load(path), "DON'T / DO for this job (" + ", ".join(areas) + "; measured roadblocks of "
                        "this harness; a change that does one of these is sent back):") if areas else ""
    return _with_design(block, low, head, path)


def _with_design(block, low, head, path):
    """A job that designs something new gets the design list below its rules."""
    new = any(w in low for w in head.get("design_words") or [])
    return "\n".join([*filter(None, [block]), *design_lines(path, short=True)]) if new else block


_FILE_WORD = re.compile(r"[\w./-]+\.(?:py|yaml|yml|md|sh|ps1|rs|json)\b")
_VERB_WORD = re.compile(r"\b(?:fieldkit|fk)\s+([a-z][\w-]+(?:\s+[a-z][\w-]+)?)")


def _rule_tokens(text):
    """-> the lower-case tokens of `text` that can name a rule: file paths, their names and stems, `ship push`."""
    toks = set()
    for f in _FILE_WORD.findall(text):
        base = f.rsplit("/", 1)[-1]
        toks.update({f, base, base.rsplit(".", 1)[0]})
    for v in _VERB_WORD.findall(text):
        toks.update({v, v.split()[0]})
    return {t.lower() for t in toks if len(t) >= 6}


def rule_at(text, rules=None):
    """-> `RULE id: its do line` for the one don't rule that names the file or command in `text`, else "" (G19.562).
    A refusal or warning shows it at the moment of the action, so nobody reads the whole list first. The longest
    token (path, file stem, `ship push`) found in a rule's id, dont or do line wins; no token found, no rule."""
    try:
        toks = _rule_tokens(str(text or "").replace("\\", "/"))
        hays = [(r, " ".join(str(r.get(k) or "") for k in ("id", "dont", "do")).lower()) for r in (dont_load() if rules is None else rules)]
        hits = [(len(t), r) for r, hay in hays for t in toks if t in hay]
        return f"RULE {max(hits, key=lambda h: h[0])[1]['id']}: {max(hits, key=lambda h: h[0])[1]['do']}" if hits else ""
    except Exception:  # noqa: BLE001 - a hint never stops a refusal
        return ""


def _holding(rules, words):
    return [r for r in rules if all(w in " ".join(str(v) for v in r.values()).lower() for w in words)]


def dont_lines(words=(), rules=None):
    """The list as a person or a small model reads it: one line per rule, or the whole rule when WORDS pick a few."""
    from fieldkit.ui import layout
    rules = dont_load() if rules is None else rules
    words = [w.lower() for w in words]
    if words == ["design"]:
        return design_lines()
    hit = _holding(rules, words)
    if not hit:
        return [f"no rule holds: {' '.join(words)}", "NEXT: fk dont"]
    if not words:
        out = [f"DON'T / DO: {len(hit)} rules from what slowed the harness down ({DONT_REF})"]
        out += [f"  {r['id']:<30} DON'T {layout.cut(r['dont'], 110)}" for r in hit]
        return out + ["NEXT: fk dont AREA (" + " ".join(AREAS) + ") or fk dont WORDS"]
    out = []
    for r in hit:
        out += [str(r["id"]), f"  DON'T  {r['dont']}", f"  COST   {r['cost']}", f"  DO     {r['do']}",
                f"  PROOF  {r['proof']}", ""]
    return out + [f"NEXT: add a rule the day a roadblock is understood: one row in {DONT_REF}, by pull request"]


def report(findings, json_out=False):
    import json
    if json_out:
        return json.dumps({"ok": not findings, "findings": findings})
    lines = [f"MISTAKE NOT BARRIERED: {f['id']}: {f['why']}" for f in findings]
    lines.append(f"{'FAIL' if findings else 'PASS'}: {len(findings)} mistake entr{'y' if len(findings) == 1 else 'ies'} "
                 "with a gap\nNEXT: " + ("fill the barrier in fieldkit/method/mistakes.yaml (a DON'T rule: " + DONT_REF + ")" if findings else "none"))
    return "\n".join(lines)
