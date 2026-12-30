"""A module imported for the first time while a test has settings.state_root patched binds the fake for good
(`from ..core.settings import state_root`): the patch is undone, the new module keeps it, and a later test fails or
writes in the wrong folder. 2026-12-20: main went red in tests/test_nextorder.py, the fake came from tests/test_board_cost.py."""
import sys
import types
from unittest import mock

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


def _is_fake(value):
    return isinstance(value, mock.NonCallableMock) or str(getattr(value, "__module__", "")).startswith(("test", "conftest"))


def rebind_run(before, real):
    """`def f(run=proc.run)` in a module first imported while a test patches proc.run keeps the fake for good
    (2026-12-30: the fake of tests/test_cards_one.py reached the keeper's reading of GitHub and turned two joined test
    runs red). Every function of a module imported since `before` gets the real one back. -> ["module.function"]"""
    fixed = []
    for name in sorted(set(sys.modules) - before):
        mod = sys.modules.get(name)
        if mod is None or not name.startswith("fieldkit."):
            continue
        owners = [mod, *(v for v in list(vars(mod).values()) if isinstance(v, type) and v.__module__ == name)]
        for owner in owners:
            for attr, fn in list(vars(owner).items()):
                if isinstance(fn, types.FunctionType) and any(_is_fake(d) for d in fn.__defaults__ or ()):
                    fn.__defaults__ = tuple(real if _is_fake(d) else d for d in fn.__defaults__)
                    fixed.append(f"{name}.{attr}")
    return fixed
