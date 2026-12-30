"""One Claude Code hook entry as one command line, whichever form it is stored in.

Claude Code stores a hook either as a command STRING, which it hands to a shell (Git Bash on Windows, sh elsewhere), or as
a program with an argument list (`command` + `args`, the exec form), which it starts itself. 2026-12-30, measured on the
owner's laptop: a hook stored as a string costs two shell programs on every tool call before the hook itself starts; a
three-step session started 130 programs with strings and 118 with the exec form for two hooks.

Every reader in Fieldkit looks for a hook by text (a module name, a client path). `line` gives that text for both forms,
so a hook in the exec form is found exactly as before. `split` and `shellless` make the exec form; `shelled` undoes it.
Other agents' hook files (Antigravity, Gemini, Codex) have no exec form: only Claude Code settings are changed."""
import re
import subprocess
from pathlib import Path

#: the first Claude Code version the exec form was PROVEN on (this computer, 2026-12-30): an older one is never switched,
#: because there a hook with `args` might not run at all, and a guard that does not run guards nothing
PROVEN = (2, 1, 354)
SHELL_ONLY = re.compile(r"[|&;<>$`*?~(){}\[\]!#%^]|\\\"")      # anything only a shell would understand: leave the line alone
QUOTE = re.compile(r'[\s\\/:"]')


def line(h):
    """-> the hook as one command line (a string hook as it is; an exec hook rebuilt, each path quoted)."""
    command = str((h or {}).get("command") or "")
    if not isinstance((h or {}).get("args"), list):
        return command
    return " ".join(f'"{w}"' if QUOTE.search(str(w)) or not str(w) else str(w) for w in [command, *h["args"]])


def split(command):
    """-> the words of a plain command line (quotes removed), or None when only a shell could run it."""
    if not command or SHELL_ONLY.search(command) or command.count('"') % 2:
        return None
    words = [a if a or not b else b for a, b in re.findall(r'"([^"]*)"|(\S+)', command)]
    return words or None


def put(h, command):
    """Store a command line in a hook entry, keeping the form the entry has."""
    words = split(command) if isinstance(h.get("args"), list) else None
    if words:
        h["command"], h["args"] = words[0], words[1:]
    else:
        h.pop("args", None)
        h["command"] = command
    return h


def ours(h):
    text = line(h)
    return "fieldkit" in text or "gorilla-hook" in text


def entries(data):
    """-> every hook entry of a loaded settings file."""
    return [h for groups in (data.get("hooks") or {}).values() for g in groups for h in g.get("hooks", [])]


def words_to_move(h):
    """-> the words of a Fieldkit string hook whose program is a real file, else None (a line only a shell could run, a
    program that is not there, somebody else's hook and a hook already in the exec form stay as they are)."""
    if h.get("type") != "command" or isinstance(h.get("args"), list) or not ours(h):
        return None
    words = split(str(h.get("command") or ""))
    if words and Path(words[0]).is_file():
        return words
    return None


def shellless(data):
    """Every Fieldkit hook of a loaded Claude Code settings file whose program is a real file goes to the exec form.
    -> the number changed."""
    changed = 0
    for h in entries(data):
        words = words_to_move(h)
        if words:
            h["command"], h["args"], changed = words[0], words[1:], changed + 1
    return changed


def shelled(data):
    """The undo: every Fieldkit hook in the exec form becomes its command line again. -> the number changed."""
    changed = 0
    for h in entries(data):
        if isinstance(h.get("args"), list) and ours(h):
            text = line(h)
            h.pop("args")
            h["command"], changed = text, changed + 1
    return changed


def version_of(text):
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", text or "")
    return tuple(int(x) for x in m.groups()) if m else None


def claude_version(run=None):
    """-> Claude Code's version as a tuple, or None when it cannot be read (then nothing is switched)."""
    from .. import proc as fkproc                    # here, not at the top: every hook reader imports this module
    try:
        r = (run or fkproc.run)(["claude", "--version"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return version_of(r.stdout) if r.returncode == 0 else None


def proven(version):
    return bool(version) and tuple(version) >= PROVEN
