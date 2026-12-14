"""G14.33 stage 1: fleet access with no login. Three fixed, read-only probes the link listener answers over its
signed channel, so a stuck computer (expired agent login, ssh closed, listener not updating) can still be read:

    update-status   is the listener's checkout current? its commit, origin/main, how far behind, last self-update
    git-status      the Fieldkit checkout: branch, commit, changed-file count, last five commits
    file-read PATH  one text file under an allowed folder of the Fieldkit checkout (state/jobs, state/coordination,
                    docs, logs), at most MAX_BYTES; never a key, token, secret or .env file, never outside the folder

Analogy: a building's intercom that only answers three fixed questions; nobody can ask it to open a door.
Later stages (plan row G14.33): per-device keys enrolled at imaging, hub-and-spoke relay for air-gapped fleets.

    fieldkit peers link probe update-status --device VAIO
"""
from __future__ import annotations

import json
import re
import subprocess
import time
from pathlib import Path

from fieldkit import proc as fkproc

MAX_BYTES = 64 * 1024
READ_ROOTS = ("state/jobs", "state/coordination", "docs", "logs")
SECRET = re.compile(r"(^|[\\/._-])(\.env|key|keys|token|tokens|secret|secrets|password|credentials?|id_rsa|"
                    r"id_ed25519|pem|p12|pfx)([\\/._-]|$)", re.I)
STATUS_FILE = "self_update.json"


def _root(root=None) -> Path:
    if root:
        return Path(root)
    from .link import LINK_ROOT
    return LINK_ROOT


def _git(root, *a, run=fkproc.run, timeout=20):
    try:
        r = run(["git", "-C", str(root), *a], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as e:
        return 1, str(e)
    return r.returncode, (r.stdout or r.stderr or "").strip()


def record_update(why, home=None, now=time.time):
    """The listener writes each self-update result here, so update-status can say why it did not move."""
    if home is None:
        from .link import home as link_home
        home = link_home()
    try:
        Path(home).mkdir(parents=True, exist_ok=True)
        (Path(home) / STATUS_FILE).write_text(json.dumps({"why": str(why), "at": now()}), encoding="utf-8")
    except OSError:
        pass


def _last_update(home=None):
    if home is None:
        from .link import home as link_home
        home = link_home()
    try:
        return json.loads((Path(home) / STATUS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def update_status(arg=None, root=None, run=fkproc.run, home=None, **_):
    """No network call: reads the commits git already has (the listener fetches every few minutes)."""
    root = _root(root)
    _, head = _git(root, "rev-parse", "HEAD", run=run)
    _, branch = _git(root, "branch", "--show-current", run=run)
    rc, origin = _git(root, "rev-parse", "origin/main", run=run)
    rcb, behind = _git(root, "rev-list", "--count", "HEAD..origin/main", run=run)
    last = _last_update(home)
    behind_n = int(behind) if rcb == 0 and behind.isdigit() else None
    data = {"head": head[:40], "branch": branch, "origin_main": origin[:40] if rc == 0 else "",
            "behind": behind_n, "last_update": last.get("why", ""),
            "last_update_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(last["at"])) if last.get("at") else ""}
    state = "UP TO DATE" if behind_n == 0 else (f"BEHIND {behind_n}" if behind_n else "UNKNOWN")
    lines = [f"update: {state} (on {branch or 'no branch'} at {head[:10]}, origin/main {data['origin_main'][:10]})",
             f"last self-update: {data['last_update'] or 'none recorded'} {data['last_update_at']}".rstrip()]
    return lines, data


def git_status(arg=None, root=None, run=fkproc.run, **_):
    root = _root(root)
    _, branch = _git(root, "branch", "--show-current", run=run)
    _, head = _git(root, "rev-parse", "--short", "HEAD", run=run)
    _, changed = _git(root, "status", "--porcelain", "--untracked-files=no", run=run)
    _, log = _git(root, "log", "--oneline", "-5", run=run)
    n = len([x for x in changed.splitlines() if x.strip()])
    data = {"branch": branch, "head": head, "changed": n, "log": log.splitlines()}
    return [f"git: {branch or 'no branch'} at {head}, {n} changed tracked file(s)", *data["log"]], data


def safe_path(arg, root=None) -> Path:
    """-> the resolved file, or ValueError: relative, under READ_ROOTS, no '..', no secret-looking name."""
    if not isinstance(arg, str) or not arg.strip() or len(arg) > 300:
        raise ValueError("file-read needs one relative path, e.g. state/jobs/T-1/report.md")
    rel = arg.strip().replace("\\", "/")
    if rel.startswith("/") or re.match(r"^[A-Za-z]:", rel) or ".." in rel.split("/"):
        raise ValueError("file-read takes a path inside the Fieldkit folder only (no absolute path, no '..')")
    if not any(rel == r or rel.startswith(r + "/") for r in READ_ROOTS):
        raise ValueError(f"file-read reads only under: {', '.join(READ_ROOTS)}")
    if SECRET.search(rel):
        raise ValueError("file-read never reads a key, token, secret or password file")
    base = _root(root).resolve()
    p = (base / rel).resolve()
    allowed = [(base / r).resolve() for r in READ_ROOTS]
    if not any(p == a or a in p.parents for a in allowed):
        raise ValueError("file-read refused: the path leaves the allowed folders (link or junction)")
    if not p.is_file():
        raise ValueError(f"no such file: {rel}")
    return p


def file_read(arg=None, root=None, **_):
    p = safe_path(arg, root)
    raw = p.read_bytes()[:MAX_BYTES + 1]
    if b"\x00" in raw[:4096]:
        raise ValueError("file-read reads text files only")
    cut = len(raw) > MAX_BYTES
    text = raw[:MAX_BYTES].decode("utf-8", "replace")
    lines = text.splitlines() + ([f"... cut at {MAX_BYTES} bytes"] if cut else [])
    return lines, {"path": str(arg), "bytes": len(raw[:MAX_BYTES]), "cut": cut}


PROBES = {"update-status": update_status, "git-status": git_status, "file-read": file_read}
