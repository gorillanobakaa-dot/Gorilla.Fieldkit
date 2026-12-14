"""Stage A: walk the disk once, in parallel, never following links, and find the stores agents leave.

A store is found by MARKERS, not by a fixed list: the SQLite header, `.jsonl`, `.jsonl.zst`, `.pb`/`.pbtxt`,
`.db-wal`, a LevelDB folder, and whatever an agent YAML file claims. A marked file no agent claims is listed as
`unclaimed`, never dropped. Secret stores are never opened, not even to read their first bytes.

Writes state/harvest/discovery.json (atomically). A second run re-reads only files whose size or time changed.
One process, a thread per folder batch; no program per file.
"""
import json
import os
import re
import stat
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from . import agents

SQLITE = b"SQLite format 3\x00"
ZSTD = b"\x28\xb5\x2f\xfd"
SQLITE_EXT = (".db", ".sqlite", ".sqlite3", ".vscdb")
HINTS = {"brain", "scratch", "sessions", "conversations", "projects", "tmp"}
# Folders that hold builds and caches, never an agent's session data.
SKIP_DIRS = {"node_modules", ".git", "__pycache__", "cache", "code cache", "gpucache", "blob_storage",
             "site-packages", ".venv", "venv", "$recycle.bin", "windowsapps", "go-build"}
# Secret stores (never opened): browser state by folder, credentials by name.
SECRET_DIRS = {"local storage", "network", "session storage", "cookies", "identities", "keychain", ".ssh", ".gnupg"}
SECRET_FILE = re.compile(r"(?i)(^|[._-])(auth|oauth|tokens?|credentials?|secrets?|cookies?|passwords?|accounts?)([._-]|$)"
                         r"|^\.env($|\.)|\.(key|pem|pfx|p12|kdbx)$|^id_(rsa|ed25519)|^login data")
MARKED = re.compile(r"(?i)\.(jsonl|jsonl\.zst|pb|pbtxt|db-wal|sqlite-wal|db|sqlite|sqlite3|vscdb)$")
CLOUD = 0x00400000 | 0x00040000          # Windows: a placeholder whose read would download it


def is_secret(name):
    return bool(SECRET_FILE.search(name))


def skip_dir(name, path):
    low = name.lower()
    return low in SKIP_DIRS or low in SECRET_DIRS or low.startswith("onedrive") or path.endswith("/state/harvest")


def _is_link(entry):
    if entry.is_symlink():
        return True
    junction = getattr(entry, "is_junction", None)
    return bool(junction and junction())


def scan_dir(path):
    """One folder: (subfolders, [(path, size, mtime_ns)], is a LevelDB store). Errors leave it empty, never stop."""
    dirs, files, names = [], [], set()
    try:
        with os.scandir(path) as it:
            for e in it:
                try:
                    if _is_link(e):
                        continue
                    full = f"{path}/{e.name}"
                    if e.is_dir(follow_symlinks=False):
                        if not skip_dir(e.name, full):
                            dirs.append(full)
                        continue
                    info = e.stat(follow_symlinks=False)
                    if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & CLOUD:
                        continue
                    names.add(e.name)
                    files.append((full, info.st_size, info.st_mtime_ns))
                except OSError:
                    continue
    except OSError:
        return [], [], False
    leveldb = "CURRENT" in names and any(n.startswith("MANIFEST-") for n in names)
    return dirs, files, leveldb


def walk(roots, workers=16):
    """Yield (files, leveldb folder or None) per folder, each folder once, whatever the roots overlap."""
    seen, pending = set(), set()
    with ThreadPoolExecutor(workers) as pool:
        def add(d):
            key = os.path.normcase(d)
            if key not in seen:
                seen.add(key)
                f = pool.submit(scan_dir, d)
                f.folder = d
                pending.add(f)

        for r in roots:
            add(agents.posix(r))
        while pending:
            done, rest = wait(pending, return_when=FIRST_COMPLETED)
            pending = set(rest)
            for f in done:
                dirs, files, leveldb = f.result()
                for d in dirs:
                    add(d)
                yield files, f.folder if leveldb else None


def _key(path):
    return path.lower() if os.name == "nt" else path


def index(stores):
    """[(store, its base folder as a compare key, the literal text every file it claims ends with)], computed once."""
    return [(c, _key(c[3] + "/"), _key(re.split(r"[*?]", c[1]["glob"])[-1].split("}")[-1])) for c in stores]


def candidates(folder, indexed):
    """The stores that can claim a file of this folder: its fixed base lies on the folder's path or under it. Done once
    per folder, on keys computed once, so a tree of millions of files costs one test per folder, not per file."""
    f = _key(folder + "/")
    return [(c, tail) for c, base, tail in indexed if f.startswith(base) or base.startswith(f)]


def marker(path, sniff=True):
    """What kind of store the file is by its bytes or name, or "" when it is not one."""
    low = path.lower()
    if low.endswith(".jsonl.zst"):
        return "jsonl.zst" if not sniff or _head(path, 4) == ZSTD else ""
    if low.endswith(".jsonl"):
        return "jsonl"
    if low.endswith((".pb", ".pbtxt")):
        return "protobuf"
    if low.endswith((".db-wal", ".sqlite-wal")):
        return "sqlite-wal"
    if low.endswith(SQLITE_EXT) or (sniff and "." not in low.rsplit("/", 1)[-1] and _under_hint(low)):
        return "sqlite" if not sniff or _head(path, 16) == SQLITE else ""
    return ""


def _under_hint(path):
    return any(p in HINTS for p in path.split("/")[:-1])


def _head(path, n):
    try:
        with open(path, "rb") as fh:
            return fh.read(n)
    except OSError:
        return b""


def extra_roots():
    """`harvest: {roots: [...]}` of fieldkit.local.json (the owner's own folders, never published)."""
    from ..core import settings
    got = (settings.local_settings().get("harvest") or {}).get("roots") or []
    return [os.path.expandvars(os.path.expanduser(str(r))) for r in got]


def default_roots(stores, home=None):
    table = agents.places(home)
    roots = [table["home"], table["temp"]]
    roots += [base for _a, _s, _r, base in stores]
    if home is None:
        roots += extra_roots()
    return roots


def _outermost(roots):
    """Drop a root that lies inside another one, so the walk of the outer one covers it."""
    norm = sorted({agents.posix(r) for r in roots if r and os.path.isdir(r)}, key=len)
    kept = []
    for r in norm:
        if not any(os.path.normcase(r).startswith(os.path.normcase(k) + os.sep if os.name == "nt" else k + "/")
                   or os.path.normcase(r) == os.path.normcase(k) for k in kept):
            kept.append(r)
    return kept


def discover(home=None, roots=None, agent_list=None, previous=None, workers=16):
    """-> {stores: [{agent, format, kind, marker, path, size, mtime}], unclaimed: [...], denied: n, roots, seconds}"""
    started = time.time()
    stores, deny = agents.compile_stores(agent_list or agents.load(), home)
    # A root that lies inside a pruned folder (a base like .../cache/x) is walked by itself: it is not "inside" a walk.
    wanted = roots if roots is not None else default_roots(stores, home)
    top = _outermost(wanted)
    hidden = [agents.posix(r) for r in wanted if os.path.isdir(r)
              and any(skip_dir(part, "") for part in agents.posix(r).split("/"))]
    known = {e["path"]: e for e in (previous or {}).get("stores", []) + (previous or {}).get("unclaimed", [])}
    indexed = index(stores)
    found, unclaimed, denied = [], [], 0
    secret_parts = {os.path.normcase(agents.posix(os.path.dirname(os.path.abspath(__file__))))}
    for files, leveldb in walk(top + hidden, workers):
        if leveldb and not any(rx.match(leveldb) for rx in deny):
            unclaimed.append({"agent": "", "format": "leveldb", "kind": "database", "marker": "leveldb",
                              "path": leveldb, "size": sum(f[1] for f in files),
                              "mtime": max((f[2] for f in files), default=0)})
        if not files:
            continue
        folder = files[0][0].rsplit("/", 1)[0]
        if os.path.normcase(folder) in secret_parts:
            continue
        claims = candidates(folder, indexed)
        hinted = _under_hint((folder + "/x").lower())
        for path, size, mtime in files:
            name = path.rsplit("/", 1)[-1]
            claim = None
            if claims:
                low = _key(path)
                claim = next((c for c, tail in claims if low.endswith(tail) and c[2].match(path)), None)
            if claim is None and not (MARKED.search(name) or (hinted and "." not in name)):
                continue
            if is_secret(name) or any(rx.match(path) for rx in deny):
                denied += 1
                continue
            old = known.get(path)
            if old and old["size"] == size and old["mtime"] == mtime:
                mark = old["marker"]
            elif claim and claim[1].get("kind") in ("scratch", "output", "notes"):
                mark = ""                                     # its bytes say nothing: do not open it
            else:
                mark = marker(path)
            row = {"agent": "", "format": mark, "kind": "unknown", "marker": mark, "path": path,
                   "size": size, "mtime": mtime}
            if claim:
                agent, spec = claim[0], claim[1]
                row.update(agent=agent, format=spec["format"], kind=spec.get("kind", "unknown"))
                found.append(row)
            elif mark and not leveldb:
                unclaimed.append(row)
    found.sort(key=lambda r: r["path"])
    unclaimed.sort(key=lambda r: r["path"])
    return {"stores": found, "unclaimed": unclaimed, "denied": denied, "roots": top,
            "seconds": round(time.time() - started, 1)}


def summary(result):
    """{agent: {format: [count, bytes]}}; unclaimed stores under "unclaimed"."""
    out = {}
    for row in result["stores"] + result["unclaimed"]:
        cell = out.setdefault(row["agent"] or "unclaimed", {}).setdefault(row["format"], [0, 0])
        cell[0] += 1
        cell[1] += row["size"]
    return out


def state_dir():
    from ..core import settings
    return settings.state_root() / "state" / "harvest"


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def load_saved(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def run(home=None, roots=None, out=None):
    """Discover, compare with the last run, save. -> the result, with `new` = stores new or changed since then."""
    out = out or state_dir()
    target = out / "discovery.json"
    previous = load_saved(target)
    result = discover(home=home, roots=roots, previous=previous)
    seen = {(r["path"], r["size"], r["mtime"]) for r in previous.get("stores", [])}
    result["new"] = sum((r["path"], r["size"], r["mtime"]) not in seen for r in result["stores"])
    save(target, result)
    return result
