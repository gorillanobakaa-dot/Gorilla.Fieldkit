# -*- coding: utf-8 -*-
r"""A long list you move through with the keyboard instead of typing numbers you have to remember.

    Up / Down        move one line          Page Up / Page Down   move one screen
    Home / End       first / last line      Space                 mark or unmark this line (on a heading: every line under it)
    A                mark all / none        Right / Left          more / less about this line
    Enter            go on with what is marked (nothing marked: this line)
    Esc or Q         back, nothing chosen

The bottom of the screen always counts: how many are marked, of how many, and how much space that is; and it
shows the FULL path of the line you are on, so nothing is chosen by a shortened name. A line that cannot be
chosen is shown with the reason and cannot be marked.

Only on a real keyboard screen (Windows console, Linux or macOS terminal). Everywhere else the cleaner asks for
numbers, as before. AI_CLEANER_TYPED=1 asks for numbers on a keyboard screen too.

Standard library only."""

import os
import shutil
import sys

WIN_KEYS = {"H": "up", "P": "down", "K": "left", "M": "right", "I": "pgup", "Q": "pgdn", "G": "home", "O": "end"}
ESC_KEYS = {"[A": "up", "[B": "down", "[C": "right", "[D": "left", "[5~": "pgup", "[6~": "pgdn", "[H": "home",
            "[F": "end", "[1~": "home", "[4~": "end", "[7~": "home", "[8~": "end", "OA": "up", "OB": "down",
            "OC": "right", "OD": "left", "OH": "home", "OF": "end"}


def interactive():
    """True when the arrow keys can be read one at a time here."""
    if os.environ.get("AI_CLEANER_TYPED"):
        return False
    for s in (sys.stdin, sys.stdout):
        if not (hasattr(s, "isatty") and s.isatty()):
            return False
    try:
        if os.name == "nt":
            import msvcrt  # noqa: F401
        else:
            import termios  # noqa: F401
            import tty  # noqa: F401
    except ImportError:
        return False
    return True


def _plain(ch):
    if ch == "\x03":
        raise KeyboardInterrupt
    if ch in ("\r", "\n"):
        return "enter"
    if ch == " ":
        return "space"
    if ch == "\x1b":
        return "esc"
    return ch.lower() if len(ch) == 1 else None


def read_key():
    """One key press, as a name: up, down, left, right, pgup, pgdn, home, end, space, enter, esc or a letter."""
    if os.name == "nt":
        import msvcrt
        ch = msvcrt.getwch()
        if ch in ("\x00", "\xe0"):
            return WIN_KEYS.get(msvcrt.getwch())
        return _plain(ch)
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


def human(n):
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return ("%d %s" % (n, unit)) if unit == "B" else ("%.1f %s" % (n, unit))
        n /= 1024


def _cut(text, width):
    """Fit one line; the END of a path is kept, because that is the part that says what it is."""
    if len(text) <= width:
        return text
    return "..." + text[-(width - 3):] if width > 3 else text[:width]


def _wrap(text, width):
    out = []
    while len(text) > width:
        out.append(text[:width])
        text = "  " + text[width:]
    return out + [text]


class Pick:
    """The list and what is marked. rows: dicts with kind ("head" or "item"), text, size (bytes), detail (list
    of full lines: paths, status, what you lose) and lock (the reason it cannot be chosen, or "")."""

    def __init__(self, rows):
        self.note = ""
        self.rows = rows
        self.free = [k for k, r in enumerate(rows) if r.get("kind", "item") == "item" and not r.get("lock")]
        # A (all) takes only what comes back by itself or is temporary; conversations, settings and the like are
        # chosen on purpose, with Space on their own heading or line
        self.safe = [k for k in self.free if rows[k].get("risk") != "lose"]
        self.tagw = max([len(r.get("tag") or "") for r in rows] or [0])
        self.kids = {}                      # a heading -> the lines under it that can be chosen (Space takes all)
        head = None
        for k, r in enumerate(rows):
            if r.get("kind", "item") == "head":
                head = k
                self.kids[k] = []
            elif head is not None and k in self.free:
                self.kids[head].append(k)
        self.items = [k for k, r in enumerate(rows) if r.get("kind", "item") == "item" or self.kids.get(k)]
        self.cur = self.items[0] if self.items else 0
        self.marked = set()
        self.top = 0
        self.page = 10
        self.more = False

    def _move(self, step):
        if not self.items:
            return
        at = self.items.index(self.cur)
        self.cur = self.items[max(0, min(len(self.items) - 1, at + step))]
        self.more = False

    def key(self, k):
        """One key; returns "done", "back" or None (keep going)."""
        if k == "up":
            self._move(-1)
        elif k == "down":
            self._move(1)
        elif k == "pgup":
            self._move(-self.page)
        elif k == "pgdn":
            self._move(self.page)
        elif k == "home":
            self._move(-len(self.items))
        elif k == "end":
            self._move(len(self.items))
        elif k == "right":
            self.more = True
        elif k == "left":
            self.more = False
        elif k == "space":
            if self.kids.get(self.cur):                     # a heading: all its lines, or none
                kids = set(self.kids[self.cur])
                self.marked = (self.marked - kids) if kids <= self.marked else (self.marked | kids)
            elif self.cur in self.free:
                self.marked ^= {self.cur}
            self._move(1)
        elif k in ("c", "o"):                               # copy the path / show it in the file manager
            return "copy" if k == "c" else "open"
        elif k == "a":
            self.marked = set() if self.marked >= set(self.safe) else (self.marked | set(self.safe))
            if self.marked and len(self.safe) < len(self.free):
                return "safe"
        elif k == "enter":
            if not self.marked and self.cur in self.free:
                self.marked = {self.cur}
            elif not self.marked and self.kids.get(self.cur):
                self.marked = set(self.kids[self.cur])
            return "done" if self.marked else None
        elif k in ("esc", "q"):
            return "back"
        return None

    def path(self):
        """The full path of the line the cursor is on (or None for a heading)."""
        r = self.rows[self.cur] if self.rows else {}
        if r.get("path"):
            return r["path"]
        if r.get("kind", "item") == "head":
            return None
        d = r.get("detail") or []
        return d[0] if d else r.get("text")

    def chosen(self):
        """The marked rows, in list order (indexes into rows)."""
        return sorted(self.marked)

    def render(self, cols, lines, T, c=lambda s, _c: s):
        """The whole screen as lines. T(key, **kw) gives the words; c(text, color) colors them."""
        cols = max(40, cols - 1)
        cur = self.rows[self.cur] if self.rows else {}
        detail = []
        if self.kids.get(self.cur):
            detail.extend(_wrap(T("pk_group", n=len(self.kids[self.cur])), cols - 4))
        for d in cur.get("detail", []):
            detail.extend(_wrap(d, cols - 4))
        if cur.get("lock"):
            detail.extend(_wrap(T("pk_locked", why=cur["lock"]), cols - 4))
        room = max(3, lines // 2) if self.more else 4
        cut_detail = len(detail) > room
        detail = detail[:room]
        head = [c(cur.get("title", ""), "bold"), c(T("pk_keys"), "gray"), ""]
        foot = 3 + len(detail) + (1 if cut_detail else 0)
        view = max(3, lines - len(head) - foot - 1)
        self.page = max(1, view - 1)
        if self.cur < self.top:
            self.top = self.cur
        if self.cur >= self.top + view:
            self.top = self.cur - view + 1
        self.top = max(0, min(self.top, max(0, len(self.rows) - view)))
        out = list(head)
        for k in range(self.top, min(len(self.rows), self.top + view)):
            r = self.rows[k]
            if r.get("kind", "item") == "head":
                kids = self.kids.get(k) or []
                if not kids:
                    out.append(c(_cut("      " + r["text"], cols), "magenta"))
                    continue
                n = len(self.marked.intersection(kids))
                box = "[ X ]" if n == len(kids) else "[ ~ ]" if n else "[   ]"
                size = sum(self.rows[j].get("size") or 0 for j in kids)
                pre = "%s %s %10s  " % (">" if k == self.cur else " ", box, human(size) if size else "")
                line = pre + _cut(r["text"], cols - len(pre))      # the box and size always stay; the path is cut
                out.append(c(line.ljust(cols), "bar") if k == self.cur else c(line, "magenta"))
                continue
            box = "  -  " if r.get("lock") else ("[ X ]" if k in self.marked else "[   ]")
            size = ("%10s" % human(r["size"])) if r.get("size") else " " * 10
            pre = "%s %s %s  " % (">" if k == self.cur else " ", box, size)
            if self.tagw:
                pre += "%-*s  " % (self.tagw, r.get("tag") or "")      # WHAT it is, on every line
            line = pre + _cut(r["text"], cols - len(pre))          # the box and size always stay; the path is cut
            if k == self.cur:
                out.append(c(line.ljust(cols), "bar"))     # a full-width bar, easy to find on any screen
            elif r.get("lock"):
                out.append(c(line, "gray"))
            elif k in self.marked:                              # marked: red = you lose something of yours
                out.append(c(line, {"lose": "red", "warn": "yellow"}.get(r.get("risk"), "green")))
            else:
                out.append(line)
        first = self.items.index(self.cur) + 1 if self.items else 0
        out.append("")
        out.append(c(T("pk_pos", k=first, n=len(self.items)), "gray"))
        total = sum(self.rows[k].get("size") or 0 for k in self.marked)
        out.append(c(T("pk_marked", n=len(self.marked), m=len(self.free), b=human(total)), "green"))
        out.extend("    " + c(d, "cyan") for d in detail)
        if self.note:
            out.append("    " + c(self.note, "yellow"))
        if cut_detail:
            out.append("    " + c(T("pk_more"), "gray"))
        return out


def _copy(text):
    try:
        from fieldkit.aiclean import screen as S
    except ImportError:
        S = sys.modules.get("aisc")
    return bool(S and S.copy_text(text))


def _open(path):
    try:
        from fieldkit.aiclean import screen as S
    except ImportError:
        S = sys.modules.get("aisc")
    return bool(S and S.open_path(path))


def run(rows, title, T, c=lambda s, _c: s, read=None, write=None, size=None, copy=None, opener=None):
    """Show the list until Enter (returns the chosen row indexes) or Esc (returns []). read/write/size are for
    the tests; by default the keyboard and the screen."""
    read = read or read_key
    write = write or (lambda s: (sys.stdout.write(s), sys.stdout.flush()))
    size = size or (lambda: shutil.get_terminal_size((100, 30)))
    for r in rows:
        r.setdefault("title", title)
    st = Pick(rows)
    if read is read_key:                              # a key pressed before the list stood there chooses nothing
        from fieldkit import asking
        asking.flush_typed()
    write("\x1b[?1049h\x1b[?25l")                     # a screen of its own; the old one comes back after
    try:
        while True:
            cols, lines = size()
            write("\x1b[H" + "\x1b[K\r\n".join(st.render(cols, lines, T, c)) + "\x1b[K\x1b[0J")   # in place: no flash on a key
            done = st.key(read())
            st.note = ""
            if done == "safe":
                st.note = T("pk_a_safe")
                continue
            if done in ("copy", "open"):
                p = st.path()
                if not p:
                    st.note = T("pk_nopath")
                elif done == "copy":
                    st.note = T("pk_copied", p=p) if (copy or _copy)(p) else T("pk_nocopy")
                else:
                    st.note = T("pk_opened", p=p) if (opener or _open)(p) else T("pk_noopen")
                continue
            if done:
                return st.chosen() if done == "done" else []
    finally:
        write("\x1b[?25h\x1b[?1049l")
