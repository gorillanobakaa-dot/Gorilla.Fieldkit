"""The code gate (G18.87; docs/ENGINEERING.md section 6, `fk dont code`): it judges only what a change touches.

    fieldkit ship preflight            gate `codegate` calls gate(root)
    python -m fieldkit.method.codegate [REPO] [BASE]    the same check on its own, plus the lines line

A whole-repository limit would refuse every push (3,021 of 15,897 functions hold more than 10 branches). So:
- a function the change adds or edits may not have more than 10 branches AND more branches than it had at the merge
  base; an old large function that did not grow passes;
- a module-level import the change adds and the file never uses is a finding;
- a proven tool moved in whole (codegate_proven.yaml, owner 2026-12-26) is old code the day it arrives: its new files
  are not judged for length; a later change to them is judged like any old code (it may not grow);
- `body()` is the text `ship push --auto` gives a new pull request: its commit messages and the count of source lines
  added and removed (tests apart). Over 300 net lines with no `Removes:` line in a commit message, the count says so; it
  refuses nothing (an unattended job has nobody to ask). Standard library only: `ast` and `git`.
"""
import ast
import re
from pathlib import Path
from .. import proc as fkproc
import sys

LIMIT = 10
NET_LIMIT = 300
ROOTS = ("fieldkit/", "hooks/")
CODE = (".py", ".rs", ".sh", ".ps1", ".js")
PROVEN = Path(__file__).with_name("codegate_proven.yaml")
PROOF = ("folder", "from", "clean", "sane", "working", "other_way", "approved", "shorten")


def proven_folders(path=PROVEN):
    """Folders of proven tools moved in whole. An entry counts only with every proof line filled and a folder that
    ends in `/`; a half-filled entry is no entry (the rule stays on)."""
    import yaml
    from ..core import settings
    try:
        rows = (settings.load_yaml(Path(path).read_text(encoding="utf-8")) or {}).get("proven") or []
    except (OSError, yaml.YAMLError):
        return ()
    full = [r for r in rows if isinstance(r, dict) and all(str(r.get(k) or "").strip() for k in PROOF)]
    return tuple(r["folder"] for r in full if r["folder"].endswith("/"))


def branches(fn):
    """Branches of one function (its nested defs count for themselves): if/for/while/except/with, a conditional
    expression, each comprehension `for`, each extra operand of and/or; plus 1."""
    n, todo = 1, list(ast.iter_child_nodes(fn))
    while todo:
        node = todo.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            continue
        n += isinstance(node, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.With,
                               ast.AsyncWith, ast.IfExp, ast.comprehension))
        n += len(node.values) - 1 if isinstance(node, ast.BoolOp) else 0
        todo.extend(ast.iter_child_nodes(node))
    return n


def functions(tree):
    """{qualified name: (node, branches)} of every function in the module."""
    found = {}

    def walk(node, prefix):
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = prefix + ch.name
                found[name] = (ch, branches(ch))
                walk(ch, name + ".")
            else:
                walk(ch, prefix + (ch.name + "." if isinstance(ch, ast.ClassDef) else ""))
    walk(tree, "")
    return found


def _imports(tree):
    out = {}
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)) and getattr(node, "module", None) != "__future__":
            for a in node.names:
                if a.name != "*":
                    out[(a.asname or a.name).split(".")[0]] = node.lineno
    return out


def _long(path, old, new):
    before = functions(old) if old else {}
    out = []
    for name, (_, n) in functions(new).items():
        was = before.get(name)
        grew = was is None or n > was[1]
        if n > LIMIT and grew:
            out.append(f"{path}: function {name} has {n} branches (limit {LIMIT}"
                       + (f", was {was[1]}" if was else ", new") + "): split it by what it decides")
    return out


def _unused(path, old, new, new_src):
    if path.endswith("__init__.py"):
        return []
    used = {n.id for n in ast.walk(new) if isinstance(n, ast.Name)}
    used |= set(re.findall(r"[\"']([A-Za-z_]\w*)[\"']", new_src)) if "__all__" in new_src else set()
    lines, was = new_src.splitlines(), (_imports(old) if old else {})
    return [f"{path}:{ln}: import {name} is new and used nowhere in the file: remove it"
            for name, ln in _imports(new).items() if name not in used and name not in was and "noqa" not in lines[ln - 1]]


def review(path, old_src, new_src, proven=()):
    """Findings (strings) for one file: old_src is None for a new file. A new file in a proven folder is old code
    that arrives whole: its length is not judged, its imports are."""
    try:
        new = ast.parse(new_src)
        old = ast.parse(old_src) if old_src else None
    except SyntaxError:
        return []
    moved_in = old is None and bool(proven) and path.startswith(tuple(proven))
    return ([] if moved_in else _long(path, old, new)) + _unused(path, old, new, new_src)


def _git(repo, *args):
    r = fkproc.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    return r.stdout if r.returncode == 0 else None


def check(repo, base="origin/main"):
    """Findings for every changed .py file under fieldkit/ or hooks/ (diff BASE...HEAD)."""
    from ..roadmap.core import _git_blobs as texts      # one git program for all the files, not two for each
    names = _git(repo, "diff", "--name-only", "--diff-filter=AM", f"{base}...HEAD") or ""
    names = [p for p in names.split() if p.endswith(".py") and p.startswith(ROOTS)]
    new, old = texts(repo, "HEAD", names), texts(repo, (_git(repo, "merge-base", base, "HEAD") or base).strip(), names)
    out, proven = [], proven_folders(Path(repo) / "fieldkit" / "method" / PROVEN.name)
    for path in names:
        if new.get(path):
            out += review(path, old.get(path), new[path], proven)
    return out


def lines(repo, base="origin/main", head="HEAD"):
    """{"added", "removed", "net"} of source lines (tests apart), plus "tests_added"/"tests_removed"."""
    got = {"added": 0, "removed": 0, "tests_added": 0, "tests_removed": 0}
    for row in (_git(repo, "diff", "--numstat", f"{base}...{head}") or "").splitlines():
        a, r, path = (row.split("\t") + ["", "", ""])[:3]
        if not (a.isdigit() and r.isdigit()) or not path.endswith(CODE):
            continue
        key = "tests_" if path.startswith("tests/") else ""
        got[key + "added"] += int(a)
        got[key + "removed"] += int(r)
    got["net"] = got["added"] - got["removed"]
    return got


def line(repo, base="origin/main", head="HEAD"):
    """The one line for the PR body."""
    n = lines(repo, base, head)
    return (f"Lines: +{n['added']} -{n['removed']} (net {n['net']}) source; "
            f"+{n['tests_added']} -{n['tests_removed']} tests")


def body(repo, base="origin/main", head="HEAD"):
    """The text of a new pull request: what the commits say, then the lines line. "" when git cannot tell."""
    said = _git(repo, "log", "--reverse", "--format=%s%n%n%b", f"{base}..{head}")
    if not said:
        return ""
    count = line(repo, base, head)
    if lines(repo, base, head)["net"] > NET_LIMIT and not re.search(r"^Removes:\s*\S", said, re.M):
        count += f". Over {NET_LIMIT} net lines and no commit names what this removes (`Removes: ...`)"
    return f"{said.strip()}\n\n{count}"


def fill(repo, base, head):
    """The arguments that give `gh pr create` its text: --body wins over the text --fill would take."""
    text = body(repo, base, head)
    return ["--fill", "--body", text] if text else ["--fill"]


def gate(root, base="main"):
    """Preflight gate: None (pass) or the finding. A merge batch is not judged: each member was, at its own push; on
    2026-12-23 this gate arrived inside a batch and refused 36 green pull requests at once."""
    if (_git(root, "branch", "--show-current") or "").startswith("night/batch-"):
        return None
    found = check(root, f"origin/{base}")
    return "; ".join(found[:5]) + (f" (+{len(found) - 5} more)" if len(found) > 5 else "") if found else None


def main(argv=None):
    argv = argv or []
    repo, base = (argv + [".", "origin/main"][len(argv):])[:2]
    found = check(repo, base)
    print(line(repo, base))
    for f in found:
        print("FAIL:", f)
    return 3 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
