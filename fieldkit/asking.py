"""The one way Fieldkit asks a person anything (owner 2026-12-25: every question, in every command, is on the first
screen). Keys pressed before the question was shown are thrown away, so a leftover Enter answers nothing. A yes
question shows a few short lines, keeps the full text behind the word `list`, and asks again on Enter alone.
Nothing else in Fieldkit calls `input` or `getpass`: tests/test_asking.py reads every file and fails when one does.
What counts as yes, and who may be asked (a terminal, the owner), stays with each caller."""
from __future__ import annotations

import builtins
import sys

MOST = 14        # lines of the screen above a question
WIDE = 150       # one line of that screen, in characters
EMPTY = 20       # Enter alone this many times is a stuck key or a closed pipe: nothing is answered


class Counting:
    """What a command printed before its first question: `lines` is counted by `counting()`, `first` is set by `read`."""
    def __init__(self, most=None):
        self.lines, self.first, self.most = 0, None, most
    def write(self, text):
        self.lines += str(text).count("\n")
        return len(text)
    def flush(self):
        pass

_COUNT = []

def counting(most=None):
    """Context manager for tests: counts the lines written to stdout and stderr until the first question; with `most`
    the first question raises AssertionError when more lines than that stood above it (a screen of pages, G19.143)."""
    import contextlib
    @contextlib.contextmanager
    def run():
        seen = Counting(most)
        _COUNT.append(seen)
        with contextlib.redirect_stdout(seen), contextlib.redirect_stderr(seen):
            try:
                yield seen
            finally:
                _COUNT.pop()
    return run()

def flush_typed():
    """Drop what was typed before the question stood on the screen. Only at a real keyboard."""
    from . import pager
    if sys.stdin is not sys.__stdin__ or not pager.is_terminal(sys.stdin):
        return
    try:
        if sys.platform == "win32":
            import msvcrt
            while msvcrt.kbhit():
                msvcrt.getwch()
        else:
            import termios
            termios.tcflush(sys.stdin.fileno(), termios.TCIFLUSH)
    except Exception:  # noqa: BLE001  it cannot be emptied: the question still asks again on Enter alone
        pass


def loading(say=print):
    """Said by a command that takes a while before its question, at a person's screen only."""
    if sys.stdout is not None and sys.stdout.isatty():
        say("Loading, please wait...")
        sys.stdout.flush()


def read(prompt="", ask=None, keep=False):
    """One typed line. `ask`: what reads it (tests); the default is `input`, looked up now. `keep`: the person is
    already typing the answer (the pager), so nothing is thrown away."""
    from . import pager
    if _COUNT and _COUNT[-1].first is None:
        _COUNT[-1].first = _COUNT[-1].lines
        if _COUNT[-1].most is not None and _COUNT[-1].first > _COUNT[-1].most:
            raise AssertionError(f"{_COUNT[-1].first} lines before the first question, at most {_COUNT[-1].most}: use asking.question(screen=, full=)")
    pager.fresh_page()                   # no page break between a person and a question
    if not keep:
        flush_typed()
    return (ask or builtins.input)(prompt)


def secret(prompt, ask=None):
    """A passphrase. Enter alone asks again; -> "" when nothing was typed."""
    import getpass
    for _ in range(EMPTY):
        flush_typed()
        said = (ask or getpass.getpass)(prompt)
        if said:
            return said
    return ""


def short(lines, most=MOST):
    """The first screen: at most `most` lines, none wider than WIDE."""
    import textwrap
    lines = [sub for line in lines for sub in str(line).split("\n")]
    out = [textwrap.shorten(x, WIDE, placeholder=" ...") if len(x) > WIDE else x for x in lines[:most]]
    if len(lines) > most:
        out.append(f"... {len(lines) - most} more lines: type list")
    return out


def pick(prompt, lines, ask=None, say=print):
    """A menu or a list with its question: at most MOST lines above it, `list` shows all. EOFError is the caller's."""
    say("\n".join(short(lines)))
    said = str(read(prompt, ask)).strip()
    while said.lower() == "list":
        say("\n".join(str(x) for x in lines))
        said = str(read(prompt, ask)).strip()
    return said


def printed(function, *args):
    """What a function prints, as lines, to stand above a question."""
    import contextlib
    import io
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        function(*args)
    return out.getvalue().strip().split("\n")


def question(prompt, screen=(), full=(), ask=None, say=print, enter=False):
    """Show `screen`, ask, -> the typed text, stripped. `list` shows `full` (else all of `screen`) and asks again.
    Enter alone asks again, unless `enter` (a menu where Enter means leave). q or end of input -> ""."""
    if screen:
        say("\n".join(short(screen)))
    for _ in range(EMPTY):
        try:
            said = str(read(prompt, ask)).strip()
        except EOFError:
            break
        if said.lower() == "list":
            say("\n".join(str(x) for x in full or screen))
        elif said or enter:
            return "" if said.lower() == "q" else said
    return ""


def yes(prompt, screen=(), full=(), words=("yes",), exact=False, ask=None, say=print):
    """True only for one of `words`, typed. `exact`: capitals count."""
    said = question(prompt, screen, full, ask, say)
    return said in words if exact else said.lower() in words
