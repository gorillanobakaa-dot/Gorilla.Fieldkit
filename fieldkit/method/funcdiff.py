"""Compare a tool (a file or a whole folder) before and after an edit, function by function: SAME, MOVED, CHANGED (with
the changed parts), LOST, ADDED.

A pure move or rename shows no changed part; a split that rewrote working code shows constants, names, calls, attributes,
operators or statements that differ. The code outside functions is one more entry per file, `<module>`. A file that
cannot be read is NOT CHECKED by name, never "nothing changed". Row G19.204: a proven tool is edited only where a fault
or a need touches it."""
import ast
import collections
import json
from pathlib import Path
import os
import sys
import warnings

from fieldkit import proc

MODULE = "<module>"
DEFS = (ast.FunctionDef, ast.AsyncFunctionDef)
UNREADABLE = (OSError, SyntaxError, ValueError, RecursionError)      # ValueError: UnicodeDecodeError, a null byte
Entry = collections.namedtuple("Entry", "file name node key")


def _functions(tree):
    """[(qualname, node)] for every def, nested ones too; a name defined twice is there twice."""
    out = []

    def walk(node, prefix):
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, (*DEFS, ast.ClassDef)):
                q = prefix + ch.name
                if not isinstance(ch, ast.ClassDef):
                    out.append((q, ch))
                walk(ch, q + ".")
            else:
                walk(ch, prefix)
    walk(tree, "")
    return out


def _outside(node):
    """The code outside functions, cut in place: a def directly in the module or a class goes; one inside an `if`, `try`
    or other block leaves its name, because the block it stands in decides whether it exists."""
    if isinstance(node, DEFS):
        return ast.Expr(ast.Name("def " + node.name, ast.Load()))
    direct = isinstance(node, (ast.Module, ast.ClassDef))
    for field in ("body", "orelse", "finalbody", "handlers", "cases"):
        block = getattr(node, field, None)
        if isinstance(block, list):
            setattr(node, field, [_outside(s) for s in block if not (direct and isinstance(s, DEFS))])
    return node


def _part(n):
    """The name of one working part, or None for a node that only holds others."""
    if isinstance(n, ast.Constant):
        return "const " + repr(n.value)
    if isinstance(n, ast.Attribute):
        return "attr " + n.attr
    if isinstance(n, ast.Call):
        return "call " + ast.unparse(n.func)
    if isinstance(n, ast.Name):
        return "name " + n.id
    if isinstance(n, (ast.arg, ast.keyword)):
        return f"{type(n).__name__} {n.arg}"
    if isinstance(n, ast.alias):
        return "import " + ast.unparse(n)
    if isinstance(n, (ast.operator, ast.cmpop, ast.boolop, ast.unaryop)):
        return "op " + type(n).__name__
    return "stmt " + type(n).__name__ if isinstance(n, ast.stmt) else None


def _parts(node):
    """The working parts of a function (or of the code outside functions) as a counter."""
    c = collections.Counter(_part(n) for n in ast.walk(node) if n is not node)
    del c[None]
    return c


def _body_key(node):
    """The code without its own name and positions: equal keys mean the same code."""
    if isinstance(node, DEFS):
        node = type(node)(**{**dict(ast.iter_fields(node)), "name": "_"})
    return ast.dump(node, include_attributes=False)


def _parse(src):
    if isinstance(src, Exception):
        raise src
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")              # an old escape in the compared file is not this command's news
        return ast.parse(src)


def _entries(files):
    """({(file, name): [Entry]}, {file: why it could not be read})."""
    out, bad = {}, {}
    for file, src in files.items():
        try:
            tree = _parse(src)
            found = _functions(tree) + [(MODULE, _outside(tree))]
            keyed = [(name, node, _body_key(node)) for name, node in found]
        except UNREADABLE as e:
            bad[file] = f"{type(e).__name__}: {e}"
            continue
        for name, node, key in keyed:
            same_name = out.setdefault((file, name), [])
            shown = f"{name}#{len(same_name) + 1}" if same_name else name
            same_name.append(Entry(file, shown, node, key))
    return out, bad


def _row(e, verdict, **more):
    return {"file": e.file, "name": e.name, "verdict": verdict, **more}


def _changed_parts(b, a):
    """What differs, never empty: with equal counters, the first line that differs."""
    pb, pa = _parts(b.node), _parts(a.node)
    parts = sorted([f"-{k} x{v}" for k, v in (pb - pa).items()] + [f"+{k} x{v}" for k, v in (pa - pb).items()])
    if parts:
        return parts
    lines = zip(ast.unparse(b.node).splitlines(), ast.unparse(a.node).splitlines())
    was, now = next(((x.strip(), y.strip()) for x, y in lines if x != y), ("?", "?"))
    return [f"same parts, different order or form: before `{was}`, after `{now}`"]


def _pair(before, after):
    """(rows, before left, after left) for one name in one file: identical bodies first, then the rest in order."""
    left, same, rest = list(after), [], []
    for b in before:
        a = next((x for x in left if x.key == b.key), None)
        if a:
            left.remove(a)
            same.append((b, a))
        else:
            rest.append(b)
    places = [after.index(a) for _, a in same]
    if places == sorted(places):
        rows = [_row(b, "SAME") for b, _ in same]
    else:
        rows = [_row(b, "CHANGED", parts=["same code, the definitions of this name stand in another order"]) for b, _ in same]
    n = min(len(rest), len(left))
    rows += [_row(b, "CHANGED", parts=_changed_parts(b, a)) for b, a in zip(rest, left)]
    return rows, rest[n:], left[n:]


def _moved(lost, added):
    """MOVED, LOST and ADDED rows for what no name paired; the same name in another file is taken first."""
    by_key = collections.defaultdict(list)
    for a in added:
        by_key[a.key].append(a)
    rows, taken = [], set()
    for b in lost:
        hits = by_key[b.key]
        if hits:
            a = next((x for x in hits if x.name == b.name), hits[0])
            hits.remove(a)
            taken.add((a.file, a.name))
            rows.append(_row(b, "MOVED", to=f"{a.file}:{a.name}"))
        else:
            rows.append(_row(b, "LOST"))
    return rows + [_row(a, "ADDED") for a in added if (a.file, a.name) not in taken]


def _worth_a_row(entries):
    """A file with nothing outside its functions has no module code to lose or add."""
    return [e for e in entries if not (isinstance(e.node, ast.Module) and not e.node.body)]


def compare(before, after):
    """Rows {file, name, verdict, parts?, to?, why?} for two {file: source}. A file unreadable on one side is left out on
    both and gets its own NOT CHECKED row: its functions are not called LOST."""
    b, bad_b = _entries(before)
    a, bad_a = _entries(after)
    bad = {**bad_b, **bad_a}
    rows, lost, added = [], [], []
    for key in dict.fromkeys([*b, *a]):
        if key[0] in bad:
            continue
        paired, left_b, left_a = _pair(b.get(key, []), a.get(key, []))
        rows += paired
        lost += left_b
        added += left_a
    rows += _moved(_worth_a_row(lost), _worth_a_row(added))
    return rows + [{"file": f, "name": "", "verdict": "NOT CHECKED", "why": why} for f, why in sorted(bad.items())]


def _git(*args, data=None):
    r = proc.run(["git", *args], input=data, capture_output=True)
    if r.returncode:
        raise RuntimeError(f"git {args[0]} failed: {r.stderr.decode('utf-8', 'replace').strip()}")
    return r.stdout


def _objects(names):
    """[(sha, type, content)] of git objects, all read by one `git cat-file --batch`."""
    out, i, found = _git("cat-file", "--batch", data="".join(n + "\n" for n in names).encode("utf-8")), 0, []
    for name in names:
        end = out.index(b"\n", i)
        head = out[i:end].decode("utf-8", "replace").split(" ")
        if len(head) != 3 or not head[2].isdigit():
            raise RuntimeError(f"git has no {name}")
        start, size = end + 1, int(head[2])
        found.append((head[0], head[1], out[start:start + size]))
        i = start + size + 1
    return found


def _from_git(spec):
    """({file: bytes}, is it one file) for REF:PATH."""
    sha, kind, content = _objects([spec.rstrip("/")])[0]
    if kind == "blob":
        return {os.path.basename(spec.split(":", 1)[1]): content}, True
    shas = {}
    for line in _git("ls-tree", "-r", "-z", "--full-tree", sha).split(b"\0"):
        meta, _, path = line.partition(b"\t")
        if path.endswith(b".py"):
            shas[path.decode("utf-8", "surrogateescape")] = meta.split()[2].decode()
    return dict(zip(shas, (o[2] for o in _objects(list(shas.values()))))), False


def _bytes(path):
    with open(path, "rb") as f:
        return f.read()


def _refuse(error):
    raise error


def _from_disk(spec):
    """({file: bytes, or the error that stopped the read}, is it one file) for a path."""
    if not os.path.isdir(spec):
        return {os.path.basename(spec): _bytes(spec)}, True
    files = {}
    for folder, inner, names in os.walk(spec, onerror=_refuse):
        inner[:] = sorted(d for d in inner if d not in (".git", "__pycache__"))
        for name in sorted(n for n in names if n.endswith(".py")):
            path = os.path.join(folder, name)
            try:
                content = _bytes(path)
            except OSError as e:
                content = e
            files[os.path.relpath(path, spec).replace(os.sep, "/")] = content
    return files, False


def _read(spec):
    in_git = ":" in spec and spec[1:3] not in (":\\", ":/")
    files, one = _from_git(spec) if in_git else _from_disk(spec)
    if not files:
        raise RuntimeError(f"no .py file in {spec}")
    return files, one


def _compare_specs(before, after):
    (b, one_b), (a, one_a) = _read(before), _read(after)
    if one_b and one_a:                               # two files are one pair, whatever each is called
        a = dict(zip(b, a.values()))
    return compare(b, a)


def _show(rows):
    count = collections.Counter(r["verdict"] for r in rows)
    for r in rows:
        if r["verdict"] == "SAME":
            continue
        where = f"{r['file']}:{r['name']}" if r["name"] else f"{r['file']}: {r['why']}"
        print(f"{r['verdict']:8} {where}" + (f" -> {r['to']}" if "to" in r else ""))
        for p in r.get("parts", []):
            print(f"           {p}")
    print(f"{count['SAME']} same, {len(rows) - count['SAME']} not")


def _no(state, why, as_json, code):
    """A refusal: JSON when JSON was asked for."""
    print(json.dumps({"state": state, "why": why}) if as_json else why if state == "usage" else f"NOT CHECKED: {why}")
    return code


def _answer(rows, as_json):
    """Print the comparison; -> the exit code."""
    unread = [r["file"] for r in rows if r["verdict"] == "NOT CHECKED"]
    if as_json:
        state = {"state": "not-checked", "why": "could not read " + ", ".join(unread)} if unread else {"state": "checked"}
        print(json.dumps({**state, "rows": rows}))
    else:
        _show(rows)
    return 3 if any(r["verdict"] in ("CHANGED", "LOST", "NOT CHECKED") for r in rows) else 0


def _gate_names(git, folders, base):
    """The changed .py files of the proven folders, or a NOT CHECKED line."""
    out = git("diff", "--name-only", "--diff-filter=AM", f"origin/{base}...HEAD")
    if out.returncode:
        return f"NOT CHECKED: git diff said {(out.stderr or '').strip()[:200]}"
    return [n for n in out.stdout.split() if n.endswith(".py") and n.startswith(folders)]


def gate(root, base="main"):
    """Preflight gate: None, or the finding. A change to a file of a proven tool (codegate_proven.yaml) may only change
    what it means to: a function CHANGED or LOST there needs a commit line `Funcs-changed: WHY`."""
    from . import codegate

    def git(*a):
        return proc.run(["git", "-C", str(root), *a], capture_output=True, text=True, encoding="utf-8", errors="replace")

    folders = codegate.proven_folders(Path(root) / "fieldkit" / "method" / codegate.PROVEN.name)
    names = _gate_names(git, folders, base) if folders else []
    if isinstance(names, str):
        return names
    if not names or "Funcs-changed:" in git("log", f"origin/{base}..HEAD", "--format=%B").stdout:
        return None
    return _gate_finding(root, git, names, base)


def _gate_finding(root, git, names, base):
    """The finding for the changed files of proven folders: CHANGED or LOST functions, merge base against HEAD."""
    from ..roadmap.core import _git_blobs as texts
    mb = git("merge-base", f"origin/{base}", "HEAD").stdout.strip() or f"origin/{base}"
    after, before = texts(root, "HEAD", names), texts(root, mb, names)
    rows = compare({n: before[n] for n in names if before.get(n)}, {n: after[n] for n in names if after.get(n)})
    bad = [f"{r['verdict']} {r['file']}:{r['name']}" for r in rows if r["verdict"] in ("CHANGED", "LOST")]
    more = f" (+{len(bad) - 5} more)" if len(bad) > 5 else ""
    return "a proven tool's functions changed: " + "; ".join(bad[:5]) + more if bad else None


HELP = """fieldkit funcs BEFORE AFTER [--json]: SAME, MOVED (same body, new file or name), CHANGED (with the parts), LOST, ADDED.
BEFORE and AFTER: a file, a folder (every .py file in it), or REF:PATH from git, file or folder.
<module> is the code of a file outside its functions: constants, tables, imports, class lines.
--json: {"state": "checked", "rows": [...]}; state is "not-checked", with "why", when something could not be read.
Exit 0 nothing changed or lost, 3 CHANGED or LOST (or NOT CHECKED), 2 wrong arguments."""
USAGE = """usage: fieldkit funcs BEFORE AFTER [--json]   (a file or a folder, or REF:PATH from git)
NEXT: fieldkit funcs origin/main:fieldkit/aiclean fieldkit/aiclean"""


def main(argv=None, prog="fieldkit funcs"):
    args = list(sys.argv[1:] if argv is None else argv)
    if "-h" in args or "--help" in args:
        print(HELP)
        raise SystemExit(0)
    as_json = "--json" in args
    args = [x for x in args if x != "--json"]
    if len(args) != 2:
        return _no("usage", USAGE, as_json, 2)
    try:
        rows = _compare_specs(*args)
    except (RuntimeError, *UNREADABLE) as e:
        return _no("not-checked", str(e), as_json, 3)
    return _answer(rows, as_json)


if __name__ == "__main__":
    sys.exit(main())
