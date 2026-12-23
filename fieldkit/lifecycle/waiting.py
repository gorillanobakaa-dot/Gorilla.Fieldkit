"""Jobs that could not start yet: saved, never dropped (owner 2026-12-13, idea I-94).

`task start` said "it starts when it cools" and then forgot the job. Now the CLI saves it here (its own copy of the
brief, so a temporary file may go) and the keeper's `waiting_start` rule starts it. One small file pair per job under
the lifecycle state folder, so two sessions never rewrite one shared list."""
import hashlib
import json
import os
import time
from pathlib import Path
from .roles import kept
from ..core import heldfile

def folder():
    from . import friction
    d = friction.state_dir() / "waiting"
    d.mkdir(parents=True, exist_ok=True)
    return d

def _write(path, rec):
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    heldfile.replace_quiet(tmp, path)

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
                 "title": args.get("title"), "why": kept(why, 300), "args": args})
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
    """The job runs now: it leaves the line, but its brief is KEPT in waiting/started/ because the ledger names it:
    a job that fails must be startable again (2026-12-21: six failed queued jobs could never restart, their brief was
    deleted at start)."""
    (folder() / f"{key}.json").unlink(missing_ok=True)
    md = folder() / f"{key}.md"
    if md.is_file():
        kept = folder() / "started"
        kept.mkdir(exist_ok=True)
        os.replace(md, kept / md.name)


def find(brief_path):
    """-> the brief to read: the path itself, or the kept copy of a waiting brief that already started."""
    p = Path(brief_path)
    if not p.is_file() and p.parent.resolve() == folder().resolve():
        kept = folder() / "started" / p.name
        if kept.is_file():
            return kept
    return p

def lines():
    """G15.46 item 9: each waiting start with its place in line (oldest first = next to start) and how long it has waited."""
    rows = items()
    now = time.time()
    return [f"WAITING  place {i} of {len(rows)}  {r.get('title') or r['brief_name']}: {r['why']} "
            f"(waiting {max(0, int((now - r.get('at', now)) / 60))} min; starts by itself)" for i, r in enumerate(rows, 1)]
