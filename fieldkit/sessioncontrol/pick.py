"""The full-screen picker of `fk session.control`: a table, the pink line, arrow keys.

The key reading, the escape-sequence table and the pink bar (bold black on light pink, colour 218) are copied from the
AI cleaning tool (Gorilla.Toolbox/Ai.Cleaning.tool/Ai.providers.paths/ai_cleaner_pick.py and ai_cleaner_screen.py),
not imported from it, so this copy runs on its own.

    Up / Down   move            Left / Right   more columns / the other actions        Space   mark or unmark
    A           mark all/none   F              filter (type a word, Enter)             Enter   actions for the marked rows
    Esc or Q    leave

Standard library and fieldkit.ui.theme only."""
from __future__ import annotations

import os
import shutil
import sys

from ..ui import theme

WIN_KEYS = {"H": "up", "P": "down", "K": "left", "M": "right", "I": "pgup", "Q": "pgdn", "G": "home", "O": "end"}
ESC_KEYS = {"[A": "up", "[B": "down", "[C": "right", "[D": "left", "[5~": "pgup", "[6~": "pgdn", "[H": "home",
            "[F": "end", "OA": "up", "OB": "down", "OC": "right", "OD": "left"}
BAR = theme.sgr("row_focus")      # the shared theme role, never a raw colour code
OFF = "\x1b[0m"
PAGES = (("state", "agent", "machine", "name", "project", "age"),
         ("state", "agent", "conversation", "session", "provider", "visible"))
WIDTH = {"state": 11, "agent": 17, "machine": 12, "name": 30, "project": 20, "age": 5, "conversation": 36,
         "session": 36, "provider": 12, "visible": 8}
ACTIONS = ("Stop", "Pause", "Resume", "Restart", "Clear context", "Read last lines", "Copy ids")
VERB = {"Stop": "stop", "Pause": "pause", "Resume": "resume", "Restart": "restart", "Clear context": "clear",
        "Read last lines": "read", "Copy ids": "copy"}


def interactive():
    if os.environ.get("SESSION_CONTROL_TYPED"):
        return False
    if not all(hasattr(s, "isatty") and s.isatty() for s in (sys.stdin, sys.stdout)):
        return False
    try:
        import msvcrt  # noqa: F401
    except ImportError:
        try:
            import termios  # noqa: F401
            import tty  # noqa: F401
        except ImportError:
            return False
    return True


def _plain(ch):
    if ch == "\x03":
        raise KeyboardInterrupt
    return {"\r": "enter", "\n": "enter", " ": "space", "\x1b": "esc", "\x7f": "back", "\x08": "back"}.get(
        ch, ch if len(ch) == 1 else None)


def read_key():
    """One key press as a name: up down left right pgup pgdn home end space enter esc back, or the character."""
    if os.name == "nt":
        import msvcrt
        ch = msvcrt.getwch()
        return WIN_KEYS.get(msvcrt.getwch()) if ch in ("\x00", "\xe0") else _plain(ch)
    import select
    import termios
    import tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        ch = os.read(fd, 1).decode("utf-8", "replace")
        if ch != "\x1b":
            return _plain(ch)
        seq = ""
        while select.select([fd], [], [], 0.05)[0] and len(seq) < 4:
            seq += os.read(fd, 1).decode("utf-8", "replace")
            if seq in ESC_KEYS:
                return ESC_KEYS[seq]
        return "esc" if not seq else ESC_KEYS.get(seq)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def cell(row, col):
    v = row.get(col, "")
    v = ("visible" if v else "headless") if col == "visible" else str(v if v is not None else "")
    w = WIDTH[col]
    return (v[: w - 1] + "…" if len(v) > w else v).ljust(w)


class Picker:
    """The state of the screen; `key(name)` is the only thing that changes it, so a test feeds it fake keys."""

    def __init__(self, rows):
        self.all = list(rows)
        self.filter = ""
        self.cur = 0
        self.marked = set()
        self.page = 0
        self.mode = "list"            # list | actions | confirm | filter
        self.action = 0
        self.typed = ""
        self.note = ""
        self.result = None            # (verb, [rows]) when a choice is final; "quit" to leave

    @property
    def rows(self):
        f = self.filter.casefold()
        return [r for r in self.all if not f or f in " ".join(str(r.get(c, "")) for c in
                                                              ("agent", "machine", "project", "name")).casefold()]

    def chosen(self):
        rows = self.rows
        picked = [r for r in rows if self.rid(r) in self.marked]
        return picked or ([rows[self.cur]] if rows else [])

    @staticmethod
    def rid(r):
        return (r.get("machine"), r.get("conversation") or r.get("name"))

    def key(self, k):
        n = len(self.rows)
        if self.mode == "filter":
            if k == "enter":
                self.filter, self.mode, self.cur = self.typed, "list", 0
            elif k == "esc":
                self.mode = "list"
            elif k == "back":
                self.typed = self.typed[:-1]
            elif k and len(k) == 1:
                self.typed += k
            elif k == "space":
                self.typed += " "
            return
        if self.mode == "confirm":
            if k in ("y", "enter"):
                self.result = (VERB[ACTIONS[self.action]], self.chosen())
            else:
                self.mode, self.note = "actions", "nothing done"
            return
        if self.mode == "actions":
            if k == "left":
                self.action = (self.action - 1) % len(ACTIONS)
            elif k == "right":
                self.action = (self.action + 1) % len(ACTIONS)
            elif k in ("esc", "q"):
                self.mode = "list"
            elif k == "enter":
                picked = self.chosen()
                if len(picked) > 1 and VERB[ACTIONS[self.action]] not in ("read", "copy"):
                    self.mode = "confirm"
                else:
                    self.result = (VERB[ACTIONS[self.action]], picked)
            return
        if k == "up":
            self.cur = max(0, self.cur - 1)
        elif k == "down":
            self.cur = min(max(n - 1, 0), self.cur + 1)
        elif k == "home":
            self.cur = 0
        elif k == "end":
            self.cur = max(n - 1, 0)
        elif k == "pgup":
            self.cur = max(0, self.cur - 10)
        elif k == "pgdn":
            self.cur = min(max(n - 1, 0), self.cur + 10)
        elif k == "left":
            self.page = (self.page - 1) % len(PAGES)
        elif k == "right":
            self.page = (self.page + 1) % len(PAGES)
        elif k == "space" and n:
            self.marked ^= {self.rid(self.rows[self.cur])}
            self.cur = min(n - 1, self.cur + 1)
        elif k == "a":
            ids = {self.rid(r) for r in self.rows}
            self.marked = set() if ids <= self.marked else self.marked | ids
        elif k == "f":
            self.mode, self.typed = "filter", self.filter
        elif k == "enter" and n:
            self.mode, self.note = "actions", ""
        elif k in ("esc", "q"):
            self.result = ("quit", [])

    def render(self, cols=100, lines=24):
        cols_now = PAGES[self.page]
        out = ["session control   (page %d of %d: Left/Right)   filter: %s" % (self.page + 1, len(PAGES),
                                                                               self.filter or "-"),
               "  " + " ".join(c.upper().ljust(WIDTH[c]) for c in cols_now)]
        rows = self.rows
        room = max(3, lines - 6)
        top = min(max(0, self.cur - room + 1), max(0, len(rows) - room))
        for i, r in enumerate(rows[top: top + room], top):
            mark = "[x]" if self.rid(r) in self.marked else "[ ]"
            line = (mark + " " + " ".join(cell(r, c) for c in cols_now))[: cols - 1]
            out.append(BAR + line.ljust(cols - 1) + OFF if i == self.cur and self.mode == "list" else line)
        out.append("")
        out.append(f"{len(self.marked)} marked of {len(rows)}   Space mark  A all  F filter  Enter actions  Esc leave")
        if self.mode == "actions":
            out.append(" ".join(BAR + f"[{a}]" + OFF if i == self.action else f"[{a}]" for i, a in enumerate(ACTIONS)))
        elif self.mode == "confirm":
            out.append(f"{ACTIONS[self.action]} {len(self.chosen())} sessions? y = yes, anything else = no")
        elif self.mode == "filter":
            out.append(f"filter by agent, machine, project or name: {self.typed}_")
        else:
            out.append(self.note)
        return out


def _drop_typed(read):
    """A key pressed before the list stood there chooses nothing."""
    if read is read_key:
        from fieldkit import asking
        asking.flush_typed()


def run(rows, load=None, perform=None, read=read_key, write=None, size=None):
    """Show the picker until the person leaves. `perform(verb, rows)` -> a plain line; `load()` -> fresh rows."""
    _drop_typed(read)
    write = write or (lambda s: (sys.stdout.write(s), sys.stdout.flush()))
    size = size or (lambda: tuple(shutil.get_terminal_size((100, 24))))
    st = Picker(rows)
    write("\x1b[?1049h\x1b[?25l")
    try:
        while True:
            cols, lines = size()
            frame = st.render(cols, lines)
            frame += [""] * max(0, lines - len(frame))       # old rows are overwritten, the screen is never wiped
            write("\x1b[H" + "".join(row + "\x1b[K\r\n" for row in frame[:lines - 1]) + (frame[lines - 1] if len(frame) >= lines else "") + "\x1b[K")
            st.key(read())
            if st.result:
                verb, picked = st.result
                st.result = None
                if verb == "quit":
                    return
                st.note = perform(verb, picked) if perform else ""
                st.mode, st.marked = "list", set()
                if load:
                    st.all = load()
    finally:
        write("\x1b[?25h\x1b[?1049l")
