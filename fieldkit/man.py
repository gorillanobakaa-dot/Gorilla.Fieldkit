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
from fieldkit.core.settings import load_yaml

from . import aliases as A
from . import proc as fkproc
from .ui import layout

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "fieldkit" / "desk" / "man.yaml"
PLAIN = ROOT / "fieldkit" / "desk" / "find_plain.txt"
TREE = ROOT / "fieldkit" / "core" / "cmdtree.json"
CARDS = ROOT / "fieldkit" / "desk" / "tools.yaml"
HELP_GROUPS = ROOT / "fieldkit" / "desk" / "help_groups.yaml"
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
    return _cached("yaml", path, lambda: load_yaml(Path(path).read_text(encoding="utf-8")) or {})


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
    cards = (load_yaml(CARDS.read_text(encoding="utf-8")) or {}).get("tools") or []
    return next((c.get("title", "") for c in cards if c.get("id") == verb), "")


def why_section(run):
    """WHY: the plain-language rationale of the command's card (fieldkit/desk/rationale/), when it has one."""
    from .desk import rationalecheck as rc
    card = rc.card(run, rc.published())
    r = rc.rationale(card) if card else None
    return ["", "WHY"] + ["  " + x for x in rc.lines(r)] if r else []


COMMON_FLAGS = {"--json": "print the answer as JSON, for a script or an agent", "--plain": "plain text, no colour or boxes",
                "--all": "show everything, not only the first part", "--show": "only print the full command, do not run it",
                "--repo": "the repository folder to use (default: this folder)", "--yes": "answer yes to the question"}

_PARSER = {}


def _parser():
    """The whole command parser, built once per process. Each page with options built it anew: 283 builds, and all
    425 pages took 6.5 s; with one build they take 1.3 s (2026-12-23). A replaced builder (a test) is built again."""
    from . import cli
    if cli.build_parser not in _PARSER:
        _PARSER.clear()
        _PARSER[cli.build_parser] = cli.build_parser()
    return _PARSER[cli.build_parser]


def flag_help(words):
    """-> {option: its help text} from the command's own parser (empty when it has none): the plain meaning of each option."""
    import argparse
    try:
        parser = _parser()
        for w in words:
            sub = next((a for a in parser._actions if isinstance(a, argparse._SubParsersAction) and w in a.choices), None)
            if sub is None:
                break
            parser = sub.choices[w]
        return {o: " ".join((a.help or "").replace("%(default)s", "the default").split())
                for a in parser._actions if a.help and a.help != argparse.SUPPRESS for o in a.option_strings}
    except Exception:  # noqa: BLE001  a parser that cannot be read is no reason to lose the page
        return {}

def options_section(node, words):
    """OPTIONS: one option per line with its plain meaning, switches first, then the ones that take a value."""
    flags = {f: takes for f, takes in sorted(node.get("f", {}).items()) if f not in ("-h", "--help")}
    if not flags:
        return []
    meaning = flag_help(words)
    out = ["", "OPTIONS"]
    for title, takes in (("Switches (no value):", False), ("Options that take a value:", True)):
        group = [f for f, t in flags.items() if bool(t) == takes]
        if not group:
            continue
        out.append("  " + title)
        w = max(len(f) + (6 if takes else 0) for f in group)
        for f in group:
            head = f + (" VALUE" if takes else "")
            what = meaning.get(f) or COMMON_FLAGS.get(f) or ("a value for this option" if takes else "turn this option on")
            out += layout.wrap_line(f"    {head:<{w}}  {what}", layout.MAX_W, hang=w + 6)
    return out

def verbs_section(used, verbs):
    """The words that may follow the command, each with its plain sentence (fieldkit/desk/find_plain.txt). A bare row of
    names told nobody which one shows the stages of a recipe (local model trial, G14.71)."""
    from .desk import findlist
    said = _cached("plain", PLAIN, lambda: findlist.plain_lines(ROOT))["en"]
    told = {v: said.get("command:" + " ".join([*used, v]), "") for v in verbs}
    if not any(told.values()):
        return layout.wrap_line("  Then one of: " + " ".join(verbs), layout.MAX_W, 6)
    w = max(map(len, verbs))
    out = ["  Then one of:"]
    for v in verbs:
        out += layout.wrap_line(f"    {v:<{w}}  {told[v]}".rstrip(), layout.MAX_W, w + 6)
    return out


def page(name, data=None, aliases=None):
    """-> the page's text, or None when `name` is neither a short name nor a fieldkit command. Sections: NAME, WHAT IT DOES,
    HOW, OPTIONS, WHY, ERRORS, SEE ALSO; every line is at most 100 characters (a hanging indent carries the rest)."""
    data = load() if data is None else data
    aliases = A.load_all()[0] if aliases is None else aliases
    entry = aliases.get(name)
    words = entry["run"].split() if entry else [name]
    used, node = node_of(words, tree())
    if not entry and not used:
        return None
    own = (data.get("pages") or {}).get(name) or {}
    does = entry.get("does", "") if entry else card_title(name) or "a fieldkit command"
    wrap = layout.wrap_line
    out = ["NAME", f"  {'fk' if entry else 'fieldkit'} {name}", "", "WHAT IT DOES"] + wrap("  " + does, layout.MAX_W, 2)
    out += ["", "HOW", "  Run it in " + own.get("folder", FOLDER) + "."]
    for x in synopsis(name, entry, node):
        if x.strip().startswith("options:"):
            continue                                   # the options have their own section
        if x.strip().startswith(("subcommands:", "one of:")):
            out += verbs_section(used, x.split(":", 1)[1].split())
        else:
            out += wrap("  Type:  " + x, layout.MAX_W, 6)
    for ex in own.get("examples") or []:
        # `--show` runs nothing. Under "Example:" a small model took `fk inbox --show` for the list itself (G14.71).
        lead = "  To read what it stands for, without running it:  $ " if ex["args"][-1] == "--show" else "  Example:  $ "
        out += ["", lead + " ".join(["fk", *ex["args"]])]
        out += wrap_all(["      " + x for x in ex.get("out", "").splitlines()])
    if not own.get("examples"):
        out += ["", f"  Example:  $ fieldkit {' '.join(used)} --help"]
    if words[0] == "size" and len(words) > 1:           # gorilla-size's own help, recorded in the repository
        recorded = ROOT / "fieldkit" / "desk" / "size_help" / f"{words[1]}.txt"
        if recorded.is_file():
            out += ["", "OPTIONS"] + wrap_all(["  " + x for x in recorded.read_text(encoding="utf-8").rstrip().splitlines()])
    else:
        out += options_section(node, used)
    out += wrap_all(why_section(" ".join(words)))
    out += ["", "ERRORS"]
    for err in (own.get("errors") or []) + (data.get("errors") or []):
        out += wrap(f"  {err['when']}", layout.MAX_W, 4) + [f"    next: {err['next']}"]
    see = list(own.get("see") or [])
    if entry:
        see += sorted(f"fk {n}" for n, e in aliases.items() if n != name and e["run"].split()[0] == words[0])
    see += [f"fieldkit {used[0]} --help"] if used else []
    seen = list(dict.fromkeys(see))
    out += ["", "SEE ALSO"] + (wrap_all(["  " + ", ".join(seen[:12])]) + ([f"  ... and {len(seen) - 12} more: fk help {words[0]}"]
                                                                   if len(seen) > 12 else []))
    return "\n".join(out)

def wrap_all(lines):
    return layout.wrap_body(lines, layout.MAX_W)


def run_example(args):
    """-> the real output of `fk ARGS` run in a new folder holding the fixtures; the folder reads as ~/project."""
    folder = tempfile.mkdtemp(prefix="fk-man-")
    try:
        for name, text in FIXTURES.items():
            Path(folder, name).write_text(text, encoding="utf-8", newline="\n")
        # FIELDKIT_BUDGET=off: the whole output. Run by an agent, the child cut its text to one page and the recorder
        # stored "... 8 more lines. Next page:" as the page's example (2026-12-22).
        env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8", FIELDKIT_BUDGET="off")
        done = fkproc.run([sys.executable, "-m", "fieldkit.aliases", *args], cwd=folder, env=env, timeout=120,
                          capture_output=True, text=True, encoding="utf-8")
        text = (done.stdout + done.stderr).replace("\r", "")
        for form in sorted({folder, os.path.realpath(folder)}, key=len, reverse=True):
            text = text.replace(form + os.sep, HERE + "/").replace(form, HERE)
        return text.rstrip()
    finally:
        shutil.rmtree(folder, ignore_errors=True)         # our own temp folder of fixtures


def record(path=DATA, names=None):
    """Run every example and store what it printed; `names`: only those pages (one new command is one page, not 424
    programs started)."""
    data = load(path)
    pages = data.get("pages") or {}
    unknown = [n for n in names or [] if n not in pages]
    if unknown:
        print(f"fk man: no page '{unknown[0]}' in {Path(path).name}. Nothing was written. Add the page first, or record "
              "every page:\n  python -m fieldkit.man --record")
        return 2
    for name, own in pages.items():
        if names and name not in names:
            continue
        for ex in own.get("examples") or []:
            ex["out"] = run_example(ex["args"])
    head = "".join(x for x in Path(path).read_text(encoding="utf-8").splitlines(True) if x.startswith("#"))
    Path(path).write_text(head + yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=110),
                          encoding="utf-8", newline="\n")
    return 0


def group_words(lang=None):
    """The group titles and lines of `fk help` in the chosen language (G17.50); {} when unreadable."""
    from fieldkit.core import uilang
    try:
        d = load_yaml(Path(__file__).with_name("help_groups_words.yaml").read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}
    return dict(d.get("en") or {}, **(d.get(lang or uilang.pick()) or {}))


def help_groups(aliases):
    """-> [{id, title, line, show, names}]: every short name in the group of its first word; the rest in "more"."""
    groups = (load_yaml(HELP_GROUPS.read_text(encoding="utf-8")) or {}).get("groups") or []
    where = {v: g["id"] for g in groups for v in g["verbs"]}
    out = [{**{k: g[k] for k in ("id", "title", "line", "show")}, "names": []} for g in groups]
    out.append({"id": "more", "title": "Everything else", "line": "the rest", "show": [], "names": []})
    by = {g["id"]: g for g in out}
    tr = group_words()
    for g in out:                                   # the person's language; English where a word is missing (G17.50)
        g["title"], g["line"] = tr.get(g["id"] + "_title", g["title"]), tr.get(g["id"] + "_line", g["line"])
    for n, e in aliases.items():
        by[where.get(e["run"].split()[0], "more")]["names"].append(n)
    return [g for g in out if g["names"]]

def _list_lines(aliases, names, title=None):
    """The names of one group, a heading per verb, one name per line with its plain meaning, wrapped with a hanging indent."""
    rows = {}
    for n in names:
        rows.setdefault(aliases[n]["run"].split()[0], []).append(n)
    out = []
    for verb, group in sorted(rows.items()):
        w = max(len(n) for n in group)
        out += ["", verb.upper()]
        for n in group:
            out += layout.wrap_line(f"  fk {n:<{w}}  {aliases[n].get('does', '')}", layout.MAX_W, hang=w + 6)
    return out

def words(lang=None):
    """The words of the help screens in the chosen language, English where one is missing (G17.50)."""
    from fieldkit.core import uilang
    d = load_yaml(Path(__file__).with_name("man_words.yaml").read_text(encoding="utf-8"))
    return dict(d["en"], **d.get(lang or uilang.pick(), {}))


def help_screen(aliases, args=()):
    """-> (title, body lines, hint, json data) for `fk help [GROUP | --all]`."""
    groups = help_groups(aliases)
    ids = {g["id"]: g for g in groups}
    pick = next((a for a in args if a in ids), None)
    if "--all" in args:
        body = []
        for g in groups:
            body += ["", g["title"].upper()] + [x for x in _list_lines(aliases, g["names"])]
        return ("fk help --all: every command", body, "Next: fk help GROUP     fk man NAME     fk what WORDS",
                {g["id"]: g["names"] for g in groups})
    if pick:
        g = ids[pick]
        return (f"fk help {pick}: {g['title']}", _list_lines(aliases, g["names"]),
                "Next: fk man NAME shows one page     fk NAME runs it     fk help lists the groups",
                {"id": pick, "title": g["title"], "names": g["names"]})
    w = max(len(g["id"]) for g in groups)
    t = words()
    body = [t["pick"], ""]
    for g in groups:
        body.append(f"  fk help {g['id']:<{w}}  {g['title']} - {g['line']}")
    body += [""] + layout.keybox([("fk help GROUP", t["group_keys"]),
                                  ("fk man NAME", t["man_key"]), ("fk what WORDS", t["what_key"]),
                                  ("fk help --all", t["all_key"])])
    return (t["title"], body, t["hint"],
            [{"id": g["id"], "title": g["title"], "line": g["line"], "count": len(g["names"]),
              "examples": [n for n in g["show"] if n in aliases]} for g in groups])

def _page_or_card(name, aliases):
    """-> the page of a command, or of the command that a tool card of this name stands for, or None."""
    text = page(name, aliases=aliases)
    if text is not None:
        return text
    from . import front
    got = front.to_type(name, aliases=aliases)
    return page(got[0] or got[1].split()[0], aliases=aliases) if got else None


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["--record"]:
        return record(names=argv[1:] or None)
    aliases = A.load_all()[0]
    as_json = "--json" in argv
    argv = [a for a in argv if a not in ("--json", "--plain")]
    if not argv or argv[0] == "--all" or argv[0] in {g["id"] for g in help_groups(aliases)}:
        title, body, hint, data = help_screen(aliases, argv)
        if as_json:
            print(json.dumps(data, indent=1))
        else:
            layout.show(title, body, hint)
        return 0
    text = _page_or_card(argv[0], aliases)
    if text is None:
        print(f"fk man: no command '{argv[0]}'. Copy this:\n  fk help")
        return 2
    if as_json:
        print(json.dumps({"name": argv[0], "page": text.split("\n")}))
        return 0
    layout.show(f"fk man {argv[0]}", text.split("\n"), "Next: run it with fk NAME (it shows the full command first); fk help lists all")
    return 0

if __name__ == "__main__":
    sys.exit(main())
