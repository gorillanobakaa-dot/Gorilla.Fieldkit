"""UK open data on this computer: one SQLite file (ONS postcode directory, TfL stations, buses and PTAL, Ofcom fixed
broadband, region and health authority codes). Read-only: `tables`, `find` (postcode, place or code), `get`. Every answer
names its source table and publisher. The file stays on your disk (2.8 GB); nothing is sent anywhere.

  uk-data tables [WORDS] [--count]        the tables (and, for one table, its columns)
  uk-data find WORDS                      a postcode, a place name or a code
  uk-data get TABLE [--where COL=VAL] [-n N]
"""
import argparse
import json
import re
import sqlite3
import sys

from . import paths

# table-name pattern -> publisher, licence. First match wins. The licence is the publisher's own; check the page before
# redistributing any of the data (the file is not packed into Fieldkit).
SOURCES = [
    (r"^ONSPD_", "Office for National Statistics (ONS Postcode Directory, Feb 2026)",
     "Open Government Licence v3.0; contains OS and Royal Mail data under their conditions"),
    (r"^202507_", "Ofcom (Connected Nations fixed broadband, 2025-07)", "Open Government Licence v3.0"),
    (r"PTAL|Grid_100m", "Transport for London (PTAL 2023)", "TfL open data terms, based on OGL v3.0"),
    (r"Station|bus_|LUTrain|Link", "Transport for London (open data)", "TfL open data terms, based on OGL v3.0"),
    (r"names_and_codes|_UK_as_at", "Office for National Statistics (names and codes)", "Open Government Licence v3.0"),
]
UNKNOWN = ("unknown (not in the source list of uk-data)", "check with the publisher before sharing")
# tables searched by `find` only when named: too big for a scan
BIG = re.compile(r"^(ONSPD_|202507_fixed_pc|PTAL_2023_Grid|StationPassenger)")
NAMEY = re.compile(r"(^|_)(nm|name|names|stop_name|full_name|nmw)$|nm$|name$", re.I)
CODEY = re.compile(r"cd$|code$|atco$", re.I)
POSTCODE = re.compile(r"^[A-Z]{1,2}[0-9][A-Z0-9]? ?[0-9][A-Z]{2}$")


def source_of(table):
    for pat, who, lic in SOURCES:
        if re.search(pat, table):
            return {"publisher": who, "licence": lic}
    return {"publisher": UNKNOWN[0], "licence": UNKNOWN[1]}


def connect(path=None):
    p = path or paths.uk_db()
    if not p.is_file():
        raise FileNotFoundError(str(p))
    return sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)


def table_names(c):
    return [r[0] for r in c.execute("select name from sqlite_master where type in ('table','view') "
                                    "and name not like 'sqlite_%' order by name")]


def columns(c, table):
    return [r[1] for r in c.execute(f'pragma table_info("{table}")')]


def tables(c, words=(), count=False):
    out = []
    for n in table_names(c):
        if words and not all(w.lower() in n.lower() for w in words):
            continue
        row = {"table": n, **source_of(n)}
        if count:
            row["rows"] = c.execute(f'select count(*) from "{n}"').fetchone()[0]
        out.append(row)
    return out


def _rows(c, sql, args=()):
    cur = c.execute(sql, args)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def norm_postcode(text):
    t = re.sub(r"\s+", "", text.upper())
    cand = f"{t[:-3]} {t[-3:]}"
    return cand if 5 <= len(t) <= 7 and POSTCODE.match(cand) else None


def find(c, words, n=8):
    """-> list of {table, publisher, licence, row}. A postcode goes to the ONSPD table by its index; anything else is
    looked for in the name columns (contains, every word) and code columns (exact) of the small tables."""
    text = " ".join(words).strip()
    hits = []
    pc = norm_postcode(text)
    if pc:
        names = set(table_names(c))
        t = "ONSPD_FEB_2026_UK"
        if t in names:
            for r in _rows(c, f'select * from "{t}" where pcds = ? limit ?', (pc, n)):
                hits.append({"table": t, **source_of(t), "row": {k: v for k, v in r.items() if v is not None}})
        return hits
    for t in table_names(c):
        if BIG.search(t):
            continue
        cols = columns(c, t)
        namecols = [x for x in cols if NAMEY.search(x)]
        codecols = [x for x in cols if CODEY.search(x)]
        conds, args = [], []
        for x in namecols:
            conds.append("(" + " and ".join(f'"{x}" like ?' for _ in words) + ")")
            args += [f"%{w}%" for w in words]
        for x in codecols:
            conds.append(f'"{x}" = ? collate nocase')
            args.append(text)
        if not conds:
            continue
        for r in _rows(c, f'select * from "{t}" where ' + " or ".join(conds) + " limit ?", (*args, n)):
            hits.append({"table": t, **source_of(t), "row": {k: v for k, v in r.items() if v is not None}})
        if len(hits) >= n:
            break
    return hits[:n]


def get(c, table, where=(), n=20):
    if table not in set(table_names(c)):
        raise KeyError(f"no table {table}")
    cols = set(columns(c, table))
    conds, args = [], []
    for w in where:
        col, sep, val = w.partition("=")
        if not sep or col not in cols:
            raise KeyError(f"{col or w}: not a column of {table} (columns: {', '.join(sorted(cols))})")
        conds.append(f'"{col}" = ?')
        args.append(val)
    sql = f'select * from "{table}"' + (" where " + " and ".join(conds) if conds else "") + " limit ?"
    return [{"table": table, **source_of(table), "row": r} for r in _rows(c, sql, (*args, n))]


def _show(hits):
    for h in hits:
        print(f"[{h['table']}]  source: {h['publisher']}; licence: {h['licence']}")
        for k, v in (h.get("row") or {}).items():
            print(f"    {k}: {v}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="uk-data", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("tables", help="list the tables, or one table's columns")
    t.add_argument("words", nargs="*")
    t.add_argument("--count", action="store_true", help="count the rows (slow on a big file)")
    f = sub.add_parser("find", help="search the tables for words")
    f.add_argument("words", nargs="+")
    f.add_argument("-n", type=int, default=8)
    g = sub.add_parser("get", help="show rows of one table")
    g.add_argument("table")
    g.add_argument("--where", action="append", default=[], metavar="COL=VAL")
    g.add_argument("-n", type=int, default=20)
    for p in (t, f, g):
        p.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        c = connect()
    except FileNotFoundError as e:
        print(f"uk-data: the database is not at {e}. Set FIELDKIT_UK_DB, or {{\"brain\": {{\"uk_db\": \"FILE\"}}}} in "
              "fieldkit.local.json (the file is not part of Fieldkit; it stays on your disk).", file=sys.stderr)
        print("NEXT: fieldkit uk-data tables  (after the path is set)")
        return 3
    try:
        if a.cmd == "tables" and len(a.words) == 1 and a.words[0] in set(table_names(c)):
            res = {"table": a.words[0], **source_of(a.words[0]), "columns": columns(c, a.words[0])}
            print(json.dumps(res, indent=1) if a.json else
                  f"[{res['table']}]  source: {res['publisher']}; licence: {res['licence']}\n  columns: "
                  + ", ".join(res["columns"]))
            print(f"NEXT: fieldkit uk-data get {a.words[0]} -n 5")
            return 0
        if a.cmd == "tables":
            res = tables(c, a.words, a.count)
            if a.json:
                print(json.dumps(res, indent=1))
            else:
                for r in res:
                    print(f"{r['table']}" + (f"  {r['rows']} rows" if "rows" in r else "") + f"  <- {r['publisher']}")
            print(f"NEXT: fieldkit uk-data tables {res[0]['table']}" if res else "NEXT: fieldkit uk-data tables")
            return 0 if res else 3
        res = find(c, a.words, a.n) if a.cmd == "find" else get(c, a.table, a.where, a.n)
    except (KeyError, sqlite3.Error) as e:
        print(f"uk-data: {e}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(res, indent=1, default=str))
    else:
        _show(res)
        if not res:
            print("nothing found")
    print("NEXT: " + (f"fieldkit uk-data get {res[0]['table']} -n 5" if res else "try fewer words, or fieldkit uk-data tables WORD"))
    return 0 if res else 3


if __name__ == "__main__":
    sys.exit(main())
