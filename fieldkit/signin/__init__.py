"""fk signin: list the coding agents installed here and open the sign-in of one (free account), in the user's language.

Offline, no model: a list with numbers; English by default, another language by number (--lang N). The agents and the
words are data (agents.yaml, locales.yaml). Nothing is typed into Fieldkit and no secret is read: --run starts the
agent's own sign-in command and stays out of its way.
"""
from __future__ import annotations

import argparse
import shutil
from fieldkit import proc as fkproc
import sys
from pathlib import Path
from fieldkit.core.settings import load_yaml


HERE = Path(__file__).parent


def _load(name):
    return load_yaml((HERE / name).read_text(encoding="utf-8"))


def agents(which=shutil.which):
    """[{n, id, title, found, login}] in file order; found is the program on PATH or None."""
    out = []
    for i, (aid, a) in enumerate(_load("agents.yaml")["agents"].items(), 1):
        found = next((p for p in a["detect"] if which(p)), None)
        out.append({"n": i, "id": aid, "title": a["title"], "found": found, "login": list(a["login"])})
    return out


def words(lang=1):
    loc = _load("locales.yaml")["locales"]
    if lang not in loc:
        raise ValueError(f"no language number {lang}; have {sorted(loc)}")
    return {**loc[1], **loc[lang]}


def render(rows, lang=1):
    w = words(lang)
    if not any(r["found"] for r in rows):
        return w["none"] + "\n" + w["pick"]
    lines = [w["title"]]
    for r in rows:
        lines.append(f"{r['n']:>3}  {r['title']:<20} {w['installed'] if r['found'] else w['missing']}")
    return "\n".join(lines + [w["pick"]])


def main(argv=None, which=shutil.which, run=fkproc.call):
    ap = argparse.ArgumentParser(prog="fieldkit signin")
    ap.add_argument("number", nargs="?", type=int, help="the agent's number from the list")
    ap.add_argument("--lang", type=int, default=1, help="language number (default 1, English)")
    ap.add_argument("--run", action="store_true", help="start the agent's own sign-in command")
    a = ap.parse_args(argv)
    rows = agents(which)
    try:
        w = words(a.lang)
    except ValueError as e:
        print(e)
        return 2
    if a.number is None:
        print(render(rows, a.lang))
        return 0
    row = next((r for r in rows if r["n"] == a.number), None)
    if row is None or not row["found"]:
        print(render(rows, a.lang))
        return 2
    cmd = [row["found"], *row["login"][1:]]
    print(f"{w['run']}: {' '.join(cmd)}")
    return run(cmd) if a.run else 0


if __name__ == "__main__":
    sys.exit(main())
