# Version: 1.0.0 · updated 26-12-14
"""fieldkit ideas vision-check (fk vision): does an idea or review item work AGAINST the project's own goal?

Owner order 2026-12-14 (plan G12.6): an eager agent can park an idea only because it sounds like what the owner said,
though it puts a human step or a brake back into an unattended run. This reads the goal, then scans the idea.

    fieldkit ideas vision-check [I-NN | --all | --status accepted] [--json] [--report]
    fk vision                      the same, over every idea waiting in the review

The goal is read from the project, never from a fixed text: `vision: PATH` in fieldkit.yaml, else docs/VISION.md (the
five tests), else rules/CORE.md (VISION line), else the README goal section. The rules are DATA:
fieldkit/ideas/vision_rules.yaml. A hit is a warning the owner sees in red; the owner still decides. Nothing is dropped
or edited. Every hit is logged once per idea and rule (state/ideas/vision-hits.jsonl). Exit 0 clean, 3 conflicts found.
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

from .core.settings import state_root
from fieldkit.core.settings import load_yaml

ROOT = Path(__file__).resolve().parents[1]
RULES = Path(__file__).with_name("ideas") / "vision_rules.yaml"
LOG_NAME = "vision-hits.jsonl"
SENTENCE = re.compile(r"(?<=[.;!?])\s+")
from .ui import theme as _theme

RED, OFF = _theme.sgr("error"), "\033[0m"
PREFIX = "WORKS AGAINST YOUR GOAL"
NOT_CHECKED = "not-checked"          # the one hit of an item the check could not read: silence would say "no conflict"


def load_rules(path=None):
    data = load_yaml(Path(path or RULES).read_text(encoding="utf-8")) or {}
    rules = []
    for r in data.get("rules", []):
        rules.append({**r, "_any": [re.compile(p, re.I) for p in r.get("any", [])],
                      "_unless": [re.compile(p, re.I) for p in r.get("unless", [])]})
    return rules


def goal_file(root=None):
    """The project's goal file: fieldkit.yaml `vision: PATH`, else docs/VISION.md, rules/CORE.md, README.md."""
    root = Path(root or ROOT)
    cfg = root / "fieldkit.yaml"
    if cfg.is_file():
        m = re.search(r"^vision:\s*(\S+)", cfg.read_text(encoding="utf-8", errors="replace"), re.M)
        if m and (root / m.group(1)).is_file():
            return root / m.group(1)
    for n in ("docs/VISION.md", "rules/CORE.md", "README.md"):
        if (root / n).is_file():
            return root / n
    return None


def _first_sentence(t, cap=220):
    """The first sentence (the bold lead), at most `cap` characters."""
    t = re.sub(r"\s+", " ", re.sub(r"[*_`]", "", t)).strip()
    m = re.match(r"(.+?[.;:])(\s|$)", t)
    s = m.group(1) if m else t
    return s[:cap].rstrip()


def goal_tests(root=None):
    """{1: sentence, ...}: the numbered goal tests of the goal file, plus 0: the file's name for the warning line."""
    gf = goal_file(root)
    if not gf:
        return {}
    text = gf.read_text(encoding="utf-8", errors="replace")
    tests = {}
    # the heading names the count in words or digits (five, six, 7 ...); "Why the five tests matter" has no list
    sec = re.search(r"^#+[^\n]*\b(?:five|six|seven|eight|nine|ten|\d+) tests\b(?![^\n]*\bmatter)[^\n]*\n(.*?)(?=\n#{1,3} )",
                    text, re.I | re.S | re.M)
    if sec:                                           # docs/VISION.md: "1. **Bold lead.** rest ..." (wrapped lines)
        for m in re.finditer(r"^(\d)\.\s+(.*?)(?=^\d\.\s|\Z)", sec.group(1), re.M | re.S):
            tests[int(m.group(1))] = _first_sentence(m.group(2))
    if not tests:                                     # rules/CORE.md: "VISION ...: (1) text; (2) text ..."
        v = re.search(r"^VISION[^\n]*\n(?:[^\n]+\n)*", text, re.M)
        if v:
            for m in re.finditer(r"\((\d)\)\s*([^;]+?)(?=\s*\(\d\)|\.\s*$|\.\n|$)", v.group(0), re.S):
                tests[int(m.group(1))] = _first_sentence(m.group(2))
    if not tests:                                     # README: the first paragraph under a goal heading
        g = re.search(r"^#+\s*[^\n]*\bgoals?\b[^\n]*\n+(.+?)(?:\n\n|\Z)", text, re.I | re.M | re.S)
        if g:
            tests[0] = _first_sentence(g.group(1))
    tests["file"] = gf.name if gf.parent == Path(root or ROOT) else gf.relative_to(Path(root or ROOT)).as_posix()
    return tests


def _hit(rule, sentences):
    """The first match of a rule in a sentence that does not excuse itself, or None."""
    for s in sentences:
        if any(p.search(s) for p in rule["_unless"]):
            continue
        m = next((x for p in rule["_any"] if (x := p.search(s))), None)
        if m:
            return m
    return None


def scan(text, rules=None, root=None, goals=None):
    """-> [{rule, test, why, fix, match, goal}]: one per rule that hits. A negating phrase cancels only the hits of
    its own sentence: one "without approval" must not hide a brake three sentences later."""
    rules = rules if rules is not None else load_rules()
    goals = goals if goals is not None else goal_tests(root)
    sentences = SENTENCE.split(re.sub(r"\s+", " ", str(text or "")))
    out = []
    for r in rules:
        m = _hit(r, sentences)
        if not m:
            continue
        n = int(r.get("test", 0))
        out.append({"rule": r["id"], "test": n, "why": r["why"].strip(), "fix": r["fix"].strip(),
                    "match": m.group(0)[:80], "goal": goals.get(n) or goals.get(0) or ""})
    return out


def item_text(e):
    """The words of an idea or review item that the rules read: title, why, what (and a command, if any)."""
    return " . ".join(str(e.get(k) or "") for k in ("title", "why", "what", "command") if e.get(k))


def check_idea(e, rules=None, root=None, goals=None):
    return scan(item_text(e), rules, root, goals)


def warning_lines(hits, color=False, lang="en"):
    """The red lines an owner sees above an item: the rule, and the goal sentence it breaks. The fixed words in the
    person's language; the rule's own text and the goal's sentence as they are written."""
    from .review_blocks import tell as _tell
    out = []
    for h in hits:
        goal = _tell("vi_goal", ' Goal: "{goal}"', lang, goal=h["goal"]) if h["goal"] else ""
        t = _tell("vi_prefix", PREFIX, lang) + f": {h['rule']} - {h['why']}{goal}"
        if h["rule"] == NOT_CHECKED:
            t = _tell("vi_not_checked", "NOT CHECKED AGAINST YOUR GOAL: {why}", lang, why=h["why"])
        out.append(f"{RED}{t}{OFF}" if color else t)
    return out


def log_path(root=None):
    return state_root(root or ROOT) / "state" / "ideas" / LOG_NAME


def log_hits(ref, hits, root=None, now=None):
    """One line per (item, rule), once: a review shown a hundred times logs it once. -> the number of new lines."""
    if not hits:
        return 0
    p = log_path(root)
    seen = set()
    if p.is_file():
        for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                j = json.loads(ln)
                seen.add((j["ref"], j["rule"]))
            except (ValueError, KeyError):
                continue
    new = [h for h in hits if (ref, h["rule"]) not in seen]
    if new:
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8", newline="\n") as f:
            for h in new:
                f.write(json.dumps({"ts": now or time.strftime("%Y-%m-%dT%H:%M:%S"), "ref": ref, "rule": h["rule"],
                                    "test": h["test"], "match": h["match"]}, ensure_ascii=False) + "\n")
    return len(new)


def gate(e, root=None):
    """The gate used by `ideas add` and the review: hits for this item, logged. Never raises (a broken rules file must
    not stop the store), and never silent: -> the hits; a check that could not run is one hit that says so."""
    try:
        hits = check_idea(e, root=root)
    except Exception as x:  # noqa: BLE001 - the guard warns; it never breaks the store or the review
        return [{"rule": NOT_CHECKED, "test": 0, "why": f"{type(x).__name__}: {str(x)[:120]}", "fix": "fk ideas vision-check",
                 "match": "", "goal": ""}]
    try:
        log_hits(e.get("id") or e.get("ref") or "?", hits, root)
    except OSError:                  # the log could not be written: the person still sees every warning
        pass
    return hits


def report(rows, goals, lang="en"):
    """The markdown: one line per idea, OK or CONFLICT + goal + fix. Owner decisions are not touched. The fixed words in
    `lang`; the rules, the goal's sentences and the ideas as they are written."""
    from .core import uilang

    def w(key, **blanks):
        return uilang.say(Path(__file__).with_name("vision_words.yaml"), key, lang, **blanks)
    bad = sum(1 for r in rows if r["hits"])
    out = [w("title"), "", w("result", bad=bad, ok=len(rows) - bad, n=len(rows), file=goals.get("file", "?")), ""]
    for r in rows:
        if not r["hits"]:
            out.append(f"- {r['id']} OK - {r['title']}")
        out += [w("conflict", id=r["id"], title=r["title"], test=h["test"], goal=h["goal"] or h["why"], why=h["why"],
                  match=h["match"], rule=h["rule"], fix=h["fix"]) for h in r["hits"]]
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fieldkit ideas vision-check", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("id", nargs="?", help="one idea (I-NN)")
    ap.add_argument("--all", action="store_true", help="every idea, any status")
    ap.add_argument("--status", help="only ideas with this status (parked | accepted | forgotten)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--report", nargs="?", const="", metavar="FILE",
                    help="write the markdown report (default state/reports/vision-check-approved.md)")
    a = ap.parse_args(argv)
    from . import ideas
    from .core import uilang
    es = ideas.listing(None)
    if a.id:
        es = [e for e in es if e["id"] == a.id]
        if not es:
            print(f"fieldkit ideas vision-check: no idea {a.id}", file=sys.stderr)
            return 1
    elif a.report is not None and not a.all and not a.status:
        es = [e for e in es if e["status"] == "accepted"]
    elif a.status:
        es = [e for e in es if e["status"] == a.status]
    elif not a.all:
        es = [e for e in es if e["status"] == "parked"]
    goals, rules = goal_tests(), load_rules()
    rows = [{"id": e["id"], "title": e["title"], "status": e["status"], "hits": scan(item_text(e), rules, goals=goals)}
            for e in es]
    if a.report is not None:
        p = Path(a.report) if a.report else state_root(ROOT) / "state" / "reports" / "vision-check-approved.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(report(rows, goals, uilang.pick()), encoding="utf-8", newline="\n")
        print(f"report written: {p}")
    bad = [r for r in rows if r["hits"]]
    if a.json:
        print(json.dumps(rows, indent=1, ensure_ascii=False))
    else:
        for r in rows:
            print(f"{r['id']}  {'CONFLICT' if r['hits'] else 'OK      '}  {r['title']}")
            for ln in warning_lines(r["hits"], sys.stdout.isatty(), uilang.screen()):
                print("   " + ln)
        print(f"{len(bad)} conflict(s) of {len(rows)}\nNEXT: " +
              ("the owner decides in fieldkit review (the warning shows there)" if bad else "nothing to do"))
    return 3 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
