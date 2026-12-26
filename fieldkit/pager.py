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
import tempfile

LINES, CHARS = 30, 1500
SLACK = 4                       # an output this little over one page is printed whole: a pager would save nothing
#: FAIL and FIX: are the two lines of a failed gate (`fk preflight`): on 2026-12-22 they were on pages 2 and 3 of a
#: refused push, and it took three more commands to learn why
KEEP = re.compile(r"^\s*(NEXT:|Copy this|COPY THIS|runs:|REFUSED|FAIL\b|FIX:|FAILED|BLOCKER|ERROR|Error:|error:|Traceback|!!)"
                  r"|\(full command:|^\s*SURVIVED\b|^\s*\d+ caught, \d+ survived")   # 2026-12-24: a proof's verdict lay on page 3
COPY = re.compile(r"^\s*(Copy this|COPY THIS)")
#: words in the arguments after which the output is read by a machine, or must appear while the command still runs
WHOLE = {"--json", "--hook", "--stop-hook", "hook", "completion", "merge-driver", "mcp", "serve", "primer", "trim",
         "watch", "ci-wait", "wait", "slate"}
DASHES = re.compile(r"^\s*-{3,}\s*$")
END_PATIENCE = 20                # Enter pressed 20 times at THE END: the reader means to leave
LIVE = ("q", "b")                # the letters that do something at a page line; Enter and Space turn the page


def _w(key, **blanks):
    """The page line in the chosen language (pager_words.yaml, G17.50): English in a pipe or a job."""
    from pathlib import Path

    from .core import uilang
    return uilang.say(Path(__file__).with_name("pager_words.yaml"), key, **blanks)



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


#: a shell that was given its work on the command line: `powershell -File x.ps1`, `cmd /c x`, `bash x.sh`
GIVEN = re.compile(r"^(-f|-fi|-fil|-file|-c|-command|-ec|-encodedcommand|/c)$", re.I)
SHELL = re.compile(r"^(powershell|pwsh|cmd|bash|sh|dash|zsh|fish)(\.exe)?$", re.I)
OWN = re.compile(r"\b(fk|fieldkit)(\.(cmd|bat|ps1|sh))?[\"']?(\s|$)", re.I)     # the starter of the command itself: look above it
STAYS = {"-noexit", "/k"}                 # the shell stays open after it: a person sits there


def script_shell(name, args) -> bool:
    """True when this shell runs a script, so its next step waits for us: nobody was told to press a key."""
    if not SHELL.match(name) or any(a.lower() in STAYS for a in args):
        return False
    return any(GIVEN.match(a) for a in args) or bool(args and not args[0].startswith(("-", "/")))


def in_a_script(start=None) -> bool:
    """True when the nearest shell above this process runs a script (2026-12-24: the owner's one approval command stood
    still for 20 minutes at a page break inside `fieldkit ship push`). Asked only when a page is about to wait."""
    try:
        import psutil
        p = start or psutil.Process()
        for up in p.parents():
            args = up.cmdline()[1:]
            if SHELL.match(up.name()) and not OWN.search(" ".join(args[:3])):
                return script_shell(up.name(), args)
    except Exception:  # noqa: BLE001  it cannot be read: a person may sit there, page as before
        return False
    return False


def _waiting(key) -> str:
    """Read a key under a marker (hung.py): a program found waiting with no console is stopped by `fk hung --stop`."""
    from . import hung
    path = hung.mark(is_terminal(sys.stdin))
    try:
        return key()
    finally:
        hung.unmark(path)


def browse(lines, ask=None, key=read_key, out=None):
    """Page `lines` at a person's terminal before a question. -> None: ask the question now (after the last page);
    "": q, nothing is answered; else the answer the person started typing on any page."""
    out = out or getattr(sys.stdout, "stream", sys.stdout)
    pages = split("\n".join(lines))
    i = 0
    while True:
        out.write("\n".join(pages[i]) + "\n")
        if len(pages) == 1:
            return None
        foot = _w("foot", i=i + 1, n=len(pages))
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
            from . import asking
            return k + asking.read("", ask, keep=True)     # the rest of what they are typing is theirs


class Budget:
    """A stdout that stops after one page. Everything else about the stream is the real one's."""

    def __init__(self, stream, tty: bool, key=read_key, save=None):
        self.stream, self.tty, self.key = stream, tty, key
        self.save = save
        self.script = False              # known at the first page break: a script runs us, print on and never wait
        self.reset()

    def reset(self):
        """A fresh page: called before a question, so the question is never hidden."""
        self.where, self.part, self.all, self.held = Pages(), "", [], []
        self.stopped = False
        self.starts_json = None
        self.run = 0                     # lines since the last blank one, at a terminal (G15.34)
        self.pending = None              # the last line, not yet written: a heading is known by the dashes under it
        self.paused = False              # a page break was shown: the end waits for q, never drops back silently
        self.total = None                # the page count, when the whole text is known before it is printed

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
        self._write_pending()                  # a heading and the dashes under it arrive in one write; a lone line is shown now
        return len(text)

    def _write_pending(self, next_line=None):
        """Write the held line. A line with a row of dashes under it is a heading: its words, and only its words, get the
        heading colour (the approved words-only highlight, owner 2026-12-19: no wall of text)."""
        if self.pending is None:
            return
        line, shown, writable = self.pending
        self.pending = None
        if not writable:
            return
        if next_line is not None and DASHES.match(next_line) and line.strip() and not DASHES.match(line):
            from .readable import color_wanted, heading_words
            shown = heading_words(line, color_wanted(True))
        self.run = self.run + 1 if line.strip() else 0
        if self.run > self.block_limit():      # a wall of text gets a breath every BLOCK_LIMIT lines
            self.stream.write("\n")
            self.run = 1
        self.stream.write(shown + "\n")

    @staticmethod
    def block_limit():
        from .readable import BLOCK_LIMIT
        return BLOCK_LIMIT

    def _line(self, line):
        self.all.append(line)
        if self.tty:
            from .readable import color_wanted, highlight
            shown = highlight(line, color_wanted(True))
            self._write_pending(line)
            if not self.stopped and not self.script and self.where.add(line):
                self.script = in_a_script()
                if not self.script:
                    self._pause()
            self.pending = (line, shown, not self.stopped or bool(KEEP.search(line)))
        elif not self.held and not self.where.add(line):
            self.stream.write(line + "\n")
        else:
            self.held.append(line)

    def _pause(self, end=False):
        """Wait at the end of a page; b shows the pages before it again. The page number is always said (owner
        2026-12-19: "it does not tell you how many pages you have been through"). `end`: the last page of a paged
        output waits for q, so Enter pressed fast never throws the reader back to the prompt with no way back."""
        self.paused = True
        seen = split("\n".join(self.all if end else self.all[:-1]))
        i = len(seen) - 1
        idle = 0                         # keys at THE END that are neither b nor q: a stuck key never loops forever
        while True:
            line = _w("end", i=i + 1, n=len(seen)) if end else _w("more", i=i + 1)
            if not end and self.total:
                line = _w("of_stop", i=i + 1, n=self.total)
            if end and i < len(seen) - 1:
                line = _w("of_leave", i=i + 1, n=len(seen))
            k = self._live_key(line)
            if end and k in ("q", "\x03"):
                return
            if end and k != "b" and i == len(seen) - 1:
                idle += 1
                if idle >= END_PATIENCE:
                    return
                continue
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

    def _live_key(self, line) -> str:
        """Show the page line and read a key. A letter or digit that does nothing here says so and waits again (owner
        2026-12-26: `a` turned the page without a word). A key held down is given up on after END_PATIENCE."""
        k = ""
        for _ in range(END_PATIENCE):
            self.stream.write(line)
            self.stream.flush()
            k = _waiting(self.key).lower()
            self.stream.write("\r" + " " * len(line) + "\r")
            if not k.isalnum() or k in LIVE:
                break
            self.stream.write(_w("dead", k=k) + "\n")
        return k

    def flush(self):
        # a partial line is a prompt (input()): show it at once
        if self.part and self.tty:
            self._write_pending()
            self.stream.write(self.part)
            self.part = ""
        self.stream.flush()

    def close_page(self, final=True):
        """`final`: the command is over, so a paged output waits on its last page; a page closed before a question
        (fresh_page) goes straight on to the question."""
        if self.part:
            self._line(self.part)
            self.part = ""
        self._write_pending()
        if final and self.tty and self.paused and not self.stopped:
            self.stream.flush()
            self._pause(end=True)
            self.stopped = True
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


def agent_capture_file(stream, tmp=None) -> bool:
    """True when `stream` is the agent harness's own capture file: a regular `*.output` file under the temp folder,
    and this process is an agent's (not a person's terminal). Any other file is a file somebody asked for."""
    try:
        name = os.path.normcase(os.path.realpath(getattr(stream, "name", "") or ""))
    except (OSError, ValueError, TypeError):
        return False
    root = os.path.normcase(os.path.realpath(tmp or tempfile.gettempdir()))
    if not (name.endswith(".output") and name.startswith(root + os.sep)):
        return False
    from .buildh import task
    return bool(task.agent_shell())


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
            # G18.18/L44: `> file` keeps everything. Only the agent harness's own capture file (a `*.output` file in
            # the temp folder) is the agent's view and is trimmed; a file the agent named is read by a gate later.
            return agent_capture_file(stream)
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


def expect(lines):
    """The whole text is known before it is printed (a framed screen, `fk man`): the page line says "page 3 of 41"."""
    out = sys.stdout
    if isinstance(out, Budget) and out.tty:
        out.total = len(split("\n".join([*out.all, out.part, *lines]))) if (out.all or out.part) else len(split("\n".join(lines)))


def fresh_page():
    if isinstance(sys.stdout, Budget):
        sys.stdout.close_page(final=False)
        sys.stdout.reset()
