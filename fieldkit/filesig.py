"""One signature of a file for every cache that must notice a rewrite (G18.27, finding L38).

A cache keyed on (size, mtime) is blind when two writes of the same size land in one clock tick (about 16 ms on
Windows): the second write looks like the first. git calls such a file "racily clean". The cure is git's: a file
touched in the last RACY_NS is signed by its content too, so a rewrite inside the tick still changes the signature.
An old file keeps the cheap (size, mtime_ns) signature, so a cache of settled data costs one stat.

    key = filesig.sig(path)         # compare with the key stored beside the cached value

No clock is read by tests: `now_ns` is an argument.
"""
from __future__ import annotations

import hashlib
import os
import time

RACY_NS = 2_000_000_000          # a file written within 2 s of now may still be rewritten inside the same tick
HASH_MAX = 8 * 1024 * 1024       # a bigger recent file keeps (size, mtime_ns, ctime_ns): hashing it each time costs more


def sig(path, now_ns: int | None = None):
    """-> a tuple that changes whenever the file's content changes, or None when the file cannot be read."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    base = (st.st_size, st.st_mtime_ns)
    now = time.time_ns() if now_ns is None else now_ns
    if now - st.st_mtime_ns >= RACY_NS:
        return base
    if st.st_size > HASH_MAX:
        return base + (getattr(st, "st_ctime_ns", 0),)
    try:
        with open(path, "rb") as fh:
            return base + (hashlib.blake2b(fh.read(), digest_size=16).hexdigest(),)
    except OSError:
        return base
