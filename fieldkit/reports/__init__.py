"""Comms and reports: every report Fieldkit asks of an agent, as a template and a checker that fails on a missing part.

    fieldkit sitrep types                          the report types, their plain names and their military and IT terms
    fieldkit sitrep template --type TYPE           the skeleton of one type (sitrep, brief, order, state, aar)
    fieldkit sitrep check FILE [--type TYPE]       the type's parts and the reader rules: exit 3 on a FAIL
    fieldkit sitrep state write|check|refresh DIR  the README.state.of.the.job.md of a job folder (fieldkit/reports/jobstate.py)
    fieldkit sitrep rhythm                         every station's last sitrep against the battle rhythm (rhythm.py)

# WHY THIS EXISTS

Owner order, 2026-12-10: work in the Desktop Review folder was never reported back, so nobody could tell what was done.
Agents report "the way they were trained", which the owner cannot see or check. Procedures that exist only as text
are ignored. So every report is a file in a published, named shape (schema.yaml), modeled on US Army staff doctrine
and simplified for civilian use (docs/COMMS-AND-REPORTS-SOURCES.md), and a program checks it the same way every time.

# ONE SCHEMA, ONE ENTRY POINT

schema.yaml holds every type. The sitrep type is the fieldkit-sitrep shape and is checked by fieldkit.sitrep.check
(its six languages and limits stay where they are). Every other type is checked here, and every item of every type
also passes fieldkit.sitrep.readability: the same reader rules (short sentences, no idioms, no abbreviations, no
italics) for a reader with ADHD, dyslexia or autism. The net one-line sitrep (fieldkit zero checkin) is declared in
the same file; a test fails if fieldkit/zero/net.py ever drifts from it. The entry point is `fieldkit sitrep`.
"""
import os
import re
from fieldkit.core.settings import load_yaml


HERE = os.path.dirname(__file__)
_SCHEMA = None
TYPE_LINE = re.compile(r"<!--\s*report:\s*([a-z_-]+)\s*-->", re.I)
ABS_PATH = re.compile(r"(?:[A-Za-z]:[\\/]|\\\\|/)[^\s`|<>\"']*")


def schema():
    global _SCHEMA
    if _SCHEMA is None:
        with open(os.path.join(HERE, "schema.yaml"), encoding="utf-8") as fh:
            _SCHEMA = load_yaml(fh) or {}
    return _SCHEMA


def types():
    return schema().get("types", {})


LANGS = ("en", "de", "ro", "es", "it", "pt", "fr")
WRITE = "[WRITE]"                                    # a writer slot a script cannot fill (G15.47)
_HEADINGS = None


def translations():
    """-> {type: {english heading: {lang: text}}} from headings.yaml (de ro es it pt fr; English is the key)."""
    global _HEADINGS
    if _HEADINGS is None:
        with open(os.path.join(HERE, "headings.yaml"), encoding="utf-8") as fh:
            raw = load_yaml(fh) or {}
        order = raw.get("order") or []
        _HEADINGS = {t: {en: dict(zip(order, row or [])) for en, row in rows.items()}
                     for t, rows in (raw.get("types") or {}).items()}
    return _HEADINGS


def heading(t, en, lang="en"):
    """The heading of type t in a language; a missing translation stays English."""
    return translations().get(t, {}).get(en, {}).get(lang) or en


def _lookup(t):
    """heading text (lower) -> section key, for one type, in every language."""
    look = {}
    for s in types()[t]["sections"]:
        for h in [s["heading"]] + list(s.get("also") or []):
            look[h.strip().lower()] = s["key"]
        for text in translations().get(t, {}).get(s["heading"], {}).values():
            look.setdefault(text.strip().lower(), s["key"])
    return look


def parse(text, t):
    """-> {"sections": {key: [items]}, "raw": {key: [lines]}, "unknown": [headings]}. Items are bullet or numbered
    lines (a bare line counts as one item); table rows are kept whole for the `items` kind."""
    look = _lookup(t)
    sec, raw, unknown, cur = {}, {}, [], None
    for line in text.splitlines():
        m = re.match(r"^\s{0,3}#{1,6}\s+(.*?)\s*#*\s*$", line)
        if m:
            name = re.sub(r"[*_`]", "", m.group(1)).strip().lower()
            cur = look.get(name)
            if cur is None and not re.match(r"^\s{0,3}#\s", line):   # a level-1 title is not a section
                unknown.append(m.group(1).strip())
            else:
                sec.setdefault(cur, [])
                raw.setdefault(cur, [])
            continue
        if cur is None or not line.strip() or line.lstrip().startswith("<!--"):
            continue
        raw[cur].append(line.rstrip())
        if re.match(r"^\s*\|[\s:|-]+\|\s*$", line):           # a table rule line
            continue
        item = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", line).strip()
        if item:
            sec[cur].append(item)
    return {"sections": sec, "raw": raw, "unknown": unknown}


def detect(text):
    """-> the type named on a `<!-- report: TYPE -->` line, else the type whose required headings the text holds
    most completely (sitrep when the seven headings are there), else None."""
    m = TYPE_LINE.search(text)
    if m and m.group(1).lower() in types():
        return m.group(1).lower()
    best, score = None, 0.0
    for t, spec in types().items():
        need = [s["key"] for s in spec["sections"] if s.get("min", 0) > 0]
        have = parse(text, t)["sections"]
        got = sum(1 for k in need if k in have) / max(1, len(need))
        if got > score:
            best, score = t, got
    return best if score >= 0.5 else None


def _sentences(s):
    from .. import sitrep
    return sitrep._sentences(s)


def _rule(rule, items, section, spec):
    """One type rule over the items of its section -> [FAIL ...]. Pure."""
    out = []
    if rule == "station_prefix":
        out += [f"FAIL '{section}' item {i}: name the station first, then a colon ('L15: ...')"
                for i, x in enumerate(items, 1) if not re.match(r"^\**[^:]{1,60}\**:\s*\S", x)]
    elif rule == "action_owner":
        out += [f"FAIL '{section}' action {i}: name who does it first, then a colon ('Zero: ...')"
                for i, x in enumerate(items, 1) if not re.match(r"^\**[^:]{1,60}\**:\s*\S", x)]
    elif rule == "mission_has_what_and_why":
        if items and not re.search(r"\b(so that|in order to|to|ca să|damit|para que|per|para|pour|afin)\b", items[0], re.I):
            out.append("FAIL 'Mission' does not say why: add 'so that ...' after what is to be done")
    elif rule == "names_report":
        joined = " ".join(items).lower()
        if not re.search(r"\b(report|sitrep|tell|message|rapport|raportează|berichte|informa|informe|riferisci|rends compte)\w*\b", joined) or not re.search(
                r"\b(zero|owner|\w+ session|station|every|when|after|before|at|daily|hour|minute|când|wenn|cuando|quando|quand|quando)\b", joined):
            out.append("FAIL 'Reporting' does not say who gets the report and when")
    elif rule in ("item_status", "item_abs_path", "done_has_evidence"):
        from . import jobstate
        for i, row in enumerate(jobstate.rows(items), 1):
            st = row.get("status")
            if rule == "item_status" and st not in spec.get("statuses", []):
                out.append(f"FAIL item {i}: status '{row.get('status_raw', '')}' is not one of "
                           f"{', '.join(spec.get('statuses', []))}")
            if rule == "item_abs_path" and not row.get("paths"):
                out.append(f"FAIL item {i}: no absolute path the owner can open to check it")
            if rule == "done_has_evidence" and st == "done" and not row.get("evidence"):
                out.append(f"FAIL item {i}: marked done with no evidence (a PR, a commit, a release or a file)")
    return out


def check(text, t=None, jobs=None):
    """-> {"ok", "type", "problems", "warnings"}. The parts of the type, then the reader rules on every item."""
    from .. import sitrep
    t = t or detect(text)
    if t not in types():
        return {"ok": False, "type": t, "warnings": [],
                "problems": [f"FAIL unknown report type '{t}': one of {', '.join(types())} "
                             "(add a `<!-- report: TYPE -->` line or pass --type)"]}
    spec = types()[t]
    if spec.get("delegate") == "fieldkit.sitrep":
        d = sitrep.check(text, jobs=jobs)
        d["type"] = t
        return d
    parsed = parse(text, t)
    sec = parsed["sections"]
    problems, warnings = [], [f"WARN heading not part of a {t}, ignored: '{h}'" for h in parsed["unknown"]]
    for s in spec["sections"]:
        name, items = s["heading"], sec.get(s["key"])
        if items is None:
            if s.get("min", 0) > 0:
                problems.append(f"FAIL missing section: '{name}'")
            continue
        if len(items) < s.get("min", 0):
            problems.append(f"FAIL empty section: '{name}' (write 'Nothing.' if that is the truth)"
                            if not items else f"FAIL '{name}' has {len(items)} item(s); at least {s['min']}")
        if s.get("max") is not None and len(items) > s["max"]:
            problems.append(f"FAIL '{name}' has {len(items)} items; at most {s['max']}")
        if any(WRITE in x for x in items):
            warnings.append(f"WARN '{name}' still has a writer slot ({WRITE}): write it in your own words")
        if any("FILL:" in x for x in items):
            problems.append(f"FAIL '{name}' still holds the template hint (FILL:); write the real content")
        if s.get("kind") == "line" and items:
            if len(_sentences(items[0])) > 1:
                problems.append(f"FAIL '{name}' is more than one sentence")
            if not re.search(r"[.!?]$", items[0]):
                problems.append(f"FAIL '{name}' does not end with a full stop: it is a sentence, not a title")
        if s.get("kind") != "items":
            exempt = ABS_PATH.findall(" ".join(items)) + re.findall(r"`[^`]*`", " ".join(items))
            p, w = sitrep.readability(name, items, text, asks=s["key"] in ("decisions", "asks"), exempt=exempt)
            problems += p
            warnings += w
    for r in spec.get("rules") or []:
        sname = next(x["heading"] for x in spec["sections"] if x["key"] == r["section"])
        if r["section"] in sec:
            problems += _rule(r["rule"], sec[r["section"]], sname, spec)
    if t == "aar":                                   # G15.47: every running headless job is listed
        from ..sitrep import hidden
        problems += hidden.hidden_problems({hidden.SECTION: sec["hidden"]} if "hidden" in sec else {}, jobs)
    return {"ok": not problems, "type": t, "problems": problems, "warnings": warnings}


#: every hint starts with FILL: and a FILL: item fails the check, so an unfilled template never passes
FILL = "FILL:"
HINTS = {"line": "FILL: one sentence, with a full stop.", "bullets": "- FILL: one point per line.",
         "numbered": "1. FILL: one step per line, in order.",
         "items": "| # | Item | Status | Claimed | Paths | Evidence |\n|---|---|---|---|---|---|\n"
                  "| 1 | FILL: what | done / not done / not verified | what the writer says | C:\\absolute\\path | "
                  "PR or commit or file |"}


def template(t):
    """The skeleton of one type, with its `<!-- report: TYPE -->` line and a hint per section."""
    if t not in types():
        raise ValueError(f"unknown report type '{t}': one of {', '.join(types())}")
    spec = types()[t]
    if spec.get("delegate") == "fieldkit.sitrep":
        from .. import sitrep
        return "<!-- report: sitrep -->\n" + sitrep.template()
    out = [f"<!-- report: {t} -->", f"# {spec['title']}", ""]
    rule_why = {r["section"]: r["why"] for r in spec.get("rules") or []}
    for s in spec["sections"]:
        out += [f"## {s['heading']}", ""]
        hint = HINTS[s["kind"]]
        if s["key"] in rule_why:
            hint += f" Rule: {rule_why[s['key']]}."
        if s.get("max"):
            hint += f" At most {s['max']}."
        out += [hint, ""]
    return "\n".join(out)


def type_rows():
    """-> [{type, title, plain, military, it_term, sections}] for `fieldkit sitrep types`."""
    return [{"type": t, "title": s["title"], "plain": s["plain"], "military": s["military"], "it_term": s["it_term"],
             "sections": [x["heading"] for x in s["sections"]]} for t, s in types().items()]


def net_fields():
    """-> (required [(key, label)], optional [(key, label)]): the net one-line sitrep, as fieldkit zero uses it."""
    f = schema()["net"]["fields"]
    return ([(x["key"], x["label"]) for x in f if x["required"]],
            [(x["key"], x["label"]) for x in f if not x["required"]])


def lines(d):
    out = [f"  type: {d.get('type')}"] if d.get("type") else []
    out += [f"  {p}" for p in d.get("problems", [])] + [f"  {w}" for w in d.get("warnings", [])]
    out.append("  OK: the report passes" if d.get("ok") else
               f"  NEXT: fix the {len(d.get('problems', []))} FAIL line(s) above, then run the check again")
    return out


def example(t):
    """A report of type t that passes its own check, to copy from."""
    if t not in types():
        raise ValueError(f"unknown report type '{t}': one of {', '.join(types())}")
    if types()[t].get("delegate") == "fieldkit.sitrep":
        from .. import sitrep
        return sitrep.example()
    with open(os.path.join(HERE, "examples", f"{t}.md"), encoding="utf-8") as fh:
        return fh.read()


def doctor():
    """Every type has a template that fails unfilled and an example that passes. -> {"ok", "problems"}"""
    problems = []
    for t in types():
        try:
            if check(example(t), t)["ok"] is not True:
                problems.append(f"{t}: its example fails its own check")
            if t != "sitrep" and check(template(t), t)["ok"]:
                problems.append(f"{t}: the empty template passes, so the check proves nothing")
        except (OSError, ValueError) as e:
            problems.append(f"{t}: {e}")
    return {"ok": not problems, "problems": problems}
