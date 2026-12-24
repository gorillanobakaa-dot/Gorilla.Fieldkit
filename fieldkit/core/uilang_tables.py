# Version: 1.0.0 · updated 26-12-22
"""The check behind "five languages everywhere" (G17.50): every words table says every word in en, es, it, pt and ro,
with the same {blanks}, and names no other language. The tables to check are listed in uilang_tables.yaml; a table
not yet done sits in its `baseline`, which may only shrink (a baseline table that is already fine must leave it)."""
import re
from pathlib import Path

from fieldkit.core import uilang
from fieldkit.core.settings import load_yaml

ROOT = Path(__file__).resolve().parents[2]
LIST = Path(__file__).with_name("uilang_tables.yaml")
BLANK = re.compile(r"{\w*}")


def _yaml(path):
    return load_yaml(Path(path).read_text(encoding="utf-8")) or {}


def problems(table):
    """What is wrong with one table (a dict {language: {word: text}}), as lines of plain words; [] when it is fine."""
    bad = []
    if not isinstance(table, dict) or "en" not in table:
        return ["no English: English is the table every other one is held against"]
    for code in sorted(set(table) - set(uilang.LANGUAGES)):
        bad.append(f"{code}: a language outside the five")
    for code in uilang.LANGUAGES:
        if code not in table:
            bad.append(f"{code}: the whole language is missing")
            continue
        said, english = table[code] or {}, table["en"]
        bad += [f"{code}: no word for {w}" for w in sorted(set(english) - set(said))]
        bad += [f"{code}: {w} is not in English" for w in sorted(set(said) - set(english))]
        for w in sorted(set(english) & set(said)):
            if sorted(BLANK.findall(str(said[w]))) != sorted(BLANK.findall(str(english[w]))):
                bad.append(f"{code}: {w} has other blanks than English")
    return bad


def check(root=ROOT, listing=None):
    """{table path: problems} for every listed table not in the baseline, plus lines about the list itself."""
    listing = listing if listing is not None else _yaml(LIST)
    tables, baseline = list(listing.get("tables") or []), list(listing.get("baseline") or [])
    out = {}
    for rel in tables:
        path = Path(root) / rel
        out[rel] = problems(_yaml(path)) if path.is_file() else ["the table is missing"]
    for rel in baseline:
        path = Path(root) / rel
        if not path.is_file():
            out[rel] = ["in the baseline but gone: take it out"]
        elif not problems(_yaml(path)):
            out[rel] = ["in the baseline but complete: take it out (the baseline may only shrink)"]
    for path in sorted((Path(root) / "fieldkit").rglob("words.yaml")):
        rel = path.relative_to(root).as_posix()
        if rel not in tables and rel not in baseline:
            out[rel] = ["a words table that is not in uilang_tables.yaml"]
    return {k: v for k, v in out.items() if v}


def _screen_problem(root, tables, row):
    """What is wrong with one screen's row, or "" when its table exists, is listed and is read by its code."""
    table, code = Path(root) / row["table"], Path(root) / row["code"]
    if not (table.is_file() or table.is_dir()):
        return f"no table {row['table']}"
    if table.is_file() and row["table"] not in tables:
        return f"{row['table']} is not in `tables`"
    if not code.is_file() or Path(row["table"]).name not in code.read_text(encoding="utf-8"):
        return f"{row['code']} never reads {Path(row['table']).name}"
    return ""


def screens(root=ROOT, listing=None):
    """{screen: problem} for every screen a person reads (the `screens` list) that has no words table its code reads."""
    listing = listing if listing is not None else _yaml(LIST)
    tables = set(listing.get("tables") or [])
    rows = listing.get("screens") or {}
    if not rows:
        return {"(list)": "the `screens` list is missing or empty: nothing is checked"}
    found = {n: _screen_problem(root, tables, r) for n, r in sorted(rows.items())}
    return {n: p for n, p in found.items() if p}
