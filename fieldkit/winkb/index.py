"""The index: markdown articles in, one SQLite FTS5 file out; and the search over it. Standard library only."""
import json
import os
import re
import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE docs(id INTEGER PRIMARY KEY, repo TEXT, path TEXT, url TEXT, source TEXT, title TEXT, body TEXT);
CREATE VIRTUAL TABLE fts USING fts5(title, body, content='docs', content_rowid='id', tokenize='porter unicode61');
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
"""
MAX_BYTES = 400_000          # a longer file is cut (generated reference pages); the source link still opens it
FRONT = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.S)


def front_matter(text):
    """-> (fields, body). Only `title:` and `redirect_url:` are read (no YAML parser: the files vary widely)."""
    m = FRONT.match(text)
    if not m:
        return {}, text
    fields = {}
    for line in m.group(1).splitlines():
        k, sep, v = line.partition(":")
        if sep and k.strip() in ("title", "redirect_url", "description"):
            fields[k.strip()] = v.strip().strip("'\"")
    return fields, text[m.end():]


def title_of(fields, body, path):
    if fields.get("title"):
        return fields["title"]
    m = re.search(r"^#\s+(.+)$", body, re.M)
    return m.group(1).strip() if m else Path(path).stem


def url_for(rel, url_map):
    """First prefix that matches wins; the .md goes, a trailing /index goes. None when no prefix matches."""
    for rule in url_map or []:
        if rule.get("regex"):                      # {regex: "^a/(?P<t>.+)\.md$", url: BASE}: the group t is the tail
            m = re.match(rule["regex"], rel)
            if m:
                return rule["url"] + m.group("t").lower()
            continue
        if rel.startswith(rule["prefix"]):
            tail = rel[len(rule["prefix"]):]
            tail = re.sub(r"\.md$", "", tail)
            tail = re.sub(r"(^|/)index$", "", tail).strip("/")
            return rule["url"] + (tail.lower() if rule["url"].startswith("https://learn.microsoft.com/") else tail)
    return None


def walk(root):
    """Markdown files below root, sorted (the same input gives the same index)."""
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in ("media", "includes", "node_modules"))
        for f in sorted(files):
            if f.lower().endswith(".md") and f.lower() not in ("toc.md", "readme.md", "contributing.md", "security.md"):
                yield Path(dirpath) / f


def add_repo(con, repo_id, base, roots, url_map, exclude=(), commit=None, github=None, log=None):
    """Index the articles of one repo checkout. -> the number of articles."""
    n = 0
    for root in roots or [""]:
        top = Path(base) / root
        if not top.is_dir():
            continue
        for f in walk(top):
            rel = f.relative_to(base).as_posix()
            if any(rel.startswith(x) for x in exclude):
                continue
            try:
                text = f.read_bytes()[:MAX_BYTES].decode("utf-8-sig", errors="replace")
            except OSError:
                continue
            fields, body = front_matter(text)
            if fields.get("redirect_url") or len(body.strip()) < 40:
                continue
            source = f"https://github.com/{github}/blob/{commit}/{rel}" if github and commit else None
            con.execute("INSERT INTO docs(repo,path,url,source,title,body) VALUES(?,?,?,?,?,?)",
                        (repo_id, rel, url_for(rel, url_map), source, title_of(fields, body, rel), body.strip()))
            n += 1
    if log:
        log(f"{repo_id}: {n} articles")
    return n


def create(db):
    db = Path(db)
    db.parent.mkdir(parents=True, exist_ok=True)
    if db.exists():
        db.unlink()
    con = sqlite3.connect(db)
    con.executescript(SCHEMA)
    return con


def finish(con, meta):
    con.execute("INSERT INTO fts(rowid,title,body) SELECT id,title,body FROM docs")
    con.execute("INSERT INTO fts(fts) VALUES('optimize')")
    for k, v in meta.items():
        con.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (k, v if isinstance(v, str) else json.dumps(v)))
    con.commit()
    con.execute("VACUUM")
    con.close()


def words(text):
    return re.findall(r"[\w\-\.]+", text, re.U)


def match_query(text, mode):
    """FTS5 MATCH text from plain words. Every word is quoted, so a person's `-` or `AND` is never syntax."""
    ws = [w.strip(".-") for w in words(text) if w.strip(".-")]
    if not ws:
        return None
    return (" OR " if mode == "any" else " ").join('"' + w.replace('"', "") + '"' for w in ws)


def find(db, text, limit=8, repo=None):
    """-> [{repo, title, url, source, path, passage, score}] best first: every word, else any word."""
    con = sqlite3.connect(f"file:{Path(db).as_posix()}?mode=ro", uri=True)
    try:
        for mode in ("all", "any"):
            q = match_query(text, mode)
            if q is None:
                return []
            sql = ("SELECT d.repo,d.title,d.url,d.source,d.path,snippet(fts,1,'[',']',' ... ',48),bm25(fts,6.0,1.0) "
                   "FROM fts JOIN docs d ON d.id=fts.rowid WHERE fts MATCH ?" + (" AND d.repo=?" if repo else "") +
                   " ORDER BY bm25(fts,6.0,1.0) LIMIT ?")
            args = [q] + ([repo] if repo else []) + [limit * 6]
            out, seen = [], set()
            for r in con.execute(sql, args).fetchall():
                key = (r[1], r[5][:60])                  # the same article in two sources (versions, copies): once
                if key not in seen:
                    seen.add(key)
                    out.append(dict(zip(("repo", "title", "url", "source", "path", "passage", "score"), r)))
            if out:
                return out[:limit]
        return []
    finally:
        con.close()


def meta(db):
    con = sqlite3.connect(f"file:{Path(db).as_posix()}?mode=ro", uri=True)
    try:
        out = dict(con.execute("SELECT key,value FROM meta"))
        out["articles"] = con.execute("SELECT count(*) FROM docs").fetchone()[0]
        return out
    finally:
        con.close()


def stamp():
    return time.strftime("%Y-%m-%d", time.gmtime())
