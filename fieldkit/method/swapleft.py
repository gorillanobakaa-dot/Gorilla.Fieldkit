"""Preflight gate swap-left (G19.489): a changed file must not hold the second half of a proof row's swap.

A proof run that is ended from outside inside a swap leaves the swapped line in the work folder. Text only; only the
plans that name a changed file are read.
"""
from pathlib import Path

import yaml

from fieldkit.core.settings import load_yaml
from fieldkit.method.mutate import PLAN_GLOB, _git


def _swap_rows(text):
    """-> [(row, file, old, new)] of a plan's text; [] when it is no list of rows."""
    try:
        plan = load_yaml(text) or []
    except yaml.YAMLError:
        return []
    return [(n, str(m["file"]).replace("\\", "/"), str(m["swap"][0]), str(m["swap"][1]))
            for n, m in enumerate(plan if isinstance(plan, list) else [], 1)
            if isinstance(m, dict) and m.get("file") and len(m.get("swap") or []) == 2]


def swap_left(root="."):
    """-> [(plan, row, file)] where a changed file holds a row's NEW text and not its OLD."""
    root = Path(root)
    changed = set()
    for args in (("diff", "--name-only", "HEAD"), ("diff", "--name-only", "--cached")):
        changed |= set(_git(root, *args)[1].splitlines())
    changed.discard("")
    out = []
    if not changed:
        return out
    for p in sorted(root.glob(PLAN_GLOB)):
        try:
            text = p.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if not any(f in text for f in changed):
            continue
        for n, f, old, new in _swap_rows(text):
            if f not in changed:
                continue
            try:
                body = (root / f).read_bytes().decode("utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if new and new not in old and old not in body and new in body:
                out.append((p.relative_to(root).as_posix(), n, f))
    return out


def swap_left_gate(root):
    """-> None, or one line naming the first file that still holds the swapped text."""
    bad = swap_left(root)
    if not bad:
        return None
    plan, n, f = bad[0]
    return (f"{f} still holds the swapped text of {plan} row {n} (a proof run was stopped inside its swap). "
            f"Put the first half back: `git diff -- {f}`, then `git checkout -- {f}` if the diff is only that line")
