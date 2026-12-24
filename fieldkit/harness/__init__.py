"""Every harness as one tree, the way `tree` shows folders: what it can do, at a glance, for a person and for any model.

    fk tree                      every harness
    fk tree firefox              one harness: its commands and its cookbook
    fk tree firefox cookbook     one branch, with every step
    fk github                    the GitHub harness (fk session: the session harness)
    fk github refusals           run one command of it
    fk github why is it red      the commands whose text fits these words, best first
    any of them --json           the same as data, for a program

A line that starts with fk or fieldkit is typed as it stands; any other line is the word after the harness's name.
A command that changes something is shown, not started: the guards and the mandate read its own name.
Data: trees/NAME.yaml; a project's tree is made from its projects/ID/project.yaml and cookbook.yaml.
"""
from __future__ import annotations

import difflib
import json
import re
import shlex
import shutil
import sys
import textwrap
from pathlib import Path

from ..core.settings import load_yaml

TREES = Path(__file__).with_name("trees")
SMALL = {"the", "a", "an", "is", "it", "of", "to", "in", "on", "and", "or", "for", "i", "we", "my", "do", "does", "what", "how"}


def _command(c, known, by_name, name):
    if isinstance(c, dict):
        typed = bool(c.get("typed"))
        return {"verb": c["verb"], "run": c["run"], "does": c["does"], "old": c["verb"] if typed else f"fieldkit {c['run']}",
                "by_name": typed}
    if name == "session":
        from ..session.core import ROUTES
        return {"verb": c, "run": f"session {c}", "does": ROUTES[c][3], "old": f"fk session {c}", "by_name": False}
    return {"verb": c.removeprefix("gh-"), "run": known[c]["run"], "does": known[c]["does"], "old": f"fk {c}",
            "by_name": c in by_name}


def _project(proj):
    """The branches of one product: what to look at first, then its cookbook, each procedure with its steps."""
    from ..cookbook import registry, schema
    first = [{"verb": e["cmd"], "run": "", "does": e["what"], "old": e["cmd"], "by_name": True} for e in proj["entry"]]
    book = []
    for p in schema.load(registry.PROJECTS / proj["id"] / "cookbook.yaml")["procedures"]:
        old = f"fk step {proj['id']} {p['id']}"
        book.append({"verb": old, "run": "", "does": f"{p['title']} ({len(p['steps'])} steps)", "old": old, "by_name": True,
                     "steps": [f"{s['id']}  " + (f"[{s['shared']}]  " if s.get("shared") else "") + s["does"] for s in p["steps"]]})
    return [{"id": "start", "title": "Start here", "ask": "Where does it stand?", "commands": first},
            {"id": "cookbook", "title": "Cookbook", "ask": "How is it done, step by step, with a check after each?",
             "commands": book}]


def _short(pid):
    return pid.removeprefix("gorilla-").removeprefix("debian-")


def _shared(name):
    """The steps of this harness that the products call instead of keeping a copy, and who calls each."""
    from ..cookbook import registry, schema, shared
    who = shared.users({d.parent.name: schema.load(d) for d in sorted(registry.PROJECTS.glob("*/cookbook.yaml"))})
    out = []
    for n, s in shared.book()["steps"].items():
        if n.startswith(name + "/"):
            by = ", ".join(sorted({_short(project) for project, _ in who[n]}))
            old = "fk step " + " ".join(who[n][0]) if who[n] else "fk cookbook"
            out.append({"verb": n, "run": "", "does": f"{s['does']} Called by: {by}", "old": old, "by_name": True, "label": n})
    return [{"id": "shared", "title": "Shared steps", "ask": "What do the product harnesses call here, and which ones?",
             "commands": out}] if out else []


def _projects():
    from ..cookbook import registry
    return {_short(p["id"]): p for p in registry.load_all()}


def names():
    return sorted(f.stem for f in TREES.glob("*.yaml")) + sorted(_projects())


def load(name):
    """-> {id, title, door, parts: [{id, title, ask, commands: [{verb, run, does, old, by_name, steps?}]}]}"""
    file = TREES / f"{name}.yaml"
    if not file.is_file():
        proj = _projects()[name]
        return {"id": name, "title": proj["name"], "door": f"fk tree {name}", "parts": _project(proj)}
    from ..aliases import load as aliases
    data, known = load_yaml(file.read_text(encoding="utf-8")), aliases()[0]
    return {"id": name, "title": data["title"], "door": data["door"], "parts": [
        {**p, "commands": [_command(c, known, data.get("by_name", []), name) for c in p["commands"]]} for p in data["parts"]]
        + _shared(name)}


def shown(tree, c):
    return c["old"] if c["by_name"] else f"{tree['door']} {c['verb']}"


def _marks():
    try:
        "├└│─".encode(sys.stdout.encoding or "ascii")
        return "├── ", "└── ", "│   "
    except (UnicodeEncodeError, LookupError):
        return "|-- ", "`-- ", "|   "


def _branch(items, before=""):
    """ITEMS = [([line, ...], items under it)] -> the lines of the tree."""
    tee, last, bar = _marks()
    for i, (text, under) in enumerate(items):
        end = i == len(items) - 1
        inner = before + ("    " if end else bar)
        yield before + (last if end else tee) + text[0]
        yield from (inner + more for more in text[1:])
        yield from _branch(under, inner)


def _leaf(name, c, pad, width, whole):
    room = max(24, width - pad)
    if not whole:
        return [name.ljust(pad) + textwrap.shorten(c["does"], room, placeholder=" ...")], []
    first, *more = textwrap.wrap(c["does"], room)
    return ([name.ljust(pad) + first] + [" " * pad + m for m in more],
            [(textwrap.wrap(s, width - 4, subsequent_indent="    "), []) for s in c.get("steps", [])])


def screen(tree, whole=False):
    """WHOLE = one branch: full sentences and the steps. Else one line for each command, as wide as the window."""
    width = max(60, min(shutil.get_terminal_size((120, 24)).columns, 140)) - 9
    out = []
    for p in tree["parts"]:
        cells = [(c.get("label") or (c["old"] if c["by_name"] else c["verb"]), c) for c in p["commands"]]
        pad = max(len(n) for n, _ in cells) + 2
        out.append(([f"{p['id']}: {p['title']}. {p['ask']}"], [_leaf(n, c, pad, width, whole) for n, c in cells]))
    return "\n".join([f"{tree['door']}   {tree['title']}", *_branch(out)])


def find(tree, words):
    """-> [command] whose name, line or branch question shares a word with WORDS, most shared words first."""
    def stems(text):
        return {w[:5] for w in re.findall(r"[a-z]+", text.lower()) if w not in SMALL}
    want = stems(" ".join(words))
    hits = [(len(want & stems(c["verb"] + " " + c["does"])) * 2 + len(want & stems(p["title"] + " " + p["ask"])), c)
            for p in tree["parts"] for c in p["commands"]]
    return [c for n, c in sorted(hits, key=lambda h: -h[0]) if n][:8]


def show(tree, as_json=False, whole=False):
    first = tree["parts"][0]["commands"][0]
    print(json.dumps(tree) if as_json else f"{screen(tree, whole)}\nNEXT: {shown(tree, first)}")
    return 0


def _search(tree, words, as_json):
    got = find(tree, words)
    if as_json:
        print(json.dumps(got))
        return 0 if got else 3
    near = difflib.get_close_matches(words[0], [c["verb"] for p in tree["parts"] for c in p["commands"]], n=1)
    print("\n".join([f"{shown(tree, c):<24} {c['does']}" for c in got] or ["No command of this harness fits these words."]))
    print("NEXT: " + (f"{tree['door']} {near[0]}" if near else shown(tree, got[0]) if got else tree["door"]))
    return 0 if got else 3


def _start(c, rest, run):
    if c["by_name"]:
        print(f"{c['does']}\nThis one is started by its own name.\nNEXT: {c['old']}")
        return 0
    from ..aliases import SLOT
    from ..cli import main as fieldkit
    line = SLOT.sub(lambda m: m.group(2) or "", c["run"])
    return (run or fieldkit)(shlex.split(line) + rest)


def door(name, argv, own=None, run=None):
    """The front door of harness NAME. OWN = the main of the tool that had this name before; it keeps its verbs.
    RUN starts any other fieldkit command."""
    words = [w for w in argv if w != "--json"]
    if words[:1] in (["-h"], ["--help"]):
        print(__doc__.strip())
        return own(["--help"]) if own else 0          # the command list reads the settings verbs from their own help
    tree = load(name)
    if not words:
        return show(tree, "--json" in argv)
    parts = {p["id"]: p for p in tree["parts"]}
    if len(words) == 1 and words[0] in parts:
        return show({**tree, "parts": [parts[words[0]]]}, "--json" in argv, whole=True)
    return _word(tree, words, argv, own, run)


def _word(tree, words, argv, own, run):
    c = {c["verb"]: c for p in tree["parts"] for c in p["commands"]}.get(words[0])
    rest = list(argv)
    rest.remove(words[0])
    if own and c and c["run"].startswith(f"{tree['id']} "):
        return own([words[0], *rest])
    sentence = len(words) > 2 and not any(w.startswith("-") for w in words)
    return _start(c, rest, run) if c and not sentence else _search(tree, words, "--json" in argv)


def front(args):
    """The commands that open a tree: fk tree ..., fk github ..., and the name of a harness alone."""
    if args[0] == "tree":
        return main(args[1:])
    from .. import github
    return door(args[0], args[1:], own=github.main if args[0] == "github" else None)


def _every(as_json):
    trees = [load(n) for n in names()]
    if as_json:
        print(json.dumps(trees))
        return 0
    print("\n".join(["fk tree   every harness of Fieldkit", *_branch(
        [([f"{t['door']}   {t['title']}"], [([f"{p['id']}: {p['title']}"], []) for p in t["parts"]]) for t in trees])]))
    print("NEXT: fk github")
    return 0


def main(argv):
    """fk tree [HARNESS [BRANCH or WORDS]]"""
    words = [w for w in argv if w != "--json"]
    if not words:
        return _every("--json" in argv)
    if words[0] in names():
        rest = list(argv)
        rest.remove(words[0])
        return front([words[0], *rest])
    if words[0].startswith("-"):
        print(__doc__.strip())
        return 0
    near = difflib.get_close_matches(words[0], names(), n=1)
    print(f"No harness is called {words[0]}. The names: {', '.join(names())}")
    print(" ".join(["NEXT: fk tree", *near]))
    return 2
