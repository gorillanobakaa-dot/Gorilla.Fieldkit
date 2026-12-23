# Version: 1.0.0 · updated 26-11-23-04-00
"""Coverage selection (CI-SPEED-PLAN C4.2-C4.4): the tests that RAN the changed lines, not every test that imports the file.

    covsel.coverage_plan(repo, base, paths, cmap, fallback)   -> the coverage selection of a change
    covsel.combine(gate, imp, cov)                            -> the selection the gate uses

A change inside a function of a file the map knows selects the tests whose covered ranges intersect the changed
lines (hunks of `git diff -U0 BASE...HEAD`, old-side numbers: the map describes the base). Per file it falls back to the
import selection (`fallback(files)`) when the file is not in the map, is new, deleted, not Python, is dirty in the work
tree, or a hunk sits outside every function (module top level, class body). A hunk outside every function of a file
the map knows ALSO selects every test that ran any line of that file: a line at the top of a file is run by whoever
loads it, also a test that reaches the file through another module and never names it (main red 2026-12-23: a new
constant in the failure reader, and the summary reader's test was not chosen). That whole-file rule is for a top-level
line that existed before and changed (`top_level_only_adds` is False). When the top of the file differs by nothing a
program reads (a comment, a docstring) or only by NEW names (an import, a constant: nothing old can read them), only
the tests that ran the changed lines are added: measured 2026-12-23 on 25 merges, the whole-file rule for every
top-level change cost 45% more test files. When the file is in the map, every hunk is
inside a function and no test ran those lines, the file is UNMAPPED: the caller refuses (fail closed, as today).
The gate (ci.yaml `selection_gate`) stays `import` until `fieldkit ciaudit replay` shows 0 misses; `union` after misses.
"""
import ast
import re
from pathlib import Path

GATES = ("import", "coverage", "union")
HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def parse_hunks(diff_text):
    """`git diff -U0` text -> [(old_first, old_last)]. A pure insertion (count 0) touches the line before and after."""
    out = []
    for line in diff_text.splitlines():
        m = HUNK.match(line)
        if not m:
            continue
        start, count = int(m.group(1)), int(m.group(2)) if m.group(2) is not None else 1
        out.append((start, start + count - 1) if count else (start, start + 1))
    return out


def function_spans(source):
    """-> [(first, last)] line spans of every function and method (decorators included); None if it does not parse."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return None
    spans = []
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            first = min([n.lineno] + [d.lineno for d in n.decorator_list])
            spans.append((first, n.end_lineno))
    return spans


def inside_function(hunk, spans):
    a, b = hunk
    return any(s <= a and b <= e for s, e in spans)


def covering(cmap, path, hunks):
    """-> the test files whose recorded ranges of `path` intersect any hunk."""
    hit = set()
    for node, files in (cmap.get("tests") or {}).items():
        for a, b in files.get(path) or []:
            if any(a <= hb and ha <= b for ha, hb in hunks):
                hit.add(node.split("::", 1)[0])
                break
    return hit


def ran(cmap, path):
    """-> every test file that ran any line of `path`."""
    return {node.split("::", 1)[0] for node, files in (cmap.get("tests") or {}).items() if files.get(path)}


def _top_level(tree):
    """-> ({name: [what binds it]}, [every other top-level statement]) as text without line numbers. Functions are left
    out (their lines are hunks inside a function), also the methods of a class; a docstring counts for nothing."""
    names, other = {}, []
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
            continue
        bound, text = [], ast.dump(n)
        if isinstance(n, (ast.Import, ast.ImportFrom)) and all(a.name != "*" for a in n.names):
            bound = [(a.asname or a.name).split(".")[0] for a in n.names]
        elif isinstance(n, ast.Assign) and all(isinstance(t, ast.Name) for t in n.targets):
            bound = [t.id for t in n.targets]
        elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name):
            bound = [n.target.id]
        elif isinstance(n, ast.ClassDef):
            bound = [n.name]
            text = ast.dump(ast.ClassDef(name=n.name, bases=n.bases, keywords=n.keywords, decorator_list=n.decorator_list,
                                         body=[x for x in n.body if not isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef))]))
        if not bound:
            other.append(text)
        for b in bound:
            names.setdefault(b, []).append(text)
    return names, sorted(other)


def top_level_only_adds(old, new):
    """True when, outside the functions, `new` differs from `old` by nothing a program reads, or only by names `old`
    does not have and does not read. Nothing that existed reads such a name, so the tests that never ran a changed line
    cannot change. False (the whole-file rule) for a changed or removed old name, a new name the old code already reads
    (a builtin it now hides), any other changed statement, or a file that does not parse."""
    try:
        tree = ast.parse(old)
        (was, rest_was), (now, rest_now) = _top_level(tree), _top_level(ast.parse(new))
    except (SyntaxError, ValueError):
        return False
    if (set(now) - set(was)) & {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}:
        return False
    return rest_was == rest_now and all(now.get(name) == what for name, what in was.items())


def mapped_files(cmap):
    return {f for files in (cmap.get("tests") or {}).values() for f in files}


def coverage_plan(paths, cmap, hunks_of, old_source_of, fallback, new_source_of=None):
    """The coverage selection. `hunks_of(path)` -> [(a, b)] or None (cannot read: new, deleted, dirty);
    `old_source_of(path)` -> the file at the base (None = new); `fallback(files)` -> {"tests": [...], "unmapped": [...]};
    `new_source_of(path)` -> the file as it is now (None, or not given = not known: the whole-file rule).
    -> {"tests", "unmapped", "fallback": {file: reason}, "covered": {file: [test files]}}"""
    known = mapped_files(cmap)
    covered, fell, unmapped = {}, {}, []
    for p in paths:
        q = p.replace("\\", "/")
        if not q.endswith(".py"):
            fell[q] = "not python"
        elif q.startswith("tests/") and Path(q).name.startswith("test_"):
            fell[q] = "a changed test runs itself"
        elif q not in known:
            fell[q] = "not in the map"
        else:
            src, hunks = old_source_of(q), hunks_of(q)
            spans = function_spans(src) if src is not None else None
            if src is None:
                fell[q] = "new file"
            elif hunks is None:
                fell[q] = "diff unreadable (deleted or dirty)"
            elif spans is None:
                fell[q] = "base source does not parse"
            elif not hunks or not all(inside_function(h, spans) for h in hunks):
                fell[q] = "change outside any function"
                new = new_source_of(q) if new_source_of else None
                if new is not None and top_level_only_adds(src, new):
                    whole = covering(cmap, q, hunks)    # only new names up there: the tests that ran a changed line
                else:
                    whole = ran(cmap, q)                # beside the import fallback, never instead of it
                if whole:
                    covered[q] = sorted(whole)
            else:
                hit = covering(cmap, q, hunks)
                if hit:
                    covered[q] = sorted(hit)
                else:
                    unmapped.append(q)
    fb = fallback(sorted(fell)) if fell else {"tests": [], "unmapped": []}
    tests = sorted({t for ts in covered.values() for t in ts} | set(fb["tests"]))
    return {"tests": tests, "unmapped": sorted(set(unmapped) | set(fb["unmapped"])), "fallback": fell,
            "covered": covered}


def combine(gate, imp, cov):
    """-> (tests, unmapped) the gate uses. import: today's rule. coverage: the map's. union: both (never fewer tests
    than the import rule), refused only when neither selection can cover a file."""
    if gate not in GATES:
        raise ValueError(f"selection_gate {gate!r}: expected one of {', '.join(GATES)}")
    if cov is None or gate == "import":
        return list(imp["tests"]), list(imp["unmapped"])
    if gate == "coverage":
        return list(cov["tests"]), list(cov["unmapped"])
    return (sorted(set(imp["tests"]) | set(cov["tests"])),
            sorted(set(imp["unmapped"]) & set(cov["unmapped"])))
