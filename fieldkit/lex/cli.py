"""fieldkit lex: UK legislation searched offline, with the legislation.gov.uk address to cite.

    fieldkit lex get [--from-source]            fetch the pack (default), or build the index here from legislation.gov.uk
    fieldkit lex get --act TYPE/YEAR/NUMBER     add ANY Act or statutory instrument of legislation.gov.uk to the index here
    fieldkit lex find WORDS [-n 8] [--act ID] [--json]   word search: the passage and the address of the section
    fieldkit lex silence --asked F --reply F    what a reply left unanswered and which evasion tactics it uses (no model)
    fieldkit lex thread --me F --them F ...     a whole exchange: every point open, answered or ignored twice (no model)
    fieldkit lex status | sources               what is installed; what is in the pack and what is left out, and why
    fieldkit lex build --out DIR                make the release pack (what the emerge recipe `lex` runs)

The same machinery as `fieldkit win-kb` (fieldkit/winkb: SQLite FTS5 index, sha256-checked pack, release lookup);
only the source differs: the official XML of each Act, under the Open Government Licence v3.0 (checked at build time,
fail closed). Standard library only. Exit codes: 0 fine, 1 error, 2 bad usage, 3 nothing found / pack not available.
Who learns what: `get` talks to GitHub (the pack, like installing Fieldkit); `--from-source` and `--act` talk to legislation.gov.uk
(one request a second); `find` never leaves the computer. Not legal advice: the text is data to read and cite, and the
current wording is always the one at the address.
"""
import argparse
import json
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path


from ..winkb import cli as wk
from ..winkb import index
from fieldkit.core.settings import load_yaml

HERE = Path(__file__).parent
DB_NAME = "lex.sqlite"
LEG = "{http://www.legislation.gov.uk/namespaces/legislation}"
DC = "{http://purl.org/dc/elements/1.1/}"
MIN_BODY = 40
ACT_ID = re.compile(r"^[a-z]{2,6}/\d{4}/\d{1,5}$")      # the address of one document: type/year/number


def sources():
    return load_yaml((HERE / "sources.yaml").read_text(encoding="utf-8"))


def data_dir():
    import os
    return Path(os.environ.get("FIELDKIT_LEX_DIR") or Path.home() / ".fieldkit" / "lex")


say = wk.say


def norm(s):
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def _pieces(el):
    """Text of an element in reading order; a provision number (1) or (a) gets a space after it, so `1` `1In` is not `11In`."""
    yield el.text or ""
    for c in el:
        yield from _pieces(c)
        if c.tag in (f"{LEG}Pnumber", f"{LEG}Number"):
            yield " "
        yield c.tail or ""


def squash(el):
    return " ".join("".join(_pieces(el)).split())


def https(u):
    return re.sub(r"^http://", "https://", u or "")


def parse_act(xml_text, act_id):
    """CLML of one Act -> (publisher's title, [{path, url, title, body}]), one row per section / schedule paragraph.
    The address is the publisher's own `DocumentURI` of the provision, so a passage always cites a real page."""
    root = ET.fromstring(xml_text)
    title = (root.findtext(f".//{DC}title") or "").strip()
    out, seen = [], set()
    parent = {c: p for p in root.iter() for c in p}
    for el in root.iter(f"{LEG}P1"):
        uri = https(el.get("DocumentURI"))
        if not uri or uri in seen:
            continue
        seen.add(uri)
        body = squash(el)
        if len(body) < MIN_BODY:
            continue
        group = parent.get(el)
        heading = ""
        if group is not None and group.tag == f"{LEG}P1group":
            heading = squash(group.find(f"{LEG}Title")) if group.find(f"{LEG}Title") is not None else ""
        num = el.findtext(f"{LEG}Pnumber") or ""
        tail = uri.split(f"/{act_id}/", 1)[-1] if f"/{act_id}/" in uri else uri
        label = tail.replace("/", " ")
        out.append({"path": tail, "url": uri, "title": f"{label}: {heading}".strip(": ") if heading else label,
                    "body": body, "number": num})
    return title, out


def licence_ok(page, marker):
    """Fail closed: the publisher's page must still say the content is offered under the Open Government Licence v3.0."""
    return marker.lower() in " ".join((page or "").split()).lower()


def fetch_text(url, ua, tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": ua})
            with urllib.request.urlopen(req, timeout=180) as r:
                return r.read().decode("utf-8", errors="replace")
        except OSError as e:
            last = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"{url}: {last}")


def attribution(src, built, acts):
    a = src["attribution"]
    rows = [f"{x['id']}: {src['fetch']['base']}/{x['id']}  ({x['title']})" for x in acts]
    return (f"UK legislation, search index of {built}.\n\nLicence: {a['licence']} ({a['licence_url']})\nCopyright: {a['holder']}\n\n"
            f"{' '.join(a['note'].split())}\n\nActs in the pack:\n  " + "\n  ".join(rows) + "\n")


def build_db(db, src, get=None, log=say):
    """Fetch (or `get(url)`), check, parse and index every Act of sources.yaml. -> (done list, db built).
    Fails closed: a licence that no longer says OGL, a title that is not the expected one, an Act with no sections."""
    f, a = src["fetch"], src["attribution"]
    pause = 0 if get else f.get("pause_seconds", 0)          # a test's own `get` needs no politeness pause
    get = get or (lambda u: fetch_text(u, f["user_agent"]))
    if not licence_ok(get(a["licence_page"]), a["licence_marker"]):
        raise RuntimeError(f"{a['licence_page']} no longer states the {a['licence_marker']}: nothing is packed (fail closed)")
    con = index.create(db)
    done = []
    for act in src["acts"]:
        xml_text = get(f"{f['base']}/{act['id']}/data.xml")
        title, rows = parse_act(xml_text, act["id"])
        if norm(act["title"]) not in norm(title):
            raise RuntimeError(f"{act['id']}: the publisher calls it {title!r}, sources.yaml says {act['title']!r}")
        if not rows:
            raise RuntimeError(f"{act['id']}: no sections found")
        for r in rows:
            con.execute("INSERT INTO docs(repo,path,url,source,title,body) VALUES(?,?,?,?,?,?)",
                        (act["id"], r["path"], r["url"], f"{f['base']}/{act['id']}/data.xml",
                         f"{act['title']}, {r['title']}", r["body"]))
        done.append({"id": act["id"], "title": act["title"], "articles": len(rows), "licence": a["licence"]})
        log(f"{act['id']}: {act['title']}: {len(rows)} provisions")
        if pause:
            time.sleep(pause)
    built = index.stamp()
    index.finish(con, {"built": built, "repos": done, "left_out": src["excluded"], "attribution": attribution(src, built, src["acts"])})
    return done


def _note_act(con, row):
    """The index's own list of what it holds (what `status` prints): this document once, the build date kept."""
    have = con.execute("SELECT value FROM meta WHERE key='repos'").fetchone()
    repos = [x for x in json.loads(have[0] if have else "[]") if x["id"] != row["id"]] + [row]
    con.execute("INSERT OR REPLACE INTO meta VALUES('repos',?)", (json.dumps(repos),))
    con.execute("INSERT OR IGNORE INTO meta VALUES('built',?)", (index.stamp(),))


def add_act(db, src, act_id, get=None):
    """Add (or refresh) ONE Act or statutory instrument in the index on this computer, by its legislation.gov.uk address.
    The pack carries the Acts of sources.yaml; this reaches every other one the publisher offers. The same checks, fail
    closed: an address of a listed type, the licence still OGL, a document with provisions. The title is the publisher's
    own. -> {id, title, articles, licence}."""
    f, a = src["fetch"], src["attribution"]
    if not ACT_ID.match(act_id) or act_id.split("/")[0] not in f["types"]:
        raise RuntimeError(f"{act_id!r} is not an address like ukpga/2019/4 (types taken: {', '.join(f['types'])})")
    get = get or (lambda u: fetch_text(u, f["user_agent"]))
    if not licence_ok(get(a["licence_page"]), a["licence_marker"]):
        raise RuntimeError(f"{a['licence_page']} no longer states the {a['licence_marker']}: nothing is added (fail closed)")
    source = f"{f['base']}/{act_id}/data.xml"
    title, rows = parse_act(get(source), act_id)
    if not title or not rows:
        raise RuntimeError(f"{act_id}: no provisions found at {f['base']}/{act_id}")
    con = sqlite3.connect(db) if Path(db).exists() else index.create(db)
    with con:                                        # one transaction: the index is the old one or the new one
        con.execute("DELETE FROM docs WHERE repo=?", (act_id,))
        con.executemany("INSERT INTO docs(repo,path,url,source,title,body) VALUES(?,?,?,?,?,?)",
                        [(act_id, r["path"], r["url"], source, f"{title}, {r['title']}", r["body"]) for r in rows])
        con.execute("INSERT INTO fts(fts) VALUES('rebuild')")
        row = {"id": act_id, "title": title, "articles": len(rows), "licence": a["licence"]}
        _note_act(con, row)
    con.close()
    return row


def cmd_add(a):
    dest = data_dir()
    dest.mkdir(parents=True, exist_ok=True)
    row = add_act(dest / DB_NAME, sources(), a.act)
    say(f"added {row['title']} ({row['id']}): {row['articles']} provisions, from legislation.gov.uk\n"
        f"NEXT: fieldkit lex find WORDS --act {row['id']}")
    return 0


def make_pack(src, out, get=None, log=say):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    db = out / DB_NAME
    done = build_db(db, src, get, log)
    built = index.stamp()
    (out / "ATTRIBUTION.txt").write_text(attribution(src, built, src["acts"]), encoding="utf-8")
    xz = out / src["pack"]["asset"]
    digest = wk.pack_xz(db, xz)
    manifest = {"asset": xz.name, "sha256": digest, "bytes": xz.stat().st_size, "unpacked_bytes": db.stat().st_size,
                "built": built, "repos": done, "left_out": src["excluded"], "articles": sum(r["articles"] for r in done),
                "licence": src["attribution"]["licence"], "redistributable": True}
    (out / src["pack"]["manifest"]).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    log(f"pack {xz.name}: {manifest['bytes'] / 1e6:.1f} MB (unpacked {manifest['unpacked_bytes'] / 1e6:.1f} MB), "
        f"{manifest['articles']} provisions, sha256 {digest}")
    return manifest


def cmd_get(a):
    src, dest = sources(), data_dir()
    if a.from_source:
        with tempfile.TemporaryDirectory(prefix="lex-") as work:
            tmp = Path(work) / DB_NAME
            done = build_db(tmp, src)
            dest.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(tmp, dest / (DB_NAME + ".part"))
            (dest / (DB_NAME + ".part")).replace(dest / DB_NAME)
        say(f"indexed {sum(r['articles'] for r in done)} provisions from legislation.gov.uk\nNEXT: fieldkit lex find WORDS")
        return 0
    try:
        tag, urls = wk.release_assets(src)
    except OSError as e:
        say(f"could not reach GitHub: {e}\nNEXT: fieldkit lex get --from-source (needs legislation.gov.uk).")
        return 3
    if not tag:
        say("no lex pack is published yet.\nNEXT: fieldkit lex get --from-source builds the same index here.")
        return 3
    import hashlib
    with tempfile.TemporaryDirectory(prefix="lex-") as work:
        man_path, xz = Path(work) / "m.json", Path(work) / "pack.xz"
        wk.fetch(urls[src["pack"]["manifest"]], man_path)
        man = json.loads(man_path.read_text(encoding="utf-8"))
        pin = src["pack"].get("sha256")
        if pin and pin != man["sha256"]:
            say(f"REFUSED: the pack of {tag} has sha256 {man['sha256']}, sources.yaml pins {pin}.")
            return 1
        say(f"downloading {tag}: {man['bytes'] / 1e6:.0f} MB ...")
        wk.fetch(urls[src["pack"]["asset"]], xz)
        h = hashlib.sha256()
        with open(xz, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        if h.hexdigest() != man["sha256"]:
            say(f"REFUSED: sha256 of the download is {h.hexdigest()}, the manifest says {man['sha256']}. Nothing installed.")
            return 1
        wk.install_xz(xz, dest, DB_NAME)
    say(f"installed {man['articles']} provisions (sha256 verified) in {dest}\nNEXT: fieldkit lex find WORDS")
    return 0


def cmd_find(a):
    db = data_dir() / DB_NAME
    if not db.exists():
        say("no index on this computer yet.\nNEXT: fieldkit lex get   (or get --from-source)")
        return 3
    text = " ".join(a.words)
    hits = index.find(db, text, a.n, a.act)
    m = index.meta(db)
    if a.json:
        print(json.dumps({"query": text, "mode": "words", "licence": "Open Government Licence v3.0 (Crown copyright; see ATTRIBUTION)",
                          "not_legal_advice": True, "built": m.get("built"), "results": hits}, ensure_ascii=False))
        return 0 if hits else 3
    if not hits:
        say(f"nothing found for {text!r}.\nNEXT: try fewer or other words; `fieldkit lex status` shows what is indexed.")
        return 3
    for i, h in enumerate(hits, 1):
        say(f"{i}. {h['title']}  [{h['repo']}]\n   {h['url']}\n   {' '.join(h['passage'].split())}")
    say(f"NEXT: open the address to read the current text and cite it. Source: legislation.gov.uk, OGL v3.0 ({m.get('built', '?')} pack). Not legal advice.")
    return 0


def cmd_status(a):
    db = data_dir() / DB_NAME
    if not db.exists():
        say(f"not installed (looked in {data_dir()}).\nNEXT: fieldkit lex get")
        return 3
    m = index.meta(db)
    say(f"installed: {m['articles']} provisions, built {m.get('built')}, {db.stat().st_size / 1e6:.0f} MB in {data_dir()}")
    for r in json.loads(m.get("repos", "[]")):
        say(f"  {r['id']}: {r['title']}: {r['articles']} provisions")
    return 0


def cmd_sources(a):
    s = sources()
    for r in s["acts"]:
        say(f"in the pack:  {r['id']:16} {r['title']}")
    for x in s["excluded"]:
        say(f"left out:     {x['id']:16} {x['why']}")
    say(f"licence:      {s['attribution']['licence']} ({s['attribution']['licence_url']}), checked at build against {s['attribution']['licence_page']}")
    return 0


def cmd_build(a):
    make_pack(sources(), a.out)
    say(f"NEXT: publish {a.out} with `fieldkit ship gh-release`; the sha256 goes into sources.yaml pack.sha256.")
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["silence"]:                      # what a reply did not answer: fieldkit/lex/silence.py
        from . import silence
        return silence.main(argv[1:])
    if argv[:1] == ["thread"]:                       # a whole exchange as one running state: fieldkit/lex/thread.py
        from . import thread
        return thread.main(argv[1:])
    ap = argparse.ArgumentParser(prog="fieldkit lex", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("get", help="fetch the pack, or build the index here")
    g.add_argument("--from-source", action="store_true", help="fetch the Acts from legislation.gov.uk and index them here")
    g.add_argument("--act", metavar="TYPE/YEAR/NUMBER", help="add one Act or statutory instrument by its legislation.gov.uk address, for example ukpga/2019/4")
    g.set_defaults(fn=lambda a: cmd_add(a) if a.act else cmd_get(a))
    f = sub.add_parser("find", help="word search")
    f.add_argument("words", nargs="+")
    f.add_argument("-n", type=int, default=8)
    f.add_argument("--act", help="only one Act, as in sources.yaml (for example ukpga/1998/42)")
    f.add_argument("--json", action="store_true")
    f.set_defaults(fn=cmd_find)
    sub.add_parser("status", help="what is installed").set_defaults(fn=cmd_status)
    sub.add_parser("sources", help="what is in the pack, what is left out and why").set_defaults(fn=cmd_sources)
    sl = sub.add_parser("silence", help="what a reply left unanswered and the evasion tactics it uses (no model)")
    sl.add_argument("--asked", required=True)
    sl.add_argument("--reply", required=True, action="append")
    sl.add_argument("--json", action="store_true")
    sl.set_defaults(fn=lambda a: 0)   # the work is silence.main, called before parsing (top of main)
    th = sub.add_parser("thread", help="a whole exchange: every point open, answered or ignored twice (no model)")
    th.add_argument("--me", action="append")
    th.add_argument("--them", action="append")
    th.add_argument("--judged")
    th.add_argument("--json", action="store_true")
    th.set_defaults(fn=lambda a: 0)   # the work is thread.main, called before parsing (top of main)
    b = sub.add_parser("build", help="make the release pack")
    b.add_argument("--out", required=True)
    b.set_defaults(fn=cmd_build)
    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except (RuntimeError, OSError, ET.ParseError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
