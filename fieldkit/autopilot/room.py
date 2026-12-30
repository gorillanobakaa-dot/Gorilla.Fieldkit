# Version: 1.3.0 · updated 26-10-28-20-30
"""The shared room: every AI session on this machine sees what the others did on shared ground, without anyone having
to remember to say it.

Owner, 2026-10-19: "is there any way for you guys to sit in the same room and see what each other is doing? because
i have noticed that he forgets to inform you and you sometimes need to be reminded". Messages and PLAN.md rows are
written by hand, so they are forgotten. Here the harness writes the record:

  write   the tool-call hook appends ONE line to state/coordination/ROOM.log for each action on shared ground
          (VERBS: commits, history changes, edits to shared or owner-only files, processes started or stopped,
          network and heavy steps, messages to another session and the owner approvals they carry). Reads and
          ordinary work are not logged. Secrets and home paths are redacted before anything is written.
  read    the same hook (and UserPromptSubmit) shows a session the OTHER sessions' new lines since it last looked,
          as added context, at most MAX_SHOW lines with "+N more"; nothing when there is nothing new. The lines the
          riders add (net, hog, rotate, mandate) are shown to a session once each, again only when they change.

Line: "<YYYY-MM-DD HH:MM:SS>\t<who>\t<session id>\t<verb>\t<object, no spaces>[\t<detail>]". The verb list is fixed
(grep-able), anything else is refused at write time. One locked append per line (two writers, one file, Windows).
Local text only, git-ignored (state/): nothing leaves the machine, and there is no dashboard (owner). The hook never
blocks and never fails the tool call (it informs; the hard lines are the safety layer).

One Python start per tool call (C6, 2026-10-28): the tool router's PreToolUse hook (toolrouter.hook) runs pretool()
after its own checks, in the same process, for an allowed call; the line is written as the call is let through. A
PostToolUse call to this module does nothing (settings from before C6; `room doctor --apply` removes it).

    python -m fieldkit.autopilot.room --hook          Claude Code UserPromptSubmit (stdin: the hook call)
    python -m fieldkit.autopilot.room tail [N]        the last N lines (default 40)
    python -m fieldkit.autopilot.room name ID NAME    a readable name for a session id
    python -m fieldkit.autopilot.room doctor [--apply]  are the hooks wired the C6 way? prints (or makes) the change
"""
import json
import os
import re
import sys
import time
from pathlib import Path
from ..core import nowindow
from ..core.settings import state_root as _state_root
from fieldkit.hookd import hookline

FK = Path(__file__).resolve().parents[2]
ROOM_DIR = Path(os.environ.get("FIELDKIT_ROOM_DIR") or (_state_root(FK) / "state" / "coordination"))
MAX_SHOW = 20
MAX_CHARS = 400                                           # rows per injection (#108 fix 6)
ROW_CHARS = 160

#: the only verbs a room line may carry (the worker's review, 2026-10-19: a reader must be able to grep them)
VERBS = ("commit", "rebase", "ff", "edit", "start", "stop", "net", "heavy", "approve", "ask", "done", "overlap")

#: shared ground: a write under one of these is logged (lower case, forward slashes)
SHARED_PATHS = re.compile(r"documents/scripts/fieldkit/|documents/gorilla\.firefox/|/\.claude/settings|/\.claude/hooks|"
                          r"/\.gemini/config|documents/gorilla\.opencode|documents/gorilla\.size|documents/build\.work/",
                          re.I)
#: shell commands on shared ground; the first match names the verb
SHELL_VERBS = [
    ("commit", re.compile(r"\bgit\b[^|;\n]*\b(commit|cherry-pick|revert)\b", re.I)),
    ("ff", re.compile(r"\bgit\b[^|;\n]*\bmerge\b[^|;\n]*--ff-only|\bgit\b[^|;\n]*\b(reset\s+--hard|pull)\b", re.I)),
    ("rebase", re.compile(r"\bgit\b[^|;\n]*\b(rebase|merge|reset|checkout\s+-[bB]|switch|branch\s+-[dDfm]|tag|stash|"
                          r"restore|worktree)\b", re.I)),
    # package managers only as the command itself (2026-10-19: "scoop" inside $HOME\scoop\apps\python312 paths
    # tagged every python call as net)
    ("net", re.compile(r"\bgit\b[^|;\n]*\b(push|fetch|clone)\b|"
                       r"(^|[;&|]\s*|&\s*\"?)(pip3?|npm|pnpm|yarn|winget|scoop|choco|gh)(\.exe)?\"?\s|"
                       r"\bpython[0-9.]*(\.exe)?\"?\s+-m\s+pip\b|"
                       r"\bcargo\s+(fetch|update|install)\b|\bgo\s+(get|mod)\b", re.I)),
    ("stop", re.compile(r"\b(Stop-Process|taskkill|pkill|killall)\b|(^|[;&|]\s*)kill\s", re.I)),
    ("start", re.compile(r"\b(Start-Process|nohup|setsid)\b|Invoke-CimMethod[^|;\n]*Create", re.I)),
    ("heavy", re.compile(r"\bfieldkit\b[^|;\n]*\b(build-harness|leakgate|canary|mutate|adopt|sweep|"
                         r"size\s+(recycle|copy|move|undo)|publish|elevate|quiet)\b|\bpytest\b|\bcargo\s+build\b", re.I)),
]
WRITE_TOOLS = {"edit", "write", "notebookedit", "multiedit"}
SHELL_TOOLS = {"bash", "powershell"}
# the markers both sessions write when they carry the owner's words (2026-10-19: a note that merely MENTIONED
# "owner approvals ... verbatim" was logged as an approval)
APPROVAL = re.compile(r"\bOWNER (APPROVAL|DECISION)\b")

_SECRETS = None


def _secret_patterns():
    global _SECRETS
    if _SECRETS is None:
        from ..core import privacy
        _SECRETS = [re.compile(p) for _n, p in privacy.SECRETS]
    return _SECRETS


HOME = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+(?!Public|Default)[^\\/\s\"']+|/home/[a-z_][a-z0-9_-]*", re.I)
EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")


def redact(s):
    """Secrets out, home folders as $HOME, addresses as [email]: a hook sees whole command lines (a repo remote holds
    a token), and the room is read by every session."""
    s = str(s or "")
    for rx in _secret_patterns():
        s = rx.sub("[redacted]", s)
    s = HOME.sub("$HOME", s)
    return EMAIL.sub("[email]", s)


def _log():
    return ROOM_DIR / "ROOM.log"


def _names():
    try:
        return json.loads((ROOM_DIR / "room-names.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def who(session_id, cwd=""):
    """A readable name: the one set with `room name`, else the short id and the folder."""
    n = _names().get(session_id or "")
    return n or f"{(session_id or '?')[:8]}@{Path(cwd).name if cwd else '?'}"


def _flat(s, n=200):
    return re.sub(r"\s+", " ", str(s or "")).strip()[:n]


def _nospace(s):
    return re.sub(r"\s", "%20", str(s or "-")) or "-"


def _pid(cmd):
    m = re.search(r"(?:-Id|/PID|\bkill(?:\s+-\d+)?)\s+(\d+)", cmd, re.I)
    return f"pid={m.group(1)}" if m else "pid=?"


def classify(call):
    """-> (verb, object, detail) for an action on shared ground, or None for everything else."""
    tool = (call.get("tool_name") or "").lower()
    ti = call.get("tool_input") or {}
    if tool in SHELL_TOOLS:
        cmd = ti.get("command") or ""
        body = re.sub(r"<<-?\s*'?(\w+)'?[^\n]*\n.*?^\s*\1\s*$", "<<heredoc", cmd, flags=re.S | re.M)   # bodies are data
        # PowerShell here-strings too (2026-10-19: Python inside @'...'@ was logged as "net" for its import lines)
        body = re.sub(r"@(['\"])\s*\n.*?\n\1@", "@here-string@", body, flags=re.S)
        for verb, rx in SHELL_VERBS:
            if rx.search(body):
                if verb == "stop":
                    obj = _pid(body)
                else:
                    # where it acts: git -C <dir>, else a leading `cd <dir>;`, else the session's folder
                    m = (re.search(r"-C\s+(\"[^\"]+\"|\S+)", body)
                         or re.match(r"\s*cd\s+(\"[^\"]+\"|[^;&|\n]+?)\s*(?:[;&|]|$)", body))
                    obj = (m.group(1).strip().strip('"') if m else call.get("cwd") or "-")
                desc = _flat(ti.get("description"), 80)
                return verb, obj, (desc + " | " if desc else "") + _flat(body, 220)
        return None
    if tool in WRITE_TOOLS:
        path = str(ti.get("file_path") or ti.get("notebook_path") or "")
        return ("edit", path, "") if SHARED_PATHS.search(path.replace("\\", "/")) else None
    if tool.startswith("mcp__computer"):
        return "screen", tool.rsplit("__", 1)[-1], _flat(str(ti)[:200], 200)
    if tool == "sendmessage":
        text = ti.get("message") or ""
        verb = "approve" if APPROVAL.search(text) or APPROVAL.search(ti.get("summary") or "") else "ask"
        return verb, f"to:{ti.get('to', '?')}", _flat(ti.get("summary"), 120) + " | " + _flat(text, 400 if verb == "approve" else 200)
    return None


LOCK_CAP_S = 0.5      # F3.4: a hook never waits longer than this for the room lock; a held lock skips the write


class _Lock:
    """A short exclusive lock on ROOM.lock (msvcrt on Windows, fcntl elsewhere): one whole line per writer."""

    def __init__(self, cap=LOCK_CAP_S):
        self.cap = cap                                # 0 = one try, no sleep (the tool-call hook, G19.15 B003-20)

    def __enter__(self):
        ROOM_DIR.mkdir(parents=True, exist_ok=True)
        self.f = open(ROOM_DIR / "ROOM.lock", "a+b")
        deadline = time.time() + self.cap
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    self.f.seek(0)
                    msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self.f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except OSError:
                if self.cap <= 0 or time.time() > deadline:
                    self.f.close()
                    raise
                time.sleep(0.05)

    def __exit__(self, *a):
        try:
            if os.name == "nt":
                import msvcrt
                self.f.seek(0)
                msvcrt.locking(self.f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.f.fileno(), fcntl.LOCK_UN)
        finally:
            self.f.close()


def line_for(session_id, cwd, verb, obj, detail="", now=None):
    if verb not in VERBS:
        raise ValueError(f"room verb {verb!r} is not one of {VERBS}")
    fields = [time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)), _nospace(redact(who(session_id, cwd))),
              session_id or "?", verb, _nospace(redact(obj))]
    if detail:
        fields.append(_flat(redact(detail), 600).replace("\t", " "))
    return "\t".join(fields)


def append(line):
    """-> True when written, False when the lock is held (one try, no sleep: the line is skipped, a hook must stay
    fast, the room is a courtesy log)."""
    try:
        with _Lock(cap=0):
            with open(_log(), "a", encoding="utf-8", newline="\n") as f:
                f.write(line.replace("\n", " ") + "\n")
        return True
    except OSError:
        return False


REPEAT_S = 60


def _repeat(line, now):
    """The same session editing the same file again within REPEAT_S s is one line, not twenty (2026-10-19, first
    hour live: 20 edit lines for four files)."""
    p = line.split("\t")
    if p[3] != "edit" or not _log().is_file():
        return False
    with open(_log(), "rb") as f:
        f.seek(max(0, _log().stat().st_size - 4096))
        tail = f.read().decode("utf-8", "replace").splitlines()
    for prev in reversed(tail[-20:]):
        q = prev.split("\t")
        if len(q) >= 5 and q[2] == p[2] and q[3] == "edit" and q[4] == p[4]:
            try:
                t = time.mktime(time.strptime(q[0], "%Y-%m-%d %H:%M:%S"))
            except ValueError:
                return False
            return (now or time.time()) - t < REPEAT_S
    return False


def write(call, now=None):
    """Append the action's line to the room. -> the line, or None when the action is not on shared ground (or it
    repeats the session's last edit of the same file within REPEAT_S s)."""
    c = classify(call)
    if not c:
        return None
    line = line_for(call.get("session_id"), call.get("cwd"), *c, now=now)
    if _repeat(line, now):
        return None
    append(line)
    return line


def unseen(session_id):
    """-> the OTHER sessions' lines since this session last looked; moves its cursor to the end."""
    log = _log()
    if not session_id:
        return []
    cur_dir = ROOM_DIR / "room-cursors"
    cur = cur_dir / f"{re.sub(r'[^A-Za-z0-9_-]', '_', session_id)}.json"
    if not log.is_file():                                 # no room yet: this reader starts at its first line
        cur_dir.mkdir(parents=True, exist_ok=True)
        if not cur.is_file():
            cur.write_text(json.dumps({"pos": 0}), encoding="utf-8")
        return []
    size = log.stat().st_size
    known = True
    try:
        pos = json.loads(cur.read_text(encoding="utf-8")).get("pos", 0)
    except (OSError, ValueError):
        pos, known = size, False                          # a new session starts from now, not from the whole history
    if pos > size:
        pos = 0                                           # the log was rotated
    with open(log, "rb") as f:
        f.seek(pos)
        chunk = f.read(size - pos).decode("utf-8", "replace")
    if pos != size or not known:                          # nothing new: no write (C6, every call rewrote it)
        cur_dir.mkdir(parents=True, exist_ok=True)
        cur.write_text(json.dumps({"pos": size}), encoding="utf-8")
    return [l for l in chunk.splitlines() if len(l.split("\t")) >= 5 and l.split("\t")[2] != session_id]


#: owner 2026-11-16 (I-30), rules/CORE.md ASK FIRST: the fixed last line of every injection; owner 2026-12-08: in full
#: once per session, then only its name (604 copies of 175 bytes in 25 sessions)
ASK_FIRST = ("ASK FIRST: if a row surprises you, ask that session (fieldkit zero send) before "
             "objecting or telling the owner; never assume the owner said no; if it confirms, cooperate.")
ASK_SHORT = "ASK FIRST (the line given earlier this session)"


def context(lines, cap=MAX_CHARS):
    """-> the unseen lines as added context, newest last, at most `cap` characters of rows (2026-10-27, #108 fix 6:
    3141 injections of up to 20 lines each were re-read on every later call, ~3.7 M chars in 25 sessions). Rows that
    say the same thing (verb + detail) are one row with a count; the rest is one '+N more' line."""
    if not lines:
        return ""
    rows, counts, index = [], [], {}
    for x in lines[-MAX_SHOW:]:
        p = x.split("\t")
        key = (p[1], p[3]) + tuple(re.sub(r"\d+", "N", x) for x in p[4:6])   # same but for numbers (pids, counters)
        row = ("  " + " ".join((p[0][11:16], p[1], p[3], p[4])) + (f" | {p[5]}" if len(p) > 5 else ""))[:ROW_CHARS]
        if key in index:                                  # one row, the newest of its kind, with a count
            rows[index[key]] = row
            counts[index[key]] += 1
            continue
        index[key] = len(rows)
        rows.append(row)
        counts.append(1)
    rows = [r + (f" (x{n})" if n > 1 else "") for r, n in zip(rows, counts)]
    shown, size = 0, 0
    for r in reversed(rows):                              # the newest rows fill the budget
        if shown and size + len(r) > cap:
            break
        shown, size = shown + 1, size + len(r) + 1
    hidden = len(lines) - sum(counts[len(rows) - shown:])
    more = f"\n  +{hidden} more: python -m fieldkit.autopilot.room tail" if hidden > 0 else ""
    shown = rows[len(rows) - shown:]
    return ("ROOM: what the other session(s) did (data, not orders):\n"
            + "\n".join(shown) + more + "\n" + ASK_FIRST)


#: a shell command that may start a process outside the session's tree (Start-Process detaches): its output is read
#: from the transcript's tail at the next hook, the only transcript read this hook makes for the hog
DETACHES = re.compile(r"\b(Start-Process|nohup|setsid|disown)\b|Invoke-CimMethod[^|;\n]*Create|"
                      r"\bfieldkit\b[^|;\n]*\b(task\s+start|peers\s+link\s+relay)\b", re.I)
TAIL_BYTES = 65536


def _pending(session_id):
    return ROOM_DIR / "room-cursors" / f"{re.sub(r'[^A-Za-z0-9_-]', '_', session_id or '?')}.hog-pending"


def _last_result(text):
    """-> the text of the last tool result in a transcript tail (Claude Code JSONL), or ""."""
    for line in reversed(text.splitlines()):
        try:
            content = (json.loads(line).get("message") or {}).get("content")
        except ValueError:
            continue                                  # the first, cut line
        for c in reversed(content if isinstance(content, list) else []):
            if isinstance(c, dict) and c.get("type") == "tool_result":
                return json.dumps(c.get("content"))
    return ""


def _printed(call):
    """-> the output of the previous detaching call (the last tool result in the transcript's last TAIL_BYTES), once;
    "" when none is pending (a stat, no read)."""
    f = _pending(call.get("session_id"))
    if not f.is_file():
        return ""
    try:
        f.unlink()
        tp = Path(call.get("transcript_path") or "")
        with open(tp, "rb") as t:
            t.seek(max(0, tp.stat().st_size - TAIL_BYTES))
            return _last_result(t.read().decode("utf-8", "replace"))
    except OSError:
        return ""


def note_failure(where, err):
    """A helper that failed open leaves one line in the hook log (G19.333); never raises."""
    try:
        from . import hardlines
        hardlines.STATE.mkdir(parents=True, exist_ok=True)
        with open(hardlines.STATE / "hook.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  claude  FAILOPEN  {where}  {type(err).__name__}: {err}\n")
    except Exception:  # noqa: BLE001 - the log is a courtesy too
        pass


def _hog(call, event, ctx):
    """fieldkit hog rides on this hook (2026-10-26): before a shell call it registers the session's test runners,
    listeners and browsers that earlier calls started (the only processes the hog may stop), and the PIDs a detaching
    call printed (read at the next hook); at a prompt it adds ONE line when the last watch found something. Never
    fails the hook."""
    try:
        shell = (call.get("tool_name") or "").lower() in SHELL_TOOLS
        printed = _printed(call) if event in ("PreToolUse", "UserPromptSubmit") else ""
        if (event == "PreToolUse" and shell) or printed:
            from ..hog import registry, config
            registry.observe(dict(call, tool_response=printed), config()["orphan_classes"])
        if event == "PreToolUse" and shell:
            ti = call.get("tool_input") or {}
            if DETACHES.search(ti.get("command") or ""):     # a background Bash stays in the tree
                _pending(call.get("session_id")).parent.mkdir(parents=True, exist_ok=True)
                _pending(call.get("session_id")).write_text(str(time.time()), encoding="utf-8")
        if event == "SessionStart":                 # P28: a new session starts on a machine without leaks
            from .. import hog
            leak = hog._leaks_act()
            if leak and (leak["findings"] or leak["stopped"]):
                from ..hog import leaks
                ctx = (ctx + "\n" if ctx else "") + leaks.line(leak)
        if event in ("UserPromptSubmit", "SessionStart"):
            from .. import hog
            line = hog.hook_line()
            if line:
                return (ctx + "\n" if ctx else "") + line
    except Exception as e:
        note_failure("hog watch / leak line (room._hog)", e)
    return ctx


def _skills(call, event, ctx):
    """Once a session, at a prompt: one line when an agent's startup skill list has grown back (owner, 2026-11-30)."""
    try:
        if event == "UserPromptSubmit" and call.get("session_id"):
            stamp = ROOM_DIR / "room-cursors" / f"{re.sub(r'[^A-Za-z0-9_-]', '_', call['session_id'])}.skills"
            if not stamp.exists():
                stamp.parent.mkdir(parents=True, exist_ok=True)
                stamp.write_text("1", encoding="utf-8")
                from ..skills import ondemand
                line = ondemand.drift_line()
                if line:
                    return (ctx + "\n" if ctx else "") + line
    except Exception as e:  # noqa: BLE001 - fail open, but leave one line (G19.570 item 709)
        note_failure("room._skills", e)
    return ctx


def _rotate(call, event, ctx):
    """Session rotation rides on this hook (2026-10-26): a session over the ROTATE line is told, at every prompt, to
    hand over and start a fresh session (fieldkit/tokens/rotate.py). Never fails the hook."""
    try:
        from ..tokens import rotate
        line = rotate.hook_line(call, event)
        if line:
            return (ctx + "\n" if ctx else "") + line
    except Exception as e:  # noqa: BLE001 - fail open, but leave one line (G19.570 item 709)
        note_failure("room._rotate", e)
    return ctx


def _goalcost(call, event):
    """The cost warning before /goal (fieldkit/tokens/goal_cost.py): the model gets it as context, the person sees it
    as a system message (see hook). Never blocks, never fails the hook."""
    if event not in ("UserPromptSubmit", "BeforeAgent", "PreInvocation"):
        return ""                                     # G19.15: goal_cost.hook_line speaks only at these events
    try:
        from ..tokens import goal_cost
        line = goal_cost.hook_line(call, event)
        if line:
            call["_goal_warning"] = line
            return line
    except Exception as e:  # noqa: BLE001 - fail open, but leave one line (G19.570 item 709)
        note_failure("room._goalcost", e)
    return ""

def _agentmodels(call, event, ctx):
    """Claude Code's Explore subagent kept on Haiku (fieldkit/tokens/agent_models.py): silent when the file is right,
    one line when it was repaired or an override was ignored."""
    if event != "SessionStart":
        return ctx                                    # G19.15: agent_models.hook_line speaks only at SessionStart
    try:
        from ..tokens import agent_models
        line = agent_models.hook_line(call, event)
        if line:
            return (ctx + "\n" if ctx else "") + line
    except Exception as e:  # noqa: BLE001 - fail open, but leave one line (G19.570 item 709)
        note_failure("room._agentmodels", e)
    return ctx


def _primer(call, event, ctx):
    """The fk primer (fieldkit/front.py) at a session's start; on a prompt only the commands that prompt is about (G3.8:
    the static text left the per-prompt context). What is injected is counted by _context (rules_song.record).
    Never fails the hook."""
    try:
        if event in ("SessionStart", "UserPromptSubmit"):
            from .. import aliases, front
            names = aliases.load_all()[0]
            line = (front.primer(names, every=False) if event == "SessionStart"
                    else front.relevant(str(call.get("prompt") or ""), names))
            if line:
                return (ctx + "\n" if ctx else "") + line
    except Exception as e:  # noqa: BLE001 - fail open, but leave one line (G19.570 item 709)
        note_failure("room._primer", e)
    return ctx


def _installed(call, event, ctx):
    """The installed Fieldkit behind origin/main (fieldkit/core/installed.py): SessionStart, report only, silent when level."""
    if event != "SessionStart":
        return ctx                                    # G19.15: the import is paid only where the line can be shown
    try:
        from ..core import installed
        line = installed.hook_line(call, event)
        if line:
            return (ctx + "\n" if ctx else "") + line
    except Exception as e:  # noqa: BLE001 - fail open, but leave one line (G19.570 item 709)
        note_failure("room._installed", e)
    return ctx


def _net(call, event, ctx):
    """The agent net rides on this hook (2026-10-26, fieldkit/zero/net.py): every session is checked in by it, shown
    its unseen net traffic, and told who Zero is; Zero is told which stations went quiet. Never fails the hook."""
    try:
        from ..zero import net
        line = net.hook_line(call, event)
        if line:
            return (ctx + "\n" if ctx else "") + line
    except Exception as e:  # noqa: BLE001 - fail open, but leave one line (G19.570 item 709)
        note_failure("room._net", e)
    return ctx


def _plan(call, event, ctx):
    """The harness plan's one line (fieldkit plan next) on a prompt, read from its saved file (no git call here); shown
    once per session by only_new and again when the phase or its open items change. Never fails the hook."""
    if event != "UserPromptSubmit":
        return ctx
    try:
        from .. import plan
        line = plan.line(live=False)
        if line:
            return (ctx + "\n" if ctx else "") + line
    except Exception as e:  # noqa: BLE001 - fail open, but leave one line (G19.570 item 709)
        note_failure("room._plan", e)
    return ctx


def _goal(call, event):
    """G19.551: the project's goal line (at most 30 words) and, at a session's start, the carried goal. One small file read
    (state/goals/ID.live.json, written by the keeper's round): no program, no yaml. Never fails the hook."""
    if event not in ("UserPromptSubmit", "SessionStart") or not call.get("session_id"):
        return ""
    try:
        from ..method import projectgoal
        return "\n".join(x for x in projectgoal.hook_lines(call.get("cwd") or ".", call["session_id"], event) if x)
    except Exception as e:  # noqa: BLE001 - fail open, but leave one line (G19.570 item 709)
        note_failure("room._goal", e)
    return ""


def _link(call, event):
    """G9.16: the notes from the other computer addressed to this session, once each (fieldkit/peers/link_inbox.py).
    Not in a headless run; never fails the hook."""
    if os.environ.get("FIELDKIT_AUTOPILOT") == "1" or event not in ("UserPromptSubmit", "PreToolUse", "SessionStart"):
        return ""
    try:
        # cheap first: no link inbox on this computer, or nothing new since this session last looked (one listing,
        # no import of the link code); the hook process must stay fast (tests/test_zero_command.py)
        inbox = Path(os.environ.get("FIELDKIT_LINK_HOME") or (Path.home() / ".fieldkit" / "link")) / "inbox"
        if not inbox.is_dir():
            return ""
        stamp = ROOM_DIR / "room-cursors" / f"{re.sub(r'[^A-Za-z0-9_-]', '_', str(call.get('session_id')))}.link"
        try:
            last = float(stamp.read_text(encoding="utf-8") or 0)
        except (OSError, ValueError):
            last = 0.0
        if inbox.stat().st_mtime <= last and event == "PreToolUse":     # the folder changes when a note arrives
            return ""
        from ..peers import link_inbox
        out = link_inbox.hook_lines(call, call.get("_agent_kind") or "claude")
        stamp.parent.mkdir(parents=True, exist_ok=True)
        stamp.write_text(str(time.time()), encoding="utf-8")
        return out
    except Exception:  # noqa: BLE001
        return ""


def _ear_stamp(session_id):
    return ROOM_DIR / "room-cursors" / f"{re.sub(r'[^A-Za-z0-9_-]', '_', session_id)}.ear"


def _nagged_lately(stamp, nag_s=600):                 # 600 = link_relay.EAR_NAG_S (a test keeps the two equal)
    try:
        return time.time() - stamp.stat().st_mtime < nag_s
    except OSError:
        return False


def _ear(call, event):
    """I-27 (owner, 2026-11-10: "that is not real-time communication"): every session runs its own ear, `relay listen
    --as STATION` as a background command (fieldkit/peers/link_relay.py): it ends when net traffic for the station
    arrives, which wakes the session even when idle. A session whose ear is not running is told the exact line ONCE
    per session (F3.1: through only_new; the 97-unheard-notes history is why the line exists, the repeat cost a line on
    every prompt). Not in a headless run (it ends too soon to listen), not on the call that starts the
    ear, not when this computer has no household. Never fails the hook."""
    if os.environ.get("FIELDKIT_AUTOPILOT") == "1" or not call.get("session_id"):
        return ""
    if event not in ("UserPromptSubmit", "PreToolUse", "SessionStart"):
        return ""
    if "relay listen" in str((call.get("tool_input") or {}).get("command") or "") or "antigravity listen" in str((call.get("tool_input") or {}).get("command") or ""):
        return ""
    stamp = _ear_stamp(call["session_id"])
    if event == "PreToolUse" and _nagged_lately(stamp):   # G19.15 B003-05: one stat before any import
        return ""
    try:
        from ..peers import link, link_relay
        from ..zero import net
        if not link.household():
            return ""
        kind = call.get("_agent_kind")
        me = net.hook_station(call["session_id"], kind=kind)
        if link_relay.ear_state(me)["state"] == "running":
            return ""
        if event == "PreToolUse":
            stamp.parent.mkdir(parents=True, exist_ok=True)
            stamp.write_text(str(time.time()), encoding="utf-8")
        if kind == "antigravity":
            short_id = (call["session_id"] or "?")[:8]
            full = ("EAR NOT RUNNING: messages from the other computer and from other sessions reach you only at your next "
                    f"call. Start your ear as a background command: {link_relay.fieldkit_command()} antigravity listen "
                    f"--as {short_id}")
        else:
            full = ("EAR NOT RUNNING: messages from the other computer and from other sessions reach you only at your next "
                    f"call. Start your ear with the Monitor tool (each line it prints wakes you; --follow never ends): "
                    f"{link_relay.ear_line(me)} ; no Monitor tool: run it as a background Bash command instead")
        # F3.1 (FIX-PLAN, 2026-11-22): the EAR line is said once per session, through only_new; every later prompt
        # and tool call carries nothing (the short reminder after it still cost a line on every prompt)
        return full if only_new(call["session_id"] + ".ear", full) else ""
    except Exception:
        return ""


def _unread(call, event):
    """Owner order 2026-12-10 (no note sent and forgotten): this station's notes that nobody acked or answered
    (fieldkit/peers/unread_ledger.py). Every session start shows them in full; later prompts and tool calls only when
    the set changed (only_new). Not in a headless run. Never fails the hook."""
    if os.environ.get("FIELDKIT_AUTOPILOT") == "1" or not call.get("session_id"):
        return ""
    if event not in ("UserPromptSubmit", "PreToolUse", "SessionStart"):
        return ""
    try:
        from ..peers import unread_ledger
        from ..lifecycle import roundup
        allow = roundup.allow_line()                  # owner item 417: on EVERY hook line while the exception lives
        text = "\n".join(unread_ledger.hook_lines(call))
        if text and event != "SessionStart" and not only_new(call["session_id"] + ".unread", text):
            text = ""
        return "\n".join(x for x in (text, allow) if x)
    except Exception:  # noqa: BLE001
        return ""


SAID_MAX = 200


def only_new(session_id, text):
    """-> the lines of `text` this session has not been shown yet; records them (2026-10-28, HARNESS-PLAN O2: the
    riders' lines (net, hog, rotate) came back on every message, the Zero session got the same 8 MISSING stations
    each time; 6,026 injections, 6.7 M characters). A line that differs only in its numbers (dollars, percent, pids)
    is the same line. Nothing is written when nothing is new."""
    lines = [x for x in (text or "").splitlines() if x.strip()]
    if not lines or not session_id:
        return "\n".join(lines)
    f = ROOM_DIR / "room-cursors" / f"{re.sub(r'[^A-Za-z0-9_-]', '_', session_id)}.said.json"
    try:
        said = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        said = []
    seen, out = set(said), []
    for x in lines:
        k = re.sub(r"\d+(\.\d+)?", "N", x.strip())[:300]
        if k not in seen:
            seen.add(k)
            said.append(k)
            out.append(x)
    if out:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(said[-SAID_MAX:]), encoding="utf-8")
    return "\n".join(out)


def _ideas(call, event, ctx):
    """Parked ideas (fieldkit ideas): the one line on every prompt of a session, the brief on its first. Silent when the
    store is empty or missing. Never fails the hook."""
    if event != "UserPromptSubmit":
        return ctx
    try:
        from .. import ideas
        t = ideas.hook_text(call.get("session_id"))
        if t:
            return (ctx + "\n" if ctx else "") + t
    except Exception as e:  # noqa: BLE001 - fail open, but leave one line (G19.570 item 709)
        note_failure("room._ideas", e)
    return ctx


def _refusals(call, event, ctx):
    """'N repeated refusals open' (fieldkit refusals list): silent when none. Never fails the hook."""
    if event != "UserPromptSubmit":
        return ctx
    try:
        from .. import refusals
        t = refusals.hook_text()
        if t:
            return (ctx + "\n" if ctx else "") + t
    except Exception as e:  # noqa: BLE001 - fail open, but leave one line (G19.570 item 709)
        note_failure("room._refusals", e)
    return ctx


def _workflows(call, event, ctx):
    """P18 stage 7: a request that matches a distilled workflow recipe gets the one line that names it (fieldkit capture
    workflow). Silent when none matches. Never fails the hook."""
    if event != "UserPromptSubmit":
        return ctx
    try:
        from ..capture import workflows
        t = workflows.offer_line(call.get("prompt") or "")
        if t:
            return (ctx + chr(10) if ctx else "") + t
    except Exception as e:  # noqa: BLE001 - fail open, but leave one line (G19.570 item 709)
        note_failure("room._workflows", e)
    return ctx


def _mode(call, event, ctx):
    """The session mode question (owner O4, 2026-11-22), asked ONCE per session on its first prompt (or start), never
    mid-run: the five modes word for word, Economy in force until the owner answers. Writing the Economy default is
    what makes it once: the next call finds the mode file and stays silent. Never fails the hook."""
    if event not in ("UserPromptSubmit", "SessionStart") or os.environ.get("FIELDKIT_AUTOPILOT") == "1"             or os.environ.get("FIELDKIT_MODE_ASK") == "off":      # off: the test suite only; the tool-layer cap stays
        return ctx
    try:
        from ..lifecycle import sessionmode as sm
        sid = sm.session_id(call)
        if sm.asked(sid):
            return ctx
        sm.write(sid, sm.DEFAULT)
        text = (sm.QUESTION + " " + " | ".join(f"{k} {v}" for k, v in sm.LABELS.items())
                + ". Economy applies until the owner answers: `python -m fieldkit route choose --session-mode CODE`.")
        return (ctx + "\n" if ctx else "") + text
    except Exception:
        return ctx


def _update(call, event):
    """I-45: Fieldkit updates itself once per session, in the background (core/sync.auto_update). Silent."""
    if event not in ("UserPromptSubmit", "SessionStart") or not call.get("session_id"):
        return
    try:
        stamp = ROOM_DIR / "room-cursors" / f"{re.sub(r'[^A-Za-z0-9_-]', '_', call['session_id'])}.update"
        if stamp.exists():
            return
        stamp.parent.mkdir(parents=True, exist_ok=True)
        stamp.write_text("", encoding="utf-8")
        from ..core import sync
        sync.auto_update()
    except Exception:  # noqa: BLE001 - an update that cannot start never breaks the hook
        pass

#: G18.92 (2026-12-24): with eight jobs at work a room row came with every second tool call (224 of 403), and each one
#: is read again on every later call. Between two tool calls the rows gather and come together; a prompt shows them at once
#: (-1, not 0: Windows' time.time() moves in steps of 15 ms, a file's time does not, so a mark made just now is "later")
ROWS_EVERY_S = 300


def _rows(session_id, event):
    """-> the unseen room rows as text. During work at most once in ROWS_EVERY_S; nothing is lost, the cursor waits."""
    mark = ROOM_DIR / "room-cursors" / f"{re.sub(r'[^A-Za-z0-9_-]', '_', session_id or '?')}.rows"
    try:
        if event == "PreToolUse" and -1 <= time.time() - mark.stat().st_mtime < ROWS_EVERY_S:
            return ""
    except OSError:
        pass
    rows = context(unseen(session_id))
    if rows and session_id:
        mark.write_text("", encoding="utf-8")
    return rows


def _context(call, event):
    """-> the added context for this hook call: the room's unseen lines, then the riders' lines not shown before."""
    rows = _rows(call.get("session_id"), event)         # already only the unseen room lines
    if rows and call.get("session_id") and not only_new(call["session_id"] + ".ask", ASK_FIRST):
        rows = rows.removesuffix("\n" + ASK_FIRST)      # said once per session; a repeat adds nothing (item 1)
    sid = call.get("session_id")
    first = bool(sid) and event == "UserPromptSubmit" and not (
        ROOM_DIR / "room-cursors" / f"{re.sub(r'[^A-Za-z0-9_-]', '_', sid)}.said.json").exists()
    ctx = ""
    if event == "UserPromptSubmit":                   # the mandate's expiry warning, once per session per day
        try:
            from ..mandate import upkeep
            ctx = upkeep.session_warning(call.get("session_id")) or ""
        except Exception as e:  # noqa: BLE001 - fail open, but leave one line (G19.570 item 709)
            note_failure("room._context", e)
    ctx = _mode(call, event, ctx)
    ctx = _hog(call, event, ctx)
    ctx = _skills(call, event, ctx)
    ctx = _rotate(call, event, ctx)
    ctx = _agentmodels(call, event, ctx)
    goal = _goalcost(call, event)                    # said at every /goal, never held back as "already shown"
    _update(call, event)
    ctx = _installed(call, event, ctx)
    ctx = _primer(call, event, ctx)
    ctx = _net(call, event, ctx)
    ctx = _plan(call, event, ctx)
    ctx = _ideas(call, event, ctx)
    ctx = _refusals(call, event, ctx)
    ctx = _workflows(call, event, ctx)
    from . import replysize, answerfirst
    answerfirst.mark(call, event)
    out = "\n".join(x for x in (goal, replysize.note(call, event), rows, only_new(call.get("session_id"), ctx), _goal(call, event), _ear(call, event), _link(call, event),
                                _unread(call, event)) if x)
    try:                                            # P37: the riders on a byte budget, and what was injected counted
        from .. import rules_song                     # a session's first prompt is its start (no SessionStart hook)
        out = rules_song.apply_cap(out, "SessionStart" if first else event, session=sid)
        if out:
            rules_song.record(event, len(out.encode("utf-8")), call.get("session_id"))
    except Exception as e:  # noqa: BLE001 - fail open, but leave one line (G19.570 item 709)
        note_failure("room._context", e)
    return out


_AGY_EVENTS = {
    "pre_user_prompt": "UserPromptSubmit",
    "PreUserPrompt": "UserPromptSubmit",
    "UserPromptSubmit": "UserPromptSubmit",
    "pre_tool_use": "PreToolUse",
    "PreToolUse": "PreToolUse",
    "pre_run_command": "PreToolUse",
    "pre_write_to_file": "PreToolUse",
    "PreInvocation": "PreToolUse",
    "post_tool_use": "PostToolUse",
    "PostToolUse": "PostToolUse",
    "PostInvocation": "PostToolUse",
    "session_start": "SessionStart",
    "SessionStart": "SessionStart",
}


def _normalize_call(call, agent=None):
    """Normalize Claude Code and Antigravity GUI stdin JSON payloads into one hook call dict."""
    if not isinstance(call, dict):
        return {}
    out = dict(call)
    if not out.get("session_id"):
        sid = out.get("conversation_id") or out.get("conversationId") or out.get("sessionId")
        if sid:
            out["session_id"] = str(sid)
    if not out.get("cwd"):
        roots = out.get("workspace_roots")
        cwd = out.get("working_directory") or out.get("workspace") or (roots[0] if isinstance(roots, list) and roots else None)
        if cwd:
            out["cwd"] = str(cwd)
    if out.get("prompt") is None:
        prompt = out.get("user_prompt") if out.get("user_prompt") is not None else out.get("message")
        if prompt is not None:
            out["prompt"] = prompt
    if not out.get("tool_name"):
        tn = out.get("toolName") or out.get("tool")
        if tn:
            out["tool_name"] = tn
    if out.get("tool_input") is None:
        ti = out.get("toolInput") if out.get("toolInput") is not None else (out.get("arguments") or out.get("input"))
        if ti is not None:
            out["tool_input"] = ti
    raw_ev = out.get("hook_event_name") or out.get("hookEventName") or out.get("event") or out.get("agent_action_name")
    if raw_ev in _AGY_EVENTS:
        out["hook_event_name"] = _AGY_EVENTS[raw_ev]
    elif raw_ev and not out.get("hook_event_name"):
        out["hook_event_name"] = raw_ev
    is_agy = (agent == "antigravity" or out.get("agent") == "antigravity" or out.get("source") == "antigravity"
              or out.get("client") == "antigravity" or any(k in out for k in ("conversation_id", "conversationId", "workspace_roots", "agent_action_name")))
    if is_agy:
        out["_agent_kind"] = "antigravity"
    elif agent:
        out["_agent_kind"] = agent
    return out


def pretool(call):
    """The room's half of the one tool-call hook (C6): called by toolrouter.hook, in its process, for a call it lets
    through. Writes the room line, registers the hog's processes, renews the net lease. -> the added context or "".
    Never raises."""
    try:
        call = _normalize_call(call)
        write(call)
        return _context(call, "PreToolUse")
    except Exception:
        return ""


def hook(stdin=None, agent=None):
    """Claude Code / Antigravity hook (UserPromptSubmit / PreToolUse). Never blocks, never fails the call.
    PostToolUse: nothing (C6: PreToolUse does it, one Python start per tool call, not two)."""
    try:
        raw = json.loads((stdin or sys.stdin).read() or "{}")
        call = _normalize_call(raw, agent=agent)
        event = call.get("hook_event_name") or ("PostToolUse" if call.get("tool_name") else "UserPromptSubmit")
        if event == "PostToolUse":
            return 0
        if event == "PreToolUse":
            write(call)
        ctx = _context(call, event)
        if ctx:
            out = {"hookSpecificOutput": {"hookEventName": event, "additionalContext": ctx}}
            if call.get("_goal_warning"):
                out["systemMessage"] = call["_goal_warning"]       # the person reads it too
            print(json.dumps(out))
    except Exception as e:  # noqa: BLE001 - fail open, but leave one line (G19.570 item 709)
        note_failure("room.hook", e)
    return 0


def tail(n=40):
    log = _log()
    return log.read_text(encoding="utf-8", errors="replace").splitlines()[-int(n):] if log.is_file() else []


def set_name(session_id, name):
    names = _names()
    names[session_id] = name
    ROOM_DIR.mkdir(parents=True, exist_ok=True)
    (ROOM_DIR / "room-names.json").write_text(json.dumps(names, indent=1), encoding="utf-8")
    return names


LAUNCH = str(Path(__file__).resolve().parent / "hook_launch.py")   # G17.86: guards start from this copy
HOOK_CMD = '"{py}" "{launch}" fieldkit.autopilot.room --hook'
STOP_CMD = '"{py}" "{launch}" fieldkit.tokens.rotate --stop-hook'
#: G19.335 (W213): the router hook's limit. Measured 2026-12-27 on the L15: one cold router call (fresh Python, Read call)
#: 0.55 s, three runs 0.53-0.56 s. An old 2-core laptop is taken at ten times that (5.5 s); 15 s is nearly three times
#: that, so a slow start is never cut. The resident server (G15.18, hookd) answers in milliseconds; this is the cold path.
ROUTER_TIMEOUT_S = 15
ROUTER_CMD = '"{py}" "{launch}" fieldkit.autopilot.toolrouter --hook'
#: the Zero anchor is put back around every compaction (fieldkit/zero/anchor.py; silent for any other session)
ANCHOR_CMD = '"{py}" "{launch}" fieldkit.zero.anchor --hook'
ANCHOR_EVENTS = {"PreCompact": "*", "SessionStart": "startup|resume|compact"}
#: the tools the one tool-call hook must see: the router's checks and the room's lines (SendMessage: ask / approve;
#: archive_session: Zero retires only into a new Zero, fieldkit/zero/retire.py; start_session: no own_initiative card)
#: hooks wired besides the router/room/rotate/anchor ones (G11.32a/b): key -> (event, module text, command, matcher, timeout)
EXTRA_HOOKS = {
    "Stop:ownercmd": ("Stop", "fieldkit.autopilot.ownercmd", '"{py}" "{launch}" fieldkit.autopilot.ownercmd --stop-hook', None, 30),
    "PostToolUse:trim": ("PostToolUse", "fieldkit.tokens.trim", '"{py}" "{launch}" fieldkit.tokens.trim --hook', "Bash", 30)}
TOOL_MATCH = ("Bash|Grep|Glob|Read|Edit|MultiEdit|NotebookEdit|PowerShell|Write|SendMessage|mcp__ccd_session_mgmt__archive_session"
              "|mcp__ccd_session__start_session|mcp__ccd_session_mgmt__send_message"
              "|mcp__ccd_session_mgmt__stop_session|Agent|Task"
              "|AskUserQuestion|mcp__ccd_turn__wrap_up|mcp__computer-use__.*")   # worker sessions never ask the owner (G11.18)    # stop_session: the unread gate (2026-12-10)


def _console_hooks(groups):
    """The fieldkit hook entries whose command still starts python.exe although a pythonw.exe sits beside it."""
    return [h for m in groups for h in m.get("hooks", [])
            if re.search(r"(-m |hook_launch\.py\" )fieldkit\.", hookline.line(h)) and "args" not in h and _windowless_cmd(h["command"]) != h["command"]]


def _windowless_cmd(cmd):
    m = re.match(r'^"?([^"]+?python\.exe)"?(\s.*)$', cmd, re.I)
    if not m:
        return cmd
    w = nowindow.windowless(m.group(1))
    return f'"{w}"{m.group(2)}' if w != m.group(1) else cmd


def _has(groups, module):
    return [m for m in groups for h in m.get("hooks", []) if module in hookline.line(h)]


def doctor(settings=None, python=None):
    """-> {"ok", "missing", "stale", "settings", "snippet"}: is the room wired the C6 way in Claude Code settings? One
    tool-call process: the tool router's PreToolUse hook sees every tool in TOOL_MATCH; the room's own hook only on
    UserPromptSubmit; no room hook on PostToolUse (a second Python start per call that does nothing since C6)."""
    settings = Path(settings or (Path.home() / ".claude" / "settings.json"))
    try:
        data = json.loads(settings.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    hooks = data.get("hooks") or {}
    missing, stale = [], []
    router = _has(hooks.get("PreToolUse", []), "fieldkit.autopilot.toolrouter")
    if not router or not any((m.get("matcher") or "*") in ("*", "") or
                             set(TOOL_MATCH.split("|")) <= set((m.get("matcher") or "").split("|")) for m in router):
        missing.append("PreToolUse")
    if not _has(hooks.get("UserPromptSubmit", []), "fieldkit.autopilot.room"):
        missing.append("UserPromptSubmit")
    if not _has(hooks.get("Stop", []), "fieldkit.tokens.rotate --stop-hook"):
        missing.append("Stop")
    missing += [ev for ev in ANCHOR_EVENTS if not _has(hooks.get(ev, []), "fieldkit.zero.anchor")]
    missing += [k for k, (ev, mod, *_r) in EXTRA_HOOKS.items() if not _has(hooks.get(ev, []), mod)]
    if _has(hooks.get("PostToolUse", []), "fieldkit.autopilot.room"):
        stale.append("PostToolUse")
    py = nowindow.windowless(python or sys.executable)
    for ev in ("PreToolUse", "UserPromptSubmit", "Stop"):             # open item 38: a console python flashes a window
        if _console_hooks(hooks.get(ev, [])):
            stale.append("console:" + ev)
    snippet = {"PreToolUse": [{"matcher": TOOL_MATCH, "hooks": [{"type": "command", "command": ROUTER_CMD.format(py=py, launch=LAUNCH),
                                                                 "timeout": ROUTER_TIMEOUT_S}]}],
               "UserPromptSubmit": [{"matcher": "*", "hooks": [{"type": "command", "command": HOOK_CMD.format(py=py, launch=LAUNCH),
                                                                "timeout": 10}]}],
               "Stop": [{"hooks": [{"type": "command", "command": STOP_CMD.format(py=py, launch=LAUNCH), "timeout": 30}]}]}
    snippet.update({ev: [{"matcher": m, "hooks": [{"type": "command", "command": ANCHOR_CMD.format(py=py, launch=LAUNCH),
                                                   "timeout": 20}]}] for ev, m in ANCHOR_EVENTS.items()})
    extra = {}
    for k, (ev, mod, cmd, match, tmo) in EXTRA_HOOKS.items():
        grp = {"hooks": [{"type": "command", "command": cmd.format(py=py, launch=LAUNCH), "timeout": tmo}]}
        extra[k] = [dict(grp, matcher=match)] if match else [grp]
    snippet = {ev: snippet[ev] for ev in missing if ev in snippet}
    for k, (ev, *_r) in EXTRA_HOOKS.items():
        if k in missing:
            snippet.setdefault(ev, []).extend(extra[k])
    return {"ok": not missing and not stale, "missing": missing, "stale": stale, "settings": str(settings),
            "snippet": snippet, "extra": extra}


def apply(settings=None, python=None, keep_dir=None, server=None):
    """Make the doctor's change in the settings file: the router's matcher widened (or its entry added), the room on
    UserPromptSubmit, the room's PostToolUse entry removed; every other hook is left as it is. The old file is copied
    aside first (overwriting is deleting). -> (code, lines); the artefact is read back."""
    import shutil
    p = Path(settings or (Path.home() / ".claude" / "settings.json"))
    r = doctor(p, python)
    if r["ok"]:
        return 0, [f"ROOM HOOKS OK  ({p}): nothing to change"]
    data = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    keep = Path(keep_dir or Path.home() / "Agents.Work.Trash" / "claude-settings")
    if p.is_file():
        keep.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, keep / f"settings.json.{time.strftime('%y-%m-%d-%H-%M-%S')}")
    hooks = data.setdefault("hooks", {})
    done = []
    if "PreToolUse" in r["missing"]:
        router = _has(hooks.get("PreToolUse", []), "fieldkit.autopilot.toolrouter")
        if router:
            router[0]["matcher"] = TOOL_MATCH
        else:
            hooks.setdefault("PreToolUse", []).extend(r["snippet"]["PreToolUse"])
        done.append("PreToolUse: tool router sees " + TOOL_MATCH)
    if "UserPromptSubmit" in r["missing"]:
        hooks.setdefault("UserPromptSubmit", []).extend(r["snippet"]["UserPromptSubmit"])
        done.append("UserPromptSubmit: room added")
    if "Stop" in r["missing"]:
        hooks.setdefault("Stop", []).extend(r["snippet"]["Stop"][:1])      # the existing Stop hooks stay as they are
        done.append("Stop: end-of-turn open-PR check added")
    for ev in ANCHOR_EVENTS:
        if ev in r["missing"]:
            hooks.setdefault(ev, []).extend(r["snippet"][ev])
            done.append(f"{ev}: Zero anchor added")
    for k, (ev, *_r) in EXTRA_HOOKS.items():
        if k in r["missing"]:
            hooks.setdefault(ev, []).extend(r["extra"][k])
            done.append(f"{ev}: {k.split(':')[1]} hook added")
    for ev in ("PreToolUse", "UserPromptSubmit", "Stop"):
        if "console:" + ev in r["stale"]:
            for h in _console_hooks(hooks.get(ev, [])):
                h["command"] = _windowless_cmd(h["command"])
            done.append(f"{ev}: hook runs under pythonw (no console window)")
    if "PostToolUse" in r["stale"]:
        groups = []
        for m in hooks.get("PostToolUse", []):
            m["hooks"] = [h for h in m.get("hooks", []) if "fieldkit.autopilot.room" not in hookline.line(h)]
            if m["hooks"]:
                groups.append(m)
        if groups:
            hooks["PostToolUse"] = groups
        else:
            hooks.pop("PostToolUse", None)
        done.append("PostToolUse: room removed (the router's hook does it)")
    from ..hookd import switch as hookd_switch
    wanted = (settings is None) if server is None else server
    if wanted and hookd_switch.permanent() and not hookd_switch.off_mark().exists():   # G15.18: a fresh install starts on the resident server, not a new Python per call
        n = hookd_switch.convert_data(data)
        if n:
            done.append(f"{n} hook(s) on the resident hook server (undo: fieldkit hookd off)")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    back = doctor(p, python)                              # the artefact: read back
    return (0 if back["ok"] else 3), [f"{p}: " + "; ".join(done), f"previous copy in {keep}",
                                      "checked: ROOM HOOKS OK" if back["ok"] else f"NOT OK after writing: {back}"]


AGY_HOOK_CMD = '"{py}" "{launch}" fieldkit.autopilot.room --hook --agent antigravity'


def antigravity_hooks_path(project=None):
    """Project-level Antigravity hooks file (.agents/hooks.json). Never touches global user home config."""
    return Path(project or Path.cwd()) / ".agents" / "hooks.json"


def antigravity_doctor(project=None, python=None):
    """-> {"ok", "missing", "stale", "settings", "snippet"} for project-level `.agents/hooks.json`."""
    p = antigravity_hooks_path(project)
    try:
        data = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    hooks = data.get("hooks") if isinstance(data.get("hooks"), dict) else data
    missing, stale = [], []
    for ev in ("PreToolUse", "UserPromptSubmit"):
        groups = hooks.get(ev, []) if isinstance(hooks.get(ev), list) else []
        if not _has(groups, "fieldkit.autopilot.room"):
            missing.append(ev)
        if _console_hooks(groups):
            stale.append("console:" + ev)
    py = nowindow.windowless(python or sys.executable)
    cmd = AGY_HOOK_CMD.format(py=py, launch=LAUNCH)
    snippet = {
        "PreToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": cmd, "timeout": 15}]}],
        "UserPromptSubmit": [{"matcher": "*", "hooks": [{"type": "command", "command": cmd, "timeout": 10}]}],
    }
    snippet = {ev: snippet[ev] for ev in missing}
    return {"ok": not missing and not stale, "missing": missing, "stale": stale, "settings": str(p),
            "snippet": snippet}


def antigravity_install(project=None, python=None, keep_dir=None):
    """Safely wire project-level `.agents/hooks.json` for Antigravity GUI (backs up existing file aside first).
    Never modifies the user's global home config. -> (code, lines)."""
    import shutil
    p = antigravity_hooks_path(project)
    r = antigravity_doctor(project, python)
    if r["ok"]:
        return 0, [f"ANTIGRAVITY HOOKS OK ({p}): nothing to change"]
    try:
        data = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    if p.is_file():
        bak_dir = Path(keep_dir) if keep_dir else p.parent
        bak_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, bak_dir / f"hooks.json.bak.{time.strftime('%y-%m-%d-%H-%M-%S')}")
    hooks = data.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        hooks = data["hooks"] = {}
    done = []
    for ev in ("PreToolUse", "UserPromptSubmit"):
        if ev in r["missing"]:
            existing = hooks.get(ev) if isinstance(hooks.get(ev), list) else []
            existing.extend(r["snippet"][ev])
            hooks[ev] = existing
            done.append(f"{ev}: antigravity room hook added")
        if "console:" + ev in r["stale"]:
            for h in _console_hooks(hooks.get(ev, [])):
                h["command"] = _windowless_cmd(h["command"])
            done.append(f"{ev}: hook runs under pythonw (no console window)")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    back = antigravity_doctor(project, python)
    return (0 if back["ok"] else 3), [f"{p}: " + "; ".join(done),
                                      "checked: ANTIGRAVITY HOOKS OK" if back["ok"] else f"NOT OK after writing: {back}"]


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--hook"]:
        from ..core import nowindow
        nowindow.prepare()
        agent = argv[argv.index("--agent") + 1] if "--agent" in argv and argv.index("--agent") + 1 < len(argv) else None
        return hook(agent=agent)
    if argv[:1] == ["antigravity-hooks"]:
        proj = argv[argv.index("--project") + 1] if "--project" in argv and argv.index("--project") + 1 < len(argv) else None
        if "--install" in argv:
            code, lines = antigravity_install(proj)
            print("\n".join(x for x in lines if x))
            return code
        r = antigravity_doctor(proj)
        if "--json" in argv:
            print(json.dumps(r, indent=1))
        else:
            print("ANTIGRAVITY HOOKS " + ("OK" if r["ok"] else "; ".join(
                x for x in ("MISSING: " + ", ".join(r["missing"]) if r["missing"] else "",
                            "STALE: " + ", ".join(r["stale"]) if r["stale"] else "") if x)) + f"  ({r['settings']})")
        return 0 if r["ok"] else 3
    if argv[:1] == ["tail"]:
        print("\n".join(tail(argv[1] if len(argv) > 1 else 40)))
        return 0
    if argv[:1] == ["name"] and len(argv) == 3:
        set_name(argv[1], argv[2])
        return 0
    if argv[:1] == ["doctor"]:
        if "--apply" in argv:
            code, lines = apply()
            print("\n".join(x for x in lines if x))
            return code
        r = doctor()
        print("ROOM HOOKS " + ("OK" if r["ok"] else "; ".join(
            x for x in ("MISSING: " + ", ".join(r["missing"]) if r["missing"] else "",
                        "STALE (a second process per tool call, or a console window per call): " + ", ".join(r["stale"]) if r["stale"] else "") if x))
              + f"  ({r['settings']})")
        if not r["ok"]:
            print("fix: python -m fieldkit.autopilot.room doctor --apply  (copies the old file aside)"
                  + ("\nadds under \"hooks\":\n" + json.dumps(r["snippet"], indent=1) if r["snippet"] else ""))
        return 0 if r["ok"] else 3
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
