# Version: 1.0.0 · updated 26-12-19-20-30
"""One rule for every message a person sees, and the check that tells when a message breaks it (plan row E10).

    say(what, why, safe, next)   -> the 4-part message, in this order, in plain words (raises on an internal code)
    check(text, failed=False)    -> [(kind, excerpt)]: what a reader would be left wondering about

The rule and every pattern are data: fieldkit/ui/plainmsg.yaml. The check is a floor, not a judge of style: it can only
look for words, so a message that passes still has to be written in the four parts.
"""
import functools
import re
from pathlib import Path

import yaml

DATA = Path(__file__).with_name("plainmsg.yaml")


@functools.lru_cache(maxsize=None)
def data():
    return yaml.safe_load(DATA.read_text(encoding="utf-8"))


@functools.lru_cache(maxsize=None)
def _bad():
    return {k: (v["why"], re.compile(v["pattern"], re.M)) for k, v in data()["bad"].items()}


def codes_in(text):
    """-> the internal codes in a text (G15.5, P53, R9, HARNESS-PLAN ...)."""
    return [m.group(0) for p in data()["internal_codes"] for m in re.finditer(p, text)]


def say(what, why, safe, next):
    """The four parts, one short line each. `safe` is 'nothing is lost' or what is; `next` is what to type, or 'nothing to do'."""
    parts = [what, why, safe, next]
    if not all(str(p).strip() for p in parts):
        raise ValueError("a message needs all four parts: what happened, why, is anything lost, what to do next")
    found = codes_in(" ".join(parts))
    if found:
        raise ValueError("internal code in a message a person reads: " + ", ".join(found))
    what, why, safe = (str(p).strip() for p in parts[:3])
    nxt = str(next).strip()
    nxt = nxt if nxt.lower().startswith(("next", "nothing to do")) else "Next: " + nxt
    return "\n".join([what, why, safe, nxt])


def _has(text, words):
    low = text.lower()
    return any(w in low for w in words)


def check(text, failed=False):
    """-> [(kind, excerpt)] for the output of one command.

    A hard offence (path, traceback, cut word, "?" count, "more to come") is reported always. A message in trouble
    (it says missing / cannot / refused ..., or the command failed) must also say whether anything is lost and what to
    do next: "missing_part" otherwise."""
    out = []
    for kind, (_why, rx) in _bad().items():
        m = rx.search(text)
        if m:
            out.append((kind, text[max(0, m.start() - 30):m.end() + 40].strip().splitlines()[0][:120] if text.strip() else ""))
    d = data()
    short = len(text.strip().splitlines()) <= 6      # a long page that mentions "error" is a page, not a message
    troubled = failed or (short and _has(text, d["trouble_words"]))
    if troubled and text.strip() and not any(k == "traceback" for k, _ in out):
        if not _has(text, d["safe_words"]):
            out.append(("missing_part", "no word on whether anything is lost: " + text.strip().splitlines()[0][:80]))
        elif not _has(text, d["next_words"]):
            out.append(("missing_part", "no next step: " + text.strip().splitlines()[0][:80]))
    elif failed and not text.strip():
        out.append(("missing_part", "failed and said nothing"))
    return out
