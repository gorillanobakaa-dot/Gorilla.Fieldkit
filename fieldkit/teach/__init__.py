"""A teaching log from a session transcript: every command a session ran, with what came back.

    fieldkit teach [SESSION|newest] --out LOG.md [--since 2026-10-14T14:00] [--tools Bash,PowerShell] [--max-chars 4000]
    fieldkit teach propose LOG.md --out DIR [--name NAME]

The owner, 2026-10-14: "every command you execute he will execute, every tool you call he will call ... open a super big
.md file in the project folder and pipe everything in there ... it should be zero effort". The transcript on disk holds
every tool call and every result in order, so a job done once by a model becomes a record the harness can be taught from.
The log says what was run, not why; the session's own words are left out on purpose. `propose` turns a log into drafts a
person edits: it never guesses a cause, never invents a fix, never marks a stage verified.

The one reader is the session program (`teach` in rust/gorilla-audit/src/handoff_w5.rs). This file only asks it: until
2026-12-24 a second reader in Python lived here, and each repair had to be made twice (G17.29)."""
import json

from fieldkit import proc as fkproc


def _ask(args, run=fkproc.run):
    """-> the program's answer {"ok": True, ...}, or {"ok": False, "why"} with its own words."""
    from fieldkit.desk import audit
    exe = audit.ready()
    if exe is None:
        return {"ok": False, "why": "the session program is not on this computer (the line above says how to get it)"}
    r = run([str(exe), "teach", *args, "--format", "json"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    first = (r.stdout.strip().splitlines() or [""])[0]
    if r.returncode == 0:
        return json.loads(first)
    return {"ok": False, "why": first or r.stderr.strip()[:300] or f"the session program ended with code {r.returncode}"}


def write(session, out, since="", tools=("Bash", "PowerShell"), max_chars=4000, title=None, run=fkproc.run):
    """-> {"ok", "source", "out", "commands", "failed"}; refused when the transcript is not found."""
    args = [session or "newest", "--out", str(out), "--tools", ",".join(tools), "--max-chars", str(max_chars)]
    return _ask(args + (["--since", since] if since else []) + (["--title", title] if title else []), run)


def propose(log, out, name=None, run=fkproc.run):
    """-> {"ok", "out", "commands", "failed", "stages", "signatures", "cards"}; refused when the log holds no commands."""
    return _ask(["propose", str(log), "--out", str(out)] + (["--name", name] if name else []), run)
