"""A local model is loaded only when the computer has room for it, and unloaded after the exam (I-61).

2026-12-11 10:56: `fieldkit exam --model qwen4-35b-a3b` made LM Studio load 35.9 GB at 94% RAM; the laptop paged
until it froze. Before a run: a model that is not loaded yet is refused when RAM use is above MAX_PERCENT, or when
the model is larger than the free RAM. After the run: a model this run loaded is unloaded. A model that was already
loaded is left alone (someone else may use it). A server that is not on this computer is not checked.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from urllib.parse import urlparse

from fieldkit import proc as fkproc

MAX_PERCENT = 70


def _lms():
    p = Path.home() / ".cache" / "lm-studio" / "bin" / ("lms.exe" if sys.platform == "win32" else "lms")
    return str(p) if p.is_file() else shutil.which("lms")


def _lms_json(*args):
    exe = _lms()
    if not exe:
        return None
    r = fkproc.run([exe, *args, "--json"], capture_output=True, text=True, timeout=60)
    try:
        return json.loads(r.stdout or "null")
    except ValueError:
        return None


def is_local(base) -> bool:
    return (urlparse(base).hostname or "") in ("localhost", "127.0.0.1", "::1")


def _key(m):
    return {m.get(k) for k in ("modelKey", "identifier", "indexedModelIdentifier", "path") if m.get(k)}


def decide(model, percent, available, listing, loaded) -> tuple[bool, str]:
    """Pure: (allowed, why). LISTING and LOADED are LM Studio's `lms ls` / `lms ps` rows (None when unknown)."""
    if loaded is not None and any(model in _key(m) for m in loaded):
        return True, f"{model} is already loaded: nothing new is loaded"
    if percent > MAX_PERCENT:
        return False, (f"RAM is {percent:.0f}% used (limit {MAX_PERCENT}%): loading {model} now would make the computer "
                       f"page to disk. Free memory first (fieldkit who memory), or use a model that is already loaded")
    size = next((m.get("sizeBytes") for m in listing or [] if model in _key(m)), None)
    if size is None:
        return True, f"size of {model} unknown (LM Studio's list does not name it): RAM {percent:.0f}% is under the limit"
    if size > available:
        return False, (f"{model} needs {size / 1e9:.1f} GB and only {available / 1e9:.1f} GB is free: it would not fit "
                       f"in memory. Pick a smaller model (lms ls) or free memory first (fieldkit who memory)")
    return True, f"{model} {size / 1e9:.1f} GB fits in {available / 1e9:.1f} GB free"


def before(model, base) -> dict:
    """{ok, why, loaded_before}. Remote servers and unknown setups pass with a reason."""
    if not is_local(base):
        return {"ok": True, "why": "the server is not on this computer", "loaded_before": True}
    import psutil
    vm = psutil.virtual_memory()
    loaded = _lms_json("ps")
    ok, why = decide(model, vm.percent, vm.available, _lms_json("ls"), loaded)
    return {"ok": ok, "why": why,
            "loaded_before": loaded is None or any(model in _key(m) for m in loaded)}


def _unload(exe, ident):
    """-> None when lms unloaded IDENT, else why not. It runs in a `finally`: it never raises over the exam's error."""
    try:
        r = fkproc.run([exe, "unload", ident], capture_output=True, text=True, timeout=120)   # waiter: one exam loads one copy
    except Exception as e:  # noqa: BLE001
        return f"lms failed ({type(e).__name__})"
    return None if r.returncode == 0 else f"lms said {(r.stderr or r.stdout or '').strip()[:100]!r}"


def after(model, state) -> str:
    """Unload MODEL when this run loaded it."""
    if state.get("loaded_before"):
        return "left loaded (it was loaded before the exam)"
    exe = _lms()
    if not exe:
        return "not unloaded: LM Studio's lms is not on this computer"
    loaded = _lms_json("ps") or []
    ids = [m.get("identifier") or m.get("modelKey") for m in loaded if model in _key(m)]
    if not ids:
        return "nothing to unload"
    bad = _unload(exe, ids[0])
    if bad:
        return f"not unloaded: {bad}; free it with: lms unload --all"
    return f"unloaded {ids[0]}" + (f" ({len(ids) - 1} more copy(ies) left: lms unload --all)" if len(ids) > 1 else "")
