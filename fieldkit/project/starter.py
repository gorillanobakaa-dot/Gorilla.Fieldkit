"""The project starter kit (G12.6): a new project gets its goal, vision and plan files at once, and an empty vision is a finding.

    fk new NAME [--public|--private] [--lang L] [--goal WORDS]   create the folder with every file (never overwrites)
    fk project [PATH]                                            list missing or empty files; an EMPTY vision is a finding
    fk project draft [PATH]                                      write a DRAFT vision from the folder (confirmed: false)
    fk project fix [PATH]                                        add only the missing files, draft the vision
    fk project interview                                         the short interview questions (a SessionStart hook asks them)
    --json                                                       any verb: the result as data

Files are data: fieldkit/project/templates/*.yaml (id, path, purpose, read_by, public_only, body). Pure parts first
(plan, render, findings); only new/fix/draft write, and only files that do not exist. LONG HORIZON: no timer, no
network; an unattended run never waits on the interview, it writes a draft.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

from .. import proc as fkproc
from fieldkit.core.settings import load_yaml

HERE = Path(__file__).parent
FIELDKIT_ROOT = HERE.parent.parent
ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
VISION_YAML = "vision.yaml"
VISION_MD = "docs/VISION.md"
PLACEHOLDER_GOAL = "(write the goal in one sentence)"


def templates():
    """-> every template dict, sorted by id."""
    return [load_yaml(p.read_text(encoding="utf-8")) for p in sorted((HERE / "templates").glob("*.yaml"))]


def interview():
    return load_yaml((HERE / "interview.yaml").read_text(encoding="utf-8"))


def plan(public=False):
    """-> the templates a project of this kind gets (the code of conduct is for public repositories only)."""
    return [t for t in templates() if public or not t.get("public_only")]


def render(t, name, goal="", owner="the project authors", year=None):
    """-> the file text. A plain replace, so braces in a body (an .editorconfig glob) stay as written."""
    body = t["body"]
    if t.get("copy_from"):
        src = FIELDKIT_ROOT / t["copy_from"]
        if src.is_file():
            body = src.read_text(encoding="utf-8")
    for k, v in (("{name}", name), ("{goal}", goal or PLACEHOLDER_GOAL), ("{owner}", owner),
                 ("{year}", str(year or datetime.date.today().year))):
        body = body.replace(k, v)
    return body


def _vision_state(folder):
    """-> (state, why): state is 'missing' | 'empty' | 'draft' | 'confirmed'."""
    vy = folder / VISION_YAML
    if not vy.is_file():
        return "missing", f"{VISION_YAML} does not exist"
    try:
        d = load_yaml(vy.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        return "empty", f"{VISION_YAML} is not valid YAML"
    if not isinstance(d, dict):
        return "empty", f"{VISION_YAML} is not a mapping"
    goal = str(d.get("goal") or "").strip()
    if not goal or goal == PLACEHOLDER_GOAL:
        return "empty", "the goal is empty"
    md = folder / VISION_MD
    if md.is_file():
        text = md.read_text(encoding="utf-8")
        real = [ln for ln in text.splitlines() if ln.strip() and not ln.startswith("#") and not ln.startswith("STATUS:")]
        if not real:
            return "empty", f"{VISION_MD} has no text"
    return ("confirmed" if d.get("confirmed") is True else "draft"), ""


STARTING = "STATUS: starting text"


def _unwritten(folder):
    """-> a finding for each two-track document that still says it is starting text."""
    out = []
    for rel in ("docs/FOR-EVERYONE.md", "docs/FOR-DEVELOPERS.md"):
        p = Path(folder) / rel
        if p.is_file() and STARTING in p.read_text(encoding="utf-8", errors="replace"):
            out.append(f"not written: {rel} still says `{STARTING}`; fill it, then delete that line")
    return out


def check(folder, public=False, written=False):
    """-> {"missing": [...], "empty": [...], "vision": state, "findings": [text]}. Pure read. `written` (G19.203): a
    two-track document that still says it is starting text is a finding."""
    folder = Path(folder)
    missing, empty = [], []
    for t in plan(public):
        p = folder / t["path"]
        if not p.is_file():
            missing.append(t["path"])
        elif not p.read_text(encoding="utf-8", errors="replace").strip():
            empty.append(t["path"])
    state, why = _vision_state(folder)
    findings = [f"missing: {m}" for m in missing] + [f"empty: {e}" for e in empty]
    if state in ("missing", "empty"):
        findings.append(f"EMPTY VISION: {why} (run the interview, or `fk project draft`)")
    if written:
        findings += _unwritten(folder)
    return {"missing": missing, "empty": empty, "vision": state, "findings": findings}


def _write_missing(folder, name, goal, public, owner):
    """Write each planned file that does not exist. -> the list written. Never overwrites."""
    folder = Path(folder)
    wrote = []
    for t in plan(public):
        p = folder / t["path"]
        if p.exists():
            continue
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(render(t, name, goal, owner), encoding="utf-8")
        wrote.append(t["path"])
    return wrote


def _lang_note(folder, lang):
    """A language only adds ignore lines to a .gitignore this call wrote; it never edits an existing one."""
    extra = {"python": "\n.venv/\n.pytest_cache/\n", "node": "\n.next/\ncoverage/\n", "rust": "\nCargo.lock.bak\n",
             "go": "\nbin/\n"}.get((lang or "").lower())
    return extra


def new(name, root=".", public=False, lang=None, goal="", owner="the project authors", register=False,
        github=None, recipe=None):
    """Create ROOT/NAME with every file. -> {"folder", "wrote", "registered"}. Adds missing files only."""
    if not ID.match(name or ""):
        raise ValueError(f"the name {name!r} must be letters, digits, dot, dash, underscore")
    folder = Path(root) / name
    existed = folder.exists()
    folder.mkdir(parents=True, exist_ok=True)
    gi_before = (folder / ".gitignore").exists()
    wrote = _write_missing(folder, name, goal, public, owner)
    from .. import one_list_check                  # P77: a new project starts with the one-list gate
    gate = []
    for rel, text in one_list_check.project_files().items():
        if not (folder / rel).exists():
            (folder / rel).parent.mkdir(parents=True, exist_ok=True)
            (folder / rel).write_text(text, encoding="utf-8", newline="\n")
            gate.append(rel)
    extra = _lang_note(folder, lang)
    if extra and not gi_before and ".gitignore" in wrote:
        with open(folder / ".gitignore", "a", encoding="utf-8") as f:
            f.write(extra)
    if not (folder / ".git").exists():
        try:                                     # the SessionStart interview only fires inside a repository
            fkproc.run(["git", "init", "-q", str(folder)], check=False, timeout=30, capture_output=True)
        except (OSError, subprocess.SubprocessError):
            pass
    registered = None
    if register:
        registered = register_project(name, goal, github, recipe, public)
    return {"folder": folder.as_posix(), "wrote": wrote, "existed": existed, "registered": registered, "one_list": gate}


def register_project(pid, goal, github, recipe, public=False, projects_root=None):
    """projects/<id>/project.yaml in Fieldkit with the keys `vision:` and `goal:` (through the cookbook skeleton, so the
    record is the one form `fieldkit cookbook check` accepts)."""
    from ..cookbook import registry, skeleton
    pid = pid.lower()
    if not (github and recipe):
        raise ValueError("--register needs --github OWNER/REPOSITORY and --recipe (the cookbook form needs both)")
    folder = skeleton.new(pid, pid, goal or PLACEHOLDER_GOAL, github, recipe, root=projects_root)
    rec = folder / "project.yaml"
    d = load_yaml(rec.read_text(encoding="utf-8"))
    d["vision"] = "docs/VISION.md"
    d["goal"] = goal or PLACEHOLDER_GOAL
    rec.write_text(yaml.safe_dump(d, sort_keys=False, width=118), encoding="utf-8")
    return folder.as_posix()


def _first_paragraph(folder):
    for fn in ("README.md", "README.rst", "README.txt", "README"):
        p = Path(folder) / fn
        if not p.is_file():
            continue
        para = []
        for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
            s = ln.strip()
            if not s or s.startswith(("#", "!", "[", "<", "=", "-", "*", "|", "`")):
                if para:
                    break
                continue
            para.append(s)
        if para:
            return " ".join(para)[:300]
    return ""


def draft(folder, name=None):
    """Write a DRAFT vision.yaml (confirmed: false) from the folder when the vision is empty or missing; a filled or
    confirmed vision is left alone. -> {"wrote": [...], "goal": text, "from": where}."""
    folder = Path(folder)
    state, _ = _vision_state(folder)
    if state in ("draft", "confirmed"):
        return {"wrote": [], "goal": None, "from": "already " + state}
    name = name or folder.resolve().name
    goal, src = _first_paragraph(folder), "README"
    if not goal:
        goal, src = f"{name}: (goal not written yet; say what it should do in one sentence)", "folder name"
    d = {"confirmed": False, "drafted_from": src, "goal": goal, "users": [], "non_goals": [], "success": [],
         "constraints": [], "unattended": False}
    (folder / VISION_YAML).write_text(
        "# DRAFT written from the folder; a person or the interview confirms it (confirmed: true).\n"
        + yaml.safe_dump(d, sort_keys=False, width=118, allow_unicode=True), encoding="utf-8")
    wrote = [VISION_YAML]
    md = folder / VISION_MD
    if not md.exists() or not md.read_text(encoding="utf-8").strip():
        md.parent.mkdir(parents=True, exist_ok=True)
        vt = next(t for t in templates() if t["id"] == "vision")
        md.write_text(render(vt, name, goal), encoding="utf-8")
        wrote.append(VISION_MD)
    return {"wrote": wrote, "goal": goal, "from": src}


def fix(folder, public=False, name=None):
    """Add only the missing files (the vision drafted from the repo, confirmed: false). -> {"wrote": [...], "draft": {...}}."""
    folder = Path(folder)
    name = name or folder.resolve().name
    state, _ = _vision_state(folder)
    dr = draft(folder, name) if state in ("missing", "empty") else {"wrote": [], "goal": None, "from": "already " + state}
    goal = dr["goal"] or ""
    wrote = _write_missing(folder, name, goal, public, "the project authors")
    return {"wrote": dr["wrote"] + wrote, "draft": dr}


def project_root(cwd):
    """-> the nearest folder at or above cwd holding .git, or None (a folder outside a repository is not a project)."""
    p = Path(cwd).resolve()
    for q in (p, *p.parents):
        if (q / ".git").exists():
            return q
    return None


def hook_line(cwd, unattended=None):
    """The SessionStart line: in a project whose vision is empty or missing the agent runs the short interview (or, when
    unattended, writes a DRAFT and never waits). '' when the vision is filled, the cwd is no project, or the
    folder opted out. Never raises."""
    try:
        root = project_root(cwd) if cwd else None
        if not root or (root / ".no-vision-interview").exists():
            return ""
        state, why = _vision_state(root)
        if state not in ("missing", "empty"):
            return ""
        if unattended is None:
            unattended = os.environ.get("FIELDKIT_AUTOPILOT") == "1"
        base = f"PROJECT VISION EMPTY ({why}) in {root.name}. "
        if unattended:
            return base + "Unattended: do not wait. Run `fk project draft` now (a draft from the folder, confirmed: false), then continue."
        return base + ("Before other work, run the short interview (`fk project interview`: at most 7 questions, one at a time, "
                       "choices with a default, plain words), write the answers to vision.yaml and docs/VISION.md. "
                       "If the person skips, run `fk project draft`.")
    except Exception as why:  # noqa: BLE001 - a hook never fails a session, and never looks like a filled vision
        return f"PROJECT VISION NOT CHECKED ({type(why).__name__}): run `fk project check` to see why."


def _print_check(r, folder, as_json):
    if as_json:
        print(json.dumps(r, indent=1))
    else:
        print(f"{folder}: vision {r['vision']}")
        for f in r["findings"]:
            print(f"  - {f}")
        todo = r["missing"] or r["empty"] or r["vision"] in ("missing", "empty")
        print("NEXT: " + ("fk project fix " + str(folder) if todo else
                          "fill each document named above, delete its STATUS line, then fk project check --written" if r["findings"]
                          else "nothing to add"))
    return 3 if r["findings"] else 0


def main(argv=None, prog="fieldkit project"):
    a = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in a
    a = [x for x in a if x != "--json"]
    if "-h" in a or "--help" in a:
        print(__doc__.strip() + "\nNEXT: fk new NAME --goal \"one sentence\"")
        return 0
    verb = a[0] if a and a[0] in ("new", "check", "draft", "fix", "interview", "hook") else "check"
    rest = a[1:] if a and a[0] == verb else a
    public = "--public" in rest
    written = "--written" in rest
    rest = [x for x in rest if x not in ("--public", "--private", "--written")]

    def opt(flag, default=None):
        if flag in rest:
            i = rest.index(flag)
            v = rest[i + 1] if i + 1 < len(rest) else default
            del rest[i:i + 2]
            return v
        return default

    try:
        if verb == "interview":
            iv = interview()
            if as_json:
                print(json.dumps(iv, indent=1))
                return 0
            for r in iv["rules"]:
                print(f"- {r}")
            for i, q in enumerate(iv["questions"], 1):
                print(f"{i}. {q['ask']}  [default: {q['default']}]")
                for j, c in enumerate(q["choices"], 1):
                    print(f"     {j}) {c}")
            print("NEXT: write the answers into vision.yaml, then `fk project`")
            return 0
        if verb == "hook":
            line = hook_line(json.loads(sys.stdin.read() or "{}").get("cwd") or os.getcwd())
            if line:
                print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": line}}))
            return 0
        if verb == "new":
            goal, lang, owner = opt("--goal", ""), opt("--lang"), opt("--owner", "the project authors")
            github, recipe, root = opt("--github"), opt("--recipe"), opt("--root", ".")
            register = "--register" in rest
            rest = [x for x in rest if x != "--register"]
            if not rest:
                print("usage: fk new NAME [--public|--private] [--lang L] [--goal WORDS] [--register --github O/R --recipe R]")
                return 2
            r = new(rest[0], root, public, lang, goal, owner, register, github, recipe)
            if as_json:
                print(json.dumps(r, indent=1))
            else:
                print(f"{r['folder']}: {len(r['wrote'])} files written" + (" (folder existed; nothing overwritten)" if r["existed"] else ""))
                print("NEXT: open a session in the folder; the interview starts by itself (or fk project interview)")
            return 0
        folder = Path(rest[0] if rest else ".")
        if not folder.is_dir():
            print(f"not a folder: {folder}")
            return 2
        if verb == "draft":
            r = draft(folder)
            print(json.dumps(r, indent=1) if as_json else f"draft: {r['wrote'] or r['from']}\nNEXT: fk project {folder}")
            return 0
        if verb == "fix":
            r = fix(folder, public)
            print(json.dumps(r, indent=1) if as_json else f"added {len(r['wrote'])}: {', '.join(r['wrote']) or 'nothing'}\nNEXT: fk project {folder}")
            return 0
        return _print_check(check(folder, public, written), folder, as_json)
    except ValueError as e:
        print(f"refused: {e}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
