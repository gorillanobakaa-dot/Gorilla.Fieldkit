"""One harness per card (G9.2, owner 2026-12-09): every card's `harness` names the job it does (github, firefox,
kernel, gorilla-opencode, windows, network, thermal, ...), written from ONE data file, fieldkit/desk/domains.yaml.

    python -m fieldkit.desk.harnesses                    the harnesses and how many cards each holds
    python -m fieldkit.desk.harnesses NAME               the cards of one harness
    python -m fieldkit.desk.harnesses --check            exit 3 when a card's harness is not its domain (the CI gate)
    python -m fieldkit.desk.harnesses --write            write each card's harness from domains.yaml
    --file PATH (repeatable): the card files (default: fieldkit/desk/tools.yaml, and local/tools.yaml when present)

Only the `harness:` line of each card changes; comments, order and every other line stay as they are. The same on
Windows and Linux; nothing is started, nothing goes online.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path


from . import cards
from fieldkit.core.settings import load_yaml

CARD = re.compile(r"^- id:", re.M)            # a card starts at column 0 in tools.yaml and local/tools.yaml
HARNESS = re.compile(r"^(  harness:[ \t]*)[^\s#]*", re.M)    # the value only: a comment after it stays


def problems(tools: list) -> list:
    """-> [{id, harness, domain}] for every card whose `harness` is not the domain domains.yaml gives it, or that no
    rule places (domain "other"). Empty = every card names the job it does."""
    out = []
    for t in tools:
        if t.get("retired"):
            continue
        want = cards.domain(t)
        if want == "other" or t.get("harness") != want:
            out.append({"id": t.get("id"), "harness": t.get("harness"), "domain": want})
    return out


def counts(tools: list) -> dict:
    """-> {harness: cards}, sorted by name, from the domain of each card (so it agrees with the catalogue)."""
    n: dict = {}
    for t in tools:
        if not t.get("retired"):
            d = cards.domain(t)
            n[d] = n.get(d, 0) + 1
    return dict(sorted(n.items()))


def rewrite(path: Path, write: bool = False) -> dict:
    """Set the `harness:` line of every card in a tools.yaml-shaped file to its domain. -> {file, cards, changed:
    {"old -> new": n}, written}. Refused (ok False) when the cards in the text and in the YAML do not line up."""
    text = Path(path).read_text(encoding="utf-8")
    tools = (load_yaml(text) or {}).get("tools") or []
    starts = [m.start() for m in CARD.finditer(text)]
    if len(starts) != len(tools):
        return {"ok": False, "file": str(path), "why": f"{len(starts)} card lines but {len(tools)} cards in the YAML"}
    starts.append(len(text))
    pieces, changed = [text[:starts[0]]], {}
    for i, t in enumerate(tools):
        block = text[starts[i]:starts[i + 1]]
        want = cards.domain(t)
        if want != "other" and t.get("harness") != want:
            block, n = HARNESS.subn(lambda m: m.group(1) + want, block, count=1)
            if not n:                                 # a card with no harness line gets one under its id
                first = block.find("\n") + 1 or len(block)
                block = block[:first] + f"  harness: {want}\n" + block[first:]
            key = f"{t.get('harness')} -> {want}"
            changed[key] = changed.get(key, 0) + 1
        pieces.append(block)
    new = "".join(pieces)
    if write and new != text:
        Path(path).write_bytes(new.encode("utf-8"))   # LF kept as it was, on Windows too
    return {"ok": True, "file": str(path), "cards": len(tools), "changed": dict(sorted(changed.items())),
            "written": bool(write and new != text)}


def card_files(files=None) -> list:
    from . import registry
    if files:
        return [Path(f) for f in files]
    return [registry.REGISTRY] + ([registry.LOCAL_REGISTRY] if registry.LOCAL_REGISTRY.is_file() else [])


def load(files) -> list:
    out = []
    for f in files:
        out += (load_yaml(Path(f).read_text(encoding="utf-8")) or {}).get("tools") or []
    return out


def lines(by: dict, name: str = "", tools=None) -> list:
    """The harness list a person reads: one line each, its title and count; with a name, that harness's cards."""
    if name:
        rows = [t for t in tools or [] if cards.domain(t) == name and not t.get("retired")]
        return ([f"{t['id']:<34} {t.get('title', '')}" for t in sorted(rows, key=lambda t: t["id"])]
                + [f"{len(rows)} card(s) in {name}" + ("" if rows else f"; the harnesses: {', '.join(by)}")])
    titles = cards.domains()
    return ([f"{d:<18} {n:>5}  {(titles.get(d) or {}).get('title', 'no rule places these')}" for d, n in by.items()]
            + [f"{sum(by.values())} card(s) in {len(by)} harness(es)", "NEXT: fieldkit find --harness NAME"])


def main(argv=None) -> int:
    import argparse
    p = argparse.ArgumentParser(prog="python -m fieldkit.desk.harnesses", description=__doc__.split("\n\n")[0])
    p.add_argument("name", nargs="?", default="", help="one harness: list its cards")
    p.add_argument("--file", action="append", help="a card file (default: tools.yaml, and local/tools.yaml)")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true", help="exit 3 when a card's harness is not its domain")
    g.add_argument("--write", action="store_true", help="write each card's harness from domains.yaml")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    files = card_files(a.file)
    if a.write:
        reps = [rewrite(f, write=True) for f in files]
        if a.json:
            print(json.dumps(reps))
        for r in reps if not a.json else []:
            if not r["ok"]:
                print(f"REFUSED {r['file']}: {r['why']}")
                continue
            moved = sum(r["changed"].values())
            print(f"{r['file']}: {moved} of {r['cards']} card(s) {'rewritten' if r['written'] else 'already right'}"
                  + "".join(f"\n  {k}: {n}" for k, n in r["changed"].items()))
        return 0 if all(r["ok"] for r in reps) else 1
    tools = load(files)
    if a.check:
        bad = problems(tools)
        if a.json:
            print(json.dumps({"ok": not bad, "cards": len(tools), "problems": bad}))
        else:
            for b in bad[:40]:
                print(f"NO DOMAIN HARNESS {b['id']}: harness {b['harness']!r}, domains.yaml says {b['domain']!r}")
            print(f"{len(tools)} card(s), {len(bad)} without their domain harness"
                  + ("\nNEXT: add a rule to fieldkit/desk/domains.yaml, then python -m fieldkit.desk.harnesses --write"
                     if bad else ""))
        return 3 if bad else 0
    by = counts(tools)
    if a.json:
        print(json.dumps({"harnesses": by} if not a.name else
                         {"harness": a.name, "cards": sorted(t["id"] for t in tools if cards.domain(t) == a.name)}))
    else:
        print("\n".join(lines(by, a.name, tools)))
    return 0 if not a.name or by.get(a.name) else 3


if __name__ == "__main__":
    sys.exit(main())
