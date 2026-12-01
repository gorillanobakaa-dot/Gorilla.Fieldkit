# Version: 1.0.0 · updated 26-10-23-02-23
"""fk: short, plain-English names for long Fieldkit commands. It always prints the full command before running it.

    fk                          every short name, what it does, and the full command
    fk NAME [values] [more]     say in one line what it does and the full command, then run it; its exit code is fk's
    fk NAME --show              print the full command only
    fk man NAME                 the manual page (also: fk NAME --help, fk manual NAME, fk help NAME), offline
    fk man                      every manual page (also: fk manual, fk help)
    fk --all                    every short name: one for every command, generated from the command tree
    fk --generate | --check     write the generated names | fail when a command has none or they are stale (CI)
    fk --json                   the list as JSON (Gorilla OpenCode reads it to offer the same names as /commands)

Owner, 2026-10-23: "comenzile sunt astronomic de lungi. dureaza mai mult sa le tastezi de mana daca vrei sa lucrezi
manual decat sa faci tu lucrul singur ... alias-uri ca in linux si comenzile sa fie scurte si in limbaj uman. comanda
intreaga va fi afisata ca sa stie user-ul ce face". Names in English: the projects are for everyone.

The names are data: fieldkit/desk/aliases.yaml, plus local/aliases.yaml (git-ignored) for a person's own names and
their defaults, e.g. which Mac. A {placeholder} is filled by the values typed after the name, in order; {name=x} has
a default; a default in local/aliases.yaml covers the rest. A missing value is asked for in words, never guessed.
"""
import difflib
import json
import re
import shlex
import subprocess
from fieldkit import proc as fkproc
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "fieldkit" / "desk" / "aliases.yaml"
LOCAL = ROOT / "local" / "aliases.yaml"
MANUAL = ("man", "manual", "help")                 # one command, under the words a person tries
FRONT = ("what", "primer")                         # the front door (fieldkit/front.py)
SLOT = re.compile(r"\{(\w+)(?:=([^}]*))?\}")


def load(public=PUBLIC, local=LOCAL):
    """-> (aliases, defaults). A local alias of the same name wins."""
    pub = yaml.safe_load(Path(public).read_text(encoding="utf-8")) or {}
    loc = (yaml.safe_load(Path(local).read_text(encoding="utf-8")) or {}) if Path(local).is_file() else {}
    aliases = dict(pub.get("aliases") or {})
    aliases.update(loc.get("aliases") or {})
    return aliases, dict(loc.get("defaults") or {})


GENERATED = ROOT / "fieldkit" / "desk" / "aliases_generated.yaml"
TREE = ROOT / "fieldkit" / "core" / "cmdtree.json"


def load_all(public=PUBLIC, local=LOCAL, generated=GENERATED):
    """-> (aliases, defaults): the names generated from the command tree, under the hand-written ones, under local."""
    aliases, defaults = load(public, local)
    gen = {}
    if Path(generated).is_file():
        gen = (yaml.safe_load(Path(generated).read_text(encoding="utf-8")) or {}).get("aliases") or {}
    return {**gen, **aliases}, defaults


def key(run):
    """-> the command words of a `run` line up to its first flag or {slot}: 'privacy scan {path=.} --git' -> (privacy, scan)."""
    out = []
    for w in run.split():
        if w.startswith(("-", "{")):
            break
        out.append(w)
    return tuple(out)


def commands(tree):
    """-> every command with a short name owed: each verb and each of its first-level subcommands, as word tuples."""
    out = []
    for v, node in sorted(tree.get("v", {}).items()):
        out.append((v,))
        out += [(v, s) for s in sorted({*node.get("c", []), *node.get("v", {})})]
    return out


def uncovered(tree, aliases):
    """-> the commands of the tree that no short name runs. CI fails when this is not empty."""
    have = {key(e["run"]) for e in aliases.values()}
    return [c for c in commands(tree) if c not in have]


def _verb_helps():
    from . import cli
    sub = next(a for a in cli.build_parser()._actions if a.dest == "cmd")
    return {a.dest: _one_line(a.help) for a in sub._choices_actions}


def _one_line(text, limit=90):
    """-> the first clause of a help text, whole words only: 'academic work in 7 countries: the deadline...' -> 'academic work in 7 countries'."""
    first = " ".join((text or "").split())
    for stop in (": ", " (", "; "):
        first = first.split(stop)[0]
    if len(first) > limit:
        first = first[:limit].rsplit(" ", 1)[0]
    return first.rstrip(" ,.")


def generate(tree, curated, helps):
    """-> {name: {run, does}} for every command no hand-written name covers. Deterministic, so CI can check it is current.
    A verb is named by itself; a subcommand by its own word when that is unique, else 'verb-sub'."""
    taken = {*MANUAL, *FRONT, "list", *curated}
    have = {key(e["run"]) for e in curated.values()}
    subs = {}
    for c in commands(tree):
        if len(c) == 2:
            subs.setdefault(c[1], []).append(c[0])
    out = {}
    cmds = commands(tree)
    for c in [c for c in cmds if len(c) == 1] + [c for c in cmds if len(c) == 2]:
        if c in have:
            continue
        v = c[0]
        about = helps.get(v) or f"see fk man {v}"
        if len(c) == 1:
            names, does = [v, f"{v}-cmd"], about
        else:
            names = [f"{v}-{c[1]}"]
            does = f"the '{c[1]}' step of fieldkit {v}: {about}"
        name = next((n for n in names if n not in taken), None)
        n = 2
        while name is None:
            name = f"{names[-1]}-{n}" if f"{names[-1]}-{n}" not in taken else None
            n += 1
        taken.add(name)
        out[name] = {"run": " ".join(c), "does": does[:140]}
    return out


def generated_text(tree=None, curated=None, helps=None):
    tree = json.loads(TREE.read_text(encoding="utf-8")) if tree is None else tree
    curated = load()[0] if curated is None else curated
    helps = _verb_helps() if helps is None else helps
    head = ("# Generated by `fk --generate` from core/cmdtree.json: a short name for every command no hand-written name in\n"
            "# aliases.yaml covers. Never edit by hand; tests/test_alias_coverage.py fails when it is stale.\n")
    return head + yaml.safe_dump({"aliases": generate(tree, curated, helps)}, sort_keys=True, allow_unicode=True,
                                 width=1000, default_flow_style=None)


def expand(entry, values, defaults):
    """-> (argv after 'fieldkit', missing slot names). Values fill the slots in order; the rest go on the end."""
    values = list(values)
    missing = []
    def fill(m):
        name, default = m.group(1), m.group(2)
        if values:
            return shlex.quote(values.pop(0))
        if default is not None:
            return default
        if name in defaults:
            return shlex.quote(str(defaults[name]))
        missing.append(name)
        return m.group(0)
    line = SLOT.sub(fill, entry["run"])
    return shlex.split(line) + values, missing


def listing(aliases):
    w = max((len(n) for n in aliases), default=4)
    out = ["SHORT NAMES (fk NAME runs the command; fk NAME --show only prints it)"]
    for n, e in aliases.items():
        out.append(f"  {n:<{w}}  {e.get('does', '')}")
        out.append(f"  {'':<{w}}    fieldkit {e['run']}")
    return out


def main(argv=None, run=fkproc.run):
    argv = list(sys.argv[1:] if argv is None else argv)
    # `fk NAME` runs a child that limits itself; only fk's own pages are limited here
    if argv and argv[0] not in MANUAL and argv[0] not in FRONT and not argv[0].startswith("-"):
        return _main(argv, run)
    from . import pager
    with pager.budget(argv):
        return _main(argv, run)


def _main(argv, run):
    if argv and argv[0] in MANUAL:
        from .man import main as man
        return man(argv[1:])
    if argv == ["--generate"]:
        GENERATED.write_text(generated_text(), encoding="utf-8", newline="\n")
        print(f"fk: wrote {GENERATED}")
        return 0
    if argv == ["--check"]:
        tree = json.loads(TREE.read_text(encoding="utf-8"))
        missing = uncovered(tree, load_all(local="/nonexistent")[0])
        stale = not GENERATED.is_file() or GENERATED.read_text(encoding="utf-8") != generated_text(tree)
        for c in missing:
            print("no short name: fieldkit " + " ".join(c))
        if stale:
            print("the generated names are stale. Copy this:\n  fk --generate")
        return 3 if missing or stale else 0
    aliases, defaults = load_all()
    if len(argv) == 2 and argv[0] in aliases and argv[1] in ("-h", "--help"):
        from .man import main as man
        return man(argv[:1])
    if argv and argv[0] in FRONT:
        from . import front
        return front.main(argv, aliases)
    if not argv:
        from . import front
        print("\n".join(front.menu(aliases)))
        return 0
    if argv[0] in ("-h", "--help", "list", "--all"):
        if argv[:1] in (["-h"], ["--help"]):
            print(__doc__.split("\n\n")[1] + "\n")          # the usage lines: NAME, --show, --json
        shown = aliases if argv[:1] == ["--all"] else load()[0]
        print("\n".join(listing(shown)))
        if shown is not aliases:
            print(f"\n  {len(aliases) - len(shown)} more names, one for every command: fk --all")
        return 0
    if argv[0] == "--json":
        print(json.dumps({n: {"run": "fieldkit " + e["run"], "does": e.get("does", "")} for n, e in aliases.items()},
                         indent=1))
        return 0
    name, rest = argv[0], argv[1:]
    show = "--show" in rest
    rest = [r for r in rest if r != "--show"]
    if name not in aliases:
        near = difflib.get_close_matches(name, list(aliases), n=3, cutoff=0.5)
        print(f"fk: no short name '{name}'." + (f" Did you mean: {', '.join(near)}?" if near else "") +
              " (fk alone lists them all)")
        return 2
    words, missing = expand(aliases[name], rest, defaults)
    full = "fieldkit " + shlex.join(words)
    if missing:
        print(f"fk {name} needs: {', '.join(missing)}.  Full command: fieldkit {aliases[name]['run']}")
        print(f"  type it after the name (fk {name} {' '.join('<' + m + '>' for m in missing)}), "
              f"or set it once in {LOCAL} under defaults:")
        return 2
    does = aliases[name].get("does", "").rstrip(".")
    print(f"{name} = {does}{'' if show else '; doing it now'} (full command: {full})", flush=True)
    if show:
        return 0
    # the streams are named: a console-less parent (a pipe) otherwise loses the child's output (as in desk/size.py)
    streams = {"stdout": sys.__stdout__, "stderr": sys.__stderr__} if run is fkproc.run else {}
    return run([sys.executable, "-m", "fieldkit", *words], **streams).returncode


if __name__ == "__main__":
    sys.exit(main())
