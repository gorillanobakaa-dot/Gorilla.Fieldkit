"""Pending device items: a release step that needs one device (the build Mac) is skipped, not blocked, when that
device is off; the work is saved here and the keeper finishes it when the device answers (G8.8, owner 2026-12-20).

    add(...)     save one item (state/pending-devices/ID.json, or $FIELDKIT_PENDING_DEVICES)
    open_items() the items still waiting
    probe(item)  True when the device answers (runs the item's probe command, exit 0 = answers)
    mark(id, status, note)   waiting -> started -> done

A skipped step is never silent: `skip_line` is the plain sentence the release page carries until the item is done."""
import json
import os
import time
from pathlib import Path

from fieldkit import proc as fkproc

from ..core import settings
from . import registry

def folder():
    return Path(os.environ.get("FIELDKIT_PENDING_DEVICES") or settings.state_root(registry.ROOT) / "state" / "pending-devices")

def _file(item_id):
    return folder() / f"{item_id}.json"

def add(item_id, device, probe, brief, note, project="", version="", now=None):
    """Save (or refresh a waiting) item. -> the item dict."""
    cur = get(item_id)
    if cur and cur.get("status") != "waiting":
        return cur
    item = {"id": item_id, "device": device, "probe": probe, "brief": brief, "note": note, "project": project,
            "version": version, "status": "waiting", "created": (cur or {}).get("created") or (time.time() if now is None else now)}
    folder().mkdir(parents=True, exist_ok=True)
    _file(item_id).write_text(json.dumps(item, indent=1), encoding="utf-8")
    return item

def get(item_id):
    try:
        return json.loads(_file(item_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None

def all_items():
    out = []
    if folder().is_dir():
        for f in sorted(folder().glob("*.json")):
            try:
                out.append(json.loads(f.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
    return out

def open_items():
    return [i for i in all_items() if i.get("status") == "waiting"]

def mark(item_id, status, note=""):
    item = get(item_id)
    if not item:
        return None
    item.update(status=status, note=note or item.get("note", ""), changed=time.time())
    _file(item_id).write_text(json.dumps(item, indent=1), encoding="utf-8")
    return item

def probe(item, runner=None, timeout=60):
    """True only when the probe command exits 0: the device answers. Anything else, or a probe that cannot run, is
    'not answering' (the item keeps waiting; nothing is guessed)."""
    run = runner or (lambda c: fkproc.run(c, shell=True, capture_output=True, text=True, timeout=timeout).returncode)
    item.pop("probe_error", None)
    try:
        return run(item["probe"]) == 0
    except Exception as e:  # noqa: BLE001 - a probe that cannot run means no answer
        item["probe_error"] = f"{type(e).__name__}: {e}"      # G19.318 W169: the release page can say why it waits
        return False

def skip_line(item):
    return item.get("note") or f"The {item['device']} package follows when the build device is back on."
