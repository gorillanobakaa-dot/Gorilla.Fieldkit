"""Who still needs each old Python session reader (G17.29): one line per `rust` row of parity.yaml.

    python rust/gorilla-audit/parity_callers.py          # writes OLD-READERS.md beside this file
    python rust/gorilla-audit/parity_callers.py --json   # the same rows as JSON, nothing written

It reads the code (ast), never runs it. A method or an inner function counts as its class or outer function. A reader stays when
  1. a `keep-python` row of its command reaches it (directly, or through other functions of the command's files), or
  2. a file outside the command's own files uses it (or uses something that needs it).
The command's door (fieldkit/cli.py, fieldkit/session/) is not such a file: it is where the old name calls the Rust verb.
Limits: a call made from a name put together at run time is not seen; `x.name` counts only when x is an imported module."""
import ast
import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUT = HERE / "OLD-READERS.md"
DOORS = ("fieldkit/cli.py", "fieldkit/session/")
DEFS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
VERDICTS = ("stays", "candidate", "no code")


def dotted(path):
    name = path[:-3].replace("/", ".")
    return name[:-9] if name.endswith(".__init__") else name


def bindings(tree, path):
    """local name -> the full dotted thing it stands for, from every import of the file (inner ones too)."""
    package = dotted(path) if path.endswith("__init__.py") else dotted(path).rpartition(".")[0]
    out = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                out[a.asname or a.name.split(".")[0]] = a.name if a.asname else a.name.split(".")[0]
        elif isinstance(n, ast.ImportFrom):
            base = package.split(".")[:len(package.split(".")) - n.level + 1] if n.level else []
            full = ".".join([*base, *([n.module] if n.module else [])])
            for a in n.names:
                out[a.asname or a.name] = f"{full}.{a.name}"
    return out


def uses(node, names):
    """Every dotted thing NODE names: `sc.resolve` -> fieldkit.tokens.session_cost.resolve."""
    out = set()
    for n in ast.walk(node):
        parts, x = [], n
        while isinstance(x, ast.Attribute):
            parts.append(x.attr)
            x = x.value
        if isinstance(x, ast.Name) and x.id in names:
            out.add(".".join([names[x.id], *reversed(parts)]))
        elif isinstance(n, ast.ImportFrom):
            out |= {names[a.asname or a.name] for a in n.names if (a.asname or a.name) in names}
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and re.fullmatch(r"fieldkit[\w.]*(:\w+)?", n.value):
            out.add(n.value.replace(":", "."))
    return out


class Module:
    """The top-level names of one old reader, and the code behind each."""

    def __init__(self, path, text):
        self.path, self.name, self.tree = path, dotted(path), ast.parse(text)
        self.nodes, self.owner = {}, {}
        for n in self.tree.body:
            if isinstance(n, DEFS):
                names = [n.name]
                for inner in ast.walk(n):
                    if isinstance(inner, DEFS):
                        self.owner.setdefault(inner.name, set()).add(n.name)
            elif isinstance(n, (ast.Assign, ast.AnnAssign)):
                targets = n.targets if isinstance(n, ast.Assign) else [n.target]
                names = [x.id for t in targets for x in ast.walk(t) if isinstance(x, ast.Name)]
            else:
                continue
            for name in names:
                self.nodes.setdefault(name, []).append(n)
        self.names = {**{n: f"{self.name}.{n}" for n in self.nodes}, **bindings(self.tree, path)}

    def holders(self, word):
        """The top-level names whose code has the text WORD (an option or a state path)."""
        return {name for name, nodes in self.nodes.items() for node in nodes for n in ast.walk(node)
                if isinstance(n, ast.Constant) and isinstance(n.value, str)
                and (word + "=" in n.value or word in n.value.split() or (word.startswith("state/") and word in n.value))}


def reach(start, edges):
    """Everything START needs -> {name: the start it was reached from}."""
    seen = {s: s for s in sorted(start)}
    todo = list(seen)
    while todo:
        at = todo.pop()
        for to in sorted(edges.get(at, ())):
            if to not in seen:
                seen[to] = seen[at]
                todo.append(to)
    return seen


def symbol(name, known, aliases):
    """The old reader's function a dotted name means (longest match; a re-export counts as the real one), or None."""
    while name:
        name = aliases.get(name, name)
        if name in known:
            return name
        name = name.rpartition(".")[0]
    return None


def table(data, texts):
    """parity data + {path: text} -> one row per `rust` entry."""
    mods = {p: Module(p, texts[p]) for c in data["commands"].values() for p in c["modules"] if p in texts}
    known = {f"{m.name}.{n}": m for m in mods.values() for n in m.nodes}
    aliases = {f"{m.name}.{k}": v for m in mods.values() for k, v in m.names.items() if v in known and f"{m.name}.{k}" not in known}

    def syms(found):
        return {s for s in (symbol(f, known, aliases) for f in found) if s}

    edges = {s: syms(set().union(*(uses(n, m.names) for n in m.nodes[s.rpartition(".")[2]]))) - {s} for s, m in known.items()}
    users = {}
    for path, text in texts.items():
        if not path.endswith(".py") or "fieldkit" not in text + path or path in mods:
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        for s in syms(uses(tree, bindings(tree, path))):
            users.setdefault(s, set()).add(path)
    for m in mods.values():                                  # one old reader used by the files of another
        for name in m.nodes:
            for s in edges[f"{m.name}.{name}"]:
                users.setdefault(s, set()).add(m.path)
    rows = []
    for command, c in data["commands"].items():
        own = [mods[p] for p in c["modules"] if p in mods]
        paths = {m.path for m in own}
        # a verb or an output with no text of its own in the code: the functions the command's door calls answer for it
        doors = {s for s, m in known.items() if m.path in paths and (s == f"{m.name}.main" or any(p.startswith(DOORS) for p in users.get(s, ())))}

        def places(e):
            path, _, fn = e["what"].partition("::")
            if fn:
                return {f"{mods[path].name}.{o}" for o in mods[path].owner.get(fn, ())} if path in mods else set()
            return {f"{m.name}.{h}" for m in own for h in m.holders(e["what"])} or doors

        def outside(s):
            return sorted(p for p in users.get(s, ()) if p not in paths and not p.startswith(("tests/", *DOORS)))

        kept = {}
        for e in c["entries"]:
            if e["status"] == "keep-python" and e["kind"] == "routine":
                for s in places(e):
                    kept.setdefault(s, e["id"].split(":", 2)[2])
        by_keep = reach(kept, edges)
        by_file = reach({s for s, m in known.items() if m.path in paths and outside(s)}, edges)
        for e in c["entries"]:
            if e["status"] != "rust":
                continue
            at = sorted(places(e))
            needed = sorted({kept[by_keep[s]] for s in at if s in by_keep})
            direct = sorted({p for s in at for p in outside(s)})
            via = sorted({by_file[s] for s in at if s in by_file})
            if not at:
                verdict = "no code"
            else:
                verdict = "stays" if needed or via else "candidate"
            rows.append({"command": command, "row": e["id"].split(":", 1)[1], "function": [s.removeprefix("fieldkit.") for s in at],
                         "callers": direct, "through": [s.rpartition(".")[2] for s in via],
                         "through_callers": sorted({p for s in via for p in outside(s)}), "keep_python": needed,
                         "tests": sorted({p for s in at for p in users.get(s, ()) if p.startswith("tests/")}), "verdict": verdict})
    return rows


def short(items, most=3):
    return ", ".join(f"`{i}`" for i in items[:most]) + (f" and {len(items) - most} more" if len(items) > most else "")


def reason(r):
    if r["verdict"] == "no code":
        return "no Python code of its own: nothing to remove"
    why = []
    if r["keep_python"]:
        why.append("keep-python needs it: " + short(r["keep_python"]))
    if r["callers"]:
        why.append("used outside the command")
    elif r["through_callers"]:
        why.append(f"needed by {short(r['through'])}, used in {short(r['through_callers'])}")
    return "; ".join(why) or "only its own command needs it"


def page(data, rows, texts):
    out = ["# Old Python session readers: who still needs each one (G17.29)", "",
           "Written by `python rust/gorilla-audit/parity_callers.py` from `parity.yaml` and the code; run it again before a removal.",
           "`stays` = a `keep-python` function or a file outside the command needs it. `candidate` = only its own command needs it.",
           "**No line is removable today**, candidates included: a new install is not proven to have the Rust program",
           "(docs/plan/rows/G17.29.md).", "",
           "| command | rust rows | stays | candidate | no code |", "|---|---|---|---|---|"]
    for name in [*data["commands"], "all"]:
        mine = [r["verdict"] for r in rows if name in (r["command"], "all")]
        out.append(f"| {name} | {len(mine)} | " + " | ".join(str(mine.count(v)) for v in VERDICTS) + " |")
    skip = (OUT.relative_to(ROOT).as_posix(), "rust/gorilla-audit/parity.yaml")
    for name, c in data["commands"].items():
        out += ["", f"## {name}", ""]
        for p in c["modules"]:
            word = re.compile(re.escape(p) + "|" + re.escape(dotted(p)) + r"\b")
            named = sorted(f for f, t in texts.items() if not f.endswith(".py") and f not in skip and word.search(t))
            out.append(f"- `{p}` is named by {len(named)} card(s), workflow(s) or page(s): {short(named, 6) or 'none'}")
        out += [f"- hook: {h['name']} (`{h['file']}`, {h['status']})" for h in data["hooks"] if h["command"] == name]
        out += ["", "| row | Python function | callers outside the command | test files | verdict | reason |", "|---|---|---|---|---|---|"]
        out += [f"| `{r['row']}` | {short(r['function']) or '-'} | {short(r['callers']) or '-'} | {len(r['tests'])} | {r['verdict']} | {reason(r)} |"
                for r in rows if r["command"] == name]
    return "\n".join(out) + "\n"


def load():
    listed = subprocess.run(["git", "ls-files", "-z", "*.py", "*.yaml", "*.yml", "*.json", "*.md", "*.rs", "*.ps1", "*.sh", "*.cmd"], cwd=ROOT,
                            capture_output=True, check=True).stdout.decode().split("\0")
    texts = {}
    for p in filter(None, listed):
        try:
            texts[p] = (ROOT / p).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError):
            pass
    return texts


def main(argv):
    if set(argv) - {"--json"}:
        print(__doc__)
        return 0 if argv in (["--help"], ["-h"]) else 2
    data, texts = yaml.safe_load((HERE / "parity.yaml").read_text(encoding="utf-8")), load()
    rows = table(data, texts)
    if "--json" in argv:
        print(json.dumps(rows, indent=1))
        return 0
    OUT.write_text(page(data, rows, texts), encoding="utf-8", newline="\n")
    print(f"{OUT.name}: {len(rows)} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
