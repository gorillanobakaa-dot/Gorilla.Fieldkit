"""who license: the Sysinternals license, accepted by the person's ONE yes on the mandate, and only by it.

    fieldkit who license            which programs have a license, which are accepted, and by whom
    fieldkit who license accept     record the acceptance for every program of who.yaml (refused without the mandate line)
    fieldkit who license undo       take back what Fieldkit recorded (what the person accepted by hand stays)

Microsoft's Sysinternals programs stop at a license window the first time they run, so an unattended look
(`fieldkit who locks`, `who crashed --arm`, `who startup`, `who talks`) cannot use them. Each program remembers the
yes in the user's registry: HKCU\\Software\\Sysinternals\\PROGRAM, EulaAccepted = 1. The mandate lists that as ONE
labelled line (machine prerequisite `sysinternals-license`); the person reads it on the approve screen and types yes
once. `fieldkit mandate start` then runs `accept` here. Without a mandate in force that carries the line, nothing is
written: a program never accepts a license by itself. Owner 2026-12-25: "that mandate click will approve the
Sysinternals tools as well"; a person who cannot read a license window, or will not click five of them, still gets
the tools. The terms: https://learn.microsoft.com/en-us/sysinternals/license-terms
Linux has no such license: every answer there is "nothing to accept".
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

ENTRY = "sysinternals-license"             # the id of the mandate's line (fieldkit/mandate/owner-wide.prereqs.yaml)
TERMS = "https://learn.microsoft.com/en-us/sysinternals/license-terms"
VALUE = "EulaAccepted"
RENEW = ("fieldkit mandate renew ~/.fieldkit/mandate/mandates/owner-wide.yaml --from "
         "fieldkit/mandate/owner-wide.prereqs.yaml")          # the same line the session start gives (lifecycle/friction.py)


def system() -> str:
    return sys.platform


def keys(cfg=None) -> dict:
    """{program: registry key} for every who.yaml program that has a license."""
    from . import answers
    tools = (cfg or answers.config()).get("tools", {})
    return {name: t["eula"] for name, t in tools.items() if t.get("eula")}


def unnamed(cfg, what) -> list:
    """The licensed programs of who.yaml that the mandate's license line does not name, by their name in who.yaml or
    the last part of their registry key (the line says Sysmon, the key says System Monitor)."""
    said = set(re.findall(r"[a-z0-9]+", str(what).lower()))
    return sorted(name for name, key in keys(cfg).items()
                  if not {name.lower(), key.rsplit("\\", 1)[-1].lower()} & said)


def gate(root="."):
    """The push gate (preflight.yaml license-line): None, or the programs with a license the line does not name.
    2026-12-25: a job added five programs with a license to who.yaml; `who tools install` and `who license accept` run
    under the person's one yes, so the yes would have covered programs the signed line does not show."""
    from ..core.settings import load_yaml
    root = Path(root)
    cfg = load_yaml((root / "fieldkit" / "who" / "who.yaml").read_text(encoding="utf-8")) or {}
    pre = load_yaml((root / "fieldkit" / "mandate" / "owner-wide.prereqs.yaml").read_text(encoding="utf-8")) or {}
    line = next((e for e in pre.get("machine_prerequisites") or [] if isinstance(e, dict) and e.get("id") == ENTRY), None)
    if line is None:
        return f"the mandate has no line {ENTRY}, and who.yaml has programs with a license" if keys(cfg) else None
    gone = unnamed(cfg, line.get("what"))
    return (f"who.yaml gives {', '.join(gone)} a license key, but the mandate's license line ({ENTRY}) does not name "
            "them: the person's one yes would cover programs the line does not show") if gone else None


def covered(in_force=None, load=None, entry=ENTRY) -> str:
    """The name of a mandate in force that carries the line `entry`; '' when none does (fail closed)."""
    from ..mandate import machine, mandate as M
    for p in (in_force or M.in_force)():
        try:
            m = (load or M.load)(p)
        except (OSError, ValueError):
            continue
        if any(e["id"] == entry for e in machine.entries(m)):
            return Path(p).stem
    return ""


def _read(key):
    from . import answers
    return answers.eula_accepted(key)


def _write(key) -> None:
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as k:
        winreg.SetValueEx(k, VALUE, 0, winreg.REG_DWORD, 1)


def _clear(key) -> None:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, VALUE)
    except OSError:
        pass


def record_path(root=None) -> Path:
    from ..core import settings
    return Path(root or settings.state_root()) / "state" / "who" / "license-accepted.json"


def recorded(path=None) -> dict:
    try:
        d = json.loads(Path(path or record_path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _remember(d, path) -> None:
    from ..core import heldfile
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    heldfile.replace_quiet(tmp, path)


def state(cfg=None, read=None, path=None) -> list:
    """[{program, key, accepted, by}]: by = 'the mandate' for what Fieldkit recorded, 'you' for a yes given by hand."""
    read, mine = read or _read, set(recorded(path).get("set") or [])
    rows = []
    for name, key in keys(cfg).items():
        ok = read(key) is True
        rows.append({"program": name, "key": key, "accepted": ok,
                     "by": "" if not ok else "the mandate" if key in mine else "you"})
    return rows


def present(cfg=None, read=None) -> bool:
    """The mandate's check: every licensed program of who.yaml has its yes. Nothing to accept off Windows."""
    if system() != "win32":
        return True
    return all(r["accepted"] for r in state(cfg, read))


def _put(todo, read, write) -> list:
    """Write the yes for each key; -> the keys that took."""
    for key in todo:
        write(key)
    return [k for k in todo if read(k) is True]                 # the registry read back, not the call's word


def _record(done, name, path, now=None) -> None:
    """What Fieldkit wrote, under which mandate: undo takes back exactly this, and nothing a person accepted by hand."""
    if done:
        mine = set(recorded(path).get("set") or []) | set(done)
        _remember({"t": now or time.time(), "mandate": name, "terms": TERMS, "set": sorted(mine)}, path)


def _result(todo, done, name) -> dict:
    if not todo:
        return {"status": "present", "set": [], "mandate": name, "why": "every program already has its yes"}
    short = len(todo) - len(done)
    return {"status": "failed" if short else "accepted", "set": done, "mandate": name,
            "why": f"{short} value(s) did not take" if short else ""}


def accept(cfg=None, mandate=None, read=None, write=None, path=None, now=None) -> dict:
    """Record the yes for every program still without one, ONLY under a mandate in force that carries the line.
    -> {status: accepted|present|failed|refused|not-this-platform, set: [keys], mandate, why}."""
    if system() != "win32":
        return {"status": "not-this-platform", "set": [], "why": "no Sysinternals license on this system"}
    name = covered() if mandate is None else mandate
    if not name:
        return {"status": "refused", "set": [],
                "why": f"no mandate in force carries the line {ENTRY}: the license is yours to accept, on the "
                       "mandate's approve screen"}
    read, path = read or _read, path or record_path()
    todo = [r["key"] for r in state(cfg, read, path) if not r["accepted"]]
    done = _put(todo, read, write or _write)
    _record(done, name, path, now)
    return _result(todo, done, name)


def undo(clear=None, path=None) -> dict:
    """Take back only what Fieldkit's own record says it wrote; a yes the person gave by hand is not Fieldkit's."""
    path = path or record_path()
    mine = list(recorded(path).get("set") or [])
    if system() == "win32":
        for key in mine:
            (clear or _clear)(key)
    if mine:
        _remember({"t": time.time(), "set": [], "undone": mine}, path)
    return {"status": "undone" if mine else "nothing", "cleared": mine}


def say(rows, name) -> list:
    out = []
    for r in rows:
        st = f"accepted by {r['by']}" if r["accepted"] else "not accepted"
        out.append(f"  {r['program']:<10} {st}")
    left = sum(1 for r in rows if not r["accepted"])
    if not rows or system() != "win32":
        return ["LICENSE: nothing to accept on this system"]
    head = f"LICENSE: {len(rows) - left} of {len(rows)} Sysinternals programs accepted"
    if not left:
        return [head] + out
    nxt = "fieldkit mandate prereqs apply   (your mandate already covers it)" if name else \
        (RENEW + "   (your one yes on that screen accepts the license for every program)")
    return [head] + out + [f"NEXT: {nxt}"]


def _show(as_json, out) -> int:
    name, rows = covered(), state()
    lines = [json.dumps({"mandate": name, "programs": rows, "terms": TERMS}, indent=1)] if as_json else say(rows, name)
    for line in lines:
        out(line)
    return 0 if system() != "win32" or all(x["accepted"] for x in rows) else 3


def _words(r) -> list:
    n = len(r.get("set") or r.get("cleared") or [])
    line = f"LICENSE: {r['status']}" + (f" ({n} program(s))" if n else "") + (f": {r['why']}" if r.get("why") else "")
    if r["status"] != "refused":
        return [line]
    return [line, "NEXT: fieldkit who license   (what is accepted, and what the mandate covers)"]


def main(sub="", as_json=False, out=print) -> int:
    if sub not in ("", "accept", "undo"):
        out("who license [accept|undo]")
        return 2
    if not sub:
        return _show(as_json, out)
    r = accept() if sub == "accept" else undo()
    for line in ([json.dumps(r, indent=1)] if as_json else _words(r)):
        out(line)
    return 3 if r["status"] in ("refused", "failed") else 0
