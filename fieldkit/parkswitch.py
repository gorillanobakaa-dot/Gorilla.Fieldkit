"""Today or park (P171, idea I-166): one owner switch that stops new plan rows.

    fieldkit ideas park            is it on? (anybody may read)
    fieldkit ideas park on|off     the owner's, at a real terminal

While it is on, every command that would add a plan row parks the text as an idea instead and says so in one line.
Rows already on the list are untouched, so their jobs go on. No model call. State: state/park-switch.json.
"""
import json

from . import ideas
from .core import heldfile

FILE = "park-switch.json"
SOURCE = "agent:park-switch"


def path(root=None):
    return ideas.store_dir(root).parent / FILE


def is_on(root=None):
    """A file that is there and cannot be read counts as on: parking keeps the text, a new job spends money."""
    try:
        return bool(json.loads(path(root).read_text(encoding="utf-8"))["on"])
    except FileNotFoundError:
        return False
    except (OSError, ValueError, KeyError, TypeError):
        return True


def set_on(on, root=None, now=None):
    """Owner terminal only."""
    ideas._owner_only("sets or clears the park switch")
    p = path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    heldfile.write_text(p, json.dumps({"on": bool(on), "at": ideas._stamp(now)}) + "\n", newline="\n")


def hold(title, text, root=None):
    """For a command about to add a plan row. -> None when the switch is off (add the row); else the text is parked as
    an idea (once per title) and the one line to say is returned."""
    if not is_on(root):
        return None
    title, text = ideas._clean(title)[:120], ideas._clean(text)
    e = next((e for e in ideas._load(root)["ideas"] if e["title"] == title), None)
    if e is None:
        e = ideas.add(title, "a plan row kept back by the park switch", text or title, SOURCE, root=root)
    return f"park switch is on: no plan row added, parked as {e['id']} (fieldkit ideas list)"


def kept_ideas(ids, action, root=None, say=print):
    """The review: -> the ideas `action` may be done to. With the switch on none is approved; it says so and goes on."""
    if action != "a" or not ids or not is_on(root):
        return ids
    say(f"park switch is on: {', '.join(ids)} stays parked (fieldkit ideas park off)")
    return []


def say(on):
    return ("PARK SWITCH: ON - new findings are parked as ideas; jobs already on the list go on" if on
            else "PARK SWITCH: off - commands add plan rows as usual")
