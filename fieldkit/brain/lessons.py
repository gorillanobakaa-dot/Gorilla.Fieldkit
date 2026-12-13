"""brain-lessons: the owner's Estate.Memory lesson atoms (machine-wide lessons: brain tooling, agent behaviour, shell traps,
system and hardware, provenance), searched and checked on this computer. One lesson = one XML file = one problem.

  brain-lessons list                  every atom, by category
  brain-lessons find WORDS [-n N]     the atoms for these words: the cue to look (when_to_recall) and the wrong instinct
  brain-lessons check                 the atom rules of Estate.Memory/SCHEMA.md: the two cue fields present, about 500 words

The atoms stay local (FIELDKIT_BRAIN_DIR or fieldkit.local.json brain.root); only this tool is public. Search is
SQLite FTS5 in memory, so it needs no model and no download. Meaning search over the same atoms is the owner's Chroma
collection (`ingest_lessons.py`); it needs chromadb, which this tool never installs.
"""
import argparse
import json
import re
import sqlite3
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from . import paths

FIELDS = ("category", "aliases", "symptoms", "when_to_recall", "wrong_instinct", "human_rationale", "execution_logic",
          "related", "verified")
REQUIRED = ("when_to_recall", "wrong_instinct")      # the two fields the whole design rests on (SCHEMA.md)
WORD_LIMIT = 500                                     # "under ~500 words"; a little over is only a note
HARD_LIMIT = 800                                     # past this the atom is a reference document, not a lesson
# bm25 weights: the cues a person or model searches by count most
WEIGHTS = {"name": 6.0, "aliases": 8.0, "symptoms": 5.0, "when_to_recall": 5.0, "wrong_instinct": 2.0,
           "human_rationale": 1.0, "execution_logic": 1.0}


def load(estate=None):
    """-> (atoms, unreadable). An atom that does not parse is listed, never fatal."""
    estate = Path(estate or paths.estate())
    atoms, bad = [], []
    for f in sorted(estate.glob("[0-9][0-9].*/*.xml")):
        try:
            root = ET.parse(f).getroot()
        except (ET.ParseError, OSError) as e:
            bad.append({"file": f.name, "why": str(e)})
            continue
        a = {k: " ".join((root.findtext(k) or "").split()) for k in FIELDS}
        a["name"] = root.get("name") or f.stem
        a["file"] = f"{f.parent.name}/{f.name}"
        a["words"] = len(" ".join(root.itertext()).split())
        atoms.append(a)
    return atoms, bad


def _q(words):
    toks = [re.sub(r"[^\w]", "", w, flags=re.UNICODE) for w in words]
    return [t for t in toks if t]


def find(words, n=3, atoms=None):
    atoms = load()[0] if atoms is None else atoms
    toks = _q(words)
    if not toks or not atoms:
        return []
    c = sqlite3.connect(":memory:")
    cols = list(WEIGHTS)
    c.execute(f"create virtual table t using fts5({', '.join(cols)}, tokenize='porter unicode61')")
    c.executemany(f"insert into t(rowid, {', '.join(cols)}) values (?{', ?' * len(cols)})",
                  [(i, *[a[k] for k in cols]) for i, a in enumerate(atoms)])
    weights = ", ".join(str(WEIGHTS[k]) for k in cols)
    for mode, joiner in (("all", " "), ("any", " OR ")):
        q = joiner.join(f'"{t}"' for t in toks)
        rows = c.execute(f"select rowid from t where t match ? order by bm25(t, {weights}) limit ?", (q, n)).fetchall()
        if rows:
            return [{**{k: atoms[r[0]][k] for k in ("name", "category", "when_to_recall", "wrong_instinct", "file")},
                     "match": mode} for r in rows]
    return []


def check(atoms=None, unreadable=None):
    """-> list of findings {file, level, what}. level fail = the atom breaks a rule; note = worth a look."""
    if atoms is None:
        atoms, unreadable = load()
    out = [{"file": b["file"], "level": "fail", "what": f"does not parse: {b['why']}"} for b in unreadable or []]
    seen = {}
    for a in atoms:
        for k in REQUIRED:
            if not a[k]:
                out.append({"file": a["file"], "level": "fail", "what": f"no {k} (the cue to look, or the wrong instinct, is the point of the atom)"})
        if a["words"] > HARD_LIMIT:
            out.append({"file": a["file"], "level": "fail", "what": f"{a['words']} words: this is a reference document, not a lesson atom"})
        elif a["words"] > WORD_LIMIT:
            out.append({"file": a["file"], "level": "note", "what": f"{a['words']} words (the rule is about {WORD_LIMIT})"})
        if a["name"] in seen:
            out.append({"file": a["file"], "level": "fail", "what": f"name {a['name']} is also in {seen[a['name']]}"})
        seen[a["name"]] = a["file"]
        for rel in re.findall(r"\[\[([^\]]+)\]\]", a["related"]):
            if rel not in {x["name"] for x in atoms}:
                out.append({"file": a["file"], "level": "note", "what": f"related atom {rel} is not in Estate.Memory"})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="brain-lessons", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="show every lesson by category").add_argument("--json", action="store_true")
    f = sub.add_parser("find", help="find the lessons for these words")
    f.add_argument("words", nargs="+")
    f.add_argument("-n", type=int, default=3)
    f.add_argument("--json", action="store_true")
    sub.add_parser("check", help="check the lessons against the lesson rules").add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    atoms, bad = load()
    if not atoms and not bad:
        print(f"brain-lessons: no atoms under {paths.estate()}. Set FIELDKIT_BRAIN_DIR, or {{\"brain\": {{\"root\": FOLDER}}}} "
              "in fieldkit.local.json (the folder that holds Estate.Memory).", file=sys.stderr)
        print("NEXT: fieldkit brain-lessons list  (after the path is set)")
        return 3
    if a.cmd == "list":
        rows = [{"name": x["name"], "category": x["category"], "file": x["file"]} for x in atoms]
        print(json.dumps(rows, indent=1) if a.json else "\n".join(f"{r['category']:<28} {r['name']}" for r in rows))
        print("NEXT: fieldkit brain-lessons find WORDS")
        return 0
    if a.cmd == "find":
        hits = find(a.words, a.n, atoms)
        if a.json:
            print(json.dumps(hits, indent=1))
        else:
            for h in hits:
                print(f"[{h['name']}]  ({h['category']}, {h['match']} words)\n  LOOK WHEN: {h['when_to_recall']}\n"
                      f"  WRONG INSTINCT: {h['wrong_instinct'][:400]}")
            if not hits:
                print("nothing found")
        print("NEXT: " + ("read the atom: " + hits[0]["file"] if hits else "try fewer or other words"))
        return 0 if hits else 3
    res = check(atoms, bad)
    fails = [r for r in res if r["level"] == "fail"]
    if a.json:
        print(json.dumps(res, indent=1))
    else:
        for r in res:
            print(f"{r['level'].upper():<5} {r['file']}: {r['what']}")
        print(f"{len(atoms)} atom(s), {len(fails)} failing")
    print("NEXT: " + ("fix each FAIL line in its atom" if fails else "nothing to fix"))
    return 3 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
