"""A card for every command (plan G3.10): the list of commands comes from the live command tree (core/cmdtree.json),
never from memory. A command is carded when a tool card starts it, or when command_cards.yaml holds its line.

    fieldkit cards commands            the commands without a card (exit 3 when there is one)
    fieldkit cards commands --write    draft the missing lines from each command's own --help text

A drafted line is marked draft: it is a description to find the command by, never a safety statement.
"""
from pathlib import Path

import yaml

from ..core import cmdtree
from . import cards as cardmod
from fieldkit.core.settings import load_yaml

FILE = Path(__file__).with_name("command_cards.yaml")
HEADER = ("# One line per command that no tool card starts (plan G3.10). Drafted by `fieldkit cards commands --write`\n"
          "# from the command's own --help; edit a title freely. The gate: no command without a card.\n")


def leaves(tree=None):
    """Every command in the tree, as a tuple of words, without the `fieldkit` in front."""
    out = []

    def walk(node, path):
        kids = node.get("v") or {}
        if not kids and path:
            out.append(path)
        for name, child in kids.items():
            walk(child, path + (name,))

    walk(tree or cmdtree.tree(), ())
    return sorted(out)


def command_of(entry):
    """The command words a tool card's entry starts, or None when it starts something else."""
    words = [str(w) for w in entry or []]
    for i, w in enumerate(words):
        if w == "fieldkit" and i and words[i - 1] == "-m":
            words = words[i + 1:]
            break
    else:
        if not words or words[0].replace("\\", "/").split("/")[-1] not in ("fieldkit", "fk", "fieldkit.exe"):
            return None
        words = words[1:]
    out = []
    for w in words:
        if w.startswith("-") or "{" in w or "<" in w:
            break
        out.append(w)
    return tuple(out) or None


def carded(cards=None):
    """{command path a tool card starts: that card}. A card for `verb` also covers `verb sub`."""
    found = {}
    for c in cards if cards is not None else cardmod.all_cards():
        path = command_of(c.get("entry"))
        if path and not c.get("retired"):
            found.setdefault(path, c)
    return found


def load(path=None):
    p = Path(path or FILE)
    return (load_yaml(p.read_text(encoding="utf-8")) or {}) if p.is_file() else {}


def _card_for(leaf, have):
    for n in range(len(leaf), 0, -1):
        if leaf[:n] in have:
            return have[leaf[:n]]
    return None


def catalogue(cards=None, lines=None, tree=None):
    """-> (rows, missing, stale): one row per command; missing have neither card nor title; stale lines name no command."""
    have, lines = carded(cards), load() if lines is None else lines
    rows, missing, names = [], [], set()
    for leaf in leaves(tree):
        name = " ".join(leaf)
        names.add(name)
        card = _card_for(leaf, have)
        title = str((lines.get(name) or {}).get("title") or (card or {}).get("title") or "").strip()
        if not title:
            missing.append(name)
            continue
        rows.append({"command": f"fieldkit {name}", "title": title, "card": (card or {}).get("id")})
    return rows, missing, sorted(set(lines) - names)


def help_lines():
    """{command words: the help text its parser gives it}. Reads the live parsers; runs no command."""
    import argparse

    from .. import cli
    out = {}

    def walk(parser, path):
        for a in parser._actions:
            if not isinstance(a, argparse._SubParsersAction):
                continue
            said = {c.dest: c.help for c in a._choices_actions}
            for name, sp in a.choices.items():
                text = said.get(name) or sp.description or ""
                out.setdefault(path + (name,), text)
                walk(sp, path + (name,))

    top = cli.build_parser()
    walk(top, ())
    sub = next(a for a in top._actions if a.dest == "cmd")
    for name, sp in sub.choices.items():
        cap = None if sp.get_default("_external_parser") else cmdtree._capture([name, "--help"])
        if cap is not None and cap.prog != top.prog:
            if not out.get((name,)):
                out[(name,)] = cap.description or ""
            walk(cap, (name,))
    return out


def draft_title(leaf, said):
    """One line: the command's own help, else the parent's help with the sub-command word, else empty (a person writes it)."""
    for path in (leaf, leaf[:-1]):
        text = " ".join(str(said.get(path) or "").split())
        if text and text != "==SUPPRESS==":
            head = text.split(". ")[0].rstrip(".")[:160]
            return head if path == leaf else f"{leaf[-1]}: {head}"
    return ""


def write(path=None):
    """Draft a line for each command that has none, drop lines for commands that are gone. -> (added, still missing)."""
    p = Path(path or FILE)
    lines = load(p)
    _, missing, stale = catalogue(lines=lines)
    said = help_lines() if missing else {}
    added, left = [], []
    for name in missing:
        title = draft_title(tuple(name.split()), said)
        if title:
            lines[name] = {"title": title, "draft": True}
            added.append(name)
        else:
            left.append(name)
    for name in stale:
        del lines[name]
    body = yaml.safe_dump(lines, sort_keys=True, allow_unicode=True, width=200) if lines else ""
    p.write_text(HEADER + body, encoding="utf-8", newline="\n")
    return added, left


SYSTEMS = ("windows", "linux", "macos")
# Sets, not tuples: a tuple starting with "powershell" reads as a command line to the Windows-only gate (desk/winonly.py),
# and these are words looked for in a title, never a program to run (main red d1ce8aa8, 2026-12-14).
HINTS = {"windows": frozenset({"powershell", "registry", "winget", "scoop", "windows"}),
         "linux": frozenset({"systemd", "dpkg", "apt ", "debian", "linux"})}


def platform_issues(lines=None):
    """P79.9: -> (bad, unchecked). A line may say `platforms: [windows]` and then must say `platforms_why`; a value that is
    not a system is bad. `unchecked` = lines with no `platforms` whose title hints at one system (a person decides)."""
    lines = load() if lines is None else lines
    bad, unchecked = [], []
    for name, line in sorted(lines.items()):
        line = line or {}
        plats = line.get("platforms")
        if plats is None:
            t = str(line.get("title") or "").lower()
            if any(h in t for hs in HINTS.values() for h in hs):
                unchecked.append(name)
            continue
        if not isinstance(plats, list) or not plats or not set(plats) <= set(SYSTEMS):
            bad.append(f"{name}: platforms must be a list of {', '.join(SYSTEMS)}")
        elif set(plats) != set(SYSTEMS) and not str(line.get("platforms_why") or "").strip():
            bad.append(f"{name}: a single-system line needs platforms_why")
    return bad, unchecked


def platforms_of(name, lines=None):
    """The systems a command line runs on (all three when the line says nothing)."""
    lines = load() if lines is None else lines
    return list((lines.get(name) or {}).get("platforms") or SYSTEMS)
