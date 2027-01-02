# Version: 1.0.0 · 2027-01-02
"""Take Fieldkit's hook lines out of every AI helper's own settings (the other half of `fieldkit portable apply`).

Until 2 January 2027 nothing did: after an uninstall the helpers' settings still named programs in a folder that was
gone, and a hook that cannot start can stop the helper. Everything else in the file stays; `fk undo` puts it back."""
import json
import re
from pathlib import Path

from ..hookd import hookline

GONE = object()
#: how a hook line of ours starts a program: a module, a file of this package, the ready program, the Antigravity guard
OURS = re.compile(r"-m fieldkit\b|fieldkit[\\/]+(?:hookd|autopilot)[\\/]|gorilla-hook(?:\.exe)?\"?\s|[\\/]hooks[\\/]+guard\.py")


def _ours(node):
    action = node.get("action") if isinstance(node.get("action"), dict) else {}
    return any(OURS.search(hookline.line(h)) for h in (node, action))


def without(node):
    """-> the same settings without our hooks; GONE for a hook of ours or a group that held nothing else."""
    if isinstance(node, list):
        return [x for x in map(without, node) if x is not GONE]
    if not isinstance(node, dict):
        return node
    if _ours(node):
        return GONE
    out = {}
    for key, value in node.items():
        kept = without(value)
        if kept is not GONE and (kept or not isinstance(value, (list, dict)) or not value):
            out[key] = kept                                       # what the person had, an empty list of theirs too
    emptied = "hooks" in node and "hooks" not in out and set(out) <= {"matcher"}
    return GONE if emptied else out


def files(home, env=None):
    """Every settings file of an AI helper that a hook of ours can stand in."""
    from ..antigravity import hooks as agy
    from ..voice import hook as voice
    found = [Path(agy.hooks_json_path(home))]
    for w in voice.data()["wiring"].values():
        p = voice.agent_home(w, env, home) / w["file"]
        found += sorted(p.parent.glob("*.json")) if w["format"] == "kiro" else [p]
    return [p for p in dict.fromkeys(found) if p.is_file()]


def run(home=None, apply=True):
    """-> [(file, a reason when it could not be read)] of the files that held hooks of ours."""
    from ..method import undo
    home = Path(home or Path.home())
    changes, out = {}, []
    for p in files(home, None if home == Path.home() else {}):
        try:
            data = json.loads(p.read_text(encoding="utf-8") or "{}")
        except (OSError, ValueError) as e:
            out.append((str(p), f"not read: {e}"))
            continue
        kept = without(data)
        kept = {} if kept is GONE else kept
        if kept != data:
            changes[p] = kept
            out.append((str(p), ""))
    if apply and changes:
        with undo.record("setting", list(changes), what="Fieldkit's hooks in the AI helpers' settings"):
            for p, data in changes.items():
                p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return out
