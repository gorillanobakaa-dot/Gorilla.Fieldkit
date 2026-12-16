"""Find and stop a Fieldkit program stuck at --More-- with no screen (2026-12-15: 31 keeper ticks waited days for a key).

Before the pager blocks on a key it writes a marker (pid, start time, argv, whether stdin is a real console) and removes it
after the key. A marker whose process is alive and had no console is PROOF it waits for nobody: it is stopped by PID and
logged with the proof line. Never time alone (rules/CORE.md LONG HORIZON). Windows, Linux and macOS.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path


def marker_dir() -> Path:
    d = os.environ.get("FIELDKIT_HUNG_DIR")
    if d:
        return Path(d)
    from .core import settings
    return Path(settings.state_root()) / "state" / "hung"


def _start_of(pid):
    try:
        import psutil
        return psutil.Process(int(pid)).create_time()
    except Exception:  # noqa: BLE001 - gone, or no psutil
        return None


def mark(console: bool) -> Path | None:
    """The marker of THIS process: it is about to wait for a key. -> its path (give it to `unmark`), None when unwritable."""
    try:
        d = marker_dir()
        d.mkdir(parents=True, exist_ok=True)
        p = d / f"{os.getpid()}.json"
        p.write_text(json.dumps({"pid": os.getpid(), "start": _start_of(os.getpid()), "argv": sys.argv[:8],
                                 "console": bool(console), "why": "waiting for a key", "at": time.time()}),
                     encoding="utf-8")
        return p
    except Exception:  # noqa: BLE001 - a marker is a help, never a reason to fail the command
        return None


def unmark(path) -> None:
    if path:
        try:
            Path(path).unlink()
        except OSError:
            pass


def alive(rec: dict) -> bool:
    """Same pid AND same start time: a reused pid is not the process that wrote the marker."""
    start = _start_of(rec.get("pid"))
    if start is None:
        return False
    return not rec.get("start") or abs(start - float(rec["start"])) < 2.0


def _no_console_now(rec: dict) -> bool:
    if rec.get("console"):
        return False
    if sys.platform != "win32":
        try:
            import psutil
            return psutil.Process(int(rec["pid"])).terminal() is None
        except Exception:  # noqa: BLE001
            return True
    return True


def scan(root=None, now=None, is_alive=alive, installed_at=None) -> list[dict]:
    """-> the proven-hung processes: [{pid, argv, proof, stale}]. Dead markers are removed. `stale`: it started before the
    installed package changed (its code is old); only reported with proof, never from age."""
    d = Path(root) if root else marker_dir()
    out = []
    for f in sorted(d.glob("*.json")) if d.is_dir() else []:
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not is_alive(rec):
            unmark(f)
            continue
        if not _no_console_now(rec):
            continue
        installed_at = installed_at if installed_at is not None else _package_mtime()
        out.append({"pid": rec["pid"], "argv": rec.get("argv"), "marker": str(f),
                    "stale": bool(rec.get("start") and rec["start"] < installed_at),
                    "proof": f"pid {rec['pid']} waits for a key (marker {time.strftime('%F %T', time.localtime(rec.get('at') or 0))}) "
                             f"and has no console: nobody can press it"})
    return out


def _package_mtime() -> float:
    try:
        return max(p.stat().st_mtime for p in Path(__file__).parent.glob("*.py"))
    except (OSError, ValueError):
        return 0.0


def stop(found, kill=None, log=None) -> list[dict]:
    """Stop each proven process by PID and log the proof line. -> what was done."""
    from . import proc
    kill = kill or proc.kill_tree
    log = Path(log) if log else marker_dir() / "stopped.log"
    done = []
    for h in found:
        rc = kill(h["pid"])
        unmark(h.get("marker"))
        done.append({**h, "stopped": rc == 0})
        try:
            log.parent.mkdir(parents=True, exist_ok=True)
            with log.open("a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%F %T')} stopped {h['pid']} {h.get('argv')}: {h['proof']}\n")
        except OSError:
            pass
    return done


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="fieldkit hung",
                                 description="List Fieldkit programs stuck waiting for a key nobody can press.")
    ap.add_argument("--stop", action="store_true",
                    help="stop each one by PID (only with proof: alive and no console) and log the proof line")
    ns = ap.parse_args(list(sys.argv[1:] if argv is None else argv))
    args = ["--stop"] if ns.stop else []
    found = scan()
    if "--stop" in args:
        found = stop(found)
    for h in found:
        print(("stopped " if h.get("stopped") else "HUNG ") + h["proof"] + (" [old code]" if h["stale"] else ""))
    if not found:
        print("no Fieldkit program is waiting for a key nobody can press")
    print("NEXT: " + ("none" if not found or "--stop" in args else "fk hung --stop"))
    return 3 if found and "--stop" not in args else 0


if __name__ == "__main__":
    raise SystemExit(main())
