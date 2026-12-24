"""The successor of a terminal session: a named terminal window, confirmed by the new session's first record.

The old session is locked (state/rotate/rotated/<id>.json) only after that record is seen. When the start fails, nothing
is written and the old session goes on (docs/P53-ACTION-PLAN.md, A4.3 and A4.4).
"""
import os
import re
import time
import uuid
from pathlib import Path

from fieldkit import proc as fkproc

#: how long a new terminal session may take to write its first record
CONFIRM_S = 60


def wait_for(find, timeout=None, sleep=time.sleep, clock=time.monotonic):
    """-> what find() returns once it is true, or None when the time is up. Asks at least once."""
    end = clock() + (CONFIRM_S if timeout is None else timeout)
    while True:
        got = find()
        if got:
            return got
        if clock() >= end:
            return None
        sleep(0.5)


def agy_session(home, launch_id, since):
    """-> the id of the `agy` conversation whose first input carries launch_id, or None."""
    brain = Path(home) / ".gemini" / "antigravity-cli" / "brain"
    for logs in brain.glob("*/.system_generated/logs"):
        for name in ("transcript_full.jsonl", "transcript.jsonl"):       # the short one may cut a long input
            f = logs / name
            try:
                if f.stat().st_mtime < since - 2:
                    continue
                with open(f, "rb") as fh:
                    if launch_id.encode() in fh.read(2_000_000):
                        return logs.parent.parent.name
            except OSError:
                continue
    return None


WALK_EVERY = 20        # polls (0.5 s each) between looks into every project folder


def first_record_of(root, new, cwd, polls):
    """The new session's transcript once it holds a byte. Looks in the folder of the working directory (its name is the
    path with each non-alphanumeric turned into a dash); every project folder only on the first poll and every
    WALK_EVERY-th, in case Claude named the folder otherwise. `polls` counts the calls."""
    polls.append(1)
    here = Path(root) / re.sub(r"[^A-Za-z0-9]", "-", str(cwd)) / f"{new}.jsonl"
    try:
        if here.stat().st_size:
            return here
    except OSError:
        pass
    if (len(polls) - 1) % WALK_EVERY:
        return None
    return next((f for f in Path(root).glob(f"*/{new}.jsonl") if f.stat().st_size), None)


def start_claude(row, brief, title, popen=None, projects=None, timeout=None, launch=None):
    """Open a named terminal window with a fresh `claude` that reads the brief; lock the old session once the new one
    has its first record. -> the rotation record. Raises RuntimeError or OSError when it did not start."""
    from ..agents.bridge import _agent_argv
    from ..antigravity import session_start
    from ..buildh.task import AGENT_ENV
    from . import session_cost as sc

    new = str(uuid.uuid4())
    cwd = row.get("cwd") if row.get("cwd") and Path(row["cwd"]).is_dir() else os.getcwd()
    argv = _agent_argv("claude", f"Read the brief in {Path(brief).resolve()} and continue that work.")
    argv[1:1] = ["--session-id", new, "--name", title]
    window = f"claude: {title}"
    launch_argv, kw = (launch or session_start.launch_visible_argv)(argv, window, cwd=cwd)
    if launch_argv == argv:
        raise RuntimeError("no terminal program was found to open a window with")
    # without this session's own marks: the new one is a session of its own, not a child of this one
    kw["env"] = {k: v for k, v in os.environ.items() if k not in AGENT_ENV}
    proc = (popen or fkproc.Popen)(launch_argv, **kw)
    root = Path(projects) if projects else sc.ClaudeCode().root

    polls = []

    def first_record():
        return first_record_of(root, new, cwd, polls)

    if wait_for(first_record, timeout) is None:
        code = proc.poll()
        raise RuntimeError(f"the new session wrote no record in the window \"{window}\""
                           + (f" (the launcher ended with code {code})" if code else "") + "; close that window if it is open")
    rec = {"old_session": row["session"], "successor": new, "title": title, "where": f"window {window}", "surface": "cli",
           "brief_file": str(brief), "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    session_start._mark_rotated(row["session"], rec)
    return rec
