"""Compare the functions of a file before and after an edit: SAME, MOVED, CHANGED (with the changed parts), LOST, ADDED.

A pure move or rename shows no changed part; a split that rewrote working code shows constants, calls, attributes,
operators or statements that differ. Row G19.204: a proven tool is edited only where a fault or a need touches it."""
import ast
import collections
import json
from fieldkit import proc
import sys


def _functions(src):
    """{qualname: node} for every def, nested ones too."""
    out = {}

    def walk(node, prefix):
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                q = prefix + ch.name
                if not isinstance(ch, ast.ClassDef):
                    out[q] = ch
                walk(ch, q + ".")
            else:
                walk(ch, prefix)
    walk(ast.parse(src), "")
    return out


def _parts(fn):
    """The working parts of a function as a counter: constants, attributes, calls, operators, statements."""
    c = collections.Counter()
    for n in ast.walk(fn):
        if n is fn:
            continue
        if isinstance(n, ast.Constant):
            c["const " + repr(n.value)] += 1
        elif isinstance(n, ast.Attribute):
            c["attr " + n.attr] += 1
        elif isinstance(n, ast.Call):
            c["call " + ast.unparse(n.func)] += 1
        elif isinstance(n, (ast.operator, ast.cmpop, ast.boolop, ast.unaryop)):
            c["op " + type(n).__name__] += 1
        elif isinstance(n, ast.stmt):
            c["stmt " + type(n).__name__] += 1
    return c


def _body_key(fn):
    """The function without its name and positions: equal keys mean the same code."""
    clone = type(fn)(name="_", args=fn.args, body=fn.body, decorator_list=fn.decorator_list,
                     returns=fn.returns, type_comment=None, **({"type_params": []} if hasattr(fn, "type_params") else {}))
    return ast.dump(clone, include_attributes=False)


def _changed(b, a):
    """SAME or CHANGED rows for the names both sides hold."""
    rows = []
    for n in b:
        if n not in a:
            continue
        if _body_key(b[n]) == _body_key(a[n]):
            rows.append({"name": n, "verdict": "SAME"})
            continue
        pb, pa = _parts(b[n]), _parts(a[n])
        parts = sorted([f"-{k} x{v}" for k, v in (pb - pa).items()] + [f"+{k} x{v}" for k, v in (pa - pb).items()])
        rows.append({"name": n, "verdict": "CHANGED", "parts": parts})
    return rows


def _moved(b, added, lost):
    """MOVED or LOST rows for names only the before side holds; matched names leave `added`."""
    rows = []
    for n in lost:
        key = _body_key(b[n])
        hit = next((m for m, f in added.items() if _body_key(f) == key), None)
        added.pop(hit, None)
        rows.append({"name": n, "verdict": "MOVED", "to": hit} if hit else {"name": n, "verdict": "LOST"})
    return rows


def compare(before, after):
    """Rows {name, verdict, parts?, to?}: verdict is SAME, MOVED, CHANGED, LOST or ADDED."""
    b, a = _functions(before), _functions(after)
    added = {n: a[n] for n in a if n not in b}
    rows = _changed(b, a) + _moved(b, added, [n for n in b if n not in a])
    return rows + [{"name": n, "verdict": "ADDED"} for n in added]


def _read(spec):
    """A file path, or REF:PATH read from git."""
    if ":" in spec and not spec[1:3] in (":\\", ":/"):
        ref, path = spec.split(":", 1)
        r = proc.run(["git", "show", f"{ref}:{path}"], capture_output=True, text=True, encoding="utf-8")
        if r.returncode:
            raise RuntimeError(f"git show {ref}:{path} failed: {r.stderr.strip()}")
        return r.stdout
    with open(spec, encoding="utf-8") as f:
        return f.read()


def _show(rows):
    shown = [r for r in rows if r["verdict"] != "SAME"]
    for r in shown:
        print(f"{r['verdict']:8} {r['name']}" + (f" -> {r['to']}" if "to" in r else ""))
        for p in r.get("parts", []):
            print(f"           {p}")
    print(f"{len(rows) - len(shown)} same, {len(shown)} not")


def main(argv=None, prog="fieldkit funcs"):
    args = list(sys.argv[1:] if argv is None else argv)
    if "-h" in args or "--help" in args:
        print("fieldkit funcs BEFORE AFTER [--json]: SAME, MOVED (same body, new place or name), CHANGED (with the parts), "
              "LOST, ADDED.\nBEFORE and AFTER: a file, or REF:PATH from git. Exit 0 nothing changed or lost, 3 CHANGED or "
              "LOST (or NOT CHECKED), 2 wrong arguments.")
        return 0
    as_json = "--json" in args
    args = [x for x in args if x != "--json"]
    if len(args) != 2:
        print("usage: fieldkit funcs BEFORE AFTER [--json]   (a file, or REF:PATH from git)\n"
              "NEXT: fieldkit funcs origin/main:fieldkit/aiclean/text.py fieldkit/aiclean/text.py")
        return 2
    try:
        rows = compare(_read(args[0]), _read(args[1]))
    except (RuntimeError, OSError, SyntaxError) as e:
        print(f"NOT CHECKED: {e}")
        return 3
    print(json.dumps(rows)) if as_json else _show(rows)
    return 3 if any(r["verdict"] in ("CHANGED", "LOST") for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
