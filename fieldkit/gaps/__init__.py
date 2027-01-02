# Version: 1.0.0 · updated 26-12-14-04-10
"""fieldkit gaps (fk gaps): what this computer has that a fresh install would not (G11.45).

    fieldkit gaps [scan] [--home DIR] [--home-only] [--json]   every hook, skill, rules file, scheduled task, git hook and local key
                                                   on this machine against a fresh install; a gap is anything not listed
                                                   in gaps.yaml `by_design`. Also each lock, hold or switch whose program
                                                   is gone (left.py)
    fieldkit gaps rows [--write]                 a plan row (docs/plan/rows/G11.45-*.md) for each gap that has none,
                                                   and for each roadblock said in a note (roadblock.py)
    fieldkit gaps install [--home DIR]           fit what is missing through `fieldkit portable apply`
Exit 0 no gap, 3 gaps, 1 error, 2 bad usage.

Plain words: it is the packing list for moving house. Everything in the old flat that the new flat would not have is
either on the "mine, on purpose" list or becomes a job. CI runs it in an empty home (no gap may exist there), and the
keeper runs it once a day on the owner's computers (rule `gaps`), writing each new gap as a plan row.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
from pathlib import Path


from .. import proc as fkproc
from fieldkit.core.settings import load_yaml
from fieldkit.hookd import hookline

ROOT = Path(__file__).resolve().parents[2]
DESIGN = Path(__file__).with_name("gaps.yaml")
ROWS = ROOT / "docs" / "plan" / "rows"


def by_design():
    return (load_yaml(DESIGN.read_text(encoding="utf-8")) or {}).get("by_design", {})


def _ok(kind, word, bd):
    """Is `word` named by design for `kind`? (a '*' entry covers the whole kind)"""
    table = bd.get(kind) or {}
    return "*" in table or any(re.search(rf"(?<![\w-]){re.escape(str(k))}(?![\w-])", word, re.I) for k in table)


def _gap(kind, key, what, fix):
    h = hashlib.sha1(f"{kind}:{key}".encode()).hexdigest()[:6]
    slug = re.sub(r"[^a-z0-9]+", "-", f"{kind}-{key}".lower()).strip("-")[:40]
    return {"id": f"G11.45-{slug}-{h}", "kind": kind, "key": key, "what": what, "fix": fix}


def main_checkout():
    """The checkout whose git-ignored files (fieldkit.local.json, local/) are the machine's own: a worktree's parent."""
    r = fkproc.run(["git", "rev-parse", "--git-common-dir"], capture_output=True, text=True, cwd=str(ROOT))
    p = Path(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip() else None
    if p is None:
        return ROOT
    p = p if p.is_absolute() else (ROOT / p)
    return p.resolve().parent


def known_modules():
    """Command words of every hook a fresh install writes (from the installer's own constants)."""
    from ..autopilot import room
    words = {"gorilla-hook", "fieldkit.autopilot.toolrouter", "fieldkit.autopilot.room", "fieldkit.tokens.rotate", "fieldkit.zero.anchor"}
    words |= {v[1] for v in room.EXTRA_HOOKS.values()}
    if _installers_wire_voice():
        words.add("voice hook --event")
    return words


def _installers_wire_voice():
    """Do both installers put the calm voice hook in? (An installed wheel has no installer files: nothing to judge.)"""
    found = [ROOT / n for n in ("install.ps1", "install.sh") if (ROOT / n).is_file()]
    return all("voice wire" in f.read_text(encoding="utf-8", errors="replace") for f in found)


def _commands(node):
    """Every `command` string in an agent's hook file, whatever shape the agent uses."""
    if isinstance(node, dict):
        if isinstance(node.get("command"), str):
            yield node["command"]
        node = list(node.values())
    if isinstance(node, list):
        for x in node:
            yield from _commands(x)


def scan_voice(home):
    """A bare speech hook in any agent's hook file (voice/hook.yaml `wiring`): the installer puts in the calm voice
    instead, so it exists on this computer only. No by_design entry silences it."""
    from ..voice import hook as vh
    d, out = vh.data(), []
    bare = re.compile("|".join(d["bare_speech"]), re.I)
    env = None if home == Path.home() else {}
    for agent, w in d["wiring"].items():
        p = (vh.agent_home(w, env, home) if env is None else home / w["dir"]) / w["file"]
        for f in sorted(p.parent.glob("*.json")) if w["format"] == "kiro" else [p]:
            try:
                conf = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            for cmd in _commands(conf):
                if bare.search(cmd):
                    out.append(_gap("voice", f"{agent}-{f.name}", f"{agent} still has a bare speech hook in {f.name}: {cmd[:90]}",
                                    "run `fk voice wire` (fk undo takes it back)"))
    return out


def scan_hooks(home, bd):
    from ..voice import hook as vh
    mods, out = known_modules(), []
    bare = re.compile("|".join(vh.data()["bare_speech"]), re.I)
    for agent, rel in (("claude", ".claude/settings.json"), ("gemini", ".gemini/settings.json")):
        try:
            data = json.loads((home / rel).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for ev, groups in (data.get("hooks") or {}).items():
            for g in groups if isinstance(groups, list) else []:
                for h in g.get("hooks", []):
                    cmd = hookline.line(h)
                    if bare.search(cmd) or any(m in cmd for m in mods) or _ok("hook", cmd, bd):   # speech: scan_voice
                        continue
                    word = re.sub(r"^.*?(-m\s+)?(fieldkit[\w. -]*?)\s*(--|$).*", r"\2", cmd) if "fieldkit" in cmd else Path(cmd.strip('" ').split('"')[0].split(" ")[0]).name
                    out.append(_gap("hook", f"{agent}-{ev}-{word}".strip(), f"{agent} {ev} hook: {cmd[:90]}",
                                    "write it into the installer (room.EXTRA_HOOKS) with a doctor check, or name it in gaps.yaml by_design with a reason"))
    return out


OPENCODE_DIRS = (".gorilla-opencode/plugins", ".config/opencode/plugins", ".kiro/hooks", ".codex/hooks")

def scan_opencode(home, bd):
    """Gorilla OpenCode plugins and Codex/Kiro native hooks: the repository ships none, so each one found is a gap."""
    out = []
    for rel in OPENCODE_DIRS:
        d = home / rel
        if not d.is_dir():
            continue
        for f in sorted(p for p in d.iterdir() if p.is_file()):
            if _ok("plugin", f.name, bd):
                continue
            out.append(_gap("plugin", f"{rel.strip('.').split('/')[0]}-{f.name}", f"~/{rel}/{f.name} is on this computer, not in the repository",
                            "ship it from the repository through the installer, or name it in gaps.yaml by_design with a reason"))
    return out

def repo_skill_names():
    names = {p.name for p in (ROOT / "skills").iterdir() if p.is_dir()} if (ROOT / "skills").is_dir() else set()
    tp = ROOT / "third_party" / "anthropic-skills" / "skills"
    if tp.is_dir():
        names |= {p.name for p in tp.iterdir() if p.is_dir()}
    return names


def scan_skills(home, bd):
    d = home / ".claude" / "skills"
    if not d.is_dir():
        return []
    have = {p.name for p in d.iterdir() if p.is_dir()}
    want = repo_skill_names()
    out = [_gap("skill", n, f"skill {n} is in ~/.claude/skills but not in the repository (skills/ or third_party)",
                "move it into skills/ (with its test) so install_skills.py ships it, or name it in gaps.yaml by_design")
           for n in sorted(have - want) if not _ok("skill", n, bd)]
    return out


def scan_rules(home, bd):
    from .. import rules
    out = []
    for x in rules.check(ROOT, home):
        if x.get("kind") == "hooks" or x.get("missing") or x.get("ok") or not x.get("problems"):
            continue
        out.append(_gap("rules", Path(x["path"]).name, f"{x['path']}: {x['problems'][0]}",
                        "run fieldkit rules install (rewrites the core block; rules sync only compares hashes), and put anything "
                        "the file holds that rules/rules.yaml lacks into rules.yaml"))
    return out


def scan_local(bd):
    out, mc = [], main_checkout()
    ex = ROOT / "fieldkit.local.example.json"
    loc = mc / "fieldkit.local.json"
    try:
        have = set(json.loads(loc.read_text(encoding="utf-8")))
        want = set(json.loads(ex.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        have, want = set(), set()
    out += [_gap("local_key", k, f"fieldkit.local.json key `{k}` is not in fieldkit.local.example.json",
                 "add the key (empty value) to the example and a line to INSTALL.md, or leave it by design")
            for k in sorted(have - want) if not _ok("local_key", k, bd)]
    ld = mc / "local"
    if ld.is_dir():
        out += [_gap("local_dir", p.name, f"local/{p.name} exists only on this machine",
                     "if it is a tool others need, move it into fieldkit/ with a card and test")
                for p in sorted(ld.iterdir()) if not p.name.startswith(".") and not _ok("local_dir", p.name, bd)]
    return out


def _tasks():
    if sys.platform == "win32":
        r = fkproc.run(["schtasks", "/query", "/fo", "csv", "/nh"], capture_output=True, text=True, errors="replace")
        return [ln.split('","')[0].strip('"').lstrip("\\") for ln in r.stdout.splitlines()] if r.returncode == 0 else []
    if sys.platform == "darwin":
        d = Path.home() / "Library" / "LaunchAgents"
        return [p.name for p in d.glob("*.plist")] if d.is_dir() else []
    r = fkproc.run(["systemctl", "--user", "list-unit-files", "--no-legend", "--type=timer,service"], capture_output=True, text=True, errors="replace") \
        if shutil.which("systemctl") else None
    return [ln.split()[0] for ln in r.stdout.splitlines() if ln.split()] if r is not None and r.returncode == 0 else []


def scan_tasks(bd):
    from . import system
    fresh = system.task_names()                              # what `fieldkit portable apply --machine` puts in
    out = []
    for t in sorted(set(_tasks())):
        if re.search(r"fieldkit|gorilla", t, re.I) \
                and not system.delivered_task(t, fresh) and not _ok("task", t, bd):
            out.append(_gap("task", t, f"scheduled task `{t}` exists here; no new computer gets it",
                            "set it up through an item of fieldkit/portable/manifest.yaml, or name it under its `left_out` with the reason"))
    return out


def scan_git_hooks(bd):
    """Hook files sitting in a Gorilla repository's .git/hooks that no tracked file puts there."""
    out = []
    base = main_checkout().parent
    names = []
    try:
        names = [x.strip() for x in (base / "repos.txt").read_text(encoding="utf-8").splitlines() if x.strip()]
    except OSError:
        pass
    for d in [main_checkout()] + [base / n for n in names]:
        hd = d / ".git" / "hooks"
        if not hd.is_dir():
            continue
        for f in sorted(hd.iterdir()):
            if f.suffix == ".sample" or _ok("repo_hook", f.name, bd):
                continue
            out.append(_gap("repo_hook", f"{d.name}-{f.name}", f"{d.name}/.git/hooks/{f.name} is not in a clone's tracked files",
                            "track it in the repository's hooks/ (with `git config core.hooksPath hooks` in INSTALL.md) or drop it"))
    return out


def scan_memory(home, bd):
    """A lesson an agent keeps only in its own notes about this project: a fresh install never learns it (P76). Claude
    Code keeps one folder of notes for each project, named after the project's path; the agents without such a folder
    have nothing to read here."""
    from .. import memory_trace
    notes = home / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(main_checkout())) / "memory"
    return [_gap("memory", n, f"the note `{n}` in the agent's memory has no line in rules/memory_trace.yaml",
                 "put the lesson into a rule, a check or a tool, then name that place in rules/memory_trace.yaml")
            for n in memory_trace.untraced(notes) if not _ok("memory", n, bd)]


def scan_left(bd):
    """A lock, a hold or a switch whose program is gone: it was never let go (left.py)."""
    from . import left
    return _left_gaps(left.look(), bd)


def _left_gaps(found, bd):
    return [_gap("left_hold", name, f"`{name}` was never let go: {why}",
                 "make the tool that took it let go on proof that its program is gone, or name it in gaps.yaml by_design")
            for name, why in found if not _ok("left_hold", name, bd)]


def _registered(bd):
    from . import system
    return system.scan_startup(bd) + system.scan_menus(bd) + system.scan_programs(bd)


def scan(home=None, bd=None, home_only=False):
    home, bd = Path(home or Path.home()), bd if bd is not None else by_design()
    seen, out = set(), []
    machine = [] if home_only else scan_local(bd) + scan_tasks(bd) + scan_git_hooks(bd) + scan_left(bd) + _registered(bd)
    for g in (scan_voice(home) + scan_hooks(home, bd) + scan_skills(home, bd) + scan_rules(home, bd) + scan_opencode(home, bd)
              + scan_memory(home, bd) + machine):
        if g["id"] not in seen:                       # the same fault twice is one row
            seen.add(g["id"])
            out.append(g)
    return out


def row_text(g):
    return (f"---\nstate: OPEN (found by fk gaps, NOT started)\nplan: docs/P53-ACTION-PLAN.md\n---\n"
            f"{g['id']}: this computer has a {g['kind'].replace('_', ' ')} a fresh install would not | fk gaps | {g['what']}. Fix: {g['fix']}\n")


def rows_here(cwd=None):
    """-> the plan rows of the Fieldkit checkout the caller stands in, else this program's own. 2026-12-24: a job in its
    worktree ran `fieldkit gaps rows --write`; the row landed beside the program, in the installed copy, three times."""
    here = Path(cwd or Path.cwd()).resolve()
    return next((d / "docs" / "plan" / "rows" for d in (here, *here.parents)
                 if (d / "fieldkit" / "gaps" / "__init__.py").is_file()), ROWS)


def _parked(g):
    """True when the park switch is on: the gap is parked as an idea, not written as a row (P171)."""
    from .. import parkswitch
    return bool(parkswitch.hold(g["id"], row_text(g)))


def rows(gaps, write=False, folder=None):
    """-> the gaps that have no row yet in `folder`; with write, their files are created (never overwritten)."""
    folder = folder or ROWS
    new = [g for g in gaps if not (folder / f"{g['id']}.md").exists()]
    if write:
        new = [g for g in new if g.get("row") or not _parked(g)]      # a row already written here is on the list
        folder.mkdir(parents=True, exist_ok=True)
        for g in new:
            (folder / f"{g['id']}.md").write_text(public_text(g.get("row") or row_text(g)), encoding="utf-8")
    return new


def public_text(text, home=None):
    """A tracked row is published: the person's home folder becomes ~ (2026-12-14: rows carried C:\\Users\\NAME and the
    privacy scan stopped the push)."""
    h = str(Path(home) if home else Path.home())
    for form in {h, h.replace("\\", "/"), h.replace("/", "\\")}:
        if len(form) > 3:
            text = text.replace(form, "~")
    return text


def close_gone(state_dir, live):
    """Move every row file in `state_dir`/rows/ whose gap is not in `live` (the ids the look found) to
    `state_dir`/closed/. Moved, never deleted: the proof is the look itself, and a gap that comes back is written as
    a new row. -> the ids moved."""
    from ..core import heldfile
    d, out = Path(state_dir), []
    for f in sorted((d / "rows").glob("*.md")):
        if f.stem not in live:
            (d / "closed").mkdir(exist_ok=True)
            heldfile.replace_quiet(f, d / "closed" / f.name)
            out.append(f.stem)
    return out


#: the looks that can find a gap of a kind (the first words of its row's name); each takes (home, by_design)
LOOKS = {"voice": [lambda home, bd: scan_voice(home)], "hook": [scan_hooks, scan_opencode], "plugin": [scan_opencode],
         "skill": [scan_skills], "rules": [scan_rules], "memory": [scan_memory],
         "local-dir": [lambda home, bd: scan_local(bd)], "local-key": [lambda home, bd: scan_local(bd)],
         "task": [lambda home, bd: scan_tasks(bd)], "repo-hook": [lambda home, bd: scan_git_hooks(bd)],
         "left-hold": [lambda home, bd: scan_left(bd)],
         **dict.fromkeys(("startup", "menu", "program"), [lambda home, bd: _registered(bd)])}


def close_repaired(state_dir, ids, home=None, looks=None):
    """Asked just before a job is paid for the gap rows `ids`: only the looks that can find them run (0.05 s for a note,
    the whole scan is 2.6 s of processor). -> the ids whose gap is gone; their row files are moved to closed/."""
    home, bd, looks = Path(home or Path.home()), by_design(), LOOKS if looks is None else looks
    of = {i: k for i in ids for k in looks if i.startswith(f"G11.45-{k}-")}      # a kind nobody can look for stays open
    known, live = set(of), set()
    for look in {f for k in set(of.values()) for f in looks[k]}:
        live |= {g["id"] for g in look(home, bd)}
    gone = known - live
    here = {f.stem for f in (Path(state_dir) / "rows").glob("*.md")}
    close_gone(state_dir, here - gone)
    return sorted(gone)


def due(state_dir, now=None, every_h=24):
    """True when the once-a-day look has not ended in the last `every_h` hours. One small file is read."""
    import time
    now = time.time() if now is None else now
    try:
        last = json.loads((Path(state_dir) / "stamp.json").read_text(encoding="utf-8")).get("at", 0)
        if now - last < every_h * 3600:
            return False
    except (OSError, ValueError):
        pass
    return True


def daily(state_dir, now=None, every_h=24, home=None):
    """The keeper's once-a-day look: scan, and put each gap with no row yet in `state_dir`/rows/ (untracked, so a checkout
    stays clean; `fieldkit gaps rows --write` in a worktree turns them into tracked rows). Never deletes anything.
    A row file here whose gap the look no longer finds is moved to `state_dir`/closed/ (G18.113: such a file stayed an
    open plan row for good, and jobs were started on it though the gap was gone).
    Inside a keeper round the looks go on over the rounds (turns.py); the rows are written in the round that ends them.
    -> the ids written this time ([] when it ran less than every_h ago, or when looks are left for the next round)."""
    import time
    from . import turns
    now = time.time() if now is None else now
    if not due(state_dir, now, every_h):
        return []
    d = Path(state_dir)
    d.mkdir(parents=True, exist_ok=True)
    (d / "rows").mkdir(exist_ok=True)
    found = turns.look(d, now, home)
    if found is None:
        return []
    from . import roadblock                           # no look finds a roadblock: it stays until main tracks its row
    closed = close_gone(d, {g["id"] for g in found + roadblock.waiting(d / "rows")})
    new = [g for g in found if not (ROWS / f"{g['id']}.md").exists() and not (d / "rows" / f"{g['id']}.md").exists()
           and not _parked(g)]
    for g in new:
        (d / "rows" / f"{g['id']}.md").write_text(public_text(row_text(g), home), encoding="utf-8")   # a job copies it into git
    (d / "stamp.json").write_text(json.dumps({"at": now, "gaps": len(new), "closed": closed}), encoding="utf-8")
    turns.forget(d)
    return [g["id"] for g in new]


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv.pop(0) if argv and argv[0] in ("scan", "rows", "install") else "scan"
    ap = argparse.ArgumentParser(prog="fieldkit gaps")
    ap.add_argument("--home")
    ap.add_argument("--home-only", action="store_true", help="skip the machine items (CI: an empty home)")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    home = Path(a.home) if a.home else Path.home()
    if cmd == "install":
        from .. import portable
        return portable.main(["apply", "--home", str(home)])
    gaps = scan(home, home_only=a.home_only)
    if cmd == "rows":
        folder = rows_here()
        from . import roadblock
        new = rows(gaps + roadblock.waiting(), a.write, folder)
        print(json.dumps(new, indent=1) if a.json else "\n".join(f"  {'wrote' if a.write else 'would write'} {g['id']}.md" for g in new))
        print(f"GAPS ROWS: {len(new)} new of {len(gaps)} gaps, in {folder}")
        return 0
    if a.json:
        print(json.dumps(gaps, indent=1))
    else:
        for g in gaps:
            print(f"  [GAP] {g['kind']:<10} {g['what']}\n        fix: {g['fix']}")
    print("GAPS: OK (a fresh install gets everything this computer has, or it is named by design)" if not gaps
          else f"GAPS: {len(gaps)} gap(s)\nNEXT: fieldkit gaps rows --write")
    return 3 if gaps else 0


if __name__ == "__main__":
    raise SystemExit(main())
