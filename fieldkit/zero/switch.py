"""The Zero switch: a coordinator session (Zero) is offered to a new user, never imposed (G13.11 part 10).

One switch stored as data in ~/.fieldkit/zero/switch.json (FIELDKIT_ZERO_SWITCH overrides the path):
{"enabled": bool, "offered": bool, "tipped": bool}. An explicit `fk zero on|off` always wins. With no file: ON on a
machine that already has a Zero (an open net, or a transcript listed in rules/permanent_zero.json is on disk), else OFF,
so a new install starts without a seat it never asked for. Off silences only the check-in and the Zero hints; guards,
hard lines and `fieldkit inbox add` do not depend on it. Never raises."""

from fieldkit import asking
import json
import os
import sys
from pathlib import Path

OFFER = ("Run one coordinator session (Zero) that watches your other sessions? Y/N - "
         "change later with `fk zero on|off`.")
TIP = "Tip: `fk zero on` gives you one coordinator."


def path():
    return Path(os.environ.get("FIELDKIT_ZERO_SWITCH") or (Path.home() / ".fieldkit" / "zero" / "switch.json"))


def _read():
    try:
        d = json.loads(path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(**kv):
    d = {**_read(), **kv}
    p = path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
        tmp.replace(p)
    except OSError:
        pass
    return d


def seat_note():
    return path().with_name("seat.json")


def transcript_on_disk(stems, proj):
    """-> the first listed transcript found under `proj`, or "". The one full walk: a stat per folder and name."""
    try:
        with os.scandir(proj) as it:
            dirs = [e.path for e in it if e.is_dir()]
    except OSError:
        return ""
    for d in dirs:
        for s in stems:
            f = os.path.join(d, f"{s}.jsonl")
            if os.path.exists(f):
                return f
    return ""


def _read_note(note):
    try:
        return json.loads(note.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_note(note, said):
    try:
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text(json.dumps(said), encoding="utf-8")
    except OSError:
        pass                                          # nothing kept: the next call walks again, the answer is the same


def _still_there(found, stems):
    return bool(found) and Path(found).stem in stems and os.path.exists(found)


def seat_on_disk(walk=transcript_on_disk):
    """True when a transcript listed in rules/permanent_zero.json is on this computer.

    Every hook call asks this, so the folders are not walked every time (2026-12-23: 5,087 project folders were
    stat-ed on every tool call of every session, two thirds of the hook's time). The answer is kept beside the switch
    file: a found transcript holds until that file is gone; a "none" holds until the listed names change or a project
    folder is added or removed (the projects folder's own modified time)."""
    from ..core.rulesroot import rules_root
    f = os.environ.get("FIELDKIT_PERMANENT_ZERO") or (rules_root() / "rules" / "permanent_zero.json")
    stems = sorted(str(s) for s in json.loads(Path(f).read_text(encoding="utf-8")).get("transcripts") or [])
    proj = Path.home() / ".claude" / "projects"
    if not stems or not proj.is_dir():
        return False
    key = [stems, os.stat(proj).st_mtime_ns]
    note = seat_note()
    kept = _read_note(note)
    if _still_there(str(kept.get("found") or ""), stems):
        return True
    if kept.get("none") == key:
        return False
    found = walk(stems, proj)
    _write_note(note, {"found": found} if found else {"none": key})
    return bool(found)


def has_seat():
    """True when this machine already runs a Zero: the owner's own setup keeps working after the upgrade. The cheap
    proof first (an open net is one small file), then the transcripts."""
    try:
        from . import net
        if net.is_open(net.load_net()):
            return True
    except Exception:  # noqa: BLE001
        pass
    try:
        return seat_on_disk()
    except Exception:  # noqa: BLE001
        pass
    return False


def enabled():
    d = _read()
    if isinstance(d.get("enabled"), bool):
        return d["enabled"]
    return has_seat()


def set_enabled(on):
    return _write(enabled=bool(on), offered=True)


NO_PERSON_ENV = ("FIELDKIT_TASK_ID", "FIELDKIT_JOB_DIR", "CI")   # a headless job or a CI runner: nobody to answer


def at_screen():
    """A person at a real terminal: stdin and stdout are a TTY, no agent, no autopilot, no headless job, no CI.
    Owner rule: no prompt without a screen (2026-12-16; PR 1803 read the e2e search sentence as its answer)."""
    try:
        from ..capture.cleanslate import real_terminal
        if not real_terminal():
            return False
    except Exception:  # noqa: BLE001
        return False
    return os.environ.get("FIELDKIT_AUTOPILOT") != "1" and not any(os.environ.get(k) for k in NO_PERSON_ENV)


def offer(ask=asking.read):
    """At the guided first run only, once: ask the plain line. No answer (or anything but y) = OFF. -> True when asked.
    With no person at a screen it asks nothing, reads nothing and records nothing: Zero stays off, the offer waits."""
    d = _read()
    if d.get("offered") or isinstance(d.get("enabled"), bool) or has_seat():
        return False
    if not at_screen():
        return False
    try:
        a = str(ask(OFFER + " ")).strip().lower()
    except (EOFError, KeyboardInterrupt):
        a = ""
    _write(enabled=a in ("y", "yes"), offered=True)
    return True


def tip():
    """Once per machine, when Zero is off and a second session or side job starts: the one-line tip, else ''."""
    d = _read()
    if enabled() or d.get("tipped"):
        return ""
    _write(tipped=True)
    return TIP


def main(verb):
    on = verb == "on"
    if "-h" in sys.argv or "--help" in sys.argv:
        print(f"usage: fieldkit zero {verb}   ({'turn the coordinator session (Zero) on' if on else 'turn Zero off: no check-in, no Zero hints'})")
        return 0
    set_enabled(on)
    print("Zero is ON: your sessions check in with one coordinator." if on else
          "Zero is OFF: no coordinator check-in, no Zero hints. Guards and `fk inbox add` still work.")
    print("NEXT: " + ("fk zero status" if on else "fk zero on   (to turn it back on)"))
    return 0
