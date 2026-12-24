"""The scan of every work folder for unsent work, run by a process of its own; the keeper reads its result a pass later.

    python -m fieldkit.lifecycle.permscan FILE      (started by the keeper only)

2026-12-24: the scan asks git about hundreds of folders and held the keeper's one loop for 131 to 221 s. It only reads and
its findings are hours old by nature, so nobody has to wait for it. One runs at a time, for as long as it needs.
"""
import contextlib
import sys
import time
from pathlib import Path

from . import flipship, jobpid


def _file(repo):
    return Path(repo) / "state" / "keeper" / "permscan.json"


def findings(repo, launch, alive=None):
    """-> what the last scan found (told once), or None while there is no new answer; then one is running or starts now."""
    f = _file(repo)
    got = flipship._read(f)
    if got:
        with contextlib.suppress(OSError):
            f.unlink()
        if got.get("error"):
            raise RuntimeError(f"the scan of the work folders failed: {got['error']}")
        return got.get("findings") or []
    who = flipship._read(f.with_suffix(".pid"))
    if not (who.get("pid") and jobpid.alive(who, alive)):
        f.parent.mkdir(parents=True, exist_ok=True)
        pid = launch([sys.executable, "-m", "fieldkit.lifecycle.permscan", str(f)])
        flipship._write(f.with_suffix(".pid"), {"pid": pid, "born": jobpid.birth(pid)})
    return None


def main(argv=None):
    f = Path((sys.argv[1:] if argv is None else argv)[0])
    from . import permanence
    try:
        out = {"findings": permanence.scan(now=time.time(), keeper=True), "at": time.time()}
    except Exception as e:  # noqa: BLE001 - said in the result, the keeper names it
        out = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
    flipship._write(f, out)
    return 1 if out.get("error") else 0


if __name__ == "__main__":
    sys.exit(main())
