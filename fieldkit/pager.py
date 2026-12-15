"""One output limit for every fieldkit / fk command (owner, 2026-12-01: short, paged, few tokens).

A page is at most 30 lines and 1,500 characters. At a person's terminal: Enter shows the next page, q stops. Without
one (an agent, a pipe): page 1 is printed, the whole output is saved (tokens/trim.py) and the last line is the one command
for page 2. Never cut: stderr, NEXT: / error lines, the command to copy, --json and other machine output.
FIELDKIT_BUDGET=off prints everything; =on forces the limit (tests). Child processes always get everything: a command
that reads another command's output must see all of it.
"""
from __future__ import annotations

import contextlib
import functools
import os
import re
import stat
import sys

LINES, CHARS = 30, 1500
SLACK = 4                       # an output this little over one page is printed whole: a pager would save nothing
KEEP = re.compile(r"^\s*(NEXT:|Copy this|COPY THIS|runs:|REFUSED|FAILED|BLOCKER|ERROR|Error:|error:|Traceback|!!)"
                  r"|\(full command:")
COPY = re.compile(r"^\s*(Copy this|COPY THIS)")
#: words in the arguments after which the output is read by a machine, or must appear while the command still runs
WHOLE = {"--json", "--hook", "--stop-hook", "hook", "completion", "merge-driver", "mcp", "serve", "primer", "trim",
         "watch", "ci-wait", "wait", "slate"}
MORE = "-- Enter/Space = next page, b = back, q = stop --"
FOOT = "-- page {}/{}: Enter next · b back · q stop · or type your answer (a, f, 1,3 a) --"


def whole_wanted(args) -> bool:
    return any(a in WHOLE or a.startswith("--json=") for a in args)


class Pages:
    """Which page a line falls on: add(line) -> True when it starts a new one."""

    def __init__(self):
        self.lines = self.chars = 0

    def add(self, line: str) -> bool:
        full = self.lines and (self.lines + 1 > LINES or self.chars + len(line) + 1 > CHARS)
        if full:
            self.lines = self.chars = 0
        self.lines += 1
        self.chars += len(line) + 1
        return bool(full)


def split(text: str) -> list:
    """-> the pages of `text`, each a list of lines. A line is never cut."""
    pages, where = [[]], Pages()
    for line in text.rstrip("\n").split("\n"):
        if where.add(line):
            pages.append([])
        pages[-1].append(line)
    return pages


def must_keep(lines) -> list:
    """The lines of a hidden part that are shown anyway: errors, NEXT:, and the command under 'Copy this'."""
    out, copy = [], False
    for line in lines:
        if KEEP.search(line):
            out.append(line)
            copy = bool(COPY.search(line)) or copy
        elif copy and line.strip():
            out.append(line)
            copy = False
    return out


def is_terminal(stream) -> bool:
    """A person's screen, not just isatty(). On Windows the null device (NUL, what a detached run's DEVNULL is)
    answers isatty() True; 2026-12-15 the keeper's `ship batch run` waited 3 h at --More-- for a key nobody could
    press, and the merge train stopped. A real console has a console mode; NUL has none."""
    try:
        if not stream.isatty():
            return False
        if sys.platform != "win32":
            return True
        import ctypes
        import msvcrt
        mode = ctypes.c_ulong()
        return bool(ctypes.windll.kernel32.GetConsoleMode(msvcrt.get_osfhandle(stream.fileno()), ctypes.byref(mode)))
    except (OSError, ValueError, AttributeError):
        return False


def read_key() -> str:
    """One key from a person. With no real console on stdin (pythonw, NUL, a pipe) nobody can press one: continue at
    once, on every OS (2026-12-15: 31 keeper ticks waited for days)."""
    if not is_terminal(sys.stdin):
        return "q"
    try:
        if sys.platform == "win32":
            import msvcrt
            return msvcrt.getwch()
        import termios
        import tty
        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        try:
            tty.setcbreak(fd)
            return sys.stdin.read(1)
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
    except Exception:  # noqa: BLE001  no key to read: stop paging, never hang or crash
        return "q"


def _waiting(key) -> str:
    """Read a key under a marker (hung.py): a program found waiting with no console is stopped by `fk hung --stop`."""
    from . import hung
    path = hung.mark(is_terminal(sys.stdin))
    try:
        return key()
    finally:
        hung.unmark(path)


def browse(lines, ask=input, key=read_key, out=None):
    """Page `lines` at a person's terminal before a question. -> None: ask the question now (after the last page);
    "": q, nothing is answered; else the answer the person started typing on any page."""
    out = out or getattr(sys.stdout, "stream", sys.stdout)
    pages = split("\n".join(lines))
    i = 0
    while True:
        out.write("\n".join(pages[i]) + "\n")
        if len(pages) == 1:
            return None
        foot = FOOT.format(i + 1, len(pages))
        out.write(foot)
        out.flush()
        while True:
            k = _waiting(key)
            if k in ("\r", "\n", " ", "b", "B", "q", "Q", "\x03", "a", "f", "p") or k.isdigit():
                break
        out.write("\r" + " " * len(foot) + "\r")
        if k in ("q", "Q", "\x03"):
            return ""
        if k in ("b", "B"):
            i = max(0, i - 1)
        elif k in ("\r", "\n", " "):
            if i == len(pages) - 1:
                return None
            i += 1
        else:
            out.write("your answer: " + k)
            out.flush()
            return k + ask("")


class Budget:
    """A stdout that stops after one page. Everything else about the stream is the real one's."""

    def __init__(self, stream, tty: bool, key=read_key, save=None):
        self.stream, self.tty, self.key = stream, tty, key
        self.save = save
        self.reset()

    def reset(self):
        """A fresh page: called before a question, so the question is never hidden."""
        self.where, self.part, self.all, self.held = Pages(), "", [], []
        self.stopped = False
        self.starts_json = None
        self.run = 0                     # lines since the last blank one, at a terminal (G15.34)

    def __getattr__(self, name):
        return getattr(self.stream, name)

    def write(self, text):
        if self.starts_json is None and text.strip():
            self.starts_json = bool(re.match(r'\s*(\{\s*($|")|\[\s*($|[{\["]))', text))
        if self.starts_json:
            return self.stream.write(text)
        *whole, self.part = (self.part + text).split("\n")
        for line in whole:
            self._line(line)
        return len(text)

    def _line(self, line):
        self.all.append(line)
        if self.tty:
            from .readable import BLOCK_LIMIT, color_wanted, highlight
            shown = highlight(line, color_wanted(True))
            if not self.stopped and self.where.add(line):
                self._pause()
            if not self.stopped or KEEP.search(line):
                self.run = self.run + 1 if line.strip() else 0
                if self.run > BLOCK_LIMIT:      # a wall of text gets a breath every BLOCK_LIMIT lines
                    self.stream.write("\n")
                    self.run = 1
                self.stream.write(shown + "\n")
        elif not self.held and not self.where.add(line):
            self.stream.write(line + "\n")
        else:
            self.held.append(line)

    def _pause(self):
        """Wait at the end of a page; b shows the pages before it again."""
        seen = split("\n".join(self.all[:-1]))
        i = len(seen) - 1
        while True:
            self.stream.write(MORE)
            self.stream.flush()
            k = _waiting(self.key).lower()
            self.stream.write("\r" + " " * len(MORE) + "\r")
            if k == "q":
                self.stopped = True
                return
            if k == "b":
                if i == 0:
                    continue
                i -= 1
            elif i == len(seen) - 1:
                return
            else:
                i += 1
            self.stream.write("\n".join(seen[i]) + "\n")

    def flush(self):
        # a partial line is a prompt (input()): show it at once
        if self.part and self.tty:
            self.stream.write(self.part)
            self.part = ""
        self.stream.flush()

    def close_page(self):
        if self.part:
            self._line(self.part)
            self.part = ""
        if self.held:
            if len(self.held) <= SLACK:
                self.stream.write("\n".join(self.held) + "\n")
            else:
                self._rest()
            self.held = []
        self.stream.flush()

    def _rest(self):
        save = self.save
        if save is None:
            from .tokens import trim
            save = trim.save_full
        try:
            slot = os.path.splitext(os.path.basename(str(save("\n".join(self.all) + "\n"))))[0]
        except OSError:
            self.stream.write("\n".join(self.held) + "\n")             # nowhere to save: lose nothing
            return
        for line in must_keep(self.held):
            self.stream.write(line + "\n")
        self.stream.write(f"... {len(self.held)} more lines. Next page:\n  fieldkit trim show {slot} --page 2\n")


def wanted(args, stream, env=None) -> bool:
    env = os.environ if env is None else env
    mode = env.get("FIELDKIT_BUDGET", "")
    if mode == "off" or whole_wanted(args) or stream is None:
        return False
    if mode == "on":
        return True
    if env.get("CI") or stream is not sys.__stdout__:
        return False
    try:
        if stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            from .buildh import task               # `> file` keeps everything; an agent's capture file does not
            return bool(task.agent_shell())
    except (OSError, ValueError, AttributeError):
        return False
    return True


@contextlib.contextmanager
def budget(args):
    """Limit stdout for one command."""
    real = sys.stdout
    if isinstance(real, Budget) or not wanted(args, real):
        yield
        return
    try:
        tty = bool(is_terminal(real) and sys.stdin and is_terminal(sys.stdin))
    except (OSError, ValueError):
        tty = False
    out = Budget(real, tty)
    before = os.environ.get("FIELDKIT_BUDGET")
    os.environ["FIELDKIT_BUDGET"] = "off"           # children give everything to the command that reads them
    sys.stdout = out
    try:
        yield
    finally:
        sys.stdout = real
        if before is None:
            os.environ.pop("FIELDKIT_BUDGET", None)
        else:
            os.environ["FIELDKIT_BUDGET"] = before
        out.close_page()


def limited(main):
    """A command line's main(argv) with its output limited."""
    @functools.wraps(main)
    def run(argv=None):
        with budget(list(sys.argv[1:] if argv is None else argv)):
            return main(argv)
    return run


def fresh_page():
    if isinstance(sys.stdout, Budget):
        sys.stdout.close_page()
        sys.stdout.reset()
