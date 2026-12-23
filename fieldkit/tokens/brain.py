"""The brain of the `extreme-fable` mode (owner, 2026-12-22): one session on the top model commands, as Zero or above
one big job. It is never replaced by another model. Below the spending ceiling the owner typed it only compacts, like
the Zero seat; at the ceiling it pauses and the owner is asked. Every other session keeps its own money line.

Read on every tool call (fieldkit/tokens/rotate_stop.py, 100 ms budget): standard library only, one small JSON file,
the same one `fk profile use` writes (fieldkit/lifecycle/profiles.py active_path). Nothing here raises.
"""
import json
import os
from pathlib import Path


def active_path():
    env = os.environ.get("FIELDKIT_MODEL_PROFILE")
    return Path(env) if env else Path.home() / ".fieldkit" / "model-profile" / "active.json"


def active():
    """-> the active mode's record when the owner gave it a spending ceiling, else None."""
    try:
        d = json.loads(active_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and float(d.get("ceiling_usd") or 0) > 0 else None
    except (OSError, ValueError, TypeError):
        return None


def ceiling(session):
    """-> the owner's ceiling in dollars when `session` is the brain of the active mode, else None."""
    a = active()
    return float(a["ceiling_usd"]) if a and session and a.get("brain") == str(session) else None


def claim(session, model):
    """A live session's own hook asks: am I the brain? The owner may name the brain (`--session`); else the first live
    session on one of the mode's orchestrator models takes the place, once. -> True when `session` is the brain."""
    a = active()
    if not a or not session:
        return False
    if a.get("brain"):
        return a["brain"] == str(session)
    name = str(model or "").lower()
    if not name or not any(name.startswith(str(m).lower()) for m in a.get("brain_models") or []):
        return False
    try:
        p = active_path()
        tmp = p.with_name(f"{p.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps({**a, "brain": str(session)}, indent=1), encoding="utf-8")
        from ..core import heldfile                # only here, once per claim: the per-call readers stay standard library
        heldfile.replace_quiet(tmp, p)             # G18.10: no window, no program: a hook path
    except (OSError, ImportError):
        return False
    return ceiling(session) is not None            # read back: two sessions asking at once, one of them holds it


def paused_text(usd, line, at_most=False):
    """What the brain is told at the ceiling (the hook line and the refusal of a tool call)."""
    return (f"EXTREME FABLE PAUSED: this session spent {'at most ' if at_most else ''}${usd:.2f}, the ceiling the owner typed is ${line:g}. Nothing is "
            "handed over and no other model takes this place: the brain waits. What still runs: fieldkit inbox, "
            "fieldkit sitrep, fieldkit ship, git status / add / commit. Write your notes down now. Only the owner "
            "raises the ceiling, at a terminal: fk profile ceiling AMOUNT")
