"""The order of a clean start: map, harvest, clean, record. A later step refuses, with the command to type,
while an earlier one is not done. The order is data (order.yaml); what is done is one small file.

The order is for the clean slate of EVERY tool before a lesson. One tool alone (`--only`), tidy, leftovers,
uninstall and the menu are a person's everyday cleaning and are never refused. The marks belong to one lesson:
the lesson start clears them, so the next lesson needs its own harvest."""
import json
import os
import sys

from fieldkit.core.settings import load_yaml

_HERE = os.path.dirname(os.path.abspath(__file__))


def steps():
    with open(os.path.join(_HERE, "order.yaml"), encoding="utf-8") as fh:
        return load_yaml(fh.read())["steps"]


def _file(root=None):
    if root is None:
        from fieldkit.aiclean import mapper
        root = mapper.out_root()
    return os.path.join(root, "order.json")


def done(root=None):
    try:
        with open(_file(root), encoding="utf-8") as fh:
            return set(json.load(fh))
    except (OSError, ValueError):
        return set()


def _write(ids, root=None):
    path = _file(root)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(sorted(ids), fh)
    from ..core import heldfile
    heldfile.replace_quiet(tmp, path)             # a marks file an editor holds open never stops a clean


def mark(step, root=None):
    _write(done(root) | {step}, root)


def reset(root=None):
    _write(set(), root)


def missing(step, root=None):
    """The first earlier step that is not done, as a row of order.yaml, or None."""
    have = done(root)
    for row in steps():
        if row["id"] == step:
            return None
        if row["id"] not in have:
            return row
    raise ValueError("unknown step %r" % step)


def lesson_started(root=None):
    """A lesson is being recorded: its marks are used up (a computer that never used the order gets no file)."""
    if done(root):
        reset(root)


def _waits(step, root):
    """The row `step` waits for, or None. A lesson waits only for a clean start somebody began (harvest marked,
    slate not run): on any other computer the lesson start cleans its own leftovers, as it always did."""
    if step == "record" and "harvest" not in done(root):
        return None
    return missing(step, root)


def check(step, root=None):
    """0 when `step` may start; else 3 after one refusal line and the command to type."""
    row = _waits(step, root)
    if row is None:
        return 0
    print("fieldkit aiclean: %s must wait: first %s (%s). Nothing was changed.\nNEXT: %s"
          % (step, row["id"], row["does"], row["command"]), file=sys.stderr)
    return 3


def _mark_in_order(step):
    """`order done STEP`: a step is marked only when every step above it is done."""
    if missing(step) is not None:
        return check(step)
    mark(step)
    print("%s: done" % step)
    return 0


HELP = """fieldkit aiclean order: the order of a clean start (map, harvest, clean, record).

    aiclean order               the four steps, which are done, and the next command
    aiclean order done STEP     mark a step done, only in order (the harvest is marked by hand)
    aiclean order reset         start again at map

It orders only the clean slate of EVERY tool before a lesson. One tool alone (`aiclean slate --only ID`), tidy,
leftovers, uninstall and the menu are never refused."""


def cmd(rest):
    if {"-h", "--help", "help"} & set(rest):
        print(HELP)
        return 0
    if rest[:1] == ["done"] and len(rest) == 2 and rest[1] in [r["id"] for r in steps()]:
        return _mark_in_order(rest[1])
    if rest[:1] == ["reset"]:
        reset()
        print("order reset: start again at map")
        return 0
    if rest:
        print("fieldkit aiclean order: use `order`, `order done STEP` or `order reset`.", file=sys.stderr)
        return 2
    return _show()


def _show():
    have = done()
    nxt = None
    for row in steps():
        ok = row["id"] in have
        print("[%s] %s: %s" % ("x" if ok else " ", row["id"], row["does"]))
        nxt = nxt or (None if ok else row)
    print("NEXT: %s" % (nxt["command"] if nxt else "fieldkit aiclean order reset"))
    return 0
