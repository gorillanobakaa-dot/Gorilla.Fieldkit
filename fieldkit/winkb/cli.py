"""fieldkit win-kb: search Microsoft's own Windows documentation offline, with the learn.microsoft.com address to cite.

    fieldkit win-kb get [--from-source | --local PATH]   fetch the pack (default), or build the index here
    fieldkit win-kb find WORDS [-n 8] [--repo ID] [--json]   word search, passages plus the article's address
    fieldkit win-kb status | sources                      what is installed; what is in the pack and what is not
    fieldkit win-kb fix list | preview|apply|undo|verify ID   documented fixes `find` names (apply: Windows only)
    fieldkit win-kb build --out DIR [--local PATH]        make the release pack (what the emerge recipe `win-kb` runs)

Standard library only. Exit codes: 0 fine, 1 error, 2 bad usage, 3 nothing found / pack not available.
Who learns what: `get` talks to GitHub (the pack, the same as installing Fieldkit); `--from-source` talks to GitHub
once per repo; `find` never leaves the computer.
"""
import argparse
import hashlib
import json
import lzma
import os
import shutil
import sys
import tempfile
import urllib.request
from pathlib import Path


from .. import proc
from . import fixes, index
from fieldkit.core.settings import load_yaml

HERE = Path(__file__).parent
DB_NAME = "win-kb.sqlite"
MEANING = ("win-kb-embeddings.int8", "win-kb-embeddings.npy")      # the optional meaning-search asset


def sources():
    return load_yaml((HERE / "sources.yaml").read_text(encoding="utf-8"))


def data_dir():
    return Path(os.environ.get("FIELDKIT_WINKB_DIR") or Path.home() / ".fieldkit" / "win-kb")


def attribution(src, built):
    a = src["attribution"]
    rows = [f"{r['id']}: https://github.com/{r['repo']} @ {r['commit']}" for r in src["repos"]]
    return (f"Microsoft Windows documentation, search index of {built}.\n\nLicence: {a['licence']} ({a['licence_url']})\n"
            f"Copyright: {a['holder']}\n\n{' '.join(a['note'].split())}\n\nRepositories and the commit of each:\n  "
            + "\n  ".join(rows) + "\n")


def say(msg):
    print(msg, flush=True)


def git(*a, cwd=None):
    r = proc.run(["git", *a], cwd=cwd, capture_output=True, text=True, timeout=3600)
    if r.returncode:
        raise RuntimeError(f"git {' '.join(a[:2])}: {(r.stderr or r.stdout).strip()[:300]}")
    return r.stdout


def checkout(repo, work):
    """The pinned commit of one repo, only its roots (sparse), into work/<id>. -> the folder."""
    dest = Path(work) / repo["id"]
    dest.mkdir(parents=True)
    git("init", "-q", cwd=dest)
    git("remote", "add", "origin", f"https://github.com/{repo['repo']}.git", cwd=dest)
    git("sparse-checkout", "set", *repo["roots"], "LICENSE.md", cwd=dest)
    git("fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", repo["commit"], cwd=dest)
    git("checkout", "-q", "FETCH_HEAD", cwd=dest)
    return dest


def licence_ok(folder):
    """Fail closed: the repo's LICENSE.md must be the CC BY 4.0 text, else the repo stays out."""
    f = Path(folder) / "LICENSE.md"
    try:
        return "Attribution 4.0" in f.read_text(encoding="utf-8-sig", errors="replace")[:600]
    except OSError:
        return False


def build_db(db, folders, src, log=say, pack=True):
    """folders: {repo id: folder}. pack=True keeps only repos whose licence is confirmed (the release pack)."""
    by_id = {r["id"]: r for r in src["repos"]}
    local = {r["id"]: r for r in src.get("local_only") or []}
    alias = {"windows-uwp": "windows-dev-docs"}
    con = index.create(db)
    done, left_out = [], []
    for rid, folder in sorted(folders.items()):
        cfg = by_id.get(alias.get(rid, rid))
        if cfg is None and pack:
            left_out.append({"id": rid, "why": "not in sources.yaml"})
            continue
        ok = licence_ok(folder) if cfg else False
        if pack and not ok:
            left_out.append({"id": rid, "why": "LICENSE.md is not CC BY 4.0 at this commit: left out (fail closed)"})
            log(f"{rid}: LEFT OUT, licence not confirmed")
            continue
        extra = local.get(rid) or {}
        n = index.add_repo(con, rid, folder, (cfg or {}).get("roots") or [""], (cfg or extra).get("url_map"),
                           (cfg or {}).get("exclude") or (), (cfg or {}).get("commit"), (cfg or {}).get("repo"), log)
        done.append({"id": rid, "articles": n, "commit": (cfg or {}).get("commit"),
                     "licence": src["attribution"]["licence"] if ok else "not confirmed (local copy, not for redistribution)"})
    built = index.stamp()
    index.finish(con, {"built": built, "repos": done, "left_out": left_out, "attribution": attribution(src, built)})
    return done, left_out


def pack_xz(db, xz):
    """Compress the index into the release asset. -> its sha256 (shared by the other packs, e.g. fieldkit lex)."""
    h = hashlib.sha256()
    with open(db, "rb") as fi, lzma.open(xz, "wb", preset=9 | lzma.PRESET_EXTREME) as fo:
        for chunk in iter(lambda: fi.read(1 << 20), b""):
            fo.write(chunk)
    with open(xz, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def make_pack(src, out, folders, log=say, confirmed=True):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    db = out / DB_NAME
    done, left_out = build_db(db, folders, src, log, pack=confirmed)
    if not done:
        raise RuntimeError("no repo with a confirmed licence: nothing to pack")
    built = index.stamp()
    (out / "ATTRIBUTION.txt").write_text(attribution(src, built), encoding="utf-8")
    xz = out / src["pack"]["asset"]
    digest = pack_xz(db, xz)
    manifest = {"asset": xz.name, "sha256": digest, "bytes": xz.stat().st_size, "unpacked_bytes": db.stat().st_size,
                "built": built, "repos": done, "left_out": left_out, "articles": sum(r["articles"] for r in done),
                "licence": src["attribution"]["licence"], "redistributable": confirmed}
    (out / src["pack"]["manifest"]).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    log(f"pack {xz.name}: {manifest['bytes'] / 1e6:.1f} MB (unpacked {manifest['unpacked_bytes'] / 1e6:.1f} MB), "
        f"{manifest['articles']} articles, sha256 {manifest['sha256']}")
    return manifest


def local_folders(path):
    root = Path(path)
    if (root / "windows" / "client-management").is_dir() or (root / "windows" / "deployment").is_dir():
        return {"windows-itpro-docs": root}          # a copy of the IT-pro repo itself, not a folder of repos
    if (root / "docs").is_dir():
        root = root / "docs"
    return {d.name: d for d in sorted(root.iterdir()) if d.is_dir() and not d.name.startswith(".")
            and any(d.rglob("*.md"))}


def fetch(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": "fieldkit-win-kb"})
    with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)


def _releases(p):
    """The one release a pinned pack names (pack.tag: read by its name, however many releases came after it), else the
    30 newest releases (G19.194)."""
    tag = p.get("tag")
    req = urllib.request.Request(f"https://api.github.com/repos/{p['repo']}/releases"
                                 + (f"/tags/{tag}" if tag else "?per_page=30"),
                                 headers={"User-Agent": "fieldkit-win-kb", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        got = json.load(r)
    return [got] if tag else got


def release_assets(src):
    """-> (tag, {asset name: url}) of the pinned release, else of the newest release with the pack's tag prefix, or
    (None, {}) when none is published."""
    p = src["pack"]
    for rel in _releases(p):
        if rel["tag_name"].startswith(p["tag_prefix"]) and not rel.get("draft"):
            urls = {a["name"]: a["browser_download_url"] for a in rel["assets"]}
            if p["asset"] in urls and p["manifest"] in urls:
                return rel["tag_name"], urls
    return None, {}


def install_xz(xz, dest, db_name=DB_NAME):
    dest.mkdir(parents=True, exist_ok=True)
    tmp = dest / (db_name + ".part")
    with lzma.open(xz, "rb") as fi, open(tmp, "wb") as fo:
        shutil.copyfileobj(fi, fo, 1 << 20)
    os.replace(tmp, dest / db_name)


def cmd_get(a):
    src, dest = sources(), data_dir()
    if a.local:
        folders = local_folders(a.local)
        if not folders:
            say(f"no folders with markdown in {a.local}\nNEXT: point --local at the folder that holds the repo folders (or its docs/).")
            return 1
        done, _ = build_db(dest / DB_NAME, folders, src, pack=False)
        say(f"indexed {sum(r['articles'] for r in done)} articles from {a.local} (not for redistribution)\nNEXT: fieldkit win-kb find WORDS")
        return 0
    if a.from_source:
        with tempfile.TemporaryDirectory(prefix="winkb-") as work:
            folders = {}
            for repo in src["repos"]:
                say(f"fetching {repo['repo']} @ {repo['commit'][:10]} ...")
                folders[repo["id"]] = checkout(repo, work)
            done, left = build_db(dest / DB_NAME, folders, src)
        say(f"indexed {sum(r['articles'] for r in done)} articles; left out: {[x['id'] for x in left] or 'none'}\nNEXT: fieldkit win-kb find WORDS")
        return 0
    try:
        tag, urls = release_assets(src)
    except OSError as e:
        say(f"could not reach GitHub: {e}\nNEXT: fieldkit win-kb get --from-source (also needs GitHub), or --local PATH.")
        return 3
    if not tag:
        say("no win-kb pack is published yet.\nNEXT: fieldkit win-kb get --from-source builds the same index here.")
        return 3
    with tempfile.TemporaryDirectory(prefix="winkb-") as work:
        man_path, xz = Path(work) / "m.json", Path(work) / "pack.xz"
        fetch(urls[src["pack"]["manifest"]], man_path)
        man = json.loads(man_path.read_text(encoding="utf-8"))
        pin = src["pack"].get("sha256")
        if pin and pin != man["sha256"]:
            say(f"REFUSED: the pack of {tag} has sha256 {man['sha256']}, sources.yaml pins {pin}.")
            return 1
        say(f"downloading {tag}: {man['bytes'] / 1e6:.0f} MB ...")
        fetch(urls[src["pack"]["asset"]], xz)
        h = hashlib.sha256()
        with open(xz, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        if h.hexdigest() != man["sha256"]:
            say(f"REFUSED: sha256 of the download is {h.hexdigest()}, the manifest says {man['sha256']}. Nothing installed.")
            return 1
        install_xz(xz, dest)
    say(f"installed {man['articles']} articles (sha256 verified) in {dest}\nNEXT: fieldkit win-kb find WORDS")
    return 0


def _no_index(as_json, text, found):
    if as_json:
        print(json.dumps({"query": text, "fixes": found, "results": [], "problem": "no index on this computer yet",
                          "next": "fieldkit win-kb get"}, ensure_ascii=False))
    else:
        say("no index on this computer yet.\nNEXT: fieldkit win-kb get   (or get --from-source, or get --local PATH)")
    return 3


def cmd_find(a):
    db = data_dir() / DB_NAME
    text = " ".join(a.words)
    found = [{"id": f["id"], "title": f["title"], "article": f["article"],
              "preview": f"fieldkit win-kb fix preview {f['id']}"} for f in fixes.search(text)]
    if not a.json:                                   # the recipes ship with Fieldkit: shown with or without an index
        for f in found:
            say(f"FIX: {f['title']}  ({f['article']})\n     {f['preview']}")
    if not db.exists():
        return _no_index(a.json, text, found)
    hits = index.find(db, text, a.n, a.repo)
    m = index.meta(db)
    emb = any((data_dir() / n).exists() for n in MEANING)
    if a.json:
        print(json.dumps({"query": text, "mode": "words", "meaning_search": emb, "licence": "CC-BY-4.0 (Microsoft; see ATTRIBUTION)",
                          "fixes": found,
                          "results": hits}, ensure_ascii=False))
        return 0 if hits else 3
    if not hits:
        say(f"nothing found for {text!r}.\nNEXT: try fewer or other words; `fieldkit win-kb status` shows what is indexed.")
        return 3
    for i, h in enumerate(hits, 1):
        say(f"{i}. {h['title']}  [{h['repo']}]\n   {h['url'] or h['source'] or h['path']}\n   {' '.join(h['passage'].split())}")
    say(f"NEXT: open the address to read the whole article; cite it. Source: Microsoft, CC BY 4.0 ({m.get('built', '?')} pack).")
    return 0


def cmd_status(a):
    db = data_dir() / DB_NAME
    if not db.exists():
        say(f"not installed (looked in {data_dir()}).\nNEXT: fieldkit win-kb get")
        return 3
    m = index.meta(db)
    repos = json.loads(m.get("repos", "[]"))
    say(f"installed: {m['articles']} articles, built {m.get('built')}, {db.stat().st_size / 1e6:.0f} MB in {data_dir()}")
    for r in repos:
        say(f"  {r['id']}: {r['articles']} articles, {r['licence']}")
    say("meaning search: " + ("embeddings asset present" if any((data_dir() / n).exists() for n in MEANING)
                              else "not installed (word search only; no embeddings asset is published yet)"))
    return 0


def cmd_sources(a):
    s = sources()
    for r in s["repos"]:
        say(f"in the pack:  {r['id']:22} {s['attribution']['licence']}  {r['repo']} @ {r['commit'][:10]}")
    for x in s["excluded"]:
        say(f"left out:     {x['id']:22} {x['why']}")
    return 0


def cmd_fix(a):
    if a.action != "list" and not a.id:
        say("which fix?\nNEXT: fieldkit win-kb fix list")
        return 2
    code, text = fixes.run(a.action, a.id, data_dir() / "fix-backups")
    say(text)
    return code


def cmd_build(a):
    src = sources()
    with tempfile.TemporaryDirectory(prefix="winkb-") as work:
        if a.local:
            folders = local_folders(a.local)
        else:
            folders = {}
            for repo in src["repos"]:
                say(f"fetching {repo['repo']} @ {repo['commit'][:10]} ...")
                folders[repo["id"]] = checkout(repo, work)
        make_pack(src, a.out, folders, confirmed=not a.local)
    say(f"NEXT: publish {a.out} with `fieldkit ship gh-release`; the sha256 goes into sources.yaml pack.sha256.")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fieldkit win-kb", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("get", help="fetch the pack, or index here")
    g.add_argument("--from-source", action="store_true", help="clone the pinned repos and build the index here")
    g.add_argument("--local", metavar="PATH", help="index a folder you already have (not for redistribution)")
    g.set_defaults(fn=cmd_get)
    f = sub.add_parser("find", help="word search")
    f.add_argument("words", nargs="+")
    f.add_argument("-n", type=int, default=8)
    f.add_argument("--repo")
    f.add_argument("--json", action="store_true")
    f.set_defaults(fn=cmd_find)
    x = sub.add_parser("fix", help="documented fixes: preview, apply, undo, verify")
    x.add_argument("action", choices=["list", "preview", "apply", "undo", "verify"])
    x.add_argument("id", nargs="?")
    x.set_defaults(fn=cmd_fix)
    sub.add_parser("status", help="what is installed").set_defaults(fn=cmd_status)
    sub.add_parser("sources", help="what is in the pack and what is not").set_defaults(fn=cmd_sources)
    b = sub.add_parser("build", help="make the release pack")
    b.add_argument("--out", required=True)
    b.add_argument("--local", metavar="PATH")
    b.set_defaults(fn=cmd_build)
    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except (RuntimeError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
