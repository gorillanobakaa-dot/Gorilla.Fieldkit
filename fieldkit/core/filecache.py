"""Parsed-file cache keyed by the file's own stat (heat emergency 2026-12-11).

The resident hook server drops every Fieldkit module between calls, so a module-level cache dies with it; this module is
in the server's KEEP list and survives. A file is parsed again only when its size or modified time changed. The caller
gets a deep copy, so changing the result never changes the cache."""
import copy
import os

_CACHE = {}
MAX_ENTRIES = 64


def load(path, parse, shared=False):
    """parse(text) -> value, cached while `path` is unchanged. Raises what open/parse raise (the caller handles it).
    shared=True returns the cached object itself, for a caller that only reads it: a deep copy of a 60,000-note ledger
    cost as much as parsing it."""
    key = os.fspath(path)
    info = os.stat(key)
    stamp = (info.st_mtime_ns, info.st_size)
    hit = _CACHE.get(key)
    if hit and hit[0] == stamp:
        return hit[1] if shared else copy.deepcopy(hit[1])
    with open(key, encoding="utf-8") as f:
        value = parse(f.read())
    if len(_CACHE) >= MAX_ENTRIES:
        _CACHE.clear()
    _CACHE[key] = (stamp, value)
    return value if shared else copy.deepcopy(value)


def clear():
    _CACHE.clear()
