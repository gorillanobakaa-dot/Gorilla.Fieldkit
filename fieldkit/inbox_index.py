"""`fk inbox` and `fk review` at a person's own terminal: one full-screen index, like aerc, NeoMutt or Alpine (owner, 2026-12-01).

The old numbered prompt only offered approve-all at the end of a list that had scrolled away. Here: newest first, one line
per item, arrows or j/k, Enter reads one, q/Esc comes back to the same place. Every decision goes through review.apply. What differs between the two callers is a View (InboxView, ReviewView).
No dependency: msvcrt on Windows, termios/tty elsewhere, plain ANSI drawing. A terminal that cannot draw gets the old
numbered prompt (usable() says no). Keys and screen are injectable, so CI drives it with fake keys on both systems.
Item text is written by agents: control characters are removed before it reaches the screen.
"""
from __future__ import annotations

import contextlib
import os
import re
import shutil
import sys
import textwrap
import time

MIN_COLUMNS, MIN_ROWS = 40, 10
ENTER_SCREEN, LEAVE_SCREEN = "\x1b[?1049h\x1b[?25l", "\x1b[0m\x1b[?7h\x1b[?25h\x1b[?1049l"
from . import inboxmsg  # noqa: E402

KEYS = ("↑↓ select", "Enter read", "a approve", "f forget", "d done", "Space mark", "A approve all", "q quit")
VIEW_KEYS = ("↑↓ scroll", "PgUp/PgDn page", "a approve", "f forget", "d done", "q/Esc back")
CONFIRM_KEYS = ("A or y = YES to all of these", "↑↓ scroll", "any other key = NO")
ONE_KEYS = ("↑↓ scroll", "PgUp/PgDn page", "a yes", "p later", "f no, forget it", "q/Esc leave")
RESULT_KEYS = ("↑↓ scroll", "PgUp/PgDn page", "Enter back to the list")
ONE_RESULT_KEYS = ("↑↓ scroll", "PgUp/PgDn page", "Enter or q = leave")
MOVES = ("up", "k", "down", "j", "pgup", "b", "pgdn", " ", "home", "end", "resize")     # the keys that scroll a page
LEAVES = ("q", "Q", "esc", "quit", "enter")
LIST_KEYS = ("up", "k", "down", "j", "pgup", "pgdn", "home", "end", " ", "enter", "A")     # what the list itself takes

_WINDOWS = {"H": "up", "P": "down", "I": "pgup", "Q": "pgdn", "G": "home", "O": "end"}
_ANSI = {"[A": "up", "[B": "down", "OA": "up", "OB": "down", "[5~": "pgup", "[6~": "pgdn", "[H": "home", "[F": "end",
         "OH": "home", "OF": "end", "[1~": "home", "[4~": "end"}
_SEQUENCE = re.compile(r"\x1b(\[[0-9;]*[A-Za-z~]|O[A-Za-z])|.", re.S)
_NAMED = {"\r": "enter", "\n": "enter", "\x1b": "esc", "\x03": "quit", "\x04": "quit", "\x08": "backspace",
          "\x7f": "backspace"}


def parse(chunk: str) -> list:
    """What a Linux terminal sent in one read -> key names. An unknown escape sequence is ignored, never typed."""
    out = []
    for m in _SEQUENCE.finditer(chunk):
        if m.group(1):
            if m.group(1) in _ANSI:
                out.append(_ANSI[m.group(1)])
        else:
            out.append(_NAMED.get(m.group(0), m.group(0)))
    return out


def windows_key(getwch) -> str:
    """One key from msvcrt.getwch: arrows and paging arrive as two reads."""
    c = getwch()
    if c in ("\x00", "\xe0"):
        return _WINDOWS.get(getwch(), "")
    return _NAMED.get(c, c)


def alarm_lines():
    """G19.470 step 3: the standing alarm as plain lines for the list screen; [] when none stands or it cannot be read."""
    try:
        from .lifecycle import keeper
        return [x for x in keeper.alarm_screen_lines().splitlines() if x.strip()]
    except Exception:  # noqa: BLE001 - a list screen must always draw
        return []


class Keyboard:
    """The real keys. A resized window is a key too ("resize"), so the screen is redrawn without a key press (owner,
    2026-12-01). flush() drops what was typed while a command ran, so it cannot answer the next item."""
    TICK = 0.2
    QUIET = 0.5                      # Windows' own double-click time: a second tap inside it belongs to the first

    def __init__(self, size=None, ready=None, read=None):
        self.pending = []
        self.size = size or (lambda: tuple(shutil.get_terminal_size()))
        self.ready, self.read = ready or self._ready, read or self._read
        self.seen = self.size()

    def __call__(self) -> str:
        while not self.pending:
            now = self.size()
            if now != self.seen:
                self.seen = now
                return "resize"
            if self.ready(self.TICK):
                self.pending = self.read()
        return self.pending.pop(0)

    def _ready(self, timeout) -> bool:
        if sys.platform == "win32":
            import msvcrt
            if not msvcrt.kbhit():
                time.sleep(timeout)
            return msvcrt.kbhit()
        import select
        return bool(select.select([sys.__stdin__.fileno()], [], [], timeout)[0])

    def _read(self) -> list:
        if sys.platform == "win32":
            import msvcrt
            return [windows_key(msvcrt.getwch)]
        data = os.read(sys.__stdin__.fileno(), 64)
        return parse(data.decode("utf-8", "replace")) if data else ["quit"]

    def flush(self):
        self.pending = []
        if sys.platform == "win32":
            import msvcrt
            while msvcrt.kbhit():
                msvcrt.getwch()
        else:
            import termios
            termios.tcflush(sys.__stdin__.fileno(), termios.TCIFLUSH)

    def settle(self):
        """Drop what was typed, and go on dropping until no key came for QUIET seconds: the second tap of "a a" lands
        just after the first was answered, and must not answer the next request (owner, 2026-12-24)."""
        self.flush()
        while self.ready(self.QUIET):
            self.flush()


def _windows_vt():
    """Turn on ANSI processing (conhost needs it asked for). -> a function that puts the old mode back, or None."""
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.GetStdHandle.restype = wintypes.HANDLE
    k.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k.SetConsoleMode.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    handle, mode = k.GetStdHandle(-11), wintypes.DWORD()
    if not k.GetConsoleMode(handle, ctypes.byref(mode)):
        return None
    if not k.SetConsoleMode(handle, mode.value | 0x0001 | 0x0004):
        return None
    return lambda: k.SetConsoleMode(handle, mode.value)


def why_not(stream=None, env=None) -> str:
    """-> "" when this terminal can draw the index and give single keys, else why not, in plain words."""
    stream = sys.__stdout__ if stream is None else stream
    env = os.environ if env is None else env
    try:
        if env.get("FIELDKIT_INBOX_INDEX") == "off":
            return "FIELDKIT_INBOX_INDEX=off is set"
        if env.get("TERM") == "dumb":
            return "this terminal says it cannot draw (TERM=dumb)"
        if not (stream.isatty() and sys.__stdin__.isatty()):
            return "the input or the output is not a terminal"
        size = shutil.get_terminal_size()
        if size.columns < MIN_COLUMNS or size.lines < MIN_ROWS:
            return f"the window is smaller than {MIN_COLUMNS} columns by {MIN_ROWS} rows"
        if sys.platform == "win32":
            restore = _windows_vt()
            if restore is None:
                return "this console has no ANSI drawing (legacy console mode)"
            restore()
        else:
            import termios
            termios.tcgetattr(sys.__stdin__.fileno())
        return ""
    except Exception as ex:  # noqa: BLE001  any doubt: the numbered prompt works everywhere
        return f"the terminal could not be checked ({type(ex).__name__})"


def usable(stream=None, env=None) -> bool:
    """True when this terminal can draw the index and give single keys."""
    return not why_not(stream, env)


@contextlib.contextmanager
def screen(stream):
    """The alternate screen and single-key input; the terminal is put back whatever happens."""
    restore = None
    try:
        if sys.platform == "win32":
            restore = _windows_vt()
        else:
            import termios
            import tty
            fd = sys.__stdin__.fileno()
            old = termios.tcgetattr(fd)
            restore = lambda: termios.tcsetattr(fd, termios.TCSADRAIN, old)  # noqa: E731
            tty.setcbreak(fd)
        stream.write(ENTER_SCREEN)
        stream.flush()
        yield
    finally:
        stream.write(LEAVE_SCREEN)
        stream.flush()
        if restore:
            restore()


def clean(text) -> str:
    return "".join(c if c.isprintable() else " " for c in str(text))


def dead(key, live) -> str:
    """What a key that does nothing on this screen says; "" for a key in `live` (owner 2026-12-26: a dead key turned
    the page, or did nothing, without a word)."""
    if not key or key in live:
        return ""
    return f"[ {clean(key)} ] does nothing here. The keys that work are on the last line."


class InboxView:
    """`fk inbox list`: the open inbox items, by number. The keys are the same on every list (owner 2026-12-26)."""
    name, state, actions = "INBOX", "open", ("a", "f", "d", "p")
    keys, view_keys, result_keys = KEYS, VIEW_KEYS, RESULT_KEYS
    stays = False                    # True: what was answered stays on screen until a key
    empty = "INBOX: empty - nothing waits for the owner (this is one moment; a new request shows here when it comes, nothing needs doing now)"

    def entries(self, root):
        from . import review
        return sorted((e for e in review.entries(root) if e["type"] == "inbox"), key=lambda e: e["raw"]["n"],
                      reverse=True)

    def row(self, e):
        from .autopilot import inbox
        it = e["raw"]
        tags = ("[APPROVED, not done] " if it.get("approved") else "") +                ("[at the laptop] " if inbox.at_laptop(it) else "") +             (f"[choose 1-{len(it['options'])}] " if it.get("options") else "")
        return f"{it['n']:>3}  {aside_tag(e)}{tags}{clean(it.get('title', ''))}"

    def recorded(self, said):
        """The lines of the result page."""
        return said

    def detail(self, e):
        from . import inboxmsg
        from .autopilot import inbox
        return inbox.detail(e["raw"], here=True) if e["raw"].get("options") else inboxmsg.message(e["raw"], here=True)

    def confirm(self, new, left, running):
        """The page before a yes to all: how many, which ones, and which are left out and why."""
        rows = sum(e["type"] == "idea" and e["if_approve"].startswith("It becomes a new row") for e in new)
        out = [inboxmsg.PRESS + f"Press A again = YES to these {len(new)}. Any other key = NO.", "",
               *(f"  {e['ref']}  {clean(e['title'])}" for e in new), "",
               f"{running} command(s) will run, {rows} idea(s) become plan rows."]
        if left:
            out += ["", inboxmsg.HEAD + "LEFT OUT: OPEN EACH ONE AND DECIDE",
                    *(f"  {e['ref']}  {clean(e['title'])} ({e['aside']})" for e in left)]
        return out


def aside_tag(e) -> str:
    """The mark on a request that a yes to all leaves out: old, already built, already in the plan."""
    return f"[{e['aside']}] " if e.get("aside") else ""


def _added(e):
    """Sort key across both stores: the minute it was added, then its number."""
    raw = e["raw"]
    number = re.sub(r"\D", "", e["ref"])
    return str(raw.get("added") or raw.get("date") or "")[:16], e["type"], int(number or 0)


class ReviewView(InboxView):
    """`fk review` and `fk inbox`: parked ideas and inbox entries together, newest first, with the keys of every list.
    An idea has no 'done': `d` on one changes nothing and says so."""
    name, state = "REVIEW", "waiting"
    empty = "REVIEW: empty - nothing waits for the owner (this is one moment; a new request shows here when it comes, nothing needs doing now)"

    def __init__(self, root=None):
        self.root = root

    def entries(self, root):
        from . import review
        return sorted(review.entries(root), key=_added, reverse=True)

    def row(self, e):
        if e["type"] == "inbox":
            number = f"{e['raw']['n']:>3}  "
            return f"{e['ref']:>5}  {super().row(e)[len(number):]}"
        return f"{e['ref']:>5}  [idea] {aside_tag(e)}{clean(e['title'])}"

    def detail(self, e):
        from . import inboxmsg, review
        if e["type"] == "inbox":
            from .autopilot import inbox
            item = e["raw"]
            options = item.get("options")
            if options:
                keys = inbox.choice_keys(item, here=True)
                lines = inbox.decision(item, here=True, show_keys=False)
                text = " ".join([item["title"], item["why"], str(item.get("command") or ""),
                                 *(f"{option['label']} {option['result']}" for option in options)])
                return [inboxmsg.PRESS + "1. WHAT TO PRESS: " + keys, "", *lines, "",
                        inboxmsg.HEAD + "WORDS AND NAMED IDEAS", *inboxmsg.glossary(text, self.root),
                        f"   Source record: fk inbox show {item['n']}"]
            return inboxmsg.message(item, here=True, root=self.root)
        return review._item_lines(None, e, {}, self.root)


class OneView(ReviewView):
    """`fk review 679`, `fk inbox show 679`: this one request and no other. Nothing else can be answered here."""
    name, view_keys, result_keys = "ONE REQUEST", ONE_KEYS, ONE_RESULT_KEYS
    actions, stays = ("a", "p", "f"), True

    def __init__(self, root, ref):
        super().__init__(root)
        self.ref = ref
        self.empty = f"{ref} is answered. Nothing else was touched."

    def entries(self, root):
        return [e for e in super().entries(root) if e["ref"] == self.ref]

    def recorded(self, said):
        """The screen of one request closes after its answer: the answer and its time are read first (owner 2026-12-26:
        after `a` the screen was gone at once, and the person pressed `a` again at the shell)."""
        return [inboxmsg.HEAD + f"YOUR ANSWER IS RECORDED ({time.strftime('%Y-%m-%d %H:%M')}). PRESS ENTER TO LEAVE.",
                "", *said]


COL_W, MARGIN = 80, "  "


class Index:
    def __init__(self, key, out, root=None, size=None, flush=None, run=None, view=None):
        self.key, self.out, self.root, self.run = key, out, root, run
        self.view = view or InboxView()
        self.size = size or (lambda: tuple(shutil.get_terminal_size()))
        self.flush = flush or (lambda: None)
        self.sel = self.top = 0
        self.marked, self.results, self.log, self.note = set(), [], [], ""
        self.items = []
        self.load()

    # -- data

    def load(self):
        """What waits, newest first. The selection stays on the same item, else on the same row."""
        was = self.items[self.sel]["ref"] if self.items else None
        self.items = self.view.entries(self.root)
        refs = [e["ref"] for e in self.items]
        self.sel = refs.index(was) if was in refs else min(self.sel, max(0, len(refs) - 1))
        self.marked &= set(refs)

    def targets(self):
        return [e for e in self.items if e["ref"] in self.marked] or self.items[self.sel:self.sel + 1]

    def will_run(self, entries):
        from . import review
        return [e for e in entries if e["type"] == "inbox" and str(e["command"] or "").strip()
                and not review.left_to_owner(e["raw"]) and not e["words"]
                and review.runnable(str(e["command"]).strip())]

    # -- drawing

    def text(self, s):
        enc = getattr(self.out, "encoding", None) or "utf-8"
        return s.encode(enc, "replace").decode(enc, "replace")

    def footer(self, keys, width):
        try:
            "↑↓·".encode(getattr(self.out, "encoding", None) or "utf-8")
            sep = " · "
        except UnicodeEncodeError:
            keys, sep = [k.replace("↑↓", "Up/Down") for k in keys], " | "
        rows = []
        for k in keys:                                  # wrapped, never cut: every key stays on screen
            if rows and len(rows[-1]) + len(sep) + len(k) < width:
                rows[-1] += sep + k
            else:
                rows.append(k)
        return rows

    @staticmethod
    def col(width):
        """The content column: at most 80 cells, never the whole terminal (G15.50)."""
        return min(width, COL_W)

    def draw(self, body, foot, wrap=False):
        _, height = self.size()
        gap = max(0, height - len(foot) - sum(rows for _, rows, _ in body))
        from .ui import theme
        role = {True: "row_focus", "dim": "muted", **inboxmsg.PAINT.ROLE}

        col = self.col(self.size()[0])

        def label(s, r, pad=0):               # highlight only the words: one space each side, never to the screen edge
            s = self.text(s)
            if not s:
                return ""
            if r == "press":                  # the key letter sits in its own high-contrast box
                s = re.sub(r"\[ ([^\]]+) \]", lambda k: theme.sgr("key") + f" {k.group(1)} " + theme.sgr("press"), s, count=1)
            if r in ("body", "muted"):         # plain words: colour covers the words only
                return f"{MARGIN}{theme.sgr(r)}{s}\x1b[0m"
            s = s.strip()                      # the painted block hugs its words: no indent inside the colour
            return f"{MARGIN}{theme.sgr(r)} {s.ljust(pad)} \x1b[0m"
        lines = [label(s, role.get(lit, "body"), col - 4 if lit is True else 0) for s, _, lit in body]
        lines += [""] * gap
        if foot:
            lines.append(MARGIN + theme.sgr("muted") + "-" * (col - 2) + "\x1b[0m")
        lines += [label(f, "footer") for f in foot]
        lines = [ln + "\x1b[0m" if ln else ln for ln in lines]
        # autowrap only where a long command must stay one logical line, so that it copies whole
        self.out.write("\x1b[?7" + ("h" if wrap else "l") + "\x1b[H" + "\n".join(lines) + "\x1b[0m\n" + "\x1b[J")
        self.out.flush()

    def draw_list(self):
        width, height = self.size()
        foot = self.footer(self.view.keys, self.col(width) - 3)
        if self.note:
            note = self.note[:width - 1]
            foot = [note] + foot
        room = max(1, height - len(foot) - 2)
        self.top = max(min(self.top, self.sel), self.sel - room + 1, 0)
        head = f"{self.view.name}: {len(self.items)} {self.view.state}, newest first" +                (f", {len(self.marked)} marked" if self.marked else "")
        body = [(head[:self.col(width) - 3], 1, False), ("", 1, False)]
        for ln in alarm_lines()[:4]:        # G19.470: the standing alarm, the same three plain lines, on the first screen
            body.append((ln[:self.col(width) - 3], 1, False))
        for i in range(self.top, min(self.top + room, len(self.items))):
            e = self.items[i]
            row = f"{'>' if i == self.sel else ' '}{'*' if e['ref'] in self.marked else ' '} {self.view.row(e)}"
            body.append((row[:self.col(width) - 3], 1, i == self.sel))
        if not self.items:
            body.append(("Nothing waits for you. Press q.", 1, False))
        self.draw(body, foot)

    # -- the scrolled views

    def rows_of(self, line, width):
        return max(1, (len(line) - 1) // width + 1)

    def page(self, lines, top, keys, dim=()):
        """Draw `lines` from `top`. -> how many lines fit."""
        width, height = self.size()
        foot = self.footer(keys, self.col(width) - 3)
        if self.note:
            note = self.note[:width - 1]
            foot = [note] + foot
        room, body, used = height - len(foot) - 1, [], 0
        pin = 0
        while pin < len(lines) and lines[pin][:1] == inboxmsg.PIN:      # the "where am I" lines never scroll away
            style, text = inboxmsg.strip(lines[pin])
            rows = self.rows_of(text, width)
            body.append((text, rows, style))
            used += rows
            pin += 1
        top = max(top, pin)
        for line in lines[top:]:
            rows = self.rows_of(inboxmsg.strip(line)[1], self.col(width) - 3)
            if body and used + rows > room:
                break
            style, text = inboxmsg.strip(line)
            body.append((text, rows, style or ("dim" if line in dim else False)))
            used += rows
        fit = len(body) - pin
        if top + fit < len(lines):
            foot = ["-- more below --"] + foot
        self.draw(body, foot, wrap=True)
        return fit

    def wrapped(self, lines, keep=()):
        """Prose is wrapped at words; a line in `keep` (a command to copy) is left whole."""
        width = max(20, self.col(self.size()[0]) - 3)
        out = []
        for line in lines:
            mark = line[:1] if line[:1] in inboxmsg.MARKS else ""
            line = clean(line[len(mark):])
            if len(line) <= width or line in keep:
                out.append(mark + line)
            else:
                out += [mark + w for w in textwrap.wrap(line, width, break_on_hyphens=False) or [""]]
        return out

    def scroll(self, key, top, fit, total):
        step = {"up": -1, "k": -1, "down": 1, "j": 1, "pgup": -fit, "b": -fit, "pgdn": fit, " ": fit,
                "home": -total, "end": total}.get(key, 0)
        if key == "end":
            return max(0, total - fit)
        if step > 0 and top + fit >= total:
            return top
        return max(0, min(total - 1, top + step))

    def read(self):
        """The full item. An action key acts on it; q or Esc goes back to the same place in the list."""
        e = self.items[self.sel]
        command = clean(e["command"] or "")
        top = 0
        options = {o["key"]: o for o in e["raw"].get("options") or ()} if e["type"] == "inbox" else {}
        chosen = next((o for o in options.values() if o.get("recommended")), None)
        while True:
            lines = self.wrapped(self.checked(e), keep={command})
            fit = self.page(lines, top, self.choice_keys(options) if options else self.view.view_keys)
            k = self.key().replace("A", "a")          # one request is open: `A`, `a` and `A A` are the same one yes
            self.note = ""
            if k in ("q", "Q", "esc", "quit", "backspace"):
                return
            if k in options or (k == "enter" and chosen):        # a decision: one key answers it (owner, 2026-12-11)
                return self.decide("a", [e], words=(options.get(k) or chosen)["key"])
            if k in self.view.actions and not (options and k == "a"):
                return self.act(k, [e])
            self.note = dead(k, MOVES)
            top = self.scroll(k, top, fit, len(lines))

    def checked(self, e) -> list:
        """The item's page; an old or already built one says so first, under the pinned lines."""
        shown = list(self.view.detail(e))
        if e.get("aside"):
            shown.insert(sum(x[:1] == inboxmsg.PIN for x in shown), inboxmsg.HEAD + f"CHECK FIRST: {e['aside']}")
        return shown

    def choice_keys(self, options):
        rec = next((o["key"] for o in options.values() if o.get("recommended")), "")
        return (f"{'/'.join(options)} choose", *((f"Enter = {rec} (recommended)",) if rec else ()), "↑↓ scroll",
                "f drop it", "q later")

    def show_result(self, said, commands, dim=()):
        top = 0
        self.flush()
        while True:
            lines = self.wrapped(said, keep=commands)
            fit = self.page(lines, top, self.view.result_keys, dim)
            k = self.key()
            self.note = dead(k, (*MOVES, *LEAVES))
            if k in LEAVES:
                return
            top = self.scroll(k, top, fit, len(lines))

    # -- decisions

    def ask_words(self, e):
        words = ""
        while True:
            self.note = f"{e['ref']} needs your words, then Enter (Esc cancels): {words}"[-(self.size()[0] - 1):]
            self.draw_list()
            k = self.key()
            if k in ("esc", "quit"):
                self.note = ""
                return None
            if k == "enter":
                self.note = ""
                return words.strip() or None
            if k == "backspace":
                words = words[:-1]
            elif len(k) == 1 and k.isprintable():
                words += k

    def act(self, action, targets):
        """An action key on the selected or marked requests. `d` (done) is for a job only: an idea is built (a) or
        forgotten (f), and `d` never forgets it."""
        idea = next((e for e in targets if e["type"] == "idea"), None)
        if action == "d" and idea:
            self.note = f"{idea['ref']} is an idea: a = build it, f = forget it. Nothing changed."
            return
        self.decide(action, targets)

    def stays_on(self, action, targets, said, commands) -> bool:
        """True when what happened stays on screen until a key: the answer of one request, an approved idea, or a
        command to read or copy."""
        if self.view.stays and said:
            return True
        if action == "a" and any(t["type"] == "idea" for t in targets):
            return True
        return any(command and command in line for command in commands for line in said)

    def decide(self, action, targets, words=""):
        """`words`: the answer already chosen (a decision's option key), so nothing is asked."""
        from . import ideas, review
        if action == "p":                                           # keep waiting: review.answer changes nothing either
            self.marked.clear()
            self.note = "Kept waiting; nothing changed."
            return
        if action == "a" and len(targets) == 1 and targets[0]["words"] and not words:
            words = self.ask_words(targets[0])
            if words is None:
                self.note = "Nothing changed."
                return
        said, commands, dim = [], set(), set()

        def say(message):
            parts = [clean(p) for p in str(message).split("\n")]
            if not said:
                self.out.write("\x1b[?7h\n" + "-" * 40 + "\n")     # a rule, never a screen wipe
            said.extend(parts)
            self.out.write(self.text("\n".join(parts)) + "\n")      # shown at once: a command may take minutes
            self.out.flush()

        for shown in targets:
            ref = shown["ref"]
            now = next((e for e in self.view.entries(self.root) if e["ref"] == ref), None)
            if now is None:
                say(f"{ref} is already closed.")
                continue
            if action == "a" and now["command"] != shown["command"]:
                say(f"{ref} NOT approved: its command changed since you saw it. Read it again.")
                continue
            command = clean(now["command"] or "")
            if command and action != "d":
                commands.add(command)
            try:
                res = review.apply([now], action, words, self.root, say=say, run=self.run)
            except ideas.Refused as ex:
                say(f"{ref} not answered: {ex}")
                continue
            self.results += res
            for r in res:
                if r.get("brief"):
                    line = clean(f"brief: {r['brief']}")          # apply said it: shown whole, dimmed
                    commands.add(line)
                    dim.add(line)
        self.marked.clear()
        self.log += said
        self.load()
        if self.stays_on(action, targets, said, commands):
            self.show_result(self.view.recorded(said), commands, dim)       # what happened, in words, until Enter
            self.note = ""
        else:
            self.flush()
            self.note = said[0] if len(targets) == 1 and said else f"{len(targets)} item(s) answered; the list is up to date."

    def approve_all(self):
        """`A A` on the main screen is a yes to all, tapped as fast as a person likes (owner, 2026-12-24): the second tap
        is the yes, so no key is dropped before it. Only new requests are in it; an old or already built one is read and
        answered by itself."""
        new, left = [e for e in self.items if not e.get("aside")], [e for e in self.items if e.get("aside")]
        if not new:
            self.note = "Nothing new to approve together. Open each one with Enter and decide."
            return
        yes = self.says_yes(self.view.confirm(new, left, len(self.will_run(new))))
        self.note = "Nothing changed."
        if yes:
            self.decide("a", new)

    def says_yes(self, lines) -> bool:
        """Show `lines`; True on `A` or `y`. The arrows scroll; every other key means no."""
        top = 0
        while True:
            shown = self.wrapped(lines)
            fit = self.page(shown, top, CONFIRM_KEYS)
            k = self.key()
            if k in ("up", "down", "pgup", "pgdn"):
                top = self.scroll(k, top, fit, len(shown))
            elif k != "resize":
                return k in ("y", "Y", "A")

    def read_one(self):
        """Read and answer the one request, then end: the list never opens."""
        if self.items:
            self.read()
            self.flush()                        # the last taps must not reach the shell as a new command

    def loop(self):
        while True:
            self.draw_list()
            k = self.key()
            if k == "resize":
                continue
            self.note = ""
            if k in ("q", "Q", "esc", "quit"):
                return self.results
            if not self.items:
                continue
            self.note = dead(k, (*LIST_KEYS, *self.view.actions))
            last, page = len(self.items) - 1, max(1, self.size()[1] - 5)
            step = {"up": -1, "k": -1, "down": 1, "j": 1, "pgup": -page, "pgdn": page, "home": -last, "end": last}
            if k in step:
                self.sel = max(0, min(last, self.sel + step[k]))
            elif k == "enter":
                self.read()
            elif k == " ":
                self.marked ^= {self.items[self.sel]["ref"]}
                self.sel = min(last, self.sel + 1)
            elif k in self.view.actions:
                self.act(k, self.targets())
            elif k == "A":
                self.approve_all()


def run(root=None, say=print, view=None, intro=(), only=None) -> list:
    """The index on the real terminal. The caller has checked that a person sits at it. -> review.apply's results.
    `only`: the ref of one request; it is read, answered and the screen closes, without the list ever opening.
    `intro`: lines the owner reads before the list (what the harness accepted by itself)."""
    keys, out = Keyboard(), sys.__stdout__
    index = None
    try:
        with screen(out):
            index = Index(keys, out, root=root, flush=keys.settle,
                          view=OneView(root, only) if only else view)
            if intro:
                index.show_result([clean(x) for x in intro], set())
            index.read_one() if only else index.loop()
    except KeyboardInterrupt:
        pass
    if index is None:
        return []
    for line in [*intro, *index.log]:           # what was decided and any command to copy stay after the screen closes
        say(line)
    from . import review
    review.write_page(root)
    say(f"{len(index.items)} item(s) still {index.view.state}." if index.items else index.view.empty)
    return index.results
