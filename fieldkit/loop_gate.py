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

import yaml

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


def _starts(node):
    f = node.func
    return isinstance(f, ast.Attribute) and f.attr in STARTS and isinstance(f.value, ast.Name) and f.value.id in MODULES


def scan_source(text):
    """-> [(function, line)] of every start of a program per item of a loop."""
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
        if isinstance(node, ast.Call) and _starts(node) and node.args and names & _names(node.args[0]):
            found.append((where or "<module>", node.lineno))
        return body(ast.iter_child_nodes(node), names, where)

    visit(ast.parse(text), set(), "")
    return found


def scan_tree(root=ROOT):
    """-> {"path::function": [lines]}"""
    out = {}
    for p in sorted((Path(root) / "fieldkit").rglob("*.py")):
        if SKIP & set(p.parts):
            continue
        for fn, line in scan_source(p.read_text(encoding="utf-8-sig")):
            out.setdefault(f"{p.relative_to(root).as_posix()}::{fn}", []).append(line)
    return out


def check(found, allow):
    """-> problems as text. An allowance needs a reason; one that nothing needs any more is a problem too."""
    bad = [f"{k} (line {', '.join(map(str, v))}) starts a program for each item of a loop: use fieldkit.many.run(calls), "
           "or give the program all the items in one call" for k, v in found.items() if k not in allow]
    bad += [f"loop_allow.yaml: {k} has no reason" for k, why in allow.items() if len(str(why or "").split()) < 4]
    return bad + [f"loop_allow.yaml: {k} is not needed any more, remove it" for k in allow if k not in found]


def main():
    bad = check(scan_tree(), yaml.safe_load(ALLOW.read_text(encoding="utf-8")) or {})
    print("\n".join(bad) or "loop gate: no new loop starts a program per item")
    return 3 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
