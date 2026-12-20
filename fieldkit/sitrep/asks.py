"""Answer the asks of `fk sitrep` where they are shown (owner test 2, 2026-12-19: "3 decisions with no way to decide").

At a person's screen each ask gets keys: a = approve, n = no, s = later. The key runs the same code as `fk inbox`
(review.apply). Without a screen (a pipe, an agent) the exact `fk inbox` command is printed under the ask instead.
"""
from __future__ import annotations

import sys

KEYS = "Keys for each ask: a = approve, n = no, s = later (the same as fk inbox). Enter = skip."
KIND = {"a": "a", "n": "f"}                 # review.apply: a = approve, f = drop; "later" changes nothing


def commands(items):
    """-> the lines that say how to answer each ask with no screen: the exact command, one per item."""
    return [f"  Answer {i['n']}: fk inbox show {i['n']}" for i in items]


def answer(items, key=None, say=print, root=None):
    """Ask once per item. -> [(n, what was done)]. `key` reads one key (tests inject it)."""
    from .. import pager, review
    key = key or pager.read_key
    numbered = {e["raw"]["n"]: e for e in review.entries(root) if e["type"] == "inbox"}
    done = []
    for k, it in enumerate(items, 1):
        e = numbered.get(it["n"])
        if e is None:
            say(f"  Ask {k}: no keys here; use fk inbox show {it['n']}")
            continue
        say(f"  Ask {k} of {len(items)} (inbox {it['n']}): a = approve, n = no, s = later, Enter = skip")
        sys.stdout.flush()
        c = (key() or "").lower()
        if c in KIND:
            review.apply([e], KIND[c], "", root, None, say)
            done.append((it["n"], "approved" if c == "a" else "no"))
        elif c == "s":
            say("  Later: nothing changes.")
            done.append((it["n"], "later"))
    return done
