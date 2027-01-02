# Version: 1.0.0 · 2027-01-02
"""The daily look for gaps, one part in each keeper round.

2027-01-02: the first look after the computer started did all its parts in one round: 25 processor seconds of a 2010 laptop,
where a whole round may take 5. The page had said 5, measured on one part with the disk already warm. Now each round does one
part and writes down where it stands in going.json; the round that does the last one hands all the gaps over.
"""
import json
from pathlib import Path

DEAR = ("rules", "task")     # 2027-01-02, slow clock: 1.7 s and 1.1 s; the seven other looks together 0.2 s
FILES_A_ROUND = 1500         # 2027-01-02: 2,514 files were 1.2 s, and about 2.4 times that just after the computer started
OLD_S = 24 * 3600            # what a look found a day ago is looked for again, as the daily look does (not measured)


def _file(state_dir):
    return Path(state_dir) / "going.json"


def _parts():
    from .. import gaps
    from . import left
    cheap = [k for k in gaps.LOOKS if k not in DEAR and k != "left-hold"]
    return [{"looks": cheap}, *({"looks": [k]} for k in DEAR), *({"root": str(r)} for r in left.roots())]


def _going(state_dir, now):
    """-> where the last round stopped: {at, todo, found}; a new look when there is none or it is a day old."""
    try:
        d = json.loads(_file(state_dir).read_text(encoding="utf-8"))
        if d["todo"] and isinstance(d["found"], list) and 0 <= now - d["at"] < OLD_S:
            return d
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {"at": now, "todo": _parts(), "found": []}


def _looks(kinds, home):
    from .. import gaps
    bd = gaps.by_design()
    return [g for look in dict.fromkeys(f for k in kinds for f in gaps.LOOKS[k]) for g in look(home, bd)]


def _left(part, now):
    """The next step for one root: some folders of the walk, or some of the files it named. -> the gaps found."""
    from .. import gaps
    from ..lifecycle import onewalk
    from . import left
    root = part["root"]
    if "files" not in part:
        if onewalk.ready([root], now):
            part["files"] = [str(f) for f in left._files(root, now)]
        return []
    turn, part["files"] = part["files"][:FILES_A_ROUND], part["files"][FILES_A_ROUND:]
    return gaps._left_gaps(left.look_at(root, [Path(f) for f in turn], now), gaps.by_design())


def look(state_dir, now, home=None):
    """-> every gap, or None while parts are left for the next round. Outside a keeper round: the whole scan at once."""
    from .. import gaps
    from ..lifecycle import slotfill
    if not slotfill.in_round():
        return gaps.scan(home)
    d = _going(state_dir, now)
    part = d["todo"][0]
    d["found"] += _looks(part["looks"], Path(home or Path.home())) if "looks" in part else _left(part, now)
    if "looks" in part or part.get("files") == []:
        d["todo"].pop(0)
    if d["todo"]:
        _file(state_dir).write_text(json.dumps(d), encoding="utf-8")
        return None
    return list({g["id"]: g for g in reversed(d["found"])}.values())


def forget(state_dir):
    """The rows are written: the next look begins anew."""
    _file(state_dir).unlink(missing_ok=True)
