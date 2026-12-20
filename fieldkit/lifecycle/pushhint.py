# Version: 1.0.0 · updated 26-12-17
"""The push path teaches at the moment it fails (G15.26, owner order 2026-12-16 22:15).

A small model ran the push command joined with another command by the AND operator; the guard refused it, the model
reported "the owner's guard blocks pushing" and then opened a new branch, which opens a NEW PR. The refusal never said
the push itself is allowed. Every refusal on the push path now carries ONE copyable fix line from here, so the Claude,
Codex, OpenCode, Gorilla OpenCode and Antigravity adapters say the same thing. The hard line itself is unchanged: only
the wording and the hint.
"""
import re

PUSH_FIX = "fieldkit ship push --auto"
_SHIP = re.compile(r"\bfieldkit(?:\.exe)?\s+ship\s+push\b|\bfk\s+ship\s+push\b", re.I)
_RAW = re.compile(r"\bgit\b[^\n]*\bpush\b", re.I)
_JOIN = re.compile(r"&&|\|\||;|\||\$\(|`")


def kind(cmd):
    """-> 'joined' (the ship command with another command in one statement), 'raw' (a raw git push) or ''."""
    cmd = cmd or ""
    if _SHIP.search(cmd):
        rest = _SHIP.sub("", cmd, count=1)
        rest = re.sub(r"\s2>&1", "", rest)
        return "joined" if _JOIN.search(rest) else ""
    return "raw" if _RAW.search(cmd) else ""


def hint(cmd):
    """-> the one-line fix for a refused push command, '' when the command is not on the push path."""
    k = kind(cmd)
    if k == "joined":
        return (f"Refused: the push command was joined with another command in one statement. The push itself is "
                f"allowed. Run it alone, as its own command: {PUSH_FIX}")
    if k == "raw":
        return f"Refused: a raw git push. The push itself is allowed. Use the one door, run alone: {PUSH_FIX}"
    return ""


def new_pr_hint(branch, pr_number=None):
    """-> the line for a push from a NEW branch that opened a NEW PR."""
    upd = f"to update PR {pr_number}" if pr_number else "to update an existing PR"
    return (f"This opened a NEW PR from branch {branch}; {upd}, run {PUSH_FIX} in the branch of that PR "
            f"(`git branch --show-current` names it), not in a new branch.")
