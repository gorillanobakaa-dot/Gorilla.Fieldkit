"""G15.30: one fixed, numbered, coloured message for every inbox item (modelled on FM 101-5-2, US Army Report and
Message Formats: the action first, then who/what/when/why, every term answered).

    message(item, here=True) -> [line]   a line may start with a style mark (PRESS, HOW, HEAD, KEYS) that the
                                         terminal view paints; without colour the mark is dropped and the numbers
                                         and capital headings still carry the order.

1 WHAT TO PRESS (first two seconds)  2 HOW TO DO IT  3 WHAT IT IS  4 WHO ASKED AND WHEN  5 WHY  6 WHERE IT LIVES
7 WORDS AND NAMED IDEAS  8 IF YOU DO IT / SKIP IT  then the key bar. Plain data in, plain lines out: no model needed.
"""
import textwrap
import re

PRESS, HOW, HEAD, KEYS, PIN = "\x01", "\x02", "\x03", "\x04", "\x05"
MARKS = {PRESS: "press", HOW: "how", HEAD: "head", KEYS: "keys", PIN: "pin"}
#: terminal paint per style: green block = press this, cyan = how, yellow = headings, white block = key bar
class _Paint(dict):
    """style -> escape from the one readable theme (fieldkit/ui/theme.py); read at use, so `fk theme` takes effect."""
    ROLE = {"press": "press", "how": "how", "head": "head", "keys": "footer", "pin": "head"}

    def __getitem__(self, style):
        from .ui import theme
        return theme.sgr(self.ROLE[style])

    def values(self):
        return [self[k] for k in self.ROLE]

    def items(self):
        return [(k, self[k]) for k in self.ROLE]


PAINT = _Paint(dict.fromkeys(_Paint.ROLE))
IDEA = re.compile(r"\bI-\d+\b")


def strip(line):
    """-> (style, text) of one message line."""
    return (MARKS[line[0]], line[1:]) if line[:1] in MARKS else ("", line)


def advice(it, here=True):
    """-> (key, plain sentence): what Zero advises the owner to press, from the item's own facts."""
    from . import review
    if it.get("approved") and it.get("state") == "open":
        if it.get("failed_rc") is not None:
            return "d", review._w("adv_failed", rc=it["failed_rc"])
        return "d", review._w("adv_approved")
    if it.get("options"):
        return "Enter", review._w("adv_options")
    if review.either_hand(it):
        return "a", review._w("adv_either")
    why = review.left_to_owner(it, True)
    if why:
        return "d", review._w("adv_only_you", why=why)
    if str(it.get("command") or "").strip():
        return "a", review._w("adv_run")
    return "d", review._w("adv_nothing")


def _idea_lines(text, root=None):
    from . import ideas
    from .review import _w
    known = {e["id"]: e for e in ideas._load(root).get("ideas", [])}
    out = []
    for iid in dict.fromkeys(IDEA.findall(text)):
        e = known.get(iid) or known.get(iid.replace("-", "-0", 1) if len(iid) == 4 else iid)
        out.append(f"  {iid}: {e['title']} - {' '.join(e['what'].split())}" if e else f"  {iid}: {_w('m_no_idea')}")
    if out:
        out.append(_w("m_ideas"))
    return out


def glossary(text, root=None):
    from . import review
    from .autopilot import inbox
    words = [f"   {review._tr(meaning)}" for pattern, meaning in inbox.JARGON if re.search(pattern, text)]
    named_ideas = _idea_lines(text, root) if IDEA.search(text) else []
    from pathlib import Path

    from .core import uilang
    lang = review._LANG.get()
    table = Path(__file__).with_name("review_words.yaml")      # the two fixed lines in the chosen language (G17.50)
    return (words + named_ideas or [uilang.say(table, "no_special_words", lang)]) + [uilang.say(table, "more_terms", lang)]


def pinned(it, here=True):
    """The two lines that stay at the top of the card while it scrolls (G15.50): where I am, and the keys."""
    from . import review
    if review.either_hand(it):
        keys = review._w("pin_either")
    else:
        keys = review._w("pin_done" if review.left_to_owner(it) else "pin_approve") + review._w("pin_tail")
    return [PIN + review._w("m_item", num=it["n"]) + f": {' '.join(str(it['title']).split())}", PIN + keys]

def first_screen(it, here=True):
    """At most 4 chunks, every line from the item's own fields: what it is, what each key does, what it ties you to,
    Zero's advice (+ pros and cons when there is a trade-off). Missing fields say so; nothing is invented. The headings
    and the fixed sentences are in the person's language (review_words.yaml); the item's own words stay as filed."""
    from .autopilot import inbox
    from .autopilot.inbox_card import short
    from .review import _tr, _w
    w = inbox.words_for(it)
    def put(head, rows):
        return [HEAD + head, *("   " + r for r in rows if r)]
    def one(key, fallback=None):
        return short(it.get(key) or fallback or _w("f_unverified"), 260)        # the abstract; the whole text is in part 3
    out = pinned(it, here) if here else []
    out += [""] + put(_w("f_what"), [one("plain", w["what"])])
    out += ["", HEAD + _w("f_press"),
            _w("f_approve") + one("approve_effect", _tr(w["if_approve"])),
            _w("f_drop") + one("drop_effect", _w("f_dismissed")),
            _w("f_nothing") + one("leave_effect", _tr(w["if_leave"])),
            _w("f_worst") + one("worst_case"),
            _w("f_undo") + one("undo")]
    out += ["", *put(_w("f_ties"), [one("ties_to")])]
    out += ["", *put(_w("f_advises"), [one("recommend")])]
    for head, key in (("f_pros", "pros"), ("f_cons", "cons")):
        if it.get(key):
            out += ["", HEAD + _w(head), *("   - " + b.strip() for b in str(it[key]).split(";") if b.strip())]
    return out + [""]

def whole_words(it):
    """The full text of every first-screen field that was cut there: nothing is lost, it only stands lower."""
    from .autopilot.inbox_card import short
    from .review import _w
    out = []
    for key, head in (("plain", "f_what"), ("approve_effect", "f_approve"), ("drop_effect", "f_drop"),
                      ("leave_effect", "f_nothing"), ("worst_case", "f_worst"), ("undo", "f_undo"), ("ties_to", "f_ties"),
                      ("recommend", "f_advises")):
        text = " ".join(str(it.get(key) or "").split())
        if short(text, 260) != text:
            out += ["", f"   {_w(head).strip().rstrip(':')} ({_w('m_whole')}):", *("   " + p for p in textwrap.wrap(text, 76))]
    return out


def message(it, here=True, root=None):
    from .autopilot import inbox
    from .review import _w
    key, said = advice(it, here)
    n = it["n"]
    out = [*first_screen(it, here), PRESS + _w("m_press", press=key), PRESS + "   " + said, "",
           HOW + _w("m_how")]
    for k, step in enumerate(inbox.steps(it, here), 1):
        out += [HOW + f"   {k}) {step}"]
    out += ["", HEAD + _w("m_story"),
            *("   " + l for l in textwrap.wrap(" ".join(str(it.get("story") or _w("f_unverified")).split()), 76))]
    out += ["", HEAD + _w("m_what"),
            f"   {_w('m_item', num=n)}{_w('m_laptop') if inbox.at_laptop(it) else ''}: {it['title']}", *whole_words(it), "",
            HEAD + _w("m_who"),
            _w("m_filed", added=it.get("added") or _w("m_undated"), kind=_kind(it.get("kind"))),
            "", HEAD + _w("m_why")]
    out += ["   " + p for p in inbox._paragraphs(it["why"], 60)]
    out += ["", HEAD + _w("m_where"),
            *_lives(it)]
    text = f"{it['title']} {it['why']} {it.get('command') or ''}"
    out += ["", HEAD + _w("m_words")]
    out += glossary(text, root)
    out += ["", HEAD + _w("m_both"),
            _w("m_do") + (str(it.get("if_approve") or "") or _w("m_closed")),
            _w("m_skip") + (str(it.get("if_leave") or "") or _w("m_stays"))]
    cmd = str(it.get("command") or "").strip()
    if cmd:
        out += ["", HEAD + _w("m_command"), cmd]
    return out + ["", KEYS + (_w("m_keys") if here else f"KEYS:  fk inbox done {n}")]

def _lives(it):
    """Where the item lives: its plan row, its files and its own record."""
    from .review import _w
    n = it["n"]
    return [_w("m_plan") + (it.get("plan") or _w("m_none")),
            _w("m_files") + (", ".join(map(str, it.get("files") or [])) or _w("m_none")),
            _w("m_itself", file=f"{n:04d}", num=n)]

def _kind(kind):
    """What the item's kind means, for a person: the words the inbox list uses too, else the kind as filed."""
    from .autopilot import inbox
    return inbox._w(f"kind_{kind}") if kind in inbox.KINDS else kind
