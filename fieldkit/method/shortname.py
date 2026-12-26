"""A new fk short name is run through the message rules in the push, not first on main (G19.173).

    fieldkit ship preflight        gate `new-short-name` calls gate(root)

Pull request 3362 added `fk plan-close`; its output lists plan rows, the message check reads a row number as an internal
code, and main went red for 25 minutes. The cause: tests/testmap.yaml sent the sweep (tests/test_command_sweep_*.py) only
for fieldkit/aliases.py, never for fieldkit/desk/aliases.yaml where the names live, so CI skipped it on that change.
Here each name the branch adds to aliases.yaml runs once, from an empty home in a clone, and its output is judged by
the same rules as the sweep (tester_path.judge). A name listed in tester_skip.yaml is not run; every other
added name is, however many there are.

A change to the code behind a name asks the same question. names_by_file() reads which files each short name runs, from
the alias files and the code that hands a command on. That takes half a minute, so no commit and no push asks it: the
`fieldkit/*.py` row of tests/testmap.yaml sends tests/test_changed_command_sweep.py, which asks it in CI and runs those
names only.
"""
import ast
import functools
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import proc as fkproc
from ..core.settings import load_yaml

ALIASES = "fieldkit/desk/aliases.yaml"


def _names(text):
    data = load_yaml(text) or {}
    return set(data.get("aliases") or data) if isinstance(data, dict) else set()


def added(old, new):
    """-> the short names in NEW and not in OLD (both the text of aliases.yaml), sorted."""
    return sorted(_names(new) - _names(old))


def _git(root, *args, run=fkproc.run):
    r = run(["git", "-C", str(root), *args], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"git {args[0]} gave no answer: {(r.stderr or '').strip()[:200]}")
    return r.stdout or ""


def offenders(root, names, judge=None):
    """Run each name once, from an empty home in a clone of ROOT -> the results that break a message rule."""
    from . import tester_path
    if not names:
        return []
    judge = judge or tester_path.judge
    with tester_path.own_copy(root) as copy, ThreadPoolExecutor(max_workers=3) as ex:       # 3 at once, as the sweep
        return [r for r in ex.map(lambda n: judge("fk " + n, tester_path.idle_of(n), copy), names) if r["problems"]]


def gate(root, base="main", run=fkproc.run, judge=None):
    """Preflight gate: module:function(root) -> None (pass) or the finding."""
    from . import tester_path
    root = Path(root)
    ref = f"origin/{base}"
    try:
        if ALIASES not in _git(root, "diff", "--name-only", f"{ref}...HEAD", run=run).split():
            return None
        old = _git(root, "show", f"{ref}:{ALIASES}", run=run)
    except RuntimeError as e:
        return f"NOT CHECKED: {e}"
    new = (root / ALIASES).read_text(encoding="utf-8")
    skip = tester_path.skipped()
    bad = offenders(root, [n for n in added(old, new) if n not in skip], judge)
    if not bad:
        return None
    return ("a new short name leaves a message problem:\n" + tester_path.told(bad) +
            "\nA command whose own content is plan rows gets its line under content: in fieldkit/ui/message_rules.yaml; "
            "any other says the thing in plain words.")


CLI = "fieldkit.cli"
UNREAD = ""                                          # stands for the file of a command that could not be followed
KEPT = 24                                            # syntax trees in memory at once (475 modules are read)
CALLS = ("main", "cli")                              # `x.main(...)`, `x.shortcut_main(...)`: the rest of the command is there


@functools.lru_cache(maxsize=4096)
def _file(root, mod):
    p = Path(root).joinpath(*mod.split("."))
    return next((f for f in (p.with_suffix(".py"), p / "__init__.py") if f.is_file()), None)


class _Source:
    """One module, read once: its functions, its top-level imports, its tables, and what each verb's parser calls."""

    def __init__(self, root, mod):
        self.root, self.mod, f = root, mod, _file(root, mod)
        self.package = mod if f.name == "__init__.py" else mod.rpartition(".")[0]
        body = ast.parse(f.read_text(encoding="utf-8")).body
        self.functions = {n.name: n for n in body if isinstance(n, ast.FunctionDef)}
        self.tables = {t.id: n.value for n in body if isinstance(n, ast.Assign) and isinstance(n.value, ast.Dict)
                       for t in n.targets if isinstance(t, ast.Name)}
        self.imports = self.bound(body)
        self.ifs, self.keyed, self.calls, self.values = {}, {}, {}, {}   # the first three by the word that chooses them
        self.parsers = {}                            # variable -> the verb whose parser it holds at that line
        note = {ast.If: self.note_if, ast.Dict: self.note_dict, ast.Assign: self.note_assign, ast.Call: self.note_call}
        for top in body:
            for n in _in_order(top):
                if type(n) in note:
                    note[type(n)](n)

    def note_if(self, n):
        for w in _texts(n.test, self):
            self.ifs.setdefault(w, []).append(n)

    def note_dict(self, n):
        for k, v in zip(n.keys, n.values):
            if isinstance(v, (ast.Name, ast.Attribute, ast.Lambda)):
                self.keyed.setdefault(getattr(k, "value", None), []).append(v)

    def note_assign(self, n):
        if _verb(n.value):
            self.parsers.update({t.id: _verb(n.value) for t in n.targets if isinstance(t, ast.Name)})

    def note_call(self, n):
        attr = getattr(n.func, "attr", "")
        if attr == "register" and self.mod == CLI:   # `gdocs_cli.register(sub, common)`
            other = self.bound(ast.walk(self.functions["build_parser"])).get(getattr(n.func.value, "id", None))
            for verb in _Source(self.root, other).calls if other else ():
                self.calls.setdefault(verb, []).append(other)
        elif attr == "set_defaults":
            on = n.func.value
            verb = _verb(on) or self.parsers.get(getattr(on, "id", None))
            if verb:
                self.calls.setdefault(verb, []).extend(k.value for k in n.keywords if k.arg in ("fn", "func"))

    def bound(self, nodes):
        """{name: module} of the import statements in NODES (not inside a function of theirs)."""
        out = {}
        for n in nodes:
            if isinstance(n, ast.Import):
                out.update({a.asname: a.name for a in n.names if a.asname and a.name.startswith("fieldkit")})
            elif isinstance(n, ast.ImportFrom) and self.base(n).startswith("fieldkit"):
                base = self.base(n)
                out.update({a.asname or a.name: f"{base}.{a.name}" if _file(self.root, f"{base}.{a.name}") else base
                            for a in n.names})
        return out

    def base(self, n):
        """The module a `from X import ...` names, its dots resolved."""
        parts = self.package.split(".")
        up = parts[:len(parts) - n.level + 1] if n.level else []
        return ".".join([*up, *([n.module] if n.module else [])])


def _parts(node):
    """The child nodes, kept on the node: each command walks the same branches again."""
    if not hasattr(node, "parts"):
        node.parts = list(ast.iter_child_nodes(node))
    return node.parts


def _in_order(node):
    todo = [node]
    while todo:
        n = todo.pop()
        yield n
        todo += reversed(_parts(n))


def _asked(test, src):
    """`if _opens_a_tree(args)`: the test is what that one-line function returns."""
    fn = src.functions.get(getattr(test.func, "id", "")) if isinstance(test, ast.Call) else None
    body = fn.body if fn else ()
    return body[-1].value if body and len(body) <= 2 and isinstance(body[-1], ast.Return) and body[-1].value else test


def _texts(test, src):
    """The words a test names, a table's keys for the table's name."""
    out = set()
    for n in _in_order(_asked(test, src)):
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            out.add(n.value)
        elif isinstance(n, ast.Name) and n.id in src.tables:
            out |= _keys(src.tables[n.id])
    return out


def _verb(node):
    """`sub.add_parser("NAME", ...)` -> NAME."""
    if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "add_parser" and node.args:
        return getattr(node.args[0], "value", None)
    return None


def _says(test, words, src):
    """Does an `if` choose this command? True, False, or None when the test is about something else."""
    test = _asked(test, src)
    if isinstance(test, ast.BoolOp):
        got = [_says(v, words, src) for v in test.values]
        first = not isinstance(test.op, ast.And)     # `or`: one True decides; `and`: one False decides
        if first in got:
            return first
        # an `and` with a part this reader cannot judge is chosen on the part it can
        return None if first and None in got or not first and True not in got else not first
    return _compares(test, words, src) if isinstance(test, ast.Compare) and len(test.ops) == 1 else None


def _compares(test, words, src):
    """The same answer for one `==` or `in`."""
    right = test.comparators[0]
    if not isinstance(test.ops[0], (ast.Eq, ast.In)):
        return None
    if isinstance(right, ast.Name) and right.id in src.tables:
        return words[0] in _keys(src.tables[right.id])
    options = _options(test, src)
    if not options:
        return None
    if _matches(options, words, _place(test.left) if src.mod == CLI else None):  # there `args[1:2]` is the second word
        return True
    # `fk voice` alone runs a default action the parser knows and this reader does not: no branch is ruled out
    return None if len(words) == 1 and isinstance(test.left, ast.Attribute) else False


def _matches(options, words, at):
    """Do the words at place AT (None = at any place) say one of the options?"""
    return any(words[i:i + len(o)] == o for o in options for i in (range(len(words)) if at is None else [at]))


def _options(test, src):
    """The words a comparison allows, each as a list, [] when they are not written out as texts."""
    right = test.comparators[0]
    if id(right) not in src.values:
        try:
            src.values[id(right)] = ast.literal_eval(right)
        except ValueError:
            src.values[id(right)] = None
    value = src.values[id(right)]
    many = isinstance(test.ops[0], ast.In) and isinstance(value, (list, tuple, set, dict))
    out = [[v] if isinstance(v, str) else v for v in (value if many else [value])]
    return out if all(isinstance(v, list) for v in out) else []


def _place(left):
    """args[:2] -> 0, args[1:2] -> 1, args[0] -> 0, anything else -> None."""
    if not isinstance(left, ast.Subscript):
        return None
    where = left.slice.lower if isinstance(left.slice, ast.Slice) else left.slice
    at = 0 if where is None else getattr(where, "value", None)
    return at if isinstance(at, int) else None


def _keys(table):
    return {getattr(k, "value", None) for k in table.keys}


def _loads(node):
    return isinstance(node, ast.Call) and bool(node.args) and (
        getattr(node.func, "attr", "") == "import_module" or getattr(node.func, "id", "") == "__import__")


def _import_module(node, words, src):
    """The module of `import_module(...)` or `__import__(...)`: its name is a text, or built from the verb and a table."""
    if not _loads(node):
        return None
    inside = list(ast.walk(node.args[0]))
    text = "".join(t for t in (getattr(n, "value", None) for n in inside)
                   if isinstance(t, str) and t.startswith((".", "fieldkit.")))
    table = next((src.tables[n.id] for n in inside if isinstance(n, ast.Name) and n.id in src.tables), None)
    if table:                                        # METHODS[args[0]][0]
        text += _first_of_row(table, words[0])
    elif text.endswith("."):
        text += words[0].replace("-", "_")
    return src.package + text if text.startswith(".") else text


def _first_of_row(table, word):
    row = next((v for k, v in zip(table.keys, table.values) if k.value == word), None)
    return row.elts[0].value if isinstance(row, ast.Tuple) else ""


def _open_nodes(node, words, src):
    """Every node under NODE (one, or a list) but the branches of another command."""
    out, todo = [], [node] if isinstance(node, ast.AST) else list(node)
    while todo:
        n = todo.pop()
        if isinstance(n, ast.If) and _says(n.test, words, src) is False:
            todo += n.orelse
            continue
        out.append(n)
        todo += _parts(n)
    return out


def _names_in(nodes, words, src):
    """{name: module} as NODES see it: the module's imports, their own, and `x = import_module(...)`."""
    names = {**src.imports, **src.bound(nodes)}
    for n in nodes:
        if isinstance(n, ast.Assign) and (mod := _import_module(n.value, words, src)):
            names.update({t.id: mod for t in n.targets if isinstance(t, ast.Name)})
    return names


def _is_shown(n):
    """`return ...`, `print(...)`, `_emit(...)`: what is called inside makes the text a person reads."""
    return isinstance(n, ast.Return) or isinstance(n, ast.Call) and getattr(n.func, "id", "") in ("print", "_emit")


def _sent_line(n, words, src):
    """`main(["plan", "master", *rest])` in cli.py -> the command line it is sent to, or None."""
    if src.mod != CLI or getattr(n.func, "id", "") != "main" or not n.args or not isinstance(n.args[0], ast.List):
        return None
    head = [e.value for e in n.args[0].elts if isinstance(e, ast.Constant)]
    return head + words[1:] if head and head[0] != words[0] else None


def _called_module(n, names, words, src):
    """`planclose.main(...)`, `getattr(adopted, verb)(...)` -> the module the call goes to, or None."""
    called = n.func
    if isinstance(called, ast.Call) and getattr(called.func, "id", "") == "getattr":
        called = called.args[0]
    while isinstance(called, ast.Attribute):
        called = called.value
    return names.get(getattr(called, "id", None)) or _import_module(called, words, src)


def _hands_on(n, src):
    return src.mod == CLI or getattr(n.func, "attr", getattr(n.func, "id", "")).endswith(CALLS)


def _next(node, words, src, done):
    """-> (modules the command goes on in, other command lines it is sent to) from one chosen piece of code,
    or from a module's name."""
    if isinstance(node, str):
        return {node}, []
    nodes = _open_nodes(node, words, src)
    names = _names_in(nodes, words, src)
    shown = {id(c) for n in nodes if _is_shown(n) for c in ast.walk(n)}
    mods, lines = set(), []
    for n in nodes:
        if isinstance(n, ast.Name) and n.id in src.functions.keys() - done:
            done.add(n.id)
            m, l = _next(src.functions[n.id].body, words, src, done)
            mods |= m
            lines += l
        elif isinstance(n, ast.Call):
            lines += filter(None, [_sent_line(n, words, src)])
            if id(n) in shown or _hands_on(n, src):
                mods.add(_called_module(n, names, words, src))
    return mods - {None, ""}, lines


def _chosen(words, src):
    """The pieces of one module that a command runs: its `if` branches, its table entries, its parser's function."""
    asked = {id(n): n for w in words for n in src.ifs.get(w, [])}
    out = [n.body for n in asked.values() if _says(n.test, words, src)]
    if src.mod != CLI:
        out += [v for w in words for v in src.keyed.get(w, [])]
    return out + [c for w in (words[:1] if src.mod == CLI else words) for c in src.calls.get(w, [])]


def _card_file(word, src, cards):
    """The script of a card that is a command by itself (CARD_COMMANDS in cli.py), as a set of none or one."""
    if src.mod != CLI or "CARD_COMMANDS" not in src.tables or word not in _keys(src.tables["CARD_COMMANDS"]):
        return set()
    card = re.search(rf"^- id: {re.escape(word)}\n(?:  .*\n)*?  path: \$\{{FIELDKIT\}}/(\S+)", cards, re.M)
    return {card.group(1)} if card else set()


def _source(root, mod, sources):
    """The module from SOURCES, or read now; the last used stay, and cli.py; the commands come verb by verb."""
    src = sources[mod] = sources.pop(mod, None) or _Source(root, mod)
    while len(sources) > KEPT:
        sources.pop(next(m for m in sources if m != CLI))
    return src


def files_of(words, root, sources, cards=""):
    """-> the files that run one command: the branch of fieldkit/cli.py that takes it, the module it hands the command
    to, the module that one hands the sub-verb to, and so on (`plan master close`: plan, masterplan, planclose)."""
    out, files, todo, sent = set(), set(), [(CLI, list(words))], [list(words)]
    while todo:
        mod, words = todo.pop()
        if mod in out - {CLI} or not _file(root, mod):
            continue
        out.add(mod)
        src, done = _source(root, mod, sources), {"main"} if mod == CLI else set()      # main() of cli.py is every command
        files |= _card_file(words[0], src, cards)
        for piece in _chosen(words, src):
            mods, lines = _next(piece, words, src, done)
            todo += [(m, words) for m in mods]
            new = [line for line in lines if line not in sent]
            sent += new
            todo += [(CLI, line) for line in new]
    return files.union(_file(root, m).relative_to(root).as_posix() for m in out - {CLI})


def names_by_file(root):
    """{file: the short names whose command it runs}, read from the alias files and the code, never from a list by hand.
    A command this reader cannot follow is under UNREAD.
    A name of tester_skip.yaml is left out: the sweep does not run it either."""
    from .. import aliases
    root, sources, out = Path(root), {}, {}
    cards = (root / "fieldkit/desk/tools.yaml").read_text(encoding="utf-8")
    table = aliases.load_all(root / ALIASES, "/nonexistent", root / "fieldkit/desk/aliases_generated.yaml")[0]
    skip = load_yaml((root / "fieldkit/desk/tester_skip.yaml").read_text(encoding="utf-8")).get("verbs") or {}
    by_command = {}
    for name, row in sorted(table.items()):
        if name not in skip and aliases.key(row["run"]):
            by_command.setdefault(aliases.key(row["run"]), []).append(name)
    for words, names in sorted(by_command.items()):
        files = files_of(words, root, sources, cards)
        if not files and words[0] in table:          # `relapse cost`: the first word is a short name itself
            files = files_of([*aliases.key(table[words[0]]["run"]), *words[1:]], root, sources, cards)
        for f in files or [UNREAD]:
            out.setdefault(f, []).extend(names)
    return out


def affected(root, files):
    """-> the short names whose command runs one of FILES, and those nobody can say it of, sorted."""
    by_file = names_by_file(root)
    return sorted({n for f in [*files, UNREAD] for n in by_file.get(f, [])})


def main(argv=None):
    f = gate(Path(argv[0]) if argv else Path("."))
    print(f"FAIL: {f}\nNEXT: fix the message, commit, push" if f else
          "PASS: each new short name was run and leaves no problem (one that fieldkit/desk/tester_skip.yaml names is not "
          "run)\nNEXT: none")
    return 3 if f else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
