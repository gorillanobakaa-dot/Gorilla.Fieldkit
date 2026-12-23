# Version: 1.0.0 · updated 26-10-18-19-00
"""Commands for the owner to paste are checked before the owner sees them.

Owner, 2026-10-18: "you were always supposed to give me the whole path ... it was supposed to be a deterministic
rule/check ... so no model ignores it or forgets". The rule (memory: owner commands in PowerShell syntax) was text
only, and a model gave `& "$env:APPDATA\\...\\claude.exe"` without `cd $HOME;` first, then "type /login" without
saying where. Every ```powershell / ```ps1 / ```pwsh block in an answer must:
  1. start with `cd` to a full path ($HOME, $env:..., or a drive path);
  2. call every program by its full path, except the commands every machine of the owner has on PATH (PATH_OK);
  3. use PowerShell syntax only: no `&&`/`||` chains, no `export X=`, no `$VAR` that is not `$env:` or a
     PowerShell variable, no `~/`, no backslash line continuations, no heredocs;
  4. (G10.5, 2026-12-10) name only real fieldkit commands, complete: each `fieldkit ...` is parsed against the command
     tree (fieldkit/core/cmdtree.json) and what it needs (fieldkit/core/cmdargs.yaml) - fieldkit_problems();
  5. (G11.33a, owner 2026-12-10) in a worker session, cite an open owner item of the inbox as inbox [N]: an owner step
     shown only in chat dies unseen on some machine. Exempt: the Zero seat, and a turn whose own user message asked
     for a command (sitrep/rules.yaml owner_steps.user_asks) - owner_step_problem().
A Claude Code Stop hook (stop_hook) sends a failing answer back to the model to fix.

    python -m fieldkit.autopilot.ownercmd FILE      check a text file; exit 3 with the problems
"""
import json
import re
import sys

PATH_OK = {"python", "py", "git", "gh", "fieldkit", "fk", "winget", "pip", "node", "npm", "code", "notepad", "explorer",
           "powershell", "pwsh", "cmd", "wsl", "ssh", "scp", "curl.exe", "tar", "certutil", "sccache"}
FENCE = re.compile(r"```(powershell|ps1|pwsh|ps)\s*\n(.*?)```", re.S | re.I)
CD = re.compile(r"^\s*(cd|set-location|push-location|sl)\s+(\"?)(\$home|\$env:[a-z_]+|[a-z]:[\\/]|\\\\)", re.I)


def _statements(block):
    out = []
    for line in block.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        out += [s.strip() for s in line.split(";") if s.strip()]
    return out


def _program(stmt):
    """The program a statement starts, or None for a cmdlet, assignment, keyword or a call through & of a path."""
    s = stmt.strip()
    if s.startswith("&"):
        return ("&", s[1:].strip())
    first = re.split(r"\s+", s, maxsplit=1)[0].strip("\"'")
    if not first or first.startswith(("$", "(", "[", "@", "{", "-")) or re.match(r"^[a-z]+-[a-z]+$", first, re.I):
        return None                                       # variable, expression, Verb-Noun cmdlet
    if first.lower() in {"cd", "sl", "set-location", "push-location", "pop-location", "if", "foreach", "for",
                         "while", "try", "catch", "return", "exit", "echo", "write-host", "start-sleep", "dir",
                         "ls", "cls", "mkdir", "copy", "move", "del", "type", "ren"}:
        return None
    return ("name", first)


def _absolute(path):
    p = path.strip().strip("\"'")
    return bool(re.match(r"^(\$home|\$env:[a-z_]+|[a-z]:[\\/]|\\\\|\.[\\/])", p, re.I))


def _only_fieldkit(stmts):
    """G14.72 (owner, 2026-12-11): `fieldkit` and `fk` work from ANY folder, so a block of only bare fieldkit/fk
    commands needs no `cd`."""
    return all(re.match(r"(fieldkit|fk)(\.exe)?(\s|$)", s, re.I) for s in stmts)


def check_block(block):
    problems = []
    stmts = _statements(block)
    if not stmts:
        return problems
    if not CD.match(stmts[0]) and not _only_fieldkit(stmts):
        problems.append("does not start with `cd` to a full path (cd $HOME; ... or cd C:\\...)")
    for s in stmts:
        if re.match(r"(export|set)\s+\w+=|source\s|\.\s+\S+\.sh\b", s, re.I):
            problems.append(f"`{s[:30]}`: bash syntax (export / source); PowerShell sets $env:NAME = 'value'")
            continue
        prog = _program(s)
        if prog and prog[0] == "&":
            target = re.match(r"\s*(\"[^\"]+\"|'[^']+'|\S+)", prog[1])
            if target and not _absolute(target.group(1)):
                problems.append(f"`& {target.group(1)}`: not a full path")
        elif prog and prog[0] == "name":
            name = prog[1]
            base = re.split(r"[\\/]", name)[-1].lower()
            if not _absolute(name) and base not in PATH_OK and base.removesuffix(".exe") not in PATH_OK:
                problems.append(f"`{name}`: call it by its full path (or it must be one of {sorted(PATH_OK)[:6]}...)")
    if re.search(r"&&|\|\|", block):
        problems.append("`&&` / `||` chains are bash/cmd, not Windows PowerShell 5.1: use `;` or separate lines")
    if re.search(r"^\s*export\s+\w+=|<<\s*['\"]?\w+|\\\s*$|(^|\s)~/", block, re.M):
        problems.append("bash syntax (export, heredoc, \\ continuation or ~/)")
    for v in re.findall(r"(?<![\w`])\$([A-Z][A-Z0-9_]{2,})\b", block):
        if v.upper() not in ("HOME", "PWD", "NULL", "TRUE", "FALSE", "ERROR", "LASTEXITCODE", "PSSCRIPTROOT"):
            problems.append(f"`${v}` looks like a bash variable: use $env:{v}")
            break
    problems += fieldkit_problems(stmts)
    return problems


def fieldkit_problems(stmts):
    """G10.5 (owner, 2026-12-10): every `fieldkit ...` command in an owner block is parsed against the real command
    tree (fieldkit/core/cmdtree.json) and what each command needs (fieldkit/core/cmdargs.yaml) before it is shown:
    an unknown verb or flag, a missing argument or flag, an unknown value (a model no command knows) is a problem.
    Incident: the owner was handed `fieldkit models allow` with no arguments; it only printed usage."""
    try:
        from ..core import cmdtree
    except Exception:  # noqa: BLE001 - a broken import never blocks an answer
        return []
    out = []
    for s in stmts:
        try:
            for inv in cmdtree.find(s):
                cmd = ("fieldkit " + " ".join(inv["argv"])).strip()
                f = cmdtree.check_argv(inv["argv"], flags=True)
                if f:
                    out.append(f"`{cmd}`: unknown {f['kind']} `{f['word']}` after `{f['at']}`"
                               + (f"; did you mean: {' | '.join(f['suggest'])}" if f.get("suggest") else ""))
                    continue
                out += [p if p.startswith("`fieldkit ") else f"`{cmd}`: {p}" for p in cmdtree.args_check(inv["argv"])]
        except Exception:  # noqa: BLE001
            continue
    return out


def check(text):
    """-> [(block number, problem)] for every PowerShell block in an answer."""
    out = []
    for i, m in enumerate(FENCE.finditer(text), 1):
        out += [(i, p) for p in check_block(m.group(2))]
    return out


_INBOX_CITE = re.compile(r"\binbox\s*\[?#?(\d+)\]?", re.I)
_SYSTEM = re.compile(r"<(system-reminder|task-notification|local-command-stdout|command-name)>.*?</\1>", re.S | re.I)


def _lines_from_end(path, chunk=65536):
    """The lines of a file, last first, read in chunks from the end (memory stays one chunk plus one line)."""
    with open(path, "rb") as f:
        pos = f.seek(0, 2)
        tail = b""
        while pos > 0:
            step = min(chunk, pos)
            pos -= step
            f.seek(pos)
            parts = (f.read(step) + tail).split(b"\n")
            tail = parts[0]
            for raw in reversed(parts[1:]):
                yield raw.rstrip(b"\r").decode("utf-8", errors="replace")
        yield tail.rstrip(b"\r").decode("utf-8", errors="replace")


def _last_user_text(transcript_path):
    """The text of the user message that started this turn, system blocks removed ("" for an automated turn)."""
    last = ""
    for line in _lines_from_end(transcript_path):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        msg = e.get("message") or {}
        if e.get("type") != "user" and msg.get("role") != "user":
            continue
        content = msg.get("content")
        if isinstance(content, str):
            last = content
            break
        if isinstance(content, list) and any(isinstance(c, dict) and c.get("type") == "text" for c in content):
            last = "".join(c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text")
            break
    return _SYSTEM.sub("", last).strip()


def _is_zero(session_id):
    try:
        from ..lifecycle import readrun
        return readrun.is_zero(session_id)
    except Exception:  # noqa: BLE001 - unknown seat: a worker (the stricter rule)
        return False


def owner_step_problem(text, session_id="", user_text="", items=None, zero=None, asks=None):
    """G11.33a: "" or why a worker's answer may not show the owner this command block. A block needs an open owner
    item of the inbox cited as inbox [N], unless this is the Zero seat or the user's own message asked for a command."""
    if not FENCE.search(text or ""):
        return ""
    if zero if zero is not None else _is_zero(session_id):
        return ""
    if asks is None:
        try:
            from .. import sitrep
            asks = (sitrep.rules().get("owner_steps") or {}).get("user_asks") or []
        except Exception:  # noqa: BLE001
            asks = []
    low = (user_text or "").lower()
    if any(re.search(r"(?<!\w)" + re.escape(a.lower()) + r"(?!\w)", low) for a in asks):
        return ""
    if items is None:
        from .. import sitrep
        items = sitrep.owner_items()
    if {int(n) for n in _INBOX_CITE.findall(text)} & set(items):
        return ""
    return ("a command block for the owner cites no open inbox item. An owner step never waits in chat: file it with "
            "`fieldkit inbox add TITLE WHY COMMAND --kind hardline`, tell Zero in the same turn, cite it as inbox [N] "
            "and leave the block out unless the owner asked for a command (owner, 2026-12-10, G11.33a)")


def _last_assistant_text(transcript_path):
    for line in _lines_from_end(transcript_path):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        msg = e.get("message") or {}
        if e.get("type") == "assistant" or msg.get("role") == "assistant":
            content = msg.get("content")
            if isinstance(content, str):
                return content
            if isinstance(content, list):
                t = "".join(c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text")
                if t:
                    return t
    return ""


def _worker_question(text, session_id):
    """-> the refusal when a worker's closing words ask the owner something (plan G11.18), else ""."""
    try:
        from ..mandate.quiet import asks_owner
        if not asks_owner(text):
            return ""
        from ..lifecycle import workers
        boss = workers.coordinator(session_id)
        if boss is None:
            return ""
        workers.log_defect(session_id, "closing question",
                           cause="a worker session ended its turn on a question instead of asking its coordinator")
        return workers.reason(boss)
    except Exception:  # noqa: BLE001 - a broken check never blocks an answer
        return ""


def stop_hook(stdin=sys.stdin, stdout=sys.stdout):
    """Claude Code Stop hook: an answer whose owner commands break the rule is sent back to be fixed (once)."""
    try:
        payload = json.load(stdin)
        if payload.get("stop_hook_active"):
            return 0                                      # already sent back once: never loop
        text = _last_assistant_text(payload["transcript_path"])
        problems = check(text)
    except Exception:  # noqa: BLE001 - a broken check never blocks an answer
        return 0
    try:
        step = owner_step_problem(text, payload.get("session_id") or "", _last_user_text(payload["transcript_path"]))
    except Exception:  # noqa: BLE001 - the inbox rule fails closed: an unreadable inbox is no items
        step = owner_step_problem(text, payload.get("session_id") or "", "", items={})
    worker = _worker_question(text, payload.get("session_id") or "")
    if worker:
        stdout.write(json.dumps({"decision": "block", "reason": worker}))
        return 0
    if problems or step:
        why = "; ".join(f"PowerShell block {n}: {p}" for n, p in problems[:6])
        reason = ("Owner commands must be pasteable as they are (owner rule, checked by fieldkit.autopilot.ownercmd): " +
                  why + ". Rewrite those blocks: cd to a full path first, full paths to programs, PowerShell syntax "
                  "only." if problems else "")
        stdout.write(json.dumps({"decision": "block", "reason": (reason + " " if reason else "") +
                                 (f"Owner step: {step}." if step else "")}))
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--stop-hook":
        from ..core import nowindow
        nowindow.prepare()
        sys.exit(stop_hook(sys.stdin, sys.stdout))
    found = check(open(sys.argv[1], encoding="utf-8").read())
    for n, p in found:
        print(f"block {n}: {p}")
    sys.exit(3 if found else 0)
