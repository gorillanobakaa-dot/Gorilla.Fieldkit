"""Parsed-file cache keyed by the file's own stat (heat emergency 2026-12-11).

The resident hook server drops every Fieldkit module between calls, so a module-level cache dies with it; this module is
in the server's KEEP list and survives. A file is parsed again only when its size or modified time changed. The caller
gets a deep copy, so changing the result never changes the cache."""
import copy
import os

_CACHE = {}
MAX_ENTRIES = 64


RACY_NS = 100_000_000      # G18.27: a write this young may share its clock tick (Windows ~16 ms) with the next one


def settled(info):
    """True when the file's stat can tell a later write from this one: its modified time is older than a clock tick
    (git's 'racily clean' rule). A young file's entry also keeps its text, and a hit is allowed only when the text still
    matches, so two writes of the same size in one tick are never mistaken for one."""
    import time
    return time.time_ns() - info.st_mtime_ns > RACY_NS


def load(path, parse, shared=False):
    """parse(text) -> value, cached while `path` is unchanged. Raises what open/parse raise (the caller handles it).
    shared=True returns the cached object itself, for a caller that only reads it: a deep copy of a 60,000-note ledger
    cost as much as parsing it."""
    key = os.fspath(path)
    info = os.stat(key)
    stamp = (info.st_mtime_ns, info.st_size)
    hit = _CACHE.get(key)
    if hit and hit[0] == stamp:
        if hit[2] is None:
            return hit[1] if shared else copy.deepcopy(hit[1])
        with open(key, encoding="utf-8") as f:       # a young file: the stat cannot tell, the content can
            text = f.read()
        if text == hit[2]:
            if settled(info):
                _CACHE[key] = (stamp, hit[1], None)
            return hit[1] if shared else copy.deepcopy(hit[1])
    else:
        with open(key, encoding="utf-8") as f:
            text = f.read()
    value = parse(text)
    if len(_CACHE) >= MAX_ENTRIES:
        _CACHE.clear()
    _CACHE[key] = (stamp, value, None if settled(info) else text)
    return value if shared else copy.deepcopy(value)


def clear():
    _CACHE.clear()


# -- readers that never hold a whole growing file (old-hardware row G17.59) ---------------------------------------------
def iter_lines(path, errors="strict"):
    """Yield the lines of a text file one at a time (the file is not held in memory). Raises OSError on open."""
    with open(path, encoding="utf-8", errors=errors, newline=None) as f:
        for line in f:
            yield line.rstrip("\n")


def tail_text(path, nbytes, errors="replace"):
    """The last `nbytes` bytes of a file as text (a cut first character is replaced). Raises OSError."""
    with open(path, "rb") as f:
        size = f.seek(0, os.SEEK_END)
        f.seek(max(0, size - nbytes))
        return f.read().decode("utf-8", errors=errors)


def tail_lines(path, n, block=1 << 16, errors="replace"):
    """The last `n` lines of a text file, reading blocks from the end only. Raises OSError."""
    with open(path, "rb") as f:
        size = f.seek(0, os.SEEK_END)
        data, pos = b"", size
        while pos > 0 and data.count(b"\n") <= n:
            step = min(block, pos)
            pos -= step
            f.seek(pos)
            data = f.read(step) + data
    lines = data.decode("utf-8", errors=errors).splitlines()
    # a cut first line is never kept: the loop stops with more than n newlines, so lines[-n:] starts after it
    return lines[-n:] if n else []


def lines_from_end(path, block=1 << 16, errors="replace"):
    """Yield the lines of a text file newest first, reading blocks from the end; stop reading when the caller stops.
    Raises OSError."""
    with open(path, "rb") as f:
        pos = f.seek(0, os.SEEK_END)
        rest = b""
        while pos > 0:
            step = min(block, pos)
            pos -= step
            f.seek(pos)
            parts = (f.read(step) + rest).split(b"\n")
            rest = parts[0]
            for raw in reversed(parts[1:]):
                if raw.strip():
                    yield raw.decode("utf-8", errors=errors)
        if rest.strip():
            yield rest.decode("utf-8", errors=errors)


def sha256_file(path, block=1 << 20):
    """Hex SHA-256 of a file read in blocks. Raises OSError."""
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(block), b""):
            h.update(b)
    return h.hexdigest()
