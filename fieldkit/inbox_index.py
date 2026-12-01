"""`fk inbox` at a person's own terminal: a full-screen index, like aerc, NeoMutt or Alpine (owner, 2026-12-01).

The old numbered prompt only offered approve-all at the end of a list that had scrolled away. Here: newest first, one line
per item, arrows or j/k, Enter reads one, q/Esc comes back to the same place. Every decision goes through review.apply.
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

MIN_COLUMNS, MIN_ROWS = 40, 10
ENTER_SCREEN, LEAVE_SCREEN = "\x1b[?1049h\x1b[?25l", "\x1b[0m\x1b[?7h\x1b[?25h\x1b[?1049l"
KEYS = ("↑↓ select", "Enter read", "a approve", "f forget", "d done", "Space mark", "A approve all", "q quit")
VIEW_KEYS = ("↑↓ scroll", "PgUp/PgDn page", "a approve", "f forget", "d done", "q/Esc back")
RESULT_KEYS = ("↑↓ scroll", "PgUp/PgDn page", "q/Esc back to the list")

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


class Keyboard:
    """The real keys. flush() drops what was typed while a command ran, so it cannot answer the next item."""

    def __init__(self):
        self.pending = []

    def __call__(self) -> str:
        if sys.platform == "win32":
            import msvcrt
            return windows_key(msvcrt.getwch)
        while not self.pending:
            data = os.read(sys.__stdin__.fileno(), 64)
            if not data:
                return "quit"
            self.pending = parse(data.decode("utf-8", "replace"))
        return self.pending.pop(0)

    def flush(self):
        self.pending = []
        if sys.platform == "win32":
            import msvcrt
            while msvcrt.kbhit():
                msvcrt.getwch()
        else:
            import termios
            termios.tcflush(sys.__stdin__.fileno(), termios.TCIFLUSH)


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


def usable(stream=None, env=None) -> bool:
    """True when this terminal can draw the index and give single keys."""
    stream = sys.__stdout__ if stream is None else stream
    env = os.environ if env is None else env
    try:
        if env.get("FIELDKIT_INBOX_INDEX") == "off" or env.get("TERM") == "dumb":
            return False
        if not (stream.isatty() and sys.__stdin__.isatty()):
            return False
        size = shutil.get_terminal_size()
        if size.columns < MIN_COLUMNS or size.lines < MIN_ROWS:
            return False
        if sys.platform == "win32":
            restore = _windows_vt()
            if restore is None:
                return False
            restore()
        else:
            import termios
            termios.tcgetattr(sys.__stdin__.fileno())
        return True
    except Exception:  # noqa: BLE001  any doubt: the numbered prompt works everywhere
        return False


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


class Index:
    def __init__(self, key, out, root=None, size=None, flush=None, run=None):
        self.key, self.out, self.root, self.run = key, out, root, run
        self.size = size or (lambda: tuple(shutil.get_terminal_size()))
        self.flush = flush or (lambda: None)
        self.sel = self.top = 0
        self.marked, self.results, self.log, self.note = set(), [], [], ""
        self.items = []
        self.load()

    # -- data

    def load(self):
        """Open items, newest first. The selection stays on the same item, else on the same row."""
        from . import review
        was = self.items[self.sel]["n"] if self.items else None
        self.items = sorted((e["raw"] for e in review.entries(self.root) if e["type"] == "inbox"),
                            key=lambda it: it["n"], reverse=True)
        numbers = [it["n"] for it in self.items]
        self.sel = numbers.index(was) if was in numbers else min(self.sel, max(0, len(numbers) - 1))
        self.marked &= set(numbers)

    def targets(self):
        return [it for it in self.items if it["n"] in self.marked] or self.items[self.sel:self.sel + 1]

    def will_run(self, items):
        from . import review
        return [it for it in items if str(it.get("command") or "").strip() and not review.left_to_owner(it)
                and not review.needs_words(it) and review.runnable(str(it["command"]).strip())]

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

    def draw(self, body, foot, wrap=False):
        _, height = self.size()
        gap = max(0, height - len(foot) - sum(rows for _, rows, _ in body))
        lines = [(f"\x1b[7m{self.text(s)}\x1b[0m" if lit else self.text(s)) + "\x1b[K" for s, _, lit in body]
        lines += ["\x1b[K"] * gap + [self.text(f) + "\x1b[K" for f in foot]
        # autowrap only where a long command must stay one logical line, so that it copies whole
        self.out.write("\x1b[?7" + ("h" if wrap else "l") + "\x1b[H" + "\n".join(lines) + "\x1b[J")
        self.out.flush()

    def draw_list(self):
        from .autopilot import inbox
        width, height = self.size()
        foot = self.footer(KEYS, width)
        if self.note:
            foot = [self.note[:width - 1]] + foot
        room = max(1, height - len(foot) - 2)
        self.top = max(min(self.top, self.sel), self.sel - room + 1, 0)
        head = f"INBOX: {len(self.items)} open, newest first" + (f", {len(self.marked)} marked" if self.marked else "")
        body = [(head[:width - 1], 1, False), ("", 1, False)]
        for i in range(self.top, min(self.top + room, len(self.items))):
            it = self.items[i]
            tags = ("[APPROVED, not done] " if it.get("approved") else "") + \
                   ("[at the laptop] " if inbox.at_laptop(it) else "")
            row = f"{'>' if i == self.sel else ' '}{'*' if it['n'] in self.marked else ' '} {it['n']:>3}  " \
                  f"{tags}{clean(it.get('title', ''))}"
            body.append((row[:width - 1], 1, i == self.sel))
        if not self.items:
            body.append(("Nothing waits for you. Press q.", 1, False))
        self.draw(body, foot)

    # -- the scrolled views

    def rows_of(self, line, width):
        return max(1, (len(line) - 1) // width + 1)

    def page(self, lines, top, keys, commands=()):
        """Draw `lines` from `top`. -> how many lines fit."""
        width, height = self.size()
        foot = self.footer(keys, width)
        if self.note:
            foot = [self.note[:width - 1]] + foot
        room, body, used = height - len(foot) - 1, [], 0
        for line in lines[top:]:
            rows = self.rows_of(line, width)
            if body and used + rows > room:
                break
            body.append((line, rows, False))
            used += rows
        fit = len(body)
        if top + fit < len(lines):
            foot = ["-- more below --"] + foot
        self.draw(body, foot, wrap=True)
        return fit

    def wrapped(self, lines, keep=()):
        """Prose is wrapped at words; a line in `keep` (a command to copy) is left whole."""
        width = max(20, self.size()[0] - 1)
        out = []
        for line in lines:
            line = clean(line)
            if len(line) <= width or line in keep:
                out.append(line)
            else:
                out += textwrap.wrap(line, width, break_on_hyphens=False) or [""]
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
        """The full item. a/f/d act on it; q or Esc goes back to the same place in the list."""
        from .autopilot import inbox
        it = self.items[self.sel]
        command = clean(it.get("command") or "")
        top = 0
        while True:
            lines = self.wrapped(inbox.detail(it, here=True), keep={command})
            fit = self.page(lines, top, VIEW_KEYS)
            k = self.key()
            if k in ("q", "Q", "esc", "quit", "backspace"):
                return
            if k in ("a", "f", "d"):
                return self.decide(k, [it])
            top = self.scroll(k, top, fit, len(lines))

    def show_result(self, said, commands):
        top = 0
        self.flush()
        while True:
            lines = self.wrapped(said, keep=commands)
            fit = self.page(lines, top, RESULT_KEYS)
            k = self.key()
            if k in ("q", "Q", "esc", "quit", "enter"):
                return
            top = self.scroll(k, top, fit, len(lines))

    # -- decisions

    def ask_words(self, it):
        words = ""
        while True:
            self.note = f"#{it['n']} needs your words, then Enter (Esc cancels): {words}"[-(self.size()[0] - 1):]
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

    def decide(self, action, targets):
        from . import review
        words = ""
        if action == "a" and len(targets) == 1 and review.needs_words(targets[0]):
            words = self.ask_words(targets[0])
            if words is None:
                self.note = "Nothing changed."
                return
        said, commands = [], set()

        def say(message):
            parts = [clean(p) for p in str(message).split("\n")]
            if not said:
                self.out.write("\x1b[H\x1b[2J\x1b[?7h")
            said.extend(parts)
            self.out.write(self.text("\n".join(parts)) + "\n")      # shown at once: a command may take minutes
            self.out.flush()

        for shown in targets:
            now = {e["raw"]["n"]: e for e in review.entries(self.root) if e["type"] == "inbox"}.get(shown["n"])
            if now is None:
                say(f"#{shown['n']} is already closed.")
                continue
            if action == "a" and now["raw"].get("command") != shown.get("command"):
                say(f"#{shown['n']} NOT approved: its command changed since you saw it. Read it again.")
                continue
            command = clean(now["raw"].get("command") or "")
            commands.add(command)
            if action == "d":
                commands.discard(command)
            self.results += review.apply([now], action, words, self.root, say=say, run=self.run)
        self.marked.clear()
        self.log += said
        self.load()
        if any(command and command in line for command in commands for line in said):
            self.show_result(said, commands)                        # a command ran or is to be copied: stay and read it
            self.note = ""
        else:
            self.flush()
            self.note = said[0] if len(targets) == 1 and said else f"{len(targets)} item(s) answered; the list is up to date."

    def approve_all(self):
        everything = list(self.items)
        running = len(self.will_run(everything))
        self.note = f"Approve all {len(everything)}? {running} command(s) will run. y = yes"
        self.draw_list()
        self.flush()
        answer = self.key()
        self.note = ""
        if answer in ("y", "Y"):
            self.decide("a", everything)
        else:
            self.note = "Nothing changed."

    def loop(self):
        while True:
            self.draw_list()
            k = self.key()
            self.note = ""
            if k in ("q", "Q", "esc", "quit"):
                return self.results
            if not self.items:
                continue
            last, page = len(self.items) - 1, max(1, self.size()[1] - 5)
            step = {"up": -1, "k": -1, "down": 1, "j": 1, "pgup": -page, "pgdn": page, "home": -last, "end": last}
            if k in step:
                self.sel = max(0, min(last, self.sel + step[k]))
            elif k == "enter":
                self.read()
            elif k == " ":
                self.marked ^= {self.items[self.sel]["n"]}
                self.sel = min(last, self.sel + 1)
            elif k in ("a", "f", "d"):
                self.decide(k, self.targets())
            elif k == "A":
                self.approve_all()


def run(root=None, say=print) -> list:
    """The index on the real terminal. The caller has checked that a person sits at it. -> review.apply's results."""
    keys, out = Keyboard(), sys.__stdout__
    index = None
    try:
        with screen(out):
            index = Index(keys, out, root=root, flush=keys.flush)
            index.loop()
    except KeyboardInterrupt:
        pass
    if index is None:
        return []
    for line in index.log:                      # what was decided and any command to copy stay after the screen closes
        say(line)
    from . import review
    review.write_page(root)
    say(f"{len(index.items)} item(s) still open." if index.items else "INBOX: empty - nothing waits for the owner")
    return index.results
