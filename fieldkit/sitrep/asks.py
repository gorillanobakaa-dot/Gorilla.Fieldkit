"""Answer the asks of `fk sitrep` where they are shown (owner test 2, 2026-12-19: "3 decisions with no way to decide").

At a person's screen each ask gets keys: a = approve, n = no, s = later. The key runs the same code as `fk inbox`
(review.apply). Without a screen (a pipe, an agent) the exact `fk inbox` command is printed under the ask instead.
"""
from __future__ import annotations

import sys
from fieldkit.core.settings import load_yaml

KEYS = "Keys for each ask: a = approve, n = no, s = later (the same as fk inbox). Enter = skip."
def word(key, **blanks):
    """One word of the asks in the person's language (asks_words.yaml, G17.50); English where one is missing."""
    from pathlib import Path
    from ..core import uilang
    try:
        d = load_yaml(Path(__file__).with_name("asks_words.yaml").read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        d = {}
    return (d.get(uilang.pick(), {}).get(key) or d.get("en", {}).get(key, key)).format(**blanks)


KIND = {"a": "a", "n": "f"}                 # review.apply: a = approve, f = drop; "later" changes nothing


def commands(items):
    """-> the lines that say how to answer each ask with no screen: the exact command, one per item."""
    return [word("answer", n=i["n"]) for i in items]


def answer(items, key=None, say=print, root=None):
    """Ask once per item. -> [(n, what was done)]. `key` reads one key (tests inject it)."""
    from .. import pager, review
    key = key or pager.read_key
    numbered = {e["raw"]["n"]: e for e in review.entries(root) if e["type"] == "inbox"}
    done = []
    for k, it in enumerate(items, 1):
        e = numbered.get(it["n"])
        if e is None:
            say(word("no_keys", k=k, n=it["n"]))
            continue
        say(word("ask", k=k, total=len(items), n=it["n"]))
        sys.stdout.flush()
        c = (key() or "").lower()
        if c in KIND:
            review.apply([e], KIND[c], "", root, None, say)
            done.append((it["n"], "approved" if c == "a" else "no"))
        elif c == "s":
            say(word("later"))
            done.append((it["n"], "later"))
    return done
