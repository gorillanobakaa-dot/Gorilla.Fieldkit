"""Jobs that could not start yet: saved, never dropped (owner 2026-12-13, idea I-94).

`task start` said "it starts when it cools" and then forgot the job. Now the CLI saves it here (its own copy of the
brief, so a temporary file may go) and the keeper's `waiting_start` rule starts it. One small file pair per job under
the lifecycle state folder, so two sessions never rewrite one shared list."""
import hashlib
import json
import os
import time
from pathlib import Path

HEAT = "starts when it cools"                          # the words of thermal/budget.gate

def is_heat(refusal):
    return HEAT in str(refusal)

def folder():
    from . import friction
    d = friction.state_dir() / "waiting"
    d.mkdir(parents=True, exist_ok=True)
    return d

def _write(path, rec):
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)

def add(brief_path, why, now=None, **args):
    """Save the job; the same brief for the same device is saved once. -> its key."""
    text = Path(brief_path).read_text(encoding="utf-8")
    key = hashlib.sha1(f"{args.get('on') or 'here'}\n{text}".encode("utf-8")).hexdigest()[:12]
    d = folder()
    copy = d / f"{key}.md"
    copy.write_text(text, encoding="utf-8")
    args["cwd"] = str(Path(args.get("cwd") or os.getcwd()).resolve())
    old = d / f"{key}.json"
    at = json.loads(old.read_text(encoding="utf-8"))["at"] if old.is_file() else (time.time() if now is None else now)
    _write(old, {"key": key, "at": at, "brief": str(copy), "brief_name": Path(brief_path).name,
                 "title": args.get("title"), "why": why[:300], "args": args})
    return key

def items():
    """Waiting jobs, oldest first. An unreadable file is left where it is."""
    out = []
    for f in folder().glob("*.json"):
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda r: (r.get("at", 0), r.get("key", "")))

def said(key, why):
    f = folder() / f"{key}.json"
    rec = json.loads(f.read_text(encoding="utf-8"))
    rec["said"] = why
    _write(f, rec)

def remove(key):
    """The job runs now: its saved copy has done its work."""
    for name in (f"{key}.json", f"{key}.md"):
        (folder() / name).unlink(missing_ok=True)

def lines():
    return [f"WAITING  {r.get('title') or r['brief_name']}: {r['why']} (starts by itself)" for r in items()]
