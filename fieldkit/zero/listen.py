"""The alarm listener: a keeper alarm for Zero starts a turn of a Zero that has stopped.

2026-12-27 20:44: the keeper raised SLOTS IDLE (2 of 8 job places busy, 116 rows open). Zero had ended its turn at 20:37
to wait for GitHub. The alarm went to the room and to Zero's hook file, which a session reads only when a turn starts;
nothing started one, and the owner asked at 20:46 why the warning was ignored.

An agent's turn starts by itself when a background command it started ends. `fieldkit zero listen` is that command: it
reads the keeper's diary and ends when the keeper writes a line that wakes Zero. The stop hook refuses Zero's stop once
while no listener runs. It watches a file's size (one stat every 20 seconds) and reads only what was added."""
import json
import os
import time

WOKE = "woke Zero"
EVERY_S = 20
MARK = "zero-listener.json"


def _dir():
    from ..lifecycle import keeper
    return keeper.state_dir()


def woke(lines):
    """-> the words of the diary lines that woke Zero; a half-written line is skipped."""
    out = []
    for line in lines:
        if WOKE.encode() not in line:
            continue
        try:
            out.append(str(json.loads(line).get("what") or ""))
        except ValueError:
            continue
    return [w for w in out if WOKE in w]


def added(path, start):
    """-> (the whole lines added to `path` after byte `start`, the byte they end at). A file that shrank is read anew."""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            f.seek(start if size >= start else 0)
            data = f.read()
    except OSError:
        return [], start
    whole = data[:data.rfind(b"\n") + 1]
    return whole.splitlines(), (start if size >= start else 0) + len(whole)


def listening(pid_lives=None):
    """True while a listener this computer started still runs (its mark names a living process)."""
    try:
        pid = int(json.loads((_dir() / MARK).read_text(encoding="utf-8")).get("pid") or 0)
    except (OSError, ValueError):
        return False
    if pid_lives is None:
        import psutil
        pid_lives = psutil.pid_exists
    return bool(pid) and bool(pid_lives(pid))


def refusal():
    """-> the words that send a stopping Zero back to start its listener, or ""."""
    if listening():
        return ""
    return ("NO ALARM LISTENER: no `fieldkit zero listen` runs, so a keeper alarm cannot start your turn while you are "
            "stopped. Start `python -m fieldkit zero listen` in the background now (it ends when the keeper wakes Zero), "
            "then stop again.")


def alarm_lines(said):
    """-> the lines the listener prints: the order to show the three plain lines of the alarm (what, the numbers, what to
    say; the person's language) in the chat first, then the lines. G19.477: the person looks in the chat window."""
    from ..github import alarmscreen
    title, three = alarmscreen.three_lines("default", " | ".join(said[-3:]))
    return ["ORDER: show these three lines to the person in your first reply, as they are, before anything else.",
            "!! " + title] + ["   " + x for x in three if x]


def listen(every=EVERY_S, out=print, sleep=time.sleep, rounds=None):
    """Wait until the keeper's diary gets a line that wakes Zero; print it; -> 0. `rounds`: for a test, give up after
    that many looks (-> 3). No time limit of its own: only the session that started it ends it."""
    diary = _dir() / "keeper.jsonl"
    mark = _dir() / MARK
    mark.write_text(json.dumps({"pid": os.getpid(), "at": time.time()}), encoding="utf-8")
    try:
        at = os.path.getsize(diary) if diary.is_file() else 0        # from the end of the diary as it is now
        n = 0
        while rounds is None or n < rounds:
            lines, at = added(diary, at)
            said = woke(lines)
            if said:
                for line in alarm_lines(said):
                    out(line)
                out("NEXT: act on it (fieldkit keeper status), then start `fieldkit zero listen` again in the background")
                return 0
            n += 1
            sleep(every)
        return 3
    finally:
        try:
            mark.unlink()
        except OSError:
            pass


def main(argv=None):
    argv = list(argv or [])
    if argv[:1] in (["-h"], ["--help"]):
        print(__doc__)
        return 0
    if argv[:1] == ["status"]:
        print("zero listen: a listener runs" if listening() else "zero listen: NO listener runs. NEXT: fieldkit zero listen (in the background)")
        return 0 if listening() else 3
    return listen()
