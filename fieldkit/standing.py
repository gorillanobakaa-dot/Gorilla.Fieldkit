"""The light door for the programs that stand all day (G19.521).

A standing program (the heat guard, the heat journal, a note listener, the alarm listener, a wait for GitHub) does one
small thing every few seconds, but it was started through the table of every command: 10 MB each that it never used
again. `python -m fieldkit` looks here first: a command in DOORS starts its own module and nothing else. A person at a
terminal, a command under sudo, a request for help and any option a door does not name take the normal way (fieldkit/cli.py)."""
import importlib
import os
import sys
import time

# the first words of the command -> (module, how it is called with the words after them)
DOORS = {
    ("thermal", "watch", "--forever"): ("thermal.watch", lambda m, rest: m.forever(target=_target(rest))),
    ("thermal", "journal"): ("thermal.journal", lambda m, rest: 0 if m.run() else 1),
    ("peers", "link", "serve"): ("peers.link", lambda m, rest: m.main(["serve", *rest])),
    ("peers", "link", "relay", "listen"): ("peers.link", lambda m, rest: m.main(["relay", "listen", *rest])),
    # None = with options it goes the normal way (run() below hands that on)
    ("watchdog", "run"): ("watchdog", lambda m, rest: None if rest else int(bool(m.loop()))),
    ("zero", "listen"): ("zero.listen", lambda m, rest: m.main(rest)),
    ("ship", "ci-wait"): ("method.train", lambda m, rest: m.main(["ci-wait", *rest], "fieldkit ship")),
}
NORMAL_WAY = ("-h", "--help", "--on")
TARGET_C = 75.0                                        # what the command table gives when no --target is typed


def _target(rest):
    return float(rest[1]) if rest else TARGET_C


def door(args):
    """-> (module, call, the words after the door) or None: this command goes the normal way."""
    if any(a.split("=")[0] in NORMAL_WAY for a in args):
        return None
    for words, (module, call) in DOORS.items():
        if tuple(args[:len(words)]) == words:
            rest = list(args[len(words):])
            if words[0] == "thermal" and rest and not (len(rest) == 2 and rest[0] == "--target" and words[1] == "watch"):
                return None
            return module, call, rest
    return None


def run(args):
    """-> the exit code, or None when the command is not one of these."""
    hit = door(args)
    if hit is None or os.environ.get("SUDO_USER") or (sys.stderr is not None and sys.stderr.isatty()):
        return None
    from .core import lowprio, nowindow
    nowindow.ensure_stdio()                            # a timer has no output at all
    nowindow.prepare()                                 # children start without a window
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    lowprio.lower_for(args)
    module, call, rest = hit
    return call(importlib.import_module(f"fieldkit.{module}"), rest)


def outdated(started, now=None, modules=None):
    """-> True when a Fieldkit file this program loaded was written after it `started`: it runs old code (2026-12-30: the
    heat guard and its journal were 5 days old and held 72 MB, 37 when started again). A file time in the future says
    nothing."""
    now = time.time() if now is None else now
    files = [getattr(m, "__file__", None) for n, m in list((modules or sys.modules).items()) if n.startswith("fieldkit")]
    for path in filter(None, files):
        try:
            if started < os.stat(path).st_mtime <= now:
                return True
        except OSError:                                # being replaced right now: the next look sees it
            continue
    return False


def renew(spawn=None, argv=None):
    """Start this same command again on the code that is on disk now; the caller ends right after. -> the new pid."""
    if spawn is None:
        from .thermal.keeper import spawn
    return spawn([sys.executable, "-m", "fieldkit", *(sys.argv[1:] if argv is None else argv)], os.getcwd())


class Code:
    """How long a loop goes on with the code it started with: every `every` rounds it looks whether an update replaced it."""

    def __init__(self, every, outdated=outdated, renew=renew):
        self.every, self.outdated, self.renew = every, outdated, renew
        self.started, self.old = time.time(), False

    def goes_on(self, n, ticks=None):
        """-> False when `ticks` rounds are over (tests) or the loop runs old code."""
        if n and n % self.every == 0:
            self.old = self.outdated(self.started)
        return not self.old and (ticks is None or n < ticks)

    def hand_over(self, say=lambda line: None):
        """After the loop: start the same command on the new code when that is why it ended."""
        if self.old:
            say(f"Fieldkit was updated: started again on the new code (pid {self.renew()})")
