"""P18 stage 7: serve the distilled workflow recipes one step at a time, and offer the matching one for a request.

    fieldkit capture workflow list                      the recipes and procedures, one line each
    fieldkit capture workflow show ID                   the recipe: each step as one sentence, one command, one check
    fieldkit capture workflow offer REQUEST...          the recipe for a request (same words as the stage 4 intents)

The prompt hook (autopilot/room.py) prints the `offer` line when a request matches a recipe.
"""
import json
import os
from pathlib import Path

from . import distill as D
WORKFLOWS = Path(__file__).resolve().parent.parent / "method" / "workflows"


def load(folder=None):
    import yaml
    out = {}
    for p in sorted(Path(folder or WORKFLOWS).glob("*.yaml")):
        d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        if d.get("id"):
            out[d["id"]] = d
    return out


def _cached(folder):
    """load() for the prompt hook (F3.4): parsing every YAML file cost about 200 ms per prompt. The parsed recipes are
    kept as JSON in the state folder, keyed on every file's name, time and size; a changed file parses again."""
    from ..core import settings
    folder = Path(folder or WORKFLOWS)
    stamp = [str(folder)] + sorted([e.name, e.stat().st_mtime_ns, e.stat().st_size]
                                   for e in os.scandir(folder) if e.name.endswith(".yaml"))
    f = Path(os.environ.get("FIELDKIT_ROOM_DIR") or settings.state_root() / "state" / "autopilot") / "workflows.json"
    try:
        c = json.loads(f.read_text(encoding="utf-8"))
        if c["stamp"] == stamp:
            return c["recipes"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    recipes = load(folder)
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"stamp": stamp, "recipes": recipes}), encoding="utf-8")
        os.replace(tmp, f)
    except (OSError, TypeError, ValueError):
        pass                                          # no cache: the next prompt parses again
    return recipes

def offer(request, folder=None):
    """-> the accepted recipe whose intent the request has, or None (no match, or the group is only a procedure)."""
    kind = D.intent_of(request)
    for d in _cached(folder).values():
        if d.get("accepted") and d.get("steps") and d.get("intent") == kind:
            return d
    return None


def offer_line(request, folder=None):
    d = offer(request, folder)
    if not d:
        return ""
    if d.get("superseded_by"):
        return f"WORKFLOW: this request looks like '{d['intent']}': follow {d['superseded_by']} (recipe {d['id']} is historical)"
    return (f"WORKFLOW: this request looks like '{d['intent']}': recipe {d['id']} has {len(d['steps'])} steps, each one "
            f"sentence, one command, one check: fieldkit capture workflow show {d['id']}")


def show_lines(d):
    out = [f"{d['id']}: {d.get('title', '')}", f"Goal: {d.get('goal', '')}"]
    if d.get("superseded_by"):
        out.append(f"HISTORICAL: follow {d['superseded_by']} instead")
    for i, s in enumerate(d.get("steps", []), 1):
        out += [f"{i}. {s['sentence']}", f"   Command: {s.get('command', '')}", f"   Check: {s['check']}"]
    return out


def list_lines(folder=None):
    out = []
    for d in load(folder).values():
        kind = f"recipe, {len(d['steps'])} steps" if d.get("accepted") and d.get("steps") else "procedure (did not replay)"
        old = f"  historical, see {d['superseded_by']}" if d.get("superseded_by") else ""
        out.append(f"{d['id']}  [{d.get('intent', '')}]  {kind}{old}")
    return out
