"""A module imported for the first time while a test has settings.state_root patched binds the fake for good
(`from ..core.settings import state_root`): the patch is undone, the new module keeps it, and a later test fails or
writes in the wrong folder. 2026-12-20: main went red in tests/test_nextorder.py, the fake came from tests/test_board_cost.py."""
import sys

NAMES = ("state_root", "_state_root")


def rebind(before, real):
    """Give every fieldkit module imported since `before` (a set of module names) the real state_root back.
    -> [names of the repaired modules]"""
    fixed = []
    for name in sorted(set(sys.modules) - before):
        mod = sys.modules.get(name)
        if mod is None or not name.startswith("fieldkit."):
            continue
        for attr in NAMES:
            got = vars(mod).get(attr)
            if callable(got) and not str(getattr(got, "__module__", "")).startswith("fieldkit."):
                setattr(mod, attr, real)
                fixed.append(name)
    return fixed
