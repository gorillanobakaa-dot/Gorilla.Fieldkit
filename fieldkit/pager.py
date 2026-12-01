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
         "watch", "ci-wait", "wait"}
MORE = "-- Enter = next page, q = stop --"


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


def read_key() -> str:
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
            if not self.stopped and self.where.add(line):
                self.stream.write(MORE)
                self.stream.flush()
                self.stopped = self.key().lower() == "q"
                self.stream.write("\r" + " " * len(MORE) + "\r")
            if not self.stopped or KEEP.search(line):
                self.stream.write(line + "\n")
        elif not self.held and not self.where.add(line):
            self.stream.write(line + "\n")
        else:
            self.held.append(line)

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
        tty = bool(real.isatty() and sys.stdin and sys.stdin.isatty())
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
