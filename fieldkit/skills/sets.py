"""fieldkit skills sets: skills load on demand (fieldkit/skills/skillsets.yaml), written into Claude Code's own
skillOverrides setting, plus the user settings this machine never uses (O1; owner 2026-11-30).

    fieldkit skills sets              what would change, changing nothing (exit 1 when something would)
    fieldkit skills sets --apply      write it
    fieldkit skills sets --check      has any agent's startup list grown back? (exit 3; fieldkit skills check)
    fieldkit skills sets --json

Writes only these keys: skillOverrides, permissions.deny (adds, never removes) and the keys under user_settings in
~/.claude/settings.json; in <project>/.claude/settings.local.json it removes the "on" overrides. Overrides the data
does not name are kept. The hooks section is never touched: a write that would change its text is refused. A
project's settings.local.json is kept out of git through the repository's .git/info/exclude (local, never published).
"""
import json
import re
import subprocess
from fieldkit import proc as fkproc
import sys
from pathlib import Path

from ..core import heldfile
from fieldkit.core.settings import load_yaml

DATA = Path(__file__).with_name("skillsets.yaml")


def load(path=DATA):
    return load_yaml(Path(path).read_text(encoding="utf-8")) or {}


def own_skills():
    """Fieldkit's own skill folders for this OS (the installer's view: skills/ and local/skills/)."""
    from . import _installer
    return [s.name for s in _installer().sources()[0]]


def user_overrides(data, own, used=()):
    """{skill: state} for every known skill: the outside state, `on` when always_full or used in the window."""
    full = set(data.get("always_full") or []) | set(used)
    outside = data.get("outside", "name-only")
    known = list(dict.fromkeys(list(own) + list(data.get("others") or [])))
    return {s: "on" if s in full else outside for s in known}


def find_projects(data, home=None):
    """{project name: folder} for every project of the data found under the roots on this machine."""
    home = str(home or Path.home())
    out = {}
    for name in data.get("projects") or {}:
        for root in data.get("roots") or []:
            d = Path(root.replace("~", home, 1) if root.startswith("~") else root) / name
            if d.is_dir():
                out[name] = d
                break
    return out


def _read(path):
    """-> (dict, raw text or '')."""
    try:
        raw = Path(path).read_bytes().decode("utf-8")   # bytes: CRLF stays CRLF (read_text would make it LF)
    except FileNotFoundError:
        return {}, ""
    return (json.loads(raw) if raw.strip() else {}), raw


def _hooks_text(raw):
    """The hooks section's text as written (from its key to the next top-level key), '' when absent."""
    m = re.search(r'\n(?P<i>[ \t]*)"hooks"\s*:', raw)
    if not m:
        return ""
    nxt = re.compile(r'\r?\n' + re.escape(m.group("i")) + r'"[^"]+"\s*:|\r?\n\}')
    end = nxt.search(raw, m.end())
    return raw[m.start(): end.start() if end else len(raw)].rstrip(",\r\n ")


def _dump(d, raw):
    """JSON in the file's own style: 2-space indent, its newline, its trailing newline or none."""
    nl = "\r\n" if "\r\n" in raw else "\n"
    text = json.dumps(d, indent=2, ensure_ascii=False).replace("\n", nl)
    return text + (nl if raw.endswith(("\n",)) or not raw else "")


def merged_user(cur, data, own, used=()):
    new = json.loads(json.dumps(cur))
    for k, v in (data.get("user_settings") or {}).items():
        new[k] = v
    ov = dict(new.get("skillOverrides") or {})
    ov.update(user_overrides(data, own, used))
    new["skillOverrides"] = ov
    deny = list((new.get("permissions") or {}).get("deny") or [])
    deny += [t for t in data.get("deny_tools") or [] if t not in deny]
    if deny:
        new.setdefault("permissions", {})["deny"] = deny
    return new


def merged_project(cur):
    """A project's settings without the "on" entries that would bring full descriptions back."""
    new = json.loads(json.dumps(cur))
    if "skillOverrides" in new:
        new["skillOverrides"] = {k: v for k, v in (new["skillOverrides"] or {}).items() if v != "on"}
    return new


def _exclude(folder):
    """Keep .claude/settings.local.json out of git in the repository holding folder -> what was done."""
    rel = ".claude/settings.local.json"
    if fkproc.run(["git", "-C", str(folder), "rev-parse", "--git-dir"], capture_output=True).returncode:
        return "not a git repository"
    if fkproc.run(["git", "-C", str(folder), "check-ignore", "-q", rel], capture_output=True).returncode == 0:
        return "already ignored"
    r = fkproc.run(["git", "-C", str(folder), "rev-parse", "--git-path", "info/exclude"], capture_output=True,
                       text=True)
    ex = Path(r.stdout.strip())
    if not ex.is_absolute():
        ex = Path(folder) / ex
    ex.parent.mkdir(parents=True, exist_ok=True)
    old = ex.read_text(encoding="utf-8") if ex.is_file() else ""
    ex.write_text(old + ("" if not old or old.endswith("\n") else "\n") + "/" + rel + "\n", encoding="utf-8")
    return f"added to {ex}"


def installed(home):
    root = Path(home) / ".claude" / "skills"
    return sorted(p.parent.name for p in root.rglob("SKILL.md")) if root.is_dir() else []


def plan(data, home=None, own=None, used=None):
    """[(path, current dict, new dict, raw text)] for every settings file the data covers on this machine."""
    home = Path(home or Path.home())
    own = list(dict.fromkeys(own_skills() + installed(home))) if own is None else own
    if used is None:
        from .ondemand import recent
        used = recent(data.get("window_minutes"), home)
    out = []
    user = home / ".claude" / "settings.json"
    cur, raw = _read(user)
    out.append((user, cur, merged_user(cur, data, own, used), raw))
    for _, folder in find_projects(data, home).items():
        f = folder / ".claude" / "settings.local.json"
        cur, raw = _read(f)
        if raw:
            out.append((f, cur, merged_project(cur), raw))
    return out


def apply(rows):
    """Write every changed file -> [(path, what)]; refuses a write that changes the hooks section's text."""
    from ..method import undo
    with undo.record("setting", [r[0] for r in rows if r[2] != r[1]], what="of the Claude skill lists"):
        return _apply(rows)


def _apply(rows):
    done = []
    for path, cur, new, raw in rows:
        if new == cur:
            done.append((path, "current"))
            continue
        text = _dump(new, raw)
        if raw and _hooks_text(raw) != _hooks_text(text):
            done.append((path, "REFUSED: the write would change the hooks section"))
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".fieldkit-tmp")
        tmp.write_bytes(text.encode("utf-8"))
        heldfile.replace_quiet(tmp, path)
        what = "written"
        if path.name == "settings.local.json":
            what += "; " + _exclude(path.parent.parent)
        done.append((path, what))
    return done


def changes(cur, new):
    """Short lines naming what differs."""
    out = []
    for k in sorted(set(cur) | set(new)):
        if cur.get(k) == new.get(k):
            continue
        if k == "skillOverrides":
            a, b = cur.get(k) or {}, new.get(k) or {}
            diff = sorted(s for s in set(a) | set(b) if a.get(s) != b.get(s))
            out.append(f"skillOverrides: {len(diff)} skill(s) -> " + ", ".join(f"{s}={b.get(s)}" for s in diff[:6])
                       + (" ..." if len(diff) > 6 else ""))
        elif k == "permissions":
            added = [t for t in (new.get(k) or {}).get("deny") or [] if t not in (cur.get(k) or {}).get("deny") or []]
            out.append("permissions.deny += " + ", ".join(added))
        else:
            out.append(f"{k}: {cur.get(k)!r} -> {new.get(k)!r}")
    return out


def main(argv=None):
    import argparse
    p = argparse.ArgumentParser(prog="fieldkit skills sets", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--apply", action="store_true", help="write the settings")
    p.add_argument("--check", action="store_true", help="has any agent's startup list grown back? (exit 3)")
    p.add_argument("--json", action="store_true")
    p.add_argument("--data", default=str(DATA), help=argparse.SUPPRESS)
    p.add_argument("--home", help=argparse.SUPPRESS)
    a = p.parse_args(argv)
    if a.check:
        from . import ondemand
        return ondemand.main(["check", "--data", a.data] + (["--home", a.home] if a.home else [])
                             + (["--json"] if a.json else []))
    rows = plan(load(a.data), home=a.home)
    pending = [(path, changes(cur, new)) for path, cur, new, _ in rows if cur != new]
    done = apply(rows) if a.apply else []
    if a.json:
        print(json.dumps({"files": [{"path": str(pth), "changes": ch} for pth, ch in pending],
                          "applied": [{"path": str(pth), "what": w} for pth, w in done]}))
    else:
        for path, ch in pending:
            print(f"{'apply' if a.apply else 'would'}  {path}")
            for line in ch:
                print(f"    {line}")
        for path, w in done:
            print(f"{w:<9} {path}" if w == "current" else f"  -> {w}")
        if not pending:
            print("current: every settings file matches fieldkit/skills/skillsets.yaml")
        print("NEXT: fieldkit cost firstcall --parts (measure the first call)" if a.apply or not pending
              else "NEXT: fieldkit skills sets --apply")
    refused = any(w.startswith("REFUSED") for _, w in done)
    return 1 if refused or (pending and not a.apply) else 0


if __name__ == "__main__":
    raise SystemExit(main())
