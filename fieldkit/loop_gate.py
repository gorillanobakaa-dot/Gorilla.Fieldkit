"""The static gate against a process per item: a loop in Fieldkit's own code that starts a program for each thing it loops
over fails CI, unless `fieldkit/loop_allow.yaml` names the function with a reason.

    python -m fieldkit.loop_gate            every new one, and every allowance nothing needs any more (exit 3)

2026-12-07: one process per file in a loop became about 410 terminal windows. Use `fieldkit.many.run(calls)`, or give the
program all the files in one call.

What counts: a call of subprocess or fieldkit.proc inside a for loop or a comprehension, where the command is built from
the loop's own variable. A loop over a list written out in the code (at most FEW things) is fine. A program started in
another function that the loop calls is not seen here; `fieldkit hog` sees the result.
"""
import ast
import sys
from pathlib import Path
from fieldkit.core.settings import load_yaml


ROOT = Path(__file__).resolve().parent.parent
ALLOW = Path(__file__).resolve().parent / "loop_allow.yaml"
STARTS = {"run", "Popen", "call", "check_call", "check_output"}
MODULES = {"subprocess", "fkproc", "proc"}
FEW = 8
SKIP = {"__pycache__", "many.py", "loop_gate.py"}


def _names(node):
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


def _small(it):
    return isinstance(it, (ast.Tuple, ast.List, ast.Set)) and len(it.elts) <= FEW


def _starts(node, mods, froms):
    f = node.func
    if isinstance(f, ast.Name):                                  # from subprocess import run [as r]
        return froms.get(f.id, ("", ""))[1] in STARTS and froms[f.id][0] in MODULES
    return isinstance(f, ast.Attribute) and f.attr in STARTS and isinstance(f.value, ast.Name) \
        and (f.value.id in MODULES or f.value.id in mods)    # import subprocess as sp


def scan_source(text):
    """-> [(function, line)] of every start of a program per item of a loop."""
    from .no_console import import_aliases
    tree = ast.parse(text)
    mods, froms = import_aliases(tree, MODULES)
    found = []

    def body(nodes, names, where):
        """names: the loop variables in force and what was made from them."""
        for node in nodes:
            visit(node, names, where)

    def visit(node, names, where):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            name = f"{where}.{node.name}" if where else node.name
            return body(ast.iter_child_nodes(node), set(), name)          # its body runs when it is called
        if isinstance(node, (ast.For, ast.AsyncFor)):
            visit(node.iter, names, where)
            inner = names if _small(node.iter) else names | _names(node.target)
            body(node.body, set(inner), where)
            return body(node.orelse, names, where)
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            inner = set(names)
            for g in node.generators:
                visit(g.iter, inner, where)
                if not _small(g.iter):
                    inner |= _names(g.target)
                body(g.ifs, inner, where)
            return body((node.key, node.value) if isinstance(node, ast.DictComp) else (node.elt,), inner, where)
        if isinstance(node, ast.Assign) and names & _names(node.value):
            visit(node.value, names, where)
            for t in node.targets:
                names |= _names(t)
            return None
        if isinstance(node, ast.Call) and _starts(node, mods, froms) and node.args and names & _names(node.args[0]):
            found.append((where or "<module>", node.lineno))
        return body(ast.iter_child_nodes(node), names, where)

    visit(tree, set(), "")
    return found


def scan_tree(root=ROOT, only=None):
    """-> {"path::function": [lines]}. only: the repository paths to read (the files a push changed); None reads
    every file. A finding belongs to one file, so the files a change did not touch say what they said in CI."""
    root, out = Path(root), {}
    if only is None:
        files = sorted((root / "fieldkit").rglob("*.py"))
    else:
        files = [root / r for r in sorted(only) if r.startswith("fieldkit/") and r.endswith(".py") and (root / r).is_file()]
    for p in files:
        if SKIP & set(p.parts):
            continue
        for fn, line in scan_source(p.read_text(encoding="utf-8-sig")):
            out.setdefault(f"{p.relative_to(root).as_posix()}::{fn}", []).append(line)
    return out


def check(found, allow, only=None):
    """-> problems as text. An allowance needs a reason; one that nothing needs any more is a problem too (with `only`,
    judged for the files that were read: a file that was not read still needs its allowance)."""
    bad = [f"{k} (line {', '.join(map(str, v))}) starts a program for each item of a loop: use fieldkit.many.run(calls), "
           "or give the program all the items in one call" for k, v in found.items() if k not in allow]
    bad += [f"loop_allow.yaml: {k} has no reason" for k, why in allow.items() if len(str(why or "").split()) < 4]
    return bad + [f"loop_allow.yaml: {k} is not needed any more, remove it" for k in allow
                  if k not in found and (only is None or k.split("::")[0] in only)]


#: a change to one of these judges every file again: the gate's own program and its allowances
WHOLE = ("fieldkit/loop_allow.yaml", "fieldkit/loop_gate.py")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    only = None
    if len(argv) == 2 and argv[0] == "--changed":        # the push gate: read the files this push changed
        from .method.shippreflight import read_changed
        only = read_changed(argv[1], WHOLE)
    bad = check(scan_tree(only=only), load_yaml(ALLOW.read_text(encoding="utf-8")) or {}, only)
    print("\n".join(bad) or "loop gate: no new loop starts a program per item"
          + ("" if only is None else f" (the {len(only)} changed file(s) only)"))
    return 3 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
