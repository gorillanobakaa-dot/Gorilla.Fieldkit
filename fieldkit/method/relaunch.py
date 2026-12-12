"""relaunch: the inverse of stopping a process or unloading a model (used by `fk undo`).

A stopped process cannot get its memory back, but it can be started again from what was journaled: its program, its
arguments and its folder. The words shown say so: "starts it again; unsaved work in it is gone".

    python -m fieldkit.method.relaunch start CWD PROGRAM [ARG ...]    start it again, detached; prints the new PID
    python -m fieldkit.method.relaunch ollama URL MODEL               load a model into Ollama again
Exit 0 done, 1 could not.
"""
import json
import os
import subprocess
import sys

WORDS = "starts it again; unsaved work in it is gone"


def capture(proc):
    """-> {exe, args, cwd, name} of a live psutil process, or None when it cannot be read (then nothing is journaled)."""
    import psutil
    try:
        cmd = proc.cmdline()
        if not cmd:
            return None
        try:
            cwd = proc.cwd()
        except psutil.Error:
            cwd = ""
        return {"exe": cmd[0], "args": cmd[1:], "cwd": cwd, "name": proc.name()}
    except psutil.Error:
        return None


def journal_stopped(what, rec, root=None, journal=None):
    """Journal that a process was stopped: undo starts it again. `rec` is capture()'s dict. -> the entry id or None."""
    if not rec:
        return None
    from . import undo
    inv = [sys.executable, "-m", "fieldkit.method.relaunch", "start", rec.get("cwd") or "", rec["exe"], *rec["args"]]
    return undo.record_command("setting", f"you stopped {rec.get('name') or what} ({WORDS})", inv, root=root, journal=journal)


def start(cwd, exe, args, popen=None):
    kw = {"cwd": cwd or None, "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        kw["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000        # detached, new group, no window
    else:
        kw["start_new_session"] = True
    p = (popen or subprocess.Popen)([exe, *args], **kw)
    return p.pid


def ollama_load(url, model, opener=None):
    import urllib.request
    req = urllib.request.Request(url.rstrip("/") + "/api/generate", method="POST",
                                 data=json.dumps({"model": model}).encode(),
                                 headers={"Content-Type": "application/json"})
    with (opener or urllib.request.urlopen)(req, timeout=120) as r:
        return 200 <= r.status < 300


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    try:
        if a[:1] == ["start"] and len(a) >= 3:
            print(f"started again, pid {start(a[1], a[2], a[3:])}")
            return 0
        if a[:1] == ["ollama"] and len(a) == 3:
            ok = ollama_load(a[1], a[2])
            print("loaded again" if ok else "Ollama refused")
            return 0 if ok else 1
    except Exception as e:  # noqa: BLE001 - reported as a plain line
        print(f"could not: {type(e).__name__}: {e}")
        return 1
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
