"""The alarm listener: a keeper alarm for Zero starts a turn of a Zero that has stopped.

2026-12-27 20:44: the keeper raised SLOTS IDLE (2 of 8 job places busy, 116 rows open). Zero had ended its turn at 20:37
to wait for GitHub. The alarm went to the room and to Zero's hook file, which a session reads only when a turn starts;
nothing started one, and the owner asked at 20:46 why the warning was ignored.

An agent's turn starts by itself when a background command it started ends. `fieldkit zero listen` is that command: it
reads the keeper's diary and ends when the keeper writes a line that wakes Zero. The stop hook refuses Zero's stop once
while no listener runs. It watches a file's size (one stat every 20 seconds) and reads only what was added."""
import json
import os
import sys
import time

WOKE = "woke Zero"
EVERY_S = 20
MARK = "zero-listener.json"
SHOWN = "alarm-shown.json"          # G19.477 step 2: the first line the woken turn must show, and whether it was asked once
MISSES = "alarm-misses.log"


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
            "stopped. Start `python -m fieldkit.zero.listen` in the background now (it ends when the keeper wakes Zero), "
            "then stop again.")


def _replied(tp, first):
    """True when an assistant text in the last 200 KB of the transcript holds `first`."""
    size = os.path.getsize(tp)
    with open(tp, "rb") as f:
        f.seek(max(0, size - 200_000))
        data = f.read().decode("utf-8", "replace")
    for line in data.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        c = (e.get("message") or {}).get("content")
        text = c if isinstance(c, str) else " ".join(str(x.get("text", "")) for x in c or [] if isinstance(x, dict))
        if e.get("type") == "assistant" and first in text:
            return True
    return False


def unshown(tp):
    """-> the words that send back a turn an alarm started when its reply lacks the first of the three lines. One refusal,
    then the turn passes and the miss is written to alarm-misses.log. Never raises."""
    try:
        mark = _dir() / SHOWN
        st = json.loads(mark.read_text(encoding="utf-8"))
        if _replied(tp, st["first"]):
            mark.unlink()
            return ""
        if not st.get("asked"):
            st["asked"] = True
            mark.write_text(json.dumps(st), encoding="utf-8")
            return "ALARM NOT SHOWN: write these three lines to the person first, as they are: " + st["first"]
        with open(_dir() / MISSES, "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": time.time(), "first": st["first"]}) + "\n")
        mark.unlink()
    except (OSError, ValueError, KeyError):
        pass
    return ""


def hook_order():
    """G19.477 step 3: an agent with hooks (Codex, Gemini CLI, Antigravity, Gorilla OpenCode) gets the three lines at its
    next turn start, once, even when it never ran the listener. '' when nothing is waiting."""
    from . import switch
    if not switch.enabled():
        return ""
    try:
        f = _dir() / SHOWN
        st = json.loads(f.read_text(encoding="utf-8"))
        if st.get("told") or not st.get("lines"):
            return ""
        st["told"] = True
        f.write_text(json.dumps(st), encoding="utf-8")
        return st.get("order", "ORDER: show these three lines to the person first, as they are:") + "\n" + "\n".join("   " + x for x in st["lines"])
    except (OSError, ValueError, AttributeError):
        return ""


def _message_lines():
    """The keeper started a repair job by itself, or one ended: the whole message goes into the chat, word for word."""
    from ..lifecycle import selfrepair
    lines = selfrepair.last_message()
    order = "ORDER: show this message to the person in your first reply, word for word, before anything else."
    if lines:
        try:
            (_dir() / SHOWN).write_text(json.dumps({"first": lines[0], "lines": lines, "order": order, "asked": False, "told": False,
                                                    "pid": os.getpid()}), encoding="utf-8")
        except OSError:
            pass                                   # the order is still printed; only the stop check is lost
    return [order, *lines] if lines else []


def lines_for(said):
    """-> what a woken turn shows: the message about a self-started job, the three alarm lines, or both."""
    from ..lifecycle.selfrepair import TOLD
    alarms = [w for w in said if TOLD not in w]
    return (alarm_lines(alarms) if alarms else []) + (_message_lines() if len(alarms) < len(said) else [])


def alarm_lines(said):
    """-> the lines the listener prints: the order to show the three plain lines of the alarm (what, the numbers, what to
    say; the person's language) in the chat first, then the lines. G19.477: the person looks in the chat window."""
    from ..github import alarmscreen
    title, three = alarmscreen.three_lines("default", " | ".join(said[-3:]))
    try:
        (_dir() / SHOWN).write_text(json.dumps({"first": three[0], "lines": [title] + [x for x in three if x], "asked": False, "told": False, "pid": os.getpid()}), encoding="utf-8")
    except OSError:
        pass                                       # the order is still printed; only the stop check is lost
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
                for line in lines_for(said):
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


if __name__ == "__main__":      # G19.521: `python -m fieldkit.zero.listen` skips the CLI (181 modules, +18 MB) a waiting listener never needs
    raise SystemExit(main(sys.argv[1:]))
