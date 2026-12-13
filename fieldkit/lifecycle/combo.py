"""F4 (findings.yaml): two pull requests green alone must not break main together.

GitHub's native merge queue needs an organisation; the owner's repositories are personal, and "require branches up to
date" was switched off on purpose (2026-12-12: it restarted every CI on every merge). The cheap sound middle: a PR whose
CI ran before main changed the SAME FILES (or the same package folder) is brought up to main with a new commit, so its CI
runs on the real combination before its auto-merge fires. PRs that touch other places keep their green CI untouched.
"""
from __future__ import annotations


def zone(path, depth=2):
    """-> the folder key of a path: its first `depth` parts (a file at the top stays itself)."""
    parts = [p for p in str(path).replace("\\", "/").split("/") if p]
    return "/".join(parts[:depth]) if len(parts) > depth else "/".join(parts)


def clash(pr_files, main_files, depth=2):
    """-> sorted list of what both sides touched: exact files first, else shared folders. Empty = no reason to rebuild."""
    pf, mf = set(pr_files), set(main_files)
    same = pf & mf
    if same:
        return sorted(same)
    if depth <= 0:
        return []
    return sorted({zone(f, depth) for f in pf} & {zone(f, depth) for f in mf})
