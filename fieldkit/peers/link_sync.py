"""G14.28: `peers link sync-repo`: bring the other computer's Fieldkit checkout up to date, with fixed steps only.

Before this, syncing the VAIO needed a pytest wrapper around git and install, because `job run --plain` allows only
pytest and friends. The verb runs exactly three fixed steps and nothing the sender writes is read:
  1. git fetch origin
  2. git merge --ff-only origin/main        (a dirty tree, a diverged branch or a non-main branch is refused)
  3. compile once (fieldkit/compileonce.py)
The evidence (before/after commit, each step's result) goes back. Cable only (link.JOB_VERBS).
"""
import socket
import subprocess
from pathlib import Path

BRANCH = "main"


def _git(root, *args, run=subprocess.run):
    p = run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=300)
    return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()


def sync_verb(req=None, root=None, run=subprocess.run, build=None):
    """Answer `sync-repo`. -> {"ok", "host", "before", "after", "steps"} or {"ok": False, "error", "steps"}."""
    if root is None:
        from .. import compileonce
        root = compileonce.ROOT
    root = Path(root)
    host = socket.gethostname()
    steps = []

    def fail(why):
        return {"ok": False, "host": host, "error": why, "steps": steps}

    rc, before, err = _git(root, "rev-parse", "HEAD", run=run)
    if rc:
        return fail(f"not a git checkout: {err}")
    rc, branch, _ = _git(root, "rev-parse", "--abbrev-ref", "HEAD", run=run)
    if branch != BRANCH:
        return fail(f"the checkout is on {branch!r}, not {BRANCH!r}: not touched")
    rc, dirty, _ = _git(root, "status", "--porcelain", "--untracked-files=no", run=run)
    if dirty:
        return fail("the working tree has local changes: not touched")
    rc, out, err = _git(root, "fetch", "origin", run=run)
    steps.append({"step": "fetch", "ok": rc == 0, "note": (err or out)[-200:]})
    if rc:
        return fail(f"git fetch failed: {err[-200:]}")
    rc, out, err = _git(root, "merge", "--ff-only", f"origin/{BRANCH}", run=run)
    steps.append({"step": "merge", "ok": rc == 0, "note": (err or out)[-200:]})
    if rc:
        return fail(f"fast-forward refused (diverged?): {err[-200:]}")
    if build is None:
        from .. import compileonce
        build = compileonce.build
    try:
        res = build(root)
    except Exception as e:  # noqa: BLE001 - reported, never a crash of the listener
        res = {"ok": False, "errors": [str(e)]}
    steps.append({"step": "compileonce", "ok": bool(res.get("ok")), "note": f"{res.get('compiled_now', 0)} compiled"})
    _, after, _ = _git(root, "rev-parse", "HEAD", run=run)
    return {"ok": bool(res.get("ok")), "host": host, "before": before, "after": after, "steps": steps,
            **({} if res.get("ok") else {"error": "compile once reported errors"})}


def sync_remote(device=None, as_json=False, call_fn=None):
    """`peers link sync-repo [--device D]`. -> exit code."""
    import json
    if call_fn is None:
        from . import link
        call_fn = link.call
    r = call_fn({"verb": "sync-repo"}, timeout=900, device=device)
    if as_json:
        print(json.dumps(r, indent=1, ensure_ascii=False))
    elif r.get("ok"):
        moved = "already current" if r.get("before") == r.get("after") else f"{r['before'][:8]} -> {r['after'][:8]}"
        print(f"{r.get('host') or device}: synced ({moved})")
    else:
        print(f"NOT SYNCED {r.get('host') or device or ''}: {r.get('error')}")
    print("NEXT: fieldkit peers link hello" + (f" --device {device}" if device else ""))
    return 0 if r.get("ok") else 3
