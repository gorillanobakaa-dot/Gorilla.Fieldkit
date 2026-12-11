"""`fieldkit integration fix` (`fk integrate`): write the missing pieces the check names, the same way every time.

    2-skill      the name `fieldkit NAME` in skills/fieldkit-tools/SKILL.md
    3-help       one CARD_COMMANDS entry in fieldkit/cli.py, so `fieldkit NAME` runs the card and --help lists it
    5-platforms  platforms_why on the card, from words a person or a model wrote (--why ID=TEXT)
    then         cmdtree.json and aliases_generated.yaml are written again (the alias)

Nothing else is guessed: every gap left is printed. The check itself is not touched."""
import json
import re
import sys
from pathlib import Path

from fieldkit import proc as fkproc

from . import core

SKILL = "skills/fieldkit-tools/SKILL.md"
CLI = "fieldkit/cli.py"
CARDS = "fieldkit/desk/tools.yaml"
HEAD = "## Tools by command (written by `fk integrate`)"
MARK = "CARD_COMMANDS = {\n"


def _plain(text):
    return " ".join(str(text or "").split())


def _read(root, rel):
    p = Path(root) / rel
    return p.read_text(encoding="utf-8") if p.is_file() else None


def _write(root, rel, text):
    (Path(root) / rel).write_text(text, encoding="utf-8", newline="\n")


def add_skill_lines(root, rows):
    """rows: {command: title} -> the commands written. Names only, many to a line: a skill has a size limit, and
    `fieldkit cards show NAME` says what each does."""
    text = _read(root, SKILL)
    if text is None or not rows:
        return []
    head, _, old = text.partition(f"\n{HEAD}\n")
    names = sorted(set(re.findall(r"`fieldkit ([\w.-]+)`", old)) | set(rows))
    lines = [""]
    for n in names:
        word = f"`fieldkit {n}` "
        if lines[-1] and len(lines[-1]) + len(word) > 118:
            lines.append("")
        lines[-1] += word
    _write(root, SKILL, head.rstrip("\n") + f"\n\n{HEAD}\n\n" + "".join(x.rstrip() + "\n" for x in lines))
    return sorted(rows)


def real_commands(root):
    """-> the top-level command words of the repository's command tree, or None when it has none."""
    text = _read(root, "fieldkit/core/cmdtree.json")
    return None if text is None else set(json.loads(text).get("v") or {})


def add_help_entries(root, rows):
    text = _read(root, CLI)
    if text is None or MARK not in text or not rows:
        return []
    new = "".join(f"    {c!r}: {_plain(t)!r},\n".replace("'" + c + "'", '"' + c + '"', 1)
                  for c, t in sorted(rows.items()) if f'"{c}":' not in text)
    _write(root, CLI, text.replace(MARK, MARK + new, 1))
    return sorted(rows)


def add_platforms_why(root, whys):
    """whys: {card id: the reason in plain words} -> the ids written (each after the card's `- id:` line)."""
    text = _read(root, CARDS)
    done = []
    for cid, why in sorted(whys.items()):
        m = re.search(rf"^- id: {re.escape(cid)}[ \t]*\n", text or "", re.M)
        if not m or not _plain(why):
            continue
        quoted = '"' + _plain(why).replace("\\", "\\\\").replace('"', '\\"') + '"'
        text = text[:m.end()] + f"  platforms_why: {quoted}\n" + text[m.end():]
        done.append(cid)
    if done:
        _write(root, CARDS, text)
    return done


def regenerate(root, run=fkproc.run):
    for args in (["fieldkit.core.cmdtree", "write"], ["fieldkit.aliases", "--generate"],
                 ["fieldkit.core.platform_gate", "--write"]):
        r = run([sys.executable, "-m", *args], cwd=str(root), capture_output=True, text=True, timeout=600)
        if r.returncode:
            return f"{args[0]} failed (exit {r.returncode}): {(r.stderr or r.stdout).strip()[-300:]}"
    return ""


def fix(root, base=None, whys=None, regen=regenerate):
    """-> {"ok", "wrote": {surface: [names]}, "left": [gap lines], "error"}"""
    r = core.run_check(root, base)
    if r.get("error"):
        return {"ok": False, "error": r["error"], "wrote": {}, "left": []}
    cards = core.load_cards(core.Repo(root), CARDS)
    skill, helps, plats = {}, {}, {}
    for g in r["gaps"]:
        card = cards.get(g["capability"]) if g["kind"] == "tool" else None
        if card is None:
            continue
        command, title = core.card_command(card), card.get("title") or g["capability"]
        if g["surface"] == "2-skill":
            skill[command] = title
        elif g["surface"] == "3-help":
            helps[command] = title
        elif g["surface"] == "5-platforms" and (whys or {}).get(g["capability"]):
            plats[g["capability"]] = whys[g["capability"]]
    known = real_commands(root)
    if known is not None:                 # a skill never names a command that does not exist: the gap stays listed
        skill = {c: t for c, t in skill.items() if c in known or c in helps}
    wrote = {"2-skill": add_skill_lines(root, skill), "3-help": add_help_entries(root, helps),
             "5-platforms": add_platforms_why(root, plats)}
    error = regen(root) if any(wrote.values()) else ""
    after = core.run_check(root, base)
    left = [f"GAP {g['kind']}:{g['capability']} [{g['surface']}] {g['what']} -> fix {g['fix']}" for g in after["gaps"]]
    return {"ok": not left and not error, "wrote": wrote, "left": left, "error": error}
