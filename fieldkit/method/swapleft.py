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


def _changed(root):
    out = set()
    for args in (("diff", "--name-only", "HEAD"), ("diff", "--name-only", "--cached")):
        out |= set(_git(root, *args)[1].splitlines())
    out.discard("")
    return out


def _text(path):
    try:
        return path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def swap_left(root="."):
    """-> [(plan, row, file)] where a changed file holds a row's NEW text and not its OLD."""
    root = Path(root)
    changed = _changed(root)
    out = []
    for p in sorted(root.glob(PLAN_GLOB)) if changed else []:
        out += [(p.relative_to(root).as_posix(), n, f) for n, f in _left_in(root, _text(p), changed)]
    return out


def _left_in(root, text, changed):
    """-> [(row, file)] of one plan's text whose changed file holds the row's new text and not its old."""
    if not any(f in text for f in changed):
        return []
    found = []
    for n, f, old, new in _swap_rows(text):
        body = _text(root / f) if f in changed else ""
        if new and new not in old and old not in body and new in body:
            found.append((n, f))
    return found


def swap_left_gate(root):
    """-> None, or one line naming the first file that still holds the swapped text."""
    bad = swap_left(root)
    if not bad:
        return None
    plan, n, f = bad[0]
    return (f"{f} still holds the swapped text of {plan} row {n} (a proof run was stopped inside its swap). "
            f"Put the first half back: `git diff -- {f}`, then `git checkout -- {f}` if the diff is only that line")
