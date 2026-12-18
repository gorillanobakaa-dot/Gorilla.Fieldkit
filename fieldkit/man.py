"""fk man: a FreeBSD-style page per command, offline (I-41). NAME and SEE ALSO come from fieldkit/desk/aliases.yaml and
the tool cards, SYNOPSIS from the generated command tree (core/cmdtree.json), FOLDER, EXAMPLES and ERRORS from
fieldkit/desk/man.yaml. Every example's output is recorded from a real run; tests/test_man.py runs each one in CI and
fails when it drifts.

    fk man                     the commands that have a page
    fk man CMD                 the page (also: fk CMD --help)
    python -m fieldkit.man --record      run every example again and write its real output into man.yaml
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

from . import aliases as A
from . import proc as fkproc
from .ui import layout

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "fieldkit" / "desk" / "man.yaml"
TREE = ROOT / "fieldkit" / "core" / "cmdtree.json"
CARDS = ROOT / "fieldkit" / "desk" / "tools.yaml"
#: what an example may read: written fresh into its folder, so the output is the same on every computer
FIXTURES = {"notes.txt": "first line\nsecond line\nthird line\n"}
FOLDER = "any folder"
#: how an example's folder reads in a page
HERE = "~/project"


_READ = {}


def _cached(kind, path, read):
    """-> read(path), kept per process while the file's stamp is unchanged."""
    st = Path(path).stat()
    stamp = (str(path), st.st_mtime_ns, st.st_size)
    got = _READ.get(kind)
    if not got or got[0] != stamp:
        got = _READ[kind] = (stamp, read())
    return got[1]


def load(path=DATA):
    """-> man.yaml. Read once per process while the file is unchanged: a page asks for it, and the reachability
    check asks for every command's page (a read per page ran that test past 2 minutes). Do not change the result."""
    return _cached("yaml", path, lambda: yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {})


def tree():
    """-> the command tree (cmdtree.json), read once while the file is unchanged."""
    return _cached("tree", TREE, lambda: json.loads(TREE.read_text(encoding="utf-8")))


def node_of(words, tree):
    """-> (the verbs of `words` the command tree knows, their node)."""
    node, used = tree, []
    for w in words:
        if w not in node.get("v", {}):
            break
        node = node["v"][w]
        used.append(w)
    return used, node


def synopsis(name, entry, node):
    lines = []
    if entry:
        slots = " ".join(f"[{n}]" if d else f"<{n}>" for n, d in A.SLOT.findall(entry["run"]))
        lines.append(" ".join(x for x in ("fk", name, slots, "[more]", "[--show]") if x))
    run = entry["run"] if entry else name
    lines.append("fieldkit " + run)
    if node.get("v"):
        lines.append("  subcommands: " + " ".join(sorted(node["v"])))
    if node.get("c"):
        lines.append("  one of: " + " ".join(node["c"]))
    flags = [f + (" VALUE" if takes else "") for f, takes in sorted(node.get("f", {}).items())
             if f not in ("-h", "--help")]
    if flags:
        lines.append("  options: " + ", ".join(flags))
    return lines


def card_title(verb):
    cards = (yaml.safe_load(CARDS.read_text(encoding="utf-8")) or {}).get("tools") or []
    return next((c.get("title", "") for c in cards if c.get("id") == verb), "")


def why_section(run):
    """WHY: the plain-language rationale of the command's card (fieldkit/desk/rationale/), when it has one."""
    from .desk import rationalecheck as rc
    card = rc.card(run, rc.published())
    r = rc.rationale(card) if card else None
    return ["", "WHY"] + ["  " + x for x in rc.lines(r)] if r else []


def page(name, data=None, aliases=None):
    """-> the page's text, or None when `name` is neither a short name nor a fieldkit command."""
    data = load() if data is None else data
    aliases = A.load_all()[0] if aliases is None else aliases
    entry = aliases.get(name)
    words = entry["run"].split() if entry else [name]
    used, node = node_of(words, tree())
    if not entry and not used:
        return None
    own = (data.get("pages") or {}).get(name) or {}
    does = entry.get("does", "") if entry else card_title(name) or "a fieldkit command"
    out = ["NAME", f"  {'fk' if entry else 'fieldkit'} {name} - {does}", "", "SYNOPSIS"]
    out += ["  " + x for x in synopsis(name, entry, node)]
    if words[0] == "size" and len(words) > 1:           # gorilla-size's own help, recorded in the repository
        recorded = ROOT / "fieldkit" / "desk" / "size_help" / f"{words[1]}.txt"
        if recorded.is_file():
            out += ["", "OPTIONS"] + ["  " + x for x in recorded.read_text(encoding="utf-8").rstrip().splitlines()]
    out += why_section(" ".join(words))
    out += ["", "FOLDER", "  Run it in " + own.get("folder", FOLDER) + ".", "", "EXAMPLES"]
    for ex in own.get("examples") or []:
        out.append("  $ " + " ".join(["fk", *ex["args"]]))
        out += ["    " + x for x in ex.get("out", "").splitlines()]
    if not own.get("examples"):
        out.append(f"  $ fieldkit {' '.join(used)} --help")
    out += ["", "ERRORS"]
    for err in (own.get("errors") or []) + (data.get("errors") or []):
        out += [f"  {err['when']}", f"    next: {err['next']}"]
    see = list(own.get("see") or [])
    if entry:
        see += sorted(f"fk {n}" for n, e in aliases.items() if n != name and e["run"].split()[0] == words[0])
    see += [f"fieldkit {used[0]} --help"] if used else []
    out += ["", "SEE ALSO", "  " + ", ".join(dict.fromkeys(see))]
    return "\n".join(out)


def run_example(args):
    """-> the real output of `fk ARGS` run in a new folder holding the fixtures; the folder reads as ~/project."""
    folder = tempfile.mkdtemp(prefix="fk-man-")
    try:
        for name, text in FIXTURES.items():
            Path(folder, name).write_text(text, encoding="utf-8", newline="\n")
        env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8")
        done = fkproc.run([sys.executable, "-m", "fieldkit.aliases", *args], cwd=folder, env=env, timeout=120,
                          capture_output=True, text=True, encoding="utf-8")
        text = (done.stdout + done.stderr).replace("\r", "")
        for form in sorted({folder, os.path.realpath(folder)}, key=len, reverse=True):
            text = text.replace(form + os.sep, HERE + "/").replace(form, HERE)
        return text.rstrip()
    finally:
        shutil.rmtree(folder, ignore_errors=True)         # our own temp folder of fixtures


def record(path=DATA):
    data = load(path)
    for own in (data.get("pages") or {}).values():
        for ex in own.get("examples") or []:
            ex["out"] = run_example(ex["args"])
    head = "".join(x for x in Path(path).read_text(encoding="utf-8").splitlines(True) if x.startswith("#"))
    Path(path).write_text(head + yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=110),
                          encoding="utf-8", newline="\n")
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv == ["--record"]:
        return record()
    aliases = A.load()[0]
    if not argv:
        layout.show("fk man: every manual page", [f"  fk man {n}  - {e.get('does', '')}" for n, e in aliases.items()],
                    "Type: fk man NAME     fk what WORDS finds a name     Q or Ctrl+C leaves a pager")
        return 0
    text = page(argv[0], aliases=A.load_all()[0])
    if text is None:
        print(f"fk man: no command '{argv[0]}'. Copy this:\n  fk man")
        return 2
    layout.show(f"fk man {argv[0]}", text.split("\n"), "Next: run it with fk NAME (it shows the full command first); fk man lists all")
    return 0


if __name__ == "__main__":
    sys.exit(main())
