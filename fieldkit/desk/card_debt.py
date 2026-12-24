"""The public cards that are not yet complete, as a list that only goes down (plan G8.1).

card_debt.yaml holds, per public card, what it still misses. tests/test_card_debt.py fails when a public card
misses something the list does not hold (a new card cannot be added incomplete) and when a listed item was mended
(remove the line, so the count cannot climb back). Run `python -m fieldkit.desk.card_debt` for the count;
`--write` removes mended items and never adds one.
"""
import sys
from pathlib import Path

import yaml

from ..core import settings
from . import cards as cardmod
from . import registry
from fieldkit.core.settings import load_yaml

FILE = Path(__file__).with_name("card_debt.yaml")
HEADER = ("# Public cards still missing something (plan G8.1). This list only goes down: mend the card, then run\n"
          "# `python -m fieldkit.desk.card_debt --write`. Never add a line by hand.\n")


def example(card):
    """One way to start the tool, from its own entry and required inputs; "" when it has no way to start."""
    words = [str(w) for w in card.get("entry") or []]
    if not words:
        return ""
    for i in card.get("inputs") or []:
        if not i.get("required"):
            continue
        flag, value = i.get("flag"), str(i.get("name") or "value").upper().replace(" ", "_")
        words += [str(flag), value] if flag and str(flag).startswith("-") else [value]
    return " ".join(f'"{w}"' if " " in w else w for w in words)


def missing(card):
    """What a public card still lacks: description, inputs, safety, start, test."""
    out = []
    if not str(card.get("title") or "").strip():
        out.append("description")
    if card.get("inputs") is None:
        out.append("inputs")
    if card.get("safety") in (None, "unknown") or card.get("draft"):
        out.append("safety")
    if not example(card):
        out.append("start")
    if not card.get("tests"):
        out.append("test")
    return out


def current(cards=None, public=None):
    """{card id: [missing items]} for the public, not retired cards that lack something."""
    public = public if public is not None else {t["id"] for t in settings.read_file(registry.REGISTRY)["tools"]}
    cards = cards if cards is not None else cardmod.all_cards()
    return {c["id"]: m for c in cards if c["id"] in public and not c.get("retired") for m in [missing(c)] if m}


def load(path=None):
    p = Path(path or FILE)
    return (load_yaml(p.read_text(encoding="utf-8")) or {}) if p.is_file() else {}


def compare(now, listed):
    """-> (new debt, mended debt), each {id: [items]}."""
    def minus(a, b):
        return {k: left for k, v in a.items() for left in [[i for i in v if i not in b.get(k, [])]] if left}

    return minus(now, listed), minus(listed, now)


def save(debt, path=None):
    body = yaml.safe_dump(debt, sort_keys=True, default_flow_style=None, width=200) if debt else ""
    Path(path or FILE).write_text(HEADER + body, encoding="utf-8", newline="\n")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    now, listed = current(), load()
    if "--write" in argv:
        kept = {k: [i for i in v if i in now.get(k, [])] for k, v in listed.items()}
        save({k: v for k, v in kept.items() if v})
        listed = load()
    new, mended = compare(now, listed)
    print(f"{len(now)} public card(s) incomplete; {len(new)} not on the list, {len(mended)} mended but still listed")
    for k, v in sorted(new.items()):
        print(f"  new: {k}: {', '.join(v)}")
    return 3 if new or mended else 0


if __name__ == "__main__":
    sys.exit(main())
