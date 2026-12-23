# Version: 1.0.0 · updated 26-10-29-19-49
"""One writer per primary checkout: in a repository's primary checkout only Zero may change the tree or its history.

Owner order 2026-10-29. Session 0696d32d ran `git checkout -b fix/emerge-fieldkit-cli` and committed in the shared main
checkout while Zero's release emerge ran there; the checkout stayed on that branch. "Own worktree per job" covered
jobs, not interactive sessions. A refusal at the moment of the command is not forgotten the way a rule is.

Rides on the tool router's PreToolUse hook (fieldkit/autopilot/toolrouter.py). Like claims.py it reads two small local
files and runs no subprocess, no git and no YAML parser:

    NET.yaml            "net: open" and the zero station (who owns the primary checkouts)
    <repo>/.git         a folder = a primary checkout; a file = a linked worktree (always free)

The installed copy (a folder named Fieldkit-installed) is a linked worktree too, but it is LIVE: every hook of every
session runs from it. 2026-12-20: a build's repair session switched it to a branch 5,639 commits old, the hook client
was gone, and every Claude session on the computer was refused for 43 minutes. So it is guarded like a primary checkout,
for everyone, Zero included, net open or not: only `fieldkit installed sync` moves it.

Judged: git checkout / switch, commit, merge, reset, rebase, stash (pop, push, drop, apply...), cherry-pick, revert,
run in a primary checkout or in the installed copy. Read-only git passes (status, log, diff, fetch, worktree add, stash list / show, and the
file-restore forms `checkout -- PATH`, `reset -- PATH`).

    Zero (fieldkit zero)                       -> allowed, logged on the net log (kind "checkout")
    FIELDKIT_CHECKOUT_OWNER=<reason> in the hook's environment -> allowed, logged with the reason
    any other station                          -> REFUSED, logged (kind "refused")
    no open net, no zero, an error             -> allowed: this hook never locks a session out of normal work
"""
import os
import re
import socket
import time
from pathlib import Path

from . import claims

VERBS = ("checkout", "switch", "commit", "merge", "reset", "rebase", "stash", "cherry-pick", "revert")
ENV = "FIELDKIT_CHECKOUT_OWNER"
GIT = re.compile(r"^\s*(?:\w+=\S*\s+)*(?:[\"']?[^\s\"';&|]*[\\/])?git(?:\.exe)?[\"']?"
                 r"((?:\s+-C\s+(?:\"[^\"]+\"|'[^']+'|\S+)|\s+-c\s+\S+|\s+--[\w-]+(?:=\S+)?)*)"
                 r"\s+(" + "|".join(VERBS) + r")(?=\s|$)([^\n]*)", re.I)
CD = re.compile(r"^\s*(?:cd|Set-Location|pushd)\s+(\"[^\"]+\"|'[^']+'|[^\s;&|]+)", re.I)
STASH_READ = re.compile(r"^\s*(list|show)\b")
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n.*?^\s*\2\s*$", re.S | re.M)
INSTALLED = "fieldkit-installed"      # hookd/switch.py INSTALLED, lower case (a test holds the two together)
LIVE = ("this is the LIVE copy every hook of every session runs from; another branch here locks them all out. Work in a "
        "worktree: git worktree add ../wt-NAME -b BRANCH origin/main. Only `fieldkit installed sync` moves this copy")
MESSAGE = ("the main checkout belongs to Zero; work in a worktree: git worktree add ../wt-NAME -b BRANCH origin/main")


def _unq(s):
    return s[1:-1] if s[:1] in "\"'" and s[-1:] == s[:1] else s


NAMED = re.compile(r"^\s*(?:export\s+)?([A-Za-z_]\w*)=(\"[^\"$`\\]*\"|'[^']*'|[^\s\"'$`\\()&|;]+)\s*$")
ASSIGN = re.compile(r"(?:^|[\s;&|({])(?:export\s+|read\s+|for\s+)?([A-Za-z_]\w*)(?==|\s+in\s)")


def named_folders(text):
    """-> {name: value} for `W=C:/x/wt; cd $W && git switch ...` (2026-12-22: a job in its own worktree was refused as
    "the main checkout"). Only a plain value set once, as a whole statement that always runs (at the start, after `;` or
    a new line), counts; every other name stays unknown and the command is judged as before."""
    seen, out = [m for m in ASSIGN.findall(text)], {}
    if re.search(r"\b(?:read|unset|eval|source|for|while|if|case)\b|\(|\{\s", text):
        return {}                                       # names may change in ways a short reader cannot follow
    parts = re.split(r"(;|&&|\|\||\||\n)", text)
    for i in range(0, len(parts), 2):
        m = NAMED.match(parts[i])
        if m and (i == 0 or parts[i - 1] in (";", "\n")) and (i + 1 >= len(parts) or parts[i + 1] in (";", "\n", "&&")) \
                and seen.count(m.group(1)) == 1:
            out[m.group(1)] = _unq(m.group(2))
    return out


def _known(word, names):
    """A folder word with the known names written out; 'single quotes' keep a $ as it is."""
    if word[:1] == "'":
        return _unq(word)
    return re.sub(r"\$(?:\{(\w+)\}|(\w+))", lambda m: names.get(m[1] or m[2], m[0]), _unq(word))


def mutations(command, cwd=""):
    """-> [(verb, folder)] for every git command in the command that changes a tree or history, with the folder it
    acts in (cwd, a leading `cd X`, then git -C X). Quoted words and heredoc bodies are data, never judged."""
    out, where = [], cwd or os.getcwd()
    text = HEREDOC.sub("", command or "")
    names = named_folders(text) if "$" in text else {}
    for part in re.split(r";|&&|\|\||\||\n", text):
        m = CD.match(part)
        if m:
            where = os.path.join(where, os.path.expanduser(_known(m.group(1), names)))
            continue
        m = GIT.match(part)
        if not m:
            continue
        verb, rest = m.group(2).lower(), m.group(3)
        if verb == "stash" and STASH_READ.match(rest):
            continue
        if verb in ("checkout", "reset") and re.search(r"(^|\s)--(\s|$)", rest):
            continue                                    # restoring files, not moving a branch
        here = where
        for c in re.findall(r"-C\s+(\"[^\"]+\"|'[^']+'|\S+)", m.group(1) or ""):
            here = os.path.join(here, os.path.expanduser(_known(c, names)))
        out.append((verb, here))
    return out


def primary_root(folder):
    """-> the normalized root of the primary checkout the folder is in, or None (a linked worktree, no repository)."""
    d = os.path.abspath(folder or ".")
    while True:
        g = os.path.join(d, ".git")
        if os.path.isdir(g):
            return claims.norm(d)
        if os.path.isfile(g):
            return None                                 # a worktree: its own branch, its own writer
        up = os.path.dirname(d)
        if up == d:
            return None
        d = up


def live_root(folder):
    """-> the normalized root of the installed copy the folder is in, or None."""
    d = os.path.abspath(folder or ".")
    while True:
        if os.path.basename(d).lower() == INSTALLED and os.path.exists(os.path.join(d, ".git")):
            return claims.norm(d)
        up = os.path.dirname(d)
        if up == d:
            return None
        d = up


def zero_station(c=None):
    """-> the zero station of an open net, else None (read as lines: no YAML parser on the hook path)."""
    c = c or claims.coord()
    try:
        text = (c / "NET.yaml").read_text(encoding="utf-8")
    except OSError:
        return None
    if not claims.OPEN.search(text):
        return None
    lines = text.splitlines()
    inside = False
    for ln in lines:
        if re.match(r"^zero:\s*$", ln):
            inside = True
        elif inside and re.match(r"^\S", ln):
            return None
        elif inside:
            m = re.match(r"^\s+station:\s*(\S+)", ln)
            if m:
                return m.group(1).strip("\"'")
    return None


def decide(call, env=None, c=None, host=None):
    """-> None (not judged) or {"station", "zero", "verb", "repo", "allowed", "by"}. Never raises."""
    try:
        if (call.get("tool_name") or "").lower() not in claims.SHELL_TOOLS:
            return None
        cmd = (call.get("tool_input") or {}).get("command") or ""
        if "git" not in cmd.lower():
            return None
        for verb, folder in mutations(cmd, call.get("cwd") or ""):
            live = live_root(folder)
            if live:
                given = (os.environ if env is None else env).get(ENV)
                return {"station": claims.station_of(call.get("session_id"), host), "zero": zero_station(c) or "*",
                        "verb": verb, "repo": live, "live": True, "allowed": bool(given),
                        "by": "override: " + given[:120] if given else ""}
            repo = primary_root(folder)
            if not repo:
                continue
            zero = zero_station(c)
            if not zero:
                return None
            me = claims.station_of(call.get("session_id"), host)
            env = os.environ if env is None else env
            by = "zero" if me == zero else ("override: " + env[ENV][:120] if env.get(ENV) else "")
            return {"station": me, "zero": zero, "verb": verb, "repo": repo, "allowed": bool(by), "by": by}
        return None
    except Exception:  # noqa: BLE001 - fail open
        return None


def message(r):
    if r.get("live"):
        return f"CHECKOUT GUARD (fieldkit zero): REFUSED git {r['verb']} in {r['repo']}: {LIVE}."
    return (f"CHECKOUT GUARD (fieldkit zero): REFUSED git {r['verb']} in {r['repo']}: {MESSAGE}. You are station "
            f"{r['station']}; Zero is {r['zero']}.")


def log(r, call, now=None):
    """Zero's and the override's use of a primary checkout, and every refusal, go on the net log. Never raises."""
    try:
        from . import net
        net.append("checkout" if r["allowed"] else "refused", r["station"], to="*" if r["allowed"] else r["zero"],
                   text=(f"git {r['verb']} in {r['repo']} ({r['by']})" if r["allowed"] else message(r))[:300],
                   data={"repo": r["repo"], "verb": r["verb"], "by": r["by"] or "refused"}, now=now)
    except Exception:  # noqa: BLE001
        pass


def pretool(call, now=None, **kw):
    """The PreToolUse verdict: the deny JSON, or None. Called from toolrouter.verdict."""
    r = decide(call, **kw)
    if not r:
        return None
    log(r, call, now)
    if r["allowed"]:
        return None
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": message(r)}}
