"""The keeper's "Plan: ROWS DONE" pull request is sent by a process of its own, one at a time; the keeper goes on.

    python -m fieldkit.lifecycle.flipship FILE      (started by the keeper only)

2026-12-23, 23:51: one such pull request took 7 minutes from its branch to its number, the whole rule 689 s, and for all
that time the one loop that starts jobs and joins merge batches stood still. Now the rule writes what is to be sent in
FILE (state/keeper/flips), starts the process and ends. The next passes read the result: sent = forgotten; refused, or a
process that ended with no word = the rows are put back as they were, so the rule works them out again. While it is
still being sent no second one starts, however long it takes: only a process proven gone counts as ended.
"""
import contextlib
import json
import sys
import time
from pathlib import Path

from ..core import heldfile
from . import jobpid


LOOP = "keeper plan flip shipment"


def folder(repo):
    return Path(repo) / "state" / "keeper" / "flips"


def _read(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write(path, data):
    heldfile.write_text(path, json.dumps(data, ensure_ascii=False))


def start(repo, files, rows, launch, stamp=None):
    """Write the shipment and start its process. -> (True, plain line); launch(argv) -> pid."""
    d = folder(repo)
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{stamp or time.strftime('%Y%m%d-%H%M%S')}.json"
    ship = {"files": files, "rows": rows}
    _write(f, ship)
    pid = launch([sys.executable, "-m", "fieldkit.lifecycle.flipship", str(f)])
    _write(f.with_suffix(".pid"), {"pid": pid, "born": jobpid.birth(pid)})
    return True, f"being sent by its own process (pid {pid})"


def _outcome(f, alive=None):
    """-> None while it is being sent, else (ok, plain line)."""
    done = _read(f.with_suffix(".done"))
    if done:
        return bool(done.get("ok")), str(done.get("why") or "")
    who = _read(f.with_suffix(".pid"))
    if who.get("pid") and jobpid.alive(who, alive):
        return None
    done = _read(f.with_suffix(".done"))             # it may have ended between the two looks
    return (bool(done.get("ok")), str(done.get("why") or "")) if done else (False, "its process ended with no word")


def _put_back(rows, before):
    """A refused shipment puts the records back as they stood, never over a newer job of the row (G19.232: a row kept
    the job of 01:07 while later jobs had run for it)."""
    for row, old in before.items():
        if (rows.get(row) or {}).get("job") in ("", None, old.get("job")):
            rows[row] = old


def settle(repo, st, alive=None):
    """Read what became of the shipments. -> (one is still being sent, [(rows, ok, line)])."""
    moving, said = False, []
    for f in sorted(folder(repo).glob("*.json")):
        got = _outcome(f, alive)
        if got is None:
            moving = True
            continue
        rows = _read(f).get("rows") or []
        said.append((rows, *got))
        before = (st.get("flip_was") or {}).pop(f.stem, {})
        if not got[0]:
            _put_back(st.setdefault("rows", {}), before)
        for end in (".pid", ".done", ".json"):
            with contextlib.suppress(OSError):
                f.with_suffix(end).unlink()
    return moving, said


def rule(p, cfg, st, ctx, work, alive=None):
    """The rule plan_flip around `work` (slotfill.rule_plan_flip): first what became of the last shipment, then new rows."""
    from . import keeper
    if not getattr(p, "repo", ""):
        return work(p, cfg, st, ctx)                 # ports with no folder of their own keep no shipments
    moving, said = settle(p.repo, st, alive)
    out = [keeper._act("plan_flip", "sent:" + ",".join(rows), f"plan flips for {', '.join(rows)}: {why}", ok)
           for rows, ok, why in said]
    if moving:
        return out
    was = {row: dict(rec) for row, rec in (st.get("rows") or {}).items()}
    out += work(p, cfg, st, ctx)
    for f in folder(p.repo).glob("*.json"):          # the one just started: how its rows stood, should it be refused
        rows = _read(f).get("rows") or []
        st.setdefault("flip_was", {})[f.stem] = {r: was[r] for r in rows if r in was}
    return out


def main(argv=None):
    f = Path((sys.argv[1:] if argv is None else argv)[0])
    ship = _read(f)
    from ..hog import registry
    from . import keeper
    registry.count_children()                        # G19.518 step 3: its git and gh starts are a loop's cost, named
    try:
        ok, why = keeper.Ports().ship_flips_now(ship["files"], ship["rows"])
    except Exception as e:  # noqa: BLE001 - said in the result: the keeper puts the rows back
        ok, why = False, f"{type(e).__name__}: {str(e)[:200]}"
    _write(f.with_suffix(".done"), {"ok": bool(ok), "why": why})
    registry.note_loop(LOOP)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
