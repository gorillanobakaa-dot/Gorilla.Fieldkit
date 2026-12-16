"""A branch must not quietly weaken the tests that judge it (docs/MANIFESTO.md, sabotage; owner order 2026-12-15).

    fieldkit ship preflight        gate `weaken` calls gate(root)
    python -m fieldkit.method.weaken [REPO]    the same check on its own

A green CI only means something while the tests still test. A branch can turn red into green by deleting the failing
test, removing its assert, or marking it skip/xfail/deselected, and every light stays green. This gate reads the
branch's diff against origin/BASE, only in test code (tests/, conftest.py, pytest settings, .github/ci_tests.py), and
counts across the WHOLE diff, so a test moved from one file to another nets to zero:

- asserts removed minus asserts added  > 0  -> weaker
- test functions removed minus added   > 0  -> weaker
- skip / xfail / deselect markers added minus removed > 0 -> weaker

A real reason exists (an obsolete test, a test replaced by a better one): a commit on the branch says
`Weakens-tests: WHY` and the gate passes, printing the reason so Zero and the batch reviewer see it. This is a speed
bump that makes weakening visible, not a lock: a branch can write the line. Nothing is skipped silently.
"""
import re
import sys
from pathlib import Path

from .. import proc as fkproc

TEST_PATHS = ("tests/", "conftest.py", "pytest.ini", "pyproject.toml", "setup.cfg", "tox.ini", ".github/ci_tests.py")
REASON = re.compile(r"^Weakens-tests:\s*(\S.*)$", re.M)
ASSERT = re.compile(r"^\s*(?:assert\b|self\.assert[A-Z]\w*\(|pytest\.raises\(|with pytest\.raises\b)")
TESTDEF = re.compile(r"^\s*(?:async\s+)?def\s+test_\w*\s*\(")
SKIP = re.compile(r"pytest\.mark\.(?:skip|skipif|xfail)\b|pytest\.(?:skip|xfail)\(|unittest\.skip|--deselect\b"
                  r"|@skip\b|\bpytestmark\s*=")
PLATFORM = re.compile(r"sys\.platform|os\.name|platform\.system\(")   # the sanctioned one-system reader (AGENTS.md)


def is_test_path(path):
    p = str(path).replace("\\", "/")
    return p.startswith("tests/") or "/tests/" in p or p.rsplit("/", 1)[-1] in TEST_PATHS or p in TEST_PATHS


def count(diff_text):
    """A unified diff -> {"assert": net removed, "test": net removed, "skip": net added, "files": [...]}.
    Only files under test paths count; the '+++'/'---' header lines are not code.

    Replayed on the last 300 merges into main that touched tests (2026-12-15): 12 of 13 raw hits were a NEW test
    with its own skip (a Windows-only reader skipped on Linux, a missing program), which weakens nothing. So a
    skip on a platform condition never counts, and in each file the skips added are first set against the test
    functions that file adds."""
    net = {"assert": 0, "test": 0, "skip": 0}
    per = {}                                   # file -> [skips added, tests added]
    files, current = [], None
    for line in (diff_text or "").splitlines():
        if line.startswith("diff --git "):
            m = re.search(r" b/(.+)$", line)
            current = m.group(1) if m else None
            continue
        if line.startswith(("+++", "---")) or not current or not is_test_path(current):
            continue
        if line[:1] not in "+-":
            continue
        sign, code = (1 if line[0] == "-" else -1), line[1:]
        before = dict(net)
        if ASSERT.search(code):
            net["assert"] += sign
        if TESTDEF.search(code):
            net["test"] += sign
            per.setdefault(current, [0, 0])[1] -= sign
        if SKIP.search(code) and not PLATFORM.search(code):
            per.setdefault(current, [0, 0])[0] -= sign     # an added marker: +1, a removed one: -1
        if net != before and current not in files:
            files.append(current)
    for f, (skips, new_tests) in per.items():
        extra = skips - max(new_tests, 0)
        if extra > 0:
            net["skip"] += extra
            if f not in files:
                files.append(f)
    net["files"] = files
    return net


def finding(diff_text, messages=()):
    """-> None (fine), or the finding text. A `Weakens-tests: WHY` commit line turns a finding into a pass."""
    n = count(diff_text)
    weak = []
    if n["assert"] > 0:
        weak.append(f"{n['assert']} assert(s) removed")
    if n["test"] > 0:
        weak.append(f"{n['test']} test function(s) removed")
    if n["skip"] > 0:
        weak.append(f"{n['skip']} skip/xfail/deselect marker(s) added")
    if not weak or reason(messages):
        return None
    where = ", ".join(n["files"][:6])
    return (f"this branch weakens the tests that judge it: {'; '.join(weak)} (in {where}). Put the check back, or, "
            f"when the test is really obsolete or replaced, say why in a commit line `Weakens-tests: WHY` "
            f"(the reason is shown to Zero and the batch reviewer).")


def reason(messages):
    return next((m.group(1).strip() for msg in messages for m in [REASON.search(msg or "")] if m), "")


def _git(root, *args, run=fkproc.run):
    r = run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return (r.stdout or "") if r.returncode == 0 else ""


def gate(root, base="main", run=fkproc.run):
    """Preflight gate: module:function(root) -> None (pass) or the finding."""
    ref = f"origin/{base}"
    diff = _git(root, "diff", "-U0", f"{ref}...HEAD", "--", *TEST_PATHS, run=run)
    msgs = _git(root, "log", f"{ref}..HEAD", "--format=%B%x00", run=run).split("\x00")
    return finding(diff, [m for m in msgs if m.strip()])


def main(argv=None):
    root = Path(argv[0]) if argv else Path(".")
    f = gate(root)
    if f:
        print(f"FAIL: {f}\nNEXT: restore the check, or add `Weakens-tests: WHY` to a commit message, then push")
        return 3
    print("PASS: no test was weakened, or the branch says why\nNEXT: none")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
