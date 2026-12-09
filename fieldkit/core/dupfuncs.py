"""Find Python functions defined with the same name in more than one file (copy-paste drift, dead twins).

Walks a folder, parses every .py with `ast` (a file that does not parse is listed, never fatal) and reports each
function name defined in two or more files. Dunder methods and names in --ignore are skipped (`main`, `setUp`...).

Origin: SECOND.BRAIN Scripts/analysis/ast_duplicate_function_scanner.py (a fixed Linux path, printed every name).
Usage: python -m fieldkit.core.dupfuncs FOLDER [--min-files 2] [--ignore NAME ...] [--json]
Exit codes: 0 none, 3 duplicates found, 2 bad usage.
"""
import argparse
import ast
import json
import sys
from collections import defaultdict
from pathlib import Path

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "build", "dist"}
DEFAULT_IGNORE = {"main", "setUp", "tearDown", "run", "test"}


def scan(root, ignore=DEFAULT_IGNORE, min_files=2):
    root = Path(root)
    where = defaultdict(set)
    unparsed = []
    for p in sorted(root.rglob("*.py")):
        if SKIP_DIRS & set(p.relative_to(root).parts):
            continue
        try:
            tree = ast.parse(p.read_text(encoding="utf-8", errors="replace"))
        except (SyntaxError, ValueError):
            unparsed.append(str(p.relative_to(root)).replace("\\", "/"))
            continue
        rel = str(p.relative_to(root)).replace("\\", "/")
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                n = node.name
                if n in ignore or (n.startswith("__") and n.endswith("__")) or n.startswith("test_"):
                    continue
                where[n].add(rel)
    dups = {n: sorted(f) for n, f in where.items() if len(f) >= min_files}
    return {"duplicates": dict(sorted(dups.items())), "unparsed": unparsed}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="size-dupfuncs", description=__doc__.split("\n\n")[0])
    ap.add_argument("folder")
    ap.add_argument("--min-files", type=int, default=2)
    ap.add_argument("--ignore", nargs="*", default=[])
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not Path(a.folder).is_dir():
        print("size-dupfuncs: not a folder", file=sys.stderr)
        return 2
    res = scan(a.folder, DEFAULT_IGNORE | set(a.ignore), a.min_files)
    if a.json:
        print(json.dumps(res, indent=1))
    else:
        for n, files in res["duplicates"].items():
            print(f"{n}: {', '.join(files)}")
        for u in res["unparsed"]:
            print(f"(not parsed) {u}")
        print(f"{len(res['duplicates'])} function name(s) defined in {a.min_files}+ files")
    print("NEXT: " + ("merge each pair into one module" if res["duplicates"] else "nothing to merge"))
    return 3 if res["duplicates"] else 0


if __name__ == "__main__":
    sys.exit(main())
