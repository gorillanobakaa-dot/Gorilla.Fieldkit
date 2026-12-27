"""One check over every place that can raise a Windows administrator prompt (G19.202).

`fieldkit/method/admin_prompts.yaml` lists the files; a new file with a ShellExecute runas call or a RunAs verb, or a listed
file that lost it, is a finding. Run: python -m fieldkit.method.adminprompts
"""
import ast
import re
import sys
from pathlib import Path

from fieldkit.core.settings import load_yaml

DOORS = re.compile(r"may_ask_admin|shell_runas")
PATTERN = re.compile(r"""["']runas["']|-Verb\s+RunAs|\belevated_wrapper\(""")


def found(root):
    """Package files (as forward-slash paths) that hold an administrator-prompt call."""
    base = Path(root)
    hits = set()
    for p in sorted((base / "fieldkit").rglob("*.py")):
        try:
            if PATTERN.search(p.read_text(encoding="utf-8", errors="replace")):
                hits.add(p.relative_to(base).as_posix())
        except OSError:
            continue
    return hits


def _text(root, name):
    try:
        return (Path(root) / name).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _functions(tree):
    """[(first line, last line, name, calls the door)] for every function of the file."""
    out = []
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            door = any(isinstance(c, ast.Call) and DOORS.search(ast.unparse(c.func)) for c in ast.walk(n))
            out.append((n.lineno, n.end_lineno, n.name, door))
    return out


def _prompt_lines(text):
    return [i for i, line in enumerate(text.splitlines(), 1) if PATTERN.search(line) and not line.lstrip().startswith(("def ", "#"))]


def _bare_functions(text, skip):
    """Functions that hold a prompt call and never reach the door, unless named in `text_functions` (only text)."""
    try:
        funcs = _functions(ast.parse(text))
    except SyntaxError:
        return []
    bare = set()
    for i in _prompt_lines(text):
        around = [f for f in funcs if f[0] <= i <= f[1]]
        if around and not any(f[3] or f[2] in skip for f in around):
            bare.add(min(around, key=lambda f: f[1] - f[0])[2])
    return sorted(bare)


def _one_door(f, row, text):
    """The findings of one listed file."""
    door = str(row.get("door", "none"))
    if door == "none":
        return ["%s can raise an administrator prompt and has no door: call may_ask_admin() first, or say door: text if it only holds text" % f]
    if door == "text" or text is None:
        return []
    if not DOORS.search(text):
        return ["%s lists door %r but the file never calls may_ask_admin" % (f, door)]
    return ["%s: function %s starts an administrator prompt and never calls may_ask_admin (or list it under text_functions)" % (f, n)
            for n in _bare_functions(text, set(row.get("text_functions") or ()))]


def _door_lines(root, places):
    """What is wrong with the doors the list names: none, a claimed door never called, or a function with a prompt and no door."""
    out = []
    for f, row in sorted(places.items()):
        out += _one_door(f, row or {}, _text(root, f))
    return out


def gate(root="."):
    """None when the list and the code agree, else the finding."""
    table = Path(root) / "fieldkit" / "method" / "admin_prompts.yaml"
    try:
        places = (load_yaml(table.read_text(encoding="utf-8")) or {}).get("places") or {}
    except OSError:
        return "fieldkit/method/admin_prompts.yaml cannot be read: the list of admin-prompt places is missing"
    hits = found(root)
    lines = ["%s can raise an administrator prompt and is not in fieldkit/method/admin_prompts.yaml" % f for f in sorted(hits - set(places))]
    lines += ["%s is listed in admin_prompts.yaml but has no administrator-prompt call: remove the line" % f for f in sorted(set(places) - hits)]
    lines += _door_lines(root, places)
    if lines:
        lines.append("fix: put the file behind a person-at-a-terminal door (fieldkit.core.adminask.may_ask_admin), then list it with its door")
    return "\n".join(lines) or None


if __name__ == "__main__":
    out = gate(sys.argv[1] if len(sys.argv) > 1 else ".")
    print(out or "ok: every administrator-prompt place is listed")
    sys.exit(3 if out else 0)
