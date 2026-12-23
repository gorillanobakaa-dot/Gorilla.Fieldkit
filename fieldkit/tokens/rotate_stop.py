"""R1 (docs/HARNESS-PLAN.md): past the ROTATE line the session may only hand over.

Runs inside the tool router's PreToolUse hook on every tool call, so it imports nothing heavier than the standard
library (the hook process has a 100 ms budget, tests/test_zero_command.py). The level comes from the mark the prompt
hook writes (fieldkit/tokens/rotate.py: hook_line); nothing is measured here.
"""
import json
import os
import re
import socket
from pathlib import Path
from ..core.settings import state_root as _state_root
from . import brain

# What still runs past ROTATE: committing, pushing, the handover itself, reading state, and writing the handover
# note or the Board row.
HANDOVER_CMD = re.compile(r"\bfieldkit\s+(rotate|ship|task|privacy|testcost|zero|inbox|sessions|sitrep|antigravity\s+start-session)\b"
                          r"|\bgit\s+(status|add|commit|log|diff|show|rev-parse|branch|worktree\s+list)\b"
                          r"|\bgh\s+pr\s+(create|view|checks)\b")
HANDOVER_FILES = ("PLAN.md", "HANDOFF.md")


def zero_session(stem, host=None):
    """True when this session id holds the Zero seat now (NET.yaml `zero`). Owner 2026-11-10: "Zero never rotates" -
    the exemption follows the seat, not one transcript id. The seat is named by its station
    (`agent:FIRST8@computer`); `session` is there only when Zero took the seat from its own shell on this computer, so
    a seat mirrored over the cable or handed over by name has no `session` and was not recognized (2026-12-10: Zero
    was told to hand over). Read with regexes: the hook loads no YAML parser (100 ms budget).
    FIELDKIT_COORDINATION_DIR overrides the folder. Never raises."""
    try:
        d = os.environ.get("FIELDKIT_COORDINATION_DIR") or (_state_root(Path(__file__).resolve().parents[2]) / "state" / "coordination")
        block = re.search(r"(?m)^zero:[ \t]*\n((?:[ \t]+.*\n?)+)", (Path(d) / "NET.yaml").read_text(encoding="utf-8"))
        if not stem or block is None:
            return False
        seat = dict(re.findall(r"(?m)^[ \t]+(session|station):[ \t]*['\"]?([^'\"\s]+)", block.group(1)))
        if seat.get("session") == stem:
            return True
        who, _, computer = seat.get("station", "").partition(":")[2].rpartition("@")
        return len(who) == 8 and who == stem[:8] and computer == (host or socket.gethostname())
    except Exception:  # noqa: BLE001 - no net, unreadable file: not Zero
        return False


def permanent_zero(stem):
    """True when this transcript stem is exempt from rotation: the session that is Zero now (zero_session), or one the
    owner listed (2026-11-09, rules/permanent_zero.json; FIELDKIT_PERMANENT_ZERO overrides the path). Never raises."""
    if zero_session(stem):
        return True
    try:
        f = os.environ.get("FIELDKIT_PERMANENT_ZERO") or (__import__("fieldkit.core.rulesroot", fromlist=["x"]).rules_root() / "rules" / "permanent_zero.json")
        return bool(stem) and stem in (json.loads(Path(f).read_text(encoding="utf-8")).get("transcripts") or [])
    except Exception:  # noqa: BLE001 - unreadable list: nobody is exempt
        return False


def _said_dir():
    root = os.environ.get("FIELDKIT_ROTATE_DIR") or (_state_root(Path(__file__).resolve().parents[2]) / "state" / "rotate")
    return Path(root) / "said"


def read_mark(mark):
    """-> the mark. Raises OSError or ValueError when it cannot be read; a file being replaced (Windows) is tried again."""
    import time
    for wait in (0.01, 0.03, None):
        try:
            d = json.loads(mark.read_text(encoding="utf-8"))
            break
        except FileNotFoundError:
            raise
        except OSError:
            if wait is None:
                raise
            time.sleep(wait)
    if not isinstance(d, dict) or d.get("level") not in ("OK", "WARN", "ROTATE", "COMPACT"):
        raise ValueError(f"not a rotate mark: {mark}")
    return d


def write_mark(mark, record):
    """Write the whole mark to a temporary file, then rename it: a reader never sees half of one."""
    import time
    mark.parent.mkdir(parents=True, exist_ok=True)
    tmp = mark.with_name(f"{mark.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(record), encoding="utf-8")
    for wait in (0.01, 0.03, None):
        try:
            os.replace(tmp, mark)
            return
        except PermissionError:                           # another hook has it open (Windows)
            if wait is None:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(wait)


def repair_mark(stem, level, how="handover"):
    """Write the session's mark when it is missing or damaged; a good one is the prompt hook's and stays. -> bool."""
    import time
    mark = _said_dir() / (stem + ".json")
    try:
        read_mark(mark)
        return False
    except (OSError, ValueError):
        write_mark(mark, {"level": level, "t": time.time(), "owner": False, "how": how})
        return True


def _successor(stem):
    """-> the record of this session's confirmed successor (state/rotate/rotated), or None."""
    try:
        d = json.loads((_said_dir().parent / "rotated" / (stem + ".json")).read_text(encoding="utf-8"))
        return d if d.get("successor") else None
    except (OSError, ValueError, AttributeError):
        return None


def _optout_log(why):
    """Every use of the FIELDKIT_ROTATE=off opt-out is logged (owner O4, 2026-11-22). Never raises."""
    try:
        import time
        d = _said_dir().parent
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "optout.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {why}\n")
    except Exception:  # noqa: BLE001
        pass


_BLOCK = ("SESSION ROTATION STOP (fieldkit rotate, R1): this session is over the ROTATE line, so it may only "
          "hand over: commit, push, write HANDOFF.md or the Board row, then `python -m fieldkit rotate handover "
          "...` and start the successor. This call is not part of that.")


#: What the paused brain may still run: write things down, ask, commit, ship. Never the handover itself (`fieldkit
#: rotate`, `fieldkit task`, a new session): nothing takes the brain's place.
CEILING_CMD = re.compile(r"\bfieldkit\s+(inbox|sitrep|ship|privacy|zero)\b"
                         r"|\bgit\s+(status|add|commit|log|diff|show|rev-parse|branch)\b")


def _ceiling_call(tool, ti):
    if tool in ("bash", "powershell", "run_command"):
        return bool(CEILING_CMD.search(ti.get("command") or ti.get("CommandLine") or ti.get("commandLine") or ""))
    return False


def _handover_call(tool, ti):
    """True when the call is part of handing over (the allow list)."""
    if tool in ("bash", "powershell", "run_command"):
        cmd = ti.get("command") or ti.get("CommandLine") or ti.get("commandLine") or ""
        return bool(HANDOVER_CMD.search(cmd))
    if tool in ("edit", "write", "multiedit", "notebookedit", "read", "read_file", "write_file", "edit_file"):
        fp = (ti.get("file_path") or ti.get("notebook_path") or ti.get("Path")
              or ti.get("AbsolutePath") or ti.get("TargetFile") or "")
        name = Path(fp).name if fp else ""
        return name in HANDOVER_FILES or (name.startswith("rotate-") and name.endswith(".md"))
    return tool.startswith("mcp__ccd_") or tool in ("antigravity_start_session", "mcp_fieldkit_antigravity_start_session")


#: a transcript this large with no readable model call is not a new session (another product's format): not judged OK
NEW_MAX_BYTES = 200_000


def _measure_new(tp, mark):
    """No mark yet: measure the session now, write its mark, -> the mark (owner, 2026-12-06: a new session is measured,
    not blocked). Raises when it cannot be measured, so the caller still fails closed."""
    import time

    from . import rotate, session_cost as sc
    path = Path(tp)
    size = path.stat().st_size
    adapter, _ = sc.resolve(str(path), [])
    if adapter is not None and adapter.name != "claude-code":
        return {"level": "OK", "how": "advise"}             # not a Claude Code session: this stop is not for it
    row = rotate.judged(rotate.measure(sc.ClaudeCode(), path))
    if not row["calls"] and size > NEW_MAX_BYTES:
        raise ValueError("no model call could be read from a long transcript")
    m = {"level": row["level"], "t": time.time(), "owner": False, "how": rotate.surface(row)["how"]}
    write_mark(mark, m)
    return m


def stop_refusal(call):
    """PreToolUse: -> the refusal text when this session is over the ROTATE line (or its state is unknown) and the call
    is not part of handing over, else None. A missing mark is measured at once (owner, 2026-12-06). Fails CLOSED (owner
    O4, 2026-11-22): an unreadable mark, or a session that cannot be measured, blocks every tool except the handover;
    every tool counts, Read, Grep and Agent included."""
    tool, ti = ((call or {}).get("tool_name") or "").lower(), (call or {}).get("tool_input") or {}
    try:
        if os.environ.get("FIELDKIT_JOB_DIR"):
            return None                                   # inside an autopilot job the budget hook enforces it
        if os.environ.get("FIELDKIT_ROTATE") == "off":
            _optout_log(f"FIELDKIT_ROTATE=off: {call.get('tool_name')} allowed ({call.get('session_id') or '?'})")
            return None
        tp = call.get("transcript_path")
        if not tp:
            return None                                   # no transcript: nothing identifies a session to hold
        if permanent_zero(Path(tp).stem) and brain.ceiling(Path(tp).stem) is None:
            return None                                   # owner 2026-11-09: Session 0 never rotates
        mark = _said_dir() / (Path(tp).stem + ".json")
        try:
            m = read_mark(mark) if mark.exists() else _measure_new(tp, mark)
        except Exception:  # noqa: BLE001 - unreadable mark, or not measurable: the state is unknown
            if _handover_call(tool, ti):
                return None
            return ("SESSION ROTATION STOP (unknown state): the rotate mark for this session is unreadable, or it has "
                    "none and could not be measured, so only the handover runs (fail closed). Run `python -m fieldkit rotate check "
                    f"--session {Path(tp).stem}` to write it; set FIELDKIT_ROTATE=off only to repair this (each use is logged).")
        if m.get("ceiling") and m["level"] == "ROTATE":   # the brain of extreme-fable at the owner's ceiling
            line = brain.ceiling(Path(tp).stem)
            if line is None or line > float(m["ceiling"]):
                return None                               # the owner raised it or ended the mode: the next prompt re-measures
            return None if _ceiling_call(tool, ti) else brain.paused_text(float(m.get("usd") or line), line)
        if m["level"] != "ROTATE" or _handover_call(tool, ti) or m.get("how") in ("in-place", "advise"):
            return None
        if m.get("how") == "window":                      # a terminal: locked only after its successor is confirmed
            rec = _successor(Path(tp).stem)
            return rec and (f"SESSION ROTATION STOP: the work goes on in {rec.get('where') or 'another terminal window'} "
                            f"(session {rec['successor']}). This session is locked; stop here.")
        return _BLOCK
    except Exception:  # noqa: BLE001 - the check itself broke: fail closed, but handing over still runs
        try:
            return None if _handover_call(tool, ti) else _BLOCK
        except Exception:  # noqa: BLE001
            return _BLOCK
