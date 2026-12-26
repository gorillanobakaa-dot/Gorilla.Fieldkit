"""Short fixed waits in test files (G18.45): the detector, and the push gate that counts them in the files a change touches.

The count over every test file (tests/test_slow_first_sign.py) runs in CI only. A pull request's own run is green when
the list and the new file merge apart, and red after: main was red for a day (2026-12-22), a pull request for half an hour
(2026-12-26). This gate reads only the changed test files, in milliseconds, against the same allowances (G19.192).
"""
import ast
from pathlib import Path

from .. import proc as fkproc

SHORT = 10                                  # seconds: a fixed timeout or wait this short fails on a loaded machine
CENSUS = "tests/test_slow_first_sign.py"    # the count over every file, and the allowance of each


def _short(node):
    return (isinstance(node, ast.Constant) and isinstance(node.value, (int, float))
            and not isinstance(node.value, bool) and node.value <= SHORT)


def _waits(call):
    """How many short fixed waits one call holds: a short `timeout=`, `.wait(N)` or `_wait_file(path, N)`."""
    f, args = call.func, call.args
    n = sum(1 for kw in call.keywords if kw.arg == "timeout" and _short(kw.value))
    n += isinstance(f, ast.Attribute) and f.attr == "wait" and bool(args) and _short(args[0])
    n += isinstance(f, ast.Name) and f.id == "_wait_file" and len(args) > 1 and _short(args[1])
    return int(n)


def short_waits(src):
    """Pure: the line numbers of short fixed waits in a test file's source."""
    return [n.lineno for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Call) for _ in range(_waits(n))]


def allowances(root):
    """-> ALLOWANCES of the census test, read as data (a test file is not imported); None when it cannot be read."""
    try:
        tree = ast.parse((Path(root) / CENSUS).read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return None
    for n in tree.body:
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "ALLOWANCES":
            return ast.literal_eval(n.value)
    return None


def over(root, files, allowed):
    """-> {file: (found, allowed)} for the test files of `files` that hold more short fixed waits than they may."""
    out = {}
    for rel in files:
        f = Path(root) / rel
        if rel == CENSUS or Path(rel).parent.as_posix() != "tests" or not f.name.startswith("test_"):
            continue
        try:
            n = len(short_waits(f.read_text(encoding="utf-8", errors="replace")))
        except (OSError, SyntaxError):
            continue                        # a file that cannot be read or parsed is another gate's finding
        if n > allowed.get(f.name, 0):
            out[rel] = (n, allowed.get(f.name, 0))
    return out


def gate(root, base="main", run=fkproc.run):
    """Preflight gate: module:function(root) -> None (pass) or the finding."""
    allowed = allowances(root)
    r = run(["git", "-C", str(root), "diff", "--name-only", "--diff-filter=AMR", f"origin/{base}...HEAD", "--", "tests"],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
    if allowed is None or r.returncode:
        return None                         # no count in this repository, or git cannot say: CI decides
    bad = over(root, [x for x in (r.stdout or "").splitlines() if x.endswith(".py")], allowed)
    return "; ".join(f"{rel} has {n} fixed wait(s) of {SHORT} seconds or less ({a} allowed)"
                     for rel, (n, a) in sorted(bad.items())) or None
