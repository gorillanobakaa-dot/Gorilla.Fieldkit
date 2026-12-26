# Version: 1.0.0 · updated 26-12-15-04-30
"""The screen for ONE inbox item, in fixed numbered lines (owner, 2026-12-15; model: US Army FM 101-5-2, public release).

Why: the old screen was a grey wall (action half-way down, no colour, key bar unseen, "the 9 parked ideas" with no list).
The new order never changes, so a stranger (an outside auditor, a person with ADHD, a small model) reads any item alike:

    ACTION       the key to press and what Zero advises, in colour (first 2 seconds)
    IN SHORT     the abstract: what, if yes, if not, worst case, undo, advice, and the keys. Always whole on page 1,
                 so a yes never needs page 2 (owner, 2026-12-24); everything below it is there to check, not to read first
    HOW TO DO IT numbered steps in their own colour, and the command whole on its own line
    ITEM         number and title
    1..9         WHO and WHEN, WHAT, WHERE, WHY IT NEEDS YOU, IF YOU APPROVE / LEAVE / FORGET, WORDS EXPLAINED, LISTED
    KEYS         the key bar, repeated

A blank line sits between every block. Colour: NO_COLOR or a non-terminal gives the same text without it.
card() -> [(text, style)]; styles: action, how, head, cmd, keys, label, "" (plain).
"""
from __future__ import annotations

import os
import re
import sys

_ROLES = {"action": "press", "how": "how", "head": "head", "cmd": "body", "keys": "footer", "label": "head", "bad": "press"}


class _Styles(dict):
    """Style -> the theme's own colour pair (contrast-audited), looked up when painted so a theme change applies."""

    def __missing__(self, key):
        from ..ui import theme
        return theme.sgr(_ROLES[key])

    def __contains__(self, key):
        return key in _ROLES

    def __getitem__(self, key):
        return self.__missing__(key)


STYLES = _Styles()
RESET = "\x1b[0m"
WORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
         "eleven": 11, "twelve": 12}
COUNTED = re.compile(r"(?i)\b(\d+|" + "|".join(WORDS) + r")\s+(?:\w+\s+){0,2}?ideas?\b")
IDEA_ID = re.compile(r"\bI-\d+\b")
ROW_ID = re.compile(r"(?<![\w.-])([RLOCIWPZG]\d+(?:\.\d+)?)\b")


def use_color(stream=None, env=None) -> bool:
    """False with NO_COLOR set (any value) or when the stream is not a terminal."""
    env = os.environ if env is None else env
    if "NO_COLOR" in env:
        return False
    stream = stream or sys.stdout
    try:
        return bool(stream.isatty())
    except (AttributeError, ValueError):
        return False


def paint(text, style, color) -> str:
    return f"{STYLES[style]}{text}{RESET}" if color and style in STYLES else text


def painted(pairs, color) -> list:
    return [paint(t, s, color) for t, s in pairs]


def _wrap(text, first="  ", rest=None):
    from . import inbox
    return inbox._wrap(text, first, rest)


def advice(it) -> str:
    rec = " ".join(str(it.get("recommend") or "").split())
    return (rec[:70] + ("..." if len(rec) > 70 else "")) if rec else "no advice written yet"


def action_line(it, here=True) -> str:
    """The first line: what to press (or copy) and what Zero advises."""
    from .. import review
    zero = f"(Zero advises: {advice(it)})"
    if it.get("options"):
        keys = " or ".join(o["key"] for o in it["options"])
        return f"PRESS {keys} TO CHOOSE  {zero}" if here else f"RUN fk inbox show {it['n']} AND TYPE a: AND {keys}  {zero}"
    if review.left_to_owner(it):
        if it.get("command"):
            return f"DO THIS BY HAND: COPY THE COMMAND BELOW, THEN PRESS d  {zero}" if here else \
                f"DO THIS BY HAND: COPY THE COMMAND BELOW, THEN RUN fk inbox done {it['n']}  {zero}"
        return f"DO IT BY HAND (SEE BELOW), THEN PRESS d  {zero}" if here else \
            f"DO IT BY HAND (SEE BELOW), THEN RUN fk inbox done {it['n']}  {zero}"
    return f"PRESS a TO APPROVE  {zero}" if here else f"TYPE a THEN Enter TO APPROVE  {zero}"


def settled(it, can=True):
    """-> (first line, key bar) when no key answers this page: the item is closed, already approved, or shown in a
    window that takes no answer; None when the reader can answer (owner 2026-12-26: an approved item still said
    "a approve", read no key, and never said it was approved)."""
    if it.get("state", "open") != "open":
        return (f"THIS ITEM IS CLOSED ({it['state']}). NOTHING TO ANSWER.", "KEYS:  none: the item is closed  |  q leave")
    if it.get("approved"):
        return (f"YOU APPROVED THIS ON {it.get('approved_at') or 'a date that was not recorded'}. NOTHING MORE FOR YOU: "
                "Zero does the work and closes it.", "KEYS:  none: you already approved this  |  q leave")
    if not can:
        return ("YOU CANNOT ANSWER IN THIS WINDOW: an AI program opened it. IN YOUR OWN TERMINAL WINDOW TYPE: "
                f"fk inbox show {it['n']}  THEN a", "KEYS:  none in this window  |  q leave")
    return None


def top(it, here=True, can=True):
    """-> (first line, key bar, True when a key answers on this page)."""
    fixed = settled(it, can)
    return (*fixed, False) if fixed else (action_line(it, here), key_bar(here), True)


def key_bar(here=True) -> str:
    return ("KEYS:  a approve  |  f forget  |  d done  |  q back (nothing changes)  |  Up/Down scroll" if here else
            "KEYS:  a approve  |  f forget  |  Enter keep it waiting")


def short(text, chars=150) -> str:
    """The start of `text`, cut at a word, so the abstract fits page 1 whatever the length of the record."""
    whole = " ".join(str(text).split())
    if len(whole) <= chars:
        return whole
    return whole[:chars].rsplit(" ", 1)[0] + " ..."


def in_short(it, what, appr, leave, keys, answers=True) -> list:
    """The abstract and the keys: all a person needs for a yes or a no, on the first page of any record."""
    from . import inbox
    silent = "the item does not say"
    out = [(f"IN SHORT (item {it['n']})", "head")]
    for label, text in (("WHAT", what), ("IF YOU APPROVE", appr), ("IF YOU LEAVE IT", leave),
                        ("WORST CASE", it.get("worst_case") or silent), ("CAN IT BE UNDONE", it.get("undo") or silent),
                        ("ZERO ADVISES", it.get("recommend") or "no advice written yet")):
        out += [(r, "") for r in inbox._wrap(f"{label}: {short(text)}", "  ", "    ")]
    rest = "You can answer now. The rest is the full record, for checking." if answers else "The rest is the full record, for reading."
    return out + [("", ""), (keys, "keys"), (rest, ""), ("", "")]


def where_lines(it) -> list:
    from . import inbox
    files = [str(p) for p in sorted(inbox.INBOX.glob(f"{int(it['n']):04d}-*.json"))] if it.get("n") else []
    out = files[:1] or [f"state/inbox/{int(it.get('n') or 0):04d}-{it.get('kind', 'hardline')}.json"]
    out += [str(f) for f in it.get("files") or ()]
    return out


def ideas_listed(it, root=None) -> list:
    """Every idea the item names: "the 9 parked ideas" lists all nine, an `I-121` lists that one. -> [(id, title, line)]."""
    from .. import ideas
    text = f"{it.get('title', '')} {it.get('why', '')} {it.get('what', '')}"
    try:
        from .. import review
        every = ideas.listing(None, root or review.ROOT)
    except Exception:  # noqa: BLE001 - a missing store never breaks the screen
        return []
    by_id = {e["id"]: e for e in every}
    chosen = [by_id[i] for i in dict.fromkeys(IDEA_ID.findall(text)) if i in by_id]
    if COUNTED.search(text):
        chosen += [e for e in every if e.get("status") == "parked" and e not in chosen]
    return [(e["id"], e.get("title", ""), " ".join(str(e.get("what") or "").split())[:110]) for e in chosen]


def rows_listed(it, root=None) -> list:
    """Every plan row the item names, with its title. -> [(id, title)]."""
    from .. import review
    titles = review.plan_titles(root)
    text = f"{it.get('title', '')} {it.get('why', '')} {it.get('plan') or ''}"
    ids = [m for m in dict.fromkeys(ROW_ID.findall(text)) if m in titles]
    return [(i, titles[i]) for i in ids]


def plan_terms(root=None):
    from .. import plan
    from pathlib import Path
    from .. import review
    p = Path(root or review.ROOT) / plan.PLAN
    try:
        left = sum(1 for st in plan.items(p.read_text(encoding="utf-8")).values() if not plan.is_done(st))
    except Exception:  # noqa: BLE001
        left = None
    return f"the plan = the master plan file {plan.PLAN}" + (f" ({left} rows are still open)" if left is not None else "")


def terms(it, root=None) -> list:
    from . import inbox
    text = f"{it.get('title', '')} {it.get('why', '')} {it.get('what') or ''} {it.get('command') or ''}"
    out = []
    if re.search(r"(?i)\bthe (?:master )?plan\b", text):
        out.append(plan_terms(root))
    if re.search(r"(?i)\bfk review\b|\bfieldkit review\b", text):
        out.append("fk review = this screen: the one list of everything that waits for you")
    if re.search(r"(?i)\bideas?\b", text):
        out.append("idea = a suggestion kept on file; approving it turns it into a numbered row in the plan")
    if re.search(r"\bI-\d+\b|\bG\d+\.\d+\b|\b[RLOCIWPZ]\d+\b", text):
        out.append("a code like I-121, G15.30 or P53 = one numbered idea or plan row; its title is listed below")
    out += [meaning for pattern, meaning in inbox.JARGON if re.search(pattern, text)]
    return list(dict.fromkeys(out))


def how_lines(it, here=True) -> list:
    from .. import review
    from . import inbox
    cmd = str(it.get("command") or "").strip()
    by_owner = review.left_to_owner(it)
    out = [("HOW TO DO IT", "how")]
    if it.get("options"):
        rows = [f"Read the choices below. Press the number of the one you want." if here else
                f"Run fk inbox show {it['n']}, then type a: and the number."]
    elif by_owner:
        rows = inbox.how_to_run(it, here, by_owner)[1:]
        rows = [r for r in rows if r and r != cmd]
        out += [(r, "how") for r in _numbered_passthrough(rows)]
        return out + ([("", ""), (cmd, "cmd")] if cmd else [])
    elif cmd:
        rows = ["Press a. Fieldkit runs the command below for you." if here else
                f"Run fk inbox show {it['n']}, then type a. Fieldkit runs the command below for you.",
                "Read the result on the screen. A command that fails keeps this item open.",
                "Press Enter to come back." if here else "Nothing else to do."]
    else:
        rows = ["Press a. There is no command: an agent reads your answer and acts." if here else
                f"Run fk inbox show {it['n']}, then type a.", "Type your words if it asks."]
    for k, r in enumerate(rows, 1):
        out += [(ln, "how") for ln in _wrap(r, f"  {k}. ", "     ")]
    return out + ([("", ""), (cmd, "cmd")] if cmd else [])


def _numbered_passthrough(rows):
    return rows


def card(it, here=True, root=None, can=True) -> list:
    """The whole screen for one item: [(text, style)], blank lines between blocks."""
    from . import inbox
    from .. import review
    inbox.ask_explain(it)
    what = review.plain(it.get("plain") or it.get("what") or it["title"], review.plan_titles(root))
    words = inbox.words_for(it)
    appr = it.get("approve_effect") or (review.approve_words(it) if hasattr(review, "approve_words") else words["if_approve"])
    if review.left_to_owner(it):
        appr = "It stays open, marked APPROVED; nothing is run. `fk inbox done " + str(it["n"]) + "` closes it."
    leave = it.get("leave_effect") or words["if_leave"]
    first, keys, answers = top(it, here, can)
    out = [(first, "action"), ("", "")]
    out += in_short(it, what, appr, leave, keys, answers)
    out += how_lines(it, here) + [("", "")]
    out += [(f"ITEM {it['n']}" + ("  [at the laptop]" if inbox.at_laptop(it) else ""), "head")]
    out += [(r, "head") for r in inbox._wrap(it["title"])] + [("", "")]

    def line(label, text):
        return [(r, "") for r in inbox._wrap(f"{label}  {text}", "", "     ")] + [("", "")]

    asked = it.get("asked_by") or "an agent session (its name was not recorded)"
    out += line("1. WHO ASKED, WHEN:", f"{asked}, on {it.get('added') or 'a date that was not recorded'}"
                + (f" (asked {it['repeats']} times, last {it.get('last')})" if int(it.get("repeats") or 1) > 1 else ""))
    out += line("2. WHAT, IN PLAIN WORDS:", what)
    out += line("3. WHERE IT LIVES:", "; ".join(where_lines(it)))
    out += line(f"4. WHY IT NEEDS YOU ({inbox.KINDS.get(it['kind'], it['kind'])}):", it.get("owner_only_because") or it["why"])
    if it.get("owner_only_because"):
        out += line("   DETAIL:", it["why"])
    out += line("5. IF YOU APPROVE (a):", appr)
    out += line("6. IF YOU LEAVE IT (q):", leave)
    out += line("7. IF YOU FORGET IT (f):", "It is closed as dismissed. Nothing is run. It is not deleted.")
    ts = terms(it, root)
    out += line("8. WORDS EXPLAINED:", " | ".join(ts) if ts else "none: every word above is everyday English.")
    ids = ideas_listed(it, root)
    rows = rows_listed(it, root)
    if ids or rows:
        out += [("9. LISTED HERE (every idea and row the item names):", "label")]
        for i, t, w in ids:
            out += [(r, "") for r in inbox._wrap(f"{i}  {t}" + (f" - {w}" if w else ""), "   - ", "     ")]
        for i, t in rows:
            out += [(r, "") for r in inbox._wrap(f"row {i}  {t}", "   - ", "     ")]
        out += [("", "")]
    else:
        out += line("9. LISTED HERE:", "the item names no idea or plan row.")
    out += [(keys, "keys")]
    return out


def plain(it, here=True, root=None, can=True) -> list:
    return [t for t, _ in card(it, here, root, can)]
