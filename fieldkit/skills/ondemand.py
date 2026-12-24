"""fieldkit skills find | load | check: skills loaded when needed, not at startup (owner, 2026-11-30).

    fieldkit skills find WORDS      the matching skills, one line each, from every skill folder on this machine
    fieldkit skills load NAME       the full SKILL.md of one skill, with its folder (relative files resolve there)
    fieldkit skills check [--json]  has any agent's startup list grown back? exit 3 when it has

Data: fieldkit/skills/skillsets.yaml (outside, always_full, window_minutes, stub, stub_dirs). Token figures are
estimates (4 characters per token), not a bill. Read-only, offline.
"""
import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

import yaml

from . import sets
from fieldkit.core.settings import load_yaml

#: folders under the home that hold skills, searched by find and load
HOME_ROOTS = [".claude/skills", ".agents/skills", ".gemini/skills", ".gemini/config/plugins", ".codex/skills",
              ".codex/plugins/cache", ".kiro/skills"]
USED = re.compile(r'"name"\s*:\s*"Skill"\s*,\s*"input"\s*:\s*\{\s*"skill"\s*:\s*"([A-Za-z0-9_:.-]+)"'
                  r'|skills load ([A-Za-z0-9_:.-]*[A-Za-z0-9_-])')
STAMP = re.compile(r'"timestamp"\s*:\s*"([^"]+)"')


def meta(folder):
    """-> (name, description) from the frontmatter; the folder's name and '' when it cannot be read."""
    try:
        text = (Path(folder) / "SKILL.md").read_text(encoding="utf-8", errors="replace")
        m = re.match(r"﻿?---\r?\n(.*?)\r?\n---", text, re.S)
        d = load_yaml(m.group(1)) if m else {}
        return str(d.get("name") or Path(folder).name), " ".join(str(d.get("description") or "").split())
    except (OSError, yaml.YAMLError, AttributeError):
        return Path(folder).name, ""


def repo_folders():
    from . import _installer
    own, third = _installer().sources()
    return own + third


def catalog(home=None, repo=None):
    """{name: (folder, description)}; Fieldkit's own sources win over installed copies."""
    home = Path(home or Path.home())
    folders = list(repo_folders() if repo is None else repo)
    for rel in HOME_ROOTS:
        root = home / rel
        if root.is_dir():
            folders += sorted(p.parent for p in root.rglob("SKILL.md"))
    out = {}
    for f in folders:
        name, desc = meta(f)
        out.setdefault(name, (Path(f), desc))
    return out


def find(words, cat, limit=8):
    terms = [w.lower() for w in words]
    scored = []
    for name, (_, desc) in cat.items():
        score = sum(3 * (t in name.lower()) + (t in desc.lower()) for t in terms)
        if score:
            scored.append((-score, name, desc))
    from ..desk import finder              # the one search first, then every skill that has the words
    first = [x[6:] for x in finder.search(words, "skill") or [] if x[6:] in cat]
    return ([(n, cat[n][1]) for n in first] + [(n, d) for _, n, d in sorted(scored) if n not in first])[:limit]


def _older(raw, since):
    """True when this transcript line carries a time before `since`."""
    at = STAMP.search(raw.decode("utf-8", "replace"))
    try:
        return bool(at) and dt.datetime.fromisoformat(at.group(1).replace("Z", "+00:00")) < since
    except ValueError:
        return False


def _to_since(fh, since, step=1 << 20):
    """Put the open transcript just before `since`: lines are only ever added at the end, so an old line found while
    stepping back means everything before it is old too. A long session's file is 200 MB; its last half hour is 1 or 2."""
    at = fh.seek(0, 2)
    while at > 0:
        at = max(0, at - step)
        fh.seek(at)
        if not at:
            return
        fh.readline()                                    # the block starts inside a line
        for _ in range(20):                              # some lines carry no time: the next ones do
            raw = fh.readline()
            if not raw:
                break
            if _older(raw, since):
                return
        step *= 2


def recent(minutes, home=None, now=None):
    """Skills loaded in the last `minutes`, read from Claude Code's transcripts."""
    root = Path(home or Path.home()) / ".claude" / "projects"
    if not root.is_dir() or not minutes:
        return set()
    now = now or dt.datetime.now(dt.timezone.utc)
    since = now - dt.timedelta(minutes=minutes)
    out = set()
    for f in root.rglob("*.jsonl"):
        try:
            if f.stat().st_mtime < since.timestamp():
                continue
            with f.open("rb") as fh:
                _to_since(fh, since)
                for raw in fh:
                    if b'"Skill"' not in raw and b"skills load" not in raw:      # 1 line in 1,000 goes on to the pattern
                        continue
                    line = raw.decode("utf-8", "replace")
                    hits = USED.findall(line)
                    if not hits:
                        continue
                    at = STAMP.search(line)
                    try:
                        if at and dt.datetime.fromisoformat(at.group(1).replace("Z", "+00:00")) < since:
                            continue
                    except ValueError:
                        pass
                    out.update(a or b for a, b in hits)
        except OSError:
            continue
    return out


def _tokens(chars):
    return (chars + 3) // 4


def check(data=None, home=None, used=None):
    """-> [{"agent", "skills", "tokens", "findings": [...]}] for every agent folder found on this machine."""
    data = sets.load() if data is None else data
    home = Path(home or Path.home())
    used = recent(data.get("window_minutes"), home) if used is None else used
    allowed = set(data.get("always_full") or []) | used
    stub = data.get("stub")
    rows = []
    claude = home / ".claude" / "skills"
    if claude.parent.is_dir():
        try:
            ov = json.loads((claude.parent / "settings.json").read_text(encoding="utf-8")).get("skillOverrides") or {}
        except (OSError, ValueError):
            ov = {}
        here = {}
        for p in sorted(claude.rglob("SKILL.md")) if claude.is_dir() else []:
            here[p.parent.name] = meta(p.parent)[1]
        chars, found = 0, []
        for name in sorted(set(here) | set(data.get("others") or [])):
            state = ov.get(name, "on")
            if state == "on":
                chars += len(name) + len(here.get(name, ""))
                if name not in allowed:
                    found.append(f"{name}: full description at startup")
            elif state == "name-only":
                chars += len(name)
        rows.append({"agent": "claude-code", "skills": len(here), "tokens": _tokens(chars), "findings": found})
    for rel in data.get("stub_dirs") or []:
        root = home / rel
        if not root.parent.is_dir():
            continue
        chars, found, n = 0, [], 0
        for p in sorted(root.glob("*/SKILL.md")):
            name, desc = meta(p.parent)
            n += 1
            chars += len(name) + len(desc)
            if name != stub:
                found.append(f"{name}: a full copy in {rel}")
        rows.append({"agent": rel, "skills": n, "tokens": _tokens(chars), "findings": found})
    return rows


def drift_line(home=None):
    """One line for the prompt hook, '' when nothing grew back."""
    if not any(r["findings"] for r in check(home=home, used=set())):       # nothing to excuse: no transcript is read
        return ""
    bad = [r for r in check(home=home) if r["findings"]]
    if not bad:
        return ""
    return ("SKILL LIST GREW BACK: " + ", ".join(f"{r['agent']} {len(r['findings'])}" for r in bad)
            + " - run: python -m fieldkit skills sets --apply ; python install_skills.py")


def main(argv=None):
    p = argparse.ArgumentParser(prog="fieldkit skills", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("find", help="find skills by plain words")
    f.add_argument("words", nargs="+")
    ld = sub.add_parser("load", help="print one skill in full")
    ld.add_argument("name")
    c = sub.add_parser("check", help="say whether an agent's startup skill list grew again")
    for x in (f, ld, c):
        x.add_argument("--home", help=argparse.SUPPRESS)
        x.add_argument("--json", action="store_true")
    c.add_argument("--data", default=str(sets.DATA), help=argparse.SUPPRESS)
    try:
        a = p.parse_args(argv)
    except SystemExit as e:
        return 0 if e.code == 0 else 2
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if a.cmd == "check":
        rows = check(sets.load(a.data), home=a.home)
        if a.json:
            print(json.dumps({"agents": rows}))
        else:
            for r in rows:
                print(f"{r['agent']:<16} {r['skills']:>3} skill(s), about {r['tokens']} tokens at startup (estimate), "
                      f"{len(r['findings'])} finding(s)")
                for x in r["findings"][:10]:
                    print(f"    {x}")
        return 3 if any(r["findings"] for r in rows) else 0
    cat = catalog(home=a.home)
    if a.cmd == "find":
        hits = find(a.words, cat)
        if a.json:
            print(json.dumps({"skills": [{"name": n, "description": d} for n, d in hits]}))
        else:
            for n, d in hits:
                print(f"{n}: {d[:140]}")
            print("NEXT: fieldkit skills load NAME" if hits else "no skill matches; try other words")
        return 0
    if a.name not in cat:
        print(f"no skill named {a.name}. NEXT: fieldkit skills find WORDS")
        return 1
    folder = cat[a.name][0]
    text = (folder / "SKILL.md").read_text(encoding="utf-8", errors="replace")
    print(json.dumps({"name": a.name, "folder": str(folder), "text": text}) if a.json
          else f"SKILL FOLDER: {folder}\n\n{text}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
