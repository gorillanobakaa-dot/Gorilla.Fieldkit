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
            return "d", f"Its command failed (exit {it['failed_rc']}). Fix the cause, run it again, then press d."
        return "d", "You approved it. Do it, then press d to close it."
    if it.get("options"):
        return "Enter", "Press Enter for the recommended answer, or the number of another."
    if review.either_hand(it):
        return "a", "Nothing to run. Press a for yes: an agent does it and closes it. Did it yourself already? Press d."
    why = review.left_to_owner(it)
    if why:
        return "d", f"Only you can do it ({why}). Do it, then press d."
    if str(it.get("command") or "").strip():
        return "a", "Press a: it approves and runs the command shown below."
    return "d", "Nothing to run. Read it, do it by hand if needed, then press d."


def _idea_lines(text, root=None):
    from . import ideas
    known = {e["id"]: e for e in ideas._load(root).get("ideas", [])}
    out = []
    for iid in dict.fromkeys(IDEA.findall(text)):
        e = known.get(iid) or known.get(iid.replace("-", "-0", 1) if len(iid) == 4 else iid)
        out.append(f"  {iid}: {e['title']} - {' '.join(e['what'].split())}" if e else f"  {iid}: no matching idea on file")
    if out:
        out.append("   Idea records: state/ideas/ideas.json")
    return out


def glossary(text, root=None):
    from .autopilot import inbox
    words = [f"   {meaning}" for pattern, meaning in inbox.JARGON if re.search(pattern, text)]
    named_ideas = _idea_lines(text, root) if IDEA.search(text) else []
    from pathlib import Path

    from . import review
    from .core import uilang
    lang = review._LANG.get()
    table = Path(__file__).with_name("review_words.yaml")      # the two fixed lines in the chosen language (G17.50)
    return (words + named_ideas or [uilang.say(table, "no_special_words", lang)]) + [uilang.say(table, "more_terms", lang)]


NOT_VERIFIED = "Not stated by the filer: not verified."

def pinned(it, here=True):
    """The two lines that stay at the top of the card while it scrolls (G15.50): where I am, and the keys."""
    from . import review
    if review.either_hand(it):
        keys = "a yes, an agent does it · d I did it myself · f drop · q back"
    else:
        keys = ("d done" if review.left_to_owner(it) else "a approve") + " · f drop · q back"
    return [PIN + f"Item {it['n']}: {' '.join(str(it['title']).split())}", PIN + keys]

def first_screen(it, here=True):
    """At most 4 chunks, every line from the item's own fields: what it is, what each key does, what it ties you to,
    Zero's advice (+ pros and cons when there is a trade-off). Missing fields say so; nothing is invented."""
    from .autopilot import inbox
    from .autopilot.inbox_card import short
    w = inbox.words_for(it)
    def put(head, rows):
        return [HEAD + head, *("   " + r for r in rows if r)]
    def one(key, fallback=NOT_VERIFIED):
        return short(it.get(key) or fallback, 40, 260)        # the abstract; the whole text is in part 3
    out = pinned(it, here) if here else []
    out += [""] + put("WHAT IT IS", [one("plain", w["what"])])
    out += ["", HEAD + "IF YOU PRESS...",
            "   a (approve): " + one("approve_effect", w["if_approve"]),
            "   f (drop): " + one("drop_effect", "It is closed as dismissed. Nothing is run."),
            "   nothing: " + one("leave_effect", w["if_leave"]),
            "   WORST CASE: " + one("worst_case"),
            "   CAN IT BE UNDONE: " + one("undo")]
    out += ["", *put("DOES IT TIE YOU TO ANYTHING (device, account, money, waiting)", [one("ties_to")])]
    out += ["", *put("ZERO ADVISES", [one("recommend")])]
    for head, key in (("PROS", "pros"), ("CONS", "cons")):
        if it.get(key):
            out += ["", HEAD + head, *("   - " + b.strip() for b in str(it[key]).split(";") if b.strip())]
    return out + [""]

def whole_words(it):
    """The full text of every first-screen field that was cut there: nothing is lost, it only stands lower."""
    from .autopilot.inbox_card import short
    out = []
    for key in ("plain", "approve_effect", "drop_effect", "leave_effect", "worst_case", "undo", "ties_to", "recommend"):
        text = " ".join(str(it.get(key) or "").split())
        if short(text, 40, 260) != text:
            out += ["", f"   {key.replace('_', ' ')}, whole:", *("   " + p for p in textwrap.wrap(text, 76))]
    return out


def message(it, here=True, root=None):
    from .autopilot import inbox
    key, said = advice(it, here)
    n = it["n"]
    out = [*first_screen(it, here), PRESS + f"1. WHAT TO PRESS:  {key}", PRESS + "   " + said, "",
           HOW + "2. HOW TO DO IT"]
    for k, step in enumerate(inbox.steps(it, here), 1):
        out += [HOW + f"   {k}) {step}"]
    out += ["", HEAD + "THE STORY (who filed it, what it was doing, what it tried, why only you)",
            *("   " + l for l in textwrap.wrap(" ".join(str(it.get("story") or NOT_VERIFIED).split()), 76))]
    out += ["", HEAD + "3. WHAT IT IS", f"   Item {n}{' [at the laptop]' if inbox.at_laptop(it) else ''}: {it['title']}", *whole_words(it), "",
            HEAD + "4. WHO ASKED AND WHEN",
            f"   Filed by an agent for you on {it.get('added', 'an unknown date')}; kind: {inbox.KINDS.get(it.get('kind'), it.get('kind'))}.",
            "", HEAD + "5. WHY IT NEEDS YOU"]
    out += ["   " + p for p in inbox._paragraphs(it["why"], 60)]
    out += ["", HEAD + "6. WHERE IT LIVES",
            f"   Plan: {it.get('plan') or 'none named'}",
            "   Files: " + (", ".join(map(str, it.get("files") or [])) or "none named"),
            f"   The item itself: state/owner/inbox/{n:04d}-*.json (`fk inbox show {n}`)"]
    text = f"{it['title']} {it['why']} {it.get('command') or ''}"
    out += ["", HEAD + "7. WORDS AND NAMED IDEAS"]
    out += glossary(text, root)
    out += ["", HEAD + "8. IF YOU DO IT, IF YOU SKIP IT",
            "   Do it: " + (str(it.get("if_approve") or "") or "it is closed as approved."),
            "   Skip it: " + (str(it.get("if_leave") or "") or "it stays on the list; nothing changes.")]
    cmd = str(it.get("command") or "").strip()
    if cmd:
        out += ["", HEAD + "THE COMMAND (copy it whole)", cmd]
    return out + ["", KEYS + ("KEYS:  a approve   f forget   d done   q back" if here else f"KEYS:  fk inbox done {n}")]
