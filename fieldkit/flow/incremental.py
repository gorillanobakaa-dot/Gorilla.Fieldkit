"""Incremental reading: an index of byte offset and content hashes per file, so a repeat run reads only what was appended.

Constant memory (one block at a time), no input ceiling, no model, no network. A file that changed before its old end
(rewritten, truncated, edited in the middle) is read again in full. The check is two hashes: the first block and the last
block before the old end; a change elsewhere in the middle of a file that keeps both blocks is not seen, so logs that are
rewritten in place need the full read (`--again`).
"""
import hashlib
import json
import os
from pathlib import Path
from ..core import heldfile

BLOCK = 1 << 20          # read size; plan.fit() may raise it on a disk that likes large blocks
EDGE = 64 * 1024         # bytes hashed at the start and just before the old end


def _edge(f, start, size):
    f.seek(start)
    return hashlib.sha256(f.read(size)).hexdigest()


def stamp(path, upto):
    """The hashes that say `path` still begins with the bytes read before."""
    with open(path, "rb") as f:
        n = min(EDGE, upto)
        return {"head": _edge(f, 0, n), "tail": _edge(f, max(0, upto - n), n), "edge": n}


def load(index_file):
    try:
        return json.loads(Path(index_file).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(index_file, index):
    p = Path(index_file)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(index, sort_keys=True), encoding="utf-8")
    heldfile.replace_quiet(tmp, p)


def start_offset(path, entry):
    """Where to begin: the old end if the file still starts the same way, else 0 (read again in full)."""
    if not entry:
        return 0, "new"
    size = os.path.getsize(path)
    old = entry.get("offset", 0)
    if size < old:
        return 0, "shrunk"
    if size == old:
        return old, "same"
    got = stamp(path, old) if old else {"head": "", "tail": "", "edge": 0}
    if got["head"] != entry.get("head") or got["tail"] != entry.get("tail") or got["edge"] != entry.get("edge"):
        return 0, "changed"
    return old, "appended"


def read_new(path, index, block=BLOCK, on_bytes=None):
    """Yield the new blocks of `path` and update `index[str(path)]` once the file is read to its end."""
    key = str(path)
    off, why = start_offset(path, index.get(key))
    done = 0
    with open(path, "rb") as f:
        f.seek(off)
        while True:
            data = f.read(block)
            if not data:
                break
            off += len(data)
            done += len(data)
            if on_bytes:
                on_bytes(done)
            yield data
    index[key] = {"offset": off, **stamp(path, off), "why": why}


def scan(paths, index_file, handle, block=BLOCK, on_bytes=None):
    """Feed every new block to handle(path, bytes). Returns {"files", "bytes_read", "bytes_skipped", "again"}."""
    index = load(index_file)
    out = {"files": 0, "bytes_read": 0, "bytes_skipped": 0, "again": []}
    for p in paths:
        p = Path(p)
        if not p.is_file():
            continue
        out["files"] += 1
        before = index.get(str(p), {}).get("offset", 0)
        n = 0
        for data in read_new(p, index, block, on_bytes):
            n += len(data)
            handle(p, data)
        why = index[str(p)]["why"]
        if why in ("changed", "shrunk"):
            out["again"].append(str(p))
        out["bytes_read"] += n
        out["bytes_skipped"] += before if why in ("appended", "same") else 0
    save(index_file, index)
    return out
