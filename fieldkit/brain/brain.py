"""brain: one entry point to the owner's SECOND.BRAIN concepts (brain.db, SQLite FTS5), on Windows and Linux.

  brain search WORDS [-n N]         keyword lookup (every word, else any word) in brain.db; no model, no extra program
  brain recall WORDS [-n N]         meaning lookup in the Chroma "core_memory" collection (needs chromadb, see below)
  brain write lesson --title T --problem P --solution S [--category C]
                                    a new concept: the XML file, then brain.db (and Chroma when it is there)
  brain rebuild [--dry-run]         build brain.db again from the XML concepts (the XML is the source of truth)

Paths come from FIELDKIT_BRAIN_DIR or fieldkit.local.json {"brain": {"root": FOLDER}}, never a fixed home path.
Chroma and sentence-transformers are NOT installed by this tool, ever: without them `recall` says so and `search` still
works. Installing them downloads an embedding model from the internet once; that is your decision, not the tool's.
"""
import argparse
import json
import os
import re
import sqlite3
import sys
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

from . import paths

CORE_MDS = ("0.noise.Snippet_Library.md", "ERROR_DATABASE.md")
SCHEMA = """
create table concepts (id integer primary key autoincrement, name text unique, human_rationale text,
                       execution_logic text, source_file text, last_updated datetime);
create virtual table concepts_fts using fts5(name, human_rationale, execution_logic, content='concepts', content_rowid='id');
create trigger concepts_ai after insert on concepts begin
  insert into concepts_fts(rowid, name, human_rationale, execution_logic)
  values (new.id, new.name, new.human_rationale, new.execution_logic); end;
create trigger concepts_ad after delete on concepts begin
  insert into concepts_fts(concepts_fts, rowid, name, human_rationale, execution_logic)
  values ('delete', old.id, old.name, old.human_rationale, old.execution_logic); end;
create trigger concepts_au after update on concepts begin
  insert into concepts_fts(concepts_fts, rowid, name, human_rationale, execution_logic)
  values ('delete', old.id, old.name, old.human_rationale, old.execution_logic);
  insert into concepts_fts(rowid, name, human_rationale, execution_logic)
  values (new.id, new.name, new.human_rationale, new.execution_logic); end;
"""
NO_CHROMA = ("recall needs chromadb and sentence-transformers, which Fieldkit never installs by itself (the first use "
             "downloads an embedding model from the internet). Until you install them yourself, use: fieldkit brain search WORDS")


def _stamp():
    return datetime.now().isoformat(timespec="seconds")


def parse_concept(text):
    """-> (human_rationale, execution_logic). A file that is not the usual shape is kept whole (nothing is dropped)."""
    try:
        root = ET.fromstring(text)
        hr = (root.findtext("human_rationale") or "").strip()
        el = (root.findtext("execution_logic") or "").strip()
        if hr or el:
            return hr, el
    except ET.ParseError:
        pass
    return text.strip(), ""


def concept_files(store):
    d = Path(store) / "Brain"
    return sorted(d.glob("*.xml")) if d.is_dir() else []


def core_dir(root):
    for cand in (Path(root) / "Core", Path(root) / "Temporary.used.scripts.and.code"):
        if all((cand / m).is_file() for m in CORE_MDS):
            return cand
    return None


def rebuild(store=None, root=None, dry_run=False):
    """XML concepts (and the two Core markdown files when found) -> a new brain.db. The new file is checked (row count
    equals what was read) before it replaces the old one; the old one is kept as brain.db.bak-STAMP."""
    store = Path(store or paths.store())
    root = Path(root or paths.root())
    files = concept_files(store)
    if not files:
        return {"ok": False, "error": f"no Brain folder with .xml concepts at {store} (refusing to make an empty database)"}
    rows = {}
    for f in files:
        hr, el = parse_concept(f.read_text(encoding="utf-8", errors="ignore"))
        rows[f.stem] = (hr, el, f.name)
    cd = core_dir(root)
    for m in (CORE_MDS if cd else ()):
        rows[m[:-3].replace("0.noise.", "")] = ((cd / m).read_text(encoding="utf-8", errors="ignore").strip(), "", m)
    res = {"ok": True, "concepts": len(rows), "xml": len(files), "core_markdown": len(rows) - len(files) if cd else 0,
           "core_dir": str(cd) if cd else None, "dry_run": dry_run}
    if not cd:
        res["warning"] = "the two Core markdown files (ERROR_DATABASE, Snippet_Library) were not found: not in this database"
    if dry_run:
        return res
    db, new = store / "brain.db", store / "brain.db.new"
    new.unlink(missing_ok=True)
    c = sqlite3.connect(new)
    c.executescript(SCHEMA)
    now = _stamp()
    c.executemany("insert into concepts (name, human_rationale, execution_logic, source_file, last_updated) values (?,?,?,?,?)",
                  [(n, hr, el, sf, now) for n, (hr, el, sf) in rows.items()])
    c.commit()
    n = c.execute("select count(*) from concepts").fetchone()[0]
    fts = c.execute("select count(*) from concepts_fts").fetchone()[0]
    c.close()
    if n != len(rows) or fts != n:
        new.unlink(missing_ok=True)
        return {"ok": False, "error": f"the new database holds {n} rows ({fts} searchable), {len(rows)} were read: "
                                      "the old brain.db is untouched"}
    if db.exists():
        bak = store / f"brain.db.bak-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
        os.replace(db, bak)
        res["backup"] = str(bak)
    os.replace(new, db)
    return res


def _fts_query(words, mode):
    toks = [re.sub(r"[^\w]", "", w, flags=re.UNICODE) for w in words]
    toks = [t for t in toks if t]
    return (" OR " if mode == "any" else " ").join(f'"{t}"' for t in toks)


def search(words, n=5, store=None):
    db = Path(store or paths.store()) / "brain.db"
    if not db.is_file():
        raise FileNotFoundError(str(db))
    c = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        for mode in ("all", "any"):
            q = _fts_query(words, mode)
            if not q:
                return []
            rows = c.execute("select c.name, c.source_file, snippet(concepts_fts, 1, '[', ']', ' ... ', 24), "
                             "snippet(concepts_fts, 2, '[', ']', ' ... ', 24) "
                             "from concepts_fts join concepts c on c.id = concepts_fts.rowid "
                             "where concepts_fts match ? order by rank limit ?", (q, n)).fetchall()
            if rows:
                return [{"name": r[0], "file": r[1], "why": r[2], "how": r[3], "match": mode} for r in rows]
    finally:
        c.close()
    return []


def _chroma(store):
    try:
        import chromadb  # optional, never installed here  # telemetry-ok: a name in a block list, a host the leak gate blocks, or a test fixture; no telemetry is sent
    except ImportError:
        return None
    return chromadb.PersistentClient(path=str(Path(store) / "chroma_db"))


def recall(words, n=3, store=None):
    store = Path(store or paths.store())
    client = _chroma(store)
    if client is None:
        return None
    col = client.get_collection("core_memory")
    r = col.query(query_texts=[" ".join(words)], n_results=n)
    return [{"name": i, "distance": d, "meta": m} for i, d, m in zip(r["ids"][0], r["distances"][0], r["metadatas"][0])]


def slug(title):
    s = re.sub(r"[^A-Za-z0-9]+", "_", title).strip("_")
    return s[:120] or "lesson"


def write_lesson(title, problem, solution, category="lessons", store=None):
    """The dual track: the XML concept is the truth, then brain.db. Chroma is updated only when chromadb is importable;
    the answer says which of the three happened."""
    store = Path(store or paths.store())
    bdir = store / "Brain"
    bdir.mkdir(parents=True, exist_ok=True)
    name = slug(title)
    f = bdir / f"{name}.xml"
    if f.exists():
        return {"ok": False, "error": f"{f.name} already exists: a lesson is never overwritten; use another title"}
    el = ET.Element("concept")
    for tag, val in (("title", title), ("category", category), ("human_rationale", f"PROBLEM: {problem}"),
                     ("execution_logic", f"SOLUTION: {solution}")):
        ET.SubElement(el, tag).text = val
    ET.ElementTree(el).write(f, encoding="utf-8", xml_declaration=False)
    res = {"ok": True, "xml": str(f), "sqlite": "not updated", "chroma": "not updated (chromadb is not installed)"}
    db = store / "brain.db"
    if db.is_file():
        c = sqlite3.connect(db)
        c.execute("insert into concepts (name, human_rationale, execution_logic, source_file, last_updated) "
                  "values (?,?,?,?,?)", (name, f"PROBLEM: {problem}", f"SOLUTION: {solution}", f.name, _stamp()))
        c.commit()
        c.close()
        res["sqlite"] = "updated"
    else:
        res["sqlite"] = "brain.db not found: run `brain rebuild`"
    client = _chroma(store)
    if client is not None:
        try:
            client.get_collection("core_memory").upsert(ids=[name], documents=[f"{title}\n{problem}\n{solution}"],
                                                        metadatas=[{"category": category, "source": f.name}])
            res["chroma"] = "updated"
        except Exception as e:  # a vector store problem never loses the lesson
            res["chroma"] = f"not updated ({type(e).__name__}); the XML and brain.db have it"
    return res


def _need_store(e):
    print(f"brain: not found: {e}. Set FIELDKIT_BRAIN_DIR, or {{\"brain\": {{\"root\": \"FOLDER\"}}}} in fieldkit.local.json "
          "(the folder that holds Chroma.DB.and.Brain.xml). A missing store is never created here.", file=sys.stderr)
    print("NEXT: fieldkit brain rebuild --dry-run  (after the path is set)")
    return 3


def main(argv=None):
    ap = argparse.ArgumentParser(prog="brain", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("search", "recall"):
        p = sub.add_parser(name, help="find concepts by keywords" if name == "search"
                           else "find concepts by meaning (needs chromadb)")
        p.add_argument("words", nargs="+")
        p.add_argument("-n", type=int, default=5 if name == "search" else 3)
        p.add_argument("--json", action="store_true")
    w = sub.add_parser("write", help="save something new in the brain")
    ws = w.add_subparsers(dest="what", required=True)
    wl = ws.add_parser("lesson", help="save a lesson: title, problem, solution")
    wl.add_argument("--title", required=True)
    wl.add_argument("--problem", required=True)
    wl.add_argument("--solution", required=True)
    wl.add_argument("--category", default="lessons")
    r = sub.add_parser("rebuild", help="build brain.db again from the XML concepts")
    r.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "search":
        try:
            hits = search(a.words, a.n)
        except FileNotFoundError as e:
            return _need_store(e)
        except sqlite3.Error as e:
            print(f"brain: {e}", file=sys.stderr)
            return 1
        if a.json:
            print(json.dumps(hits, indent=1))
        else:
            for h in hits:
                print(f"[{h['name']}]  ({h['file']}, {h['match']} words)\n    {h['why']}\n    {h['how']}")
            if not hits:
                print("nothing found")
        print("NEXT: " + ("brain search with a more exact word from a hit" if hits else "brain search with fewer or other words"))
        return 0 if hits else 3
    if a.cmd == "recall":
        try:
            hits = recall(a.words, a.n)
        except Exception as e:
            print(f"brain: recall failed: {type(e).__name__}: {e}", file=sys.stderr)
            return 1
        if hits is None:
            print("brain: " + NO_CHROMA, file=sys.stderr)
            print("NEXT: fieldkit brain search " + " ".join(a.words))
            return 3
        print(json.dumps(hits, indent=1) if a.json else "\n".join(f"{h['name']}  (distance {h['distance']:.3f})" for h in hits))
        return 0 if hits else 3
    if a.cmd == "write":
        res = write_lesson(a.title, a.problem, a.solution, a.category)
        print(json.dumps(res, indent=1))
        print("NEXT: " + (f"fieldkit brain search {a.title.split()[0]}" if res["ok"] else "choose another title"))
        return 0 if res["ok"] else 1
    res = rebuild(dry_run=a.dry_run)
    print(json.dumps(res, indent=1))
    print("NEXT: " + ("fieldkit brain search WORDS" if res["ok"] else "put the XML concepts in the Brain folder, then rebuild"))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
