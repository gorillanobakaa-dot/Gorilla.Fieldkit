"""`fieldkit cookbook new ID`: the skeleton of a new project, its record and its cookbook in the one form (plan P53
Stage C, row C8). Every future project starts here, so it has a cookbook from its first commit; `fieldkit cookbook
check` (CI) refuses a project record or an emerge recipe that has none."""
import re
from pathlib import Path

import yaml

from . import registry, schema
from fieldkit.core.settings import load_yaml

ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def files(pid, name, purpose, github, recipe, platforms=("linux", "windows"), local=None, why=None):
    """-> {filename: text} of the two files; nothing is written here."""
    plats = list(platforms)
    record = {
        "id": pid, "name": name, "purpose": purpose,
        "repos": [{"name": "source", "github": github, "local": local or "${DOCUMENTS}/" + github.split("/")[-1]},
                  {"name": "fieldkit", "github": "gorillanobakaa-dot/Gorilla.Fieldkit", "local": "${FIELDKIT}"}],
        "recipes": [recipe],
        "cookbook": [{"repo": "fieldkit", "path": f"projects/{pid}/cookbook.yaml",
                      "what": f"every procedure (fieldkit cookbook next {pid} PROCEDURE)"},
                     # every project links the one DON'T / DO list (owner 2026-12-22; mistakes.dont_check)
                     {"repo": "fieldkit", "path": "fieldkit/method/dont.yaml",
                      "what": "what NOT to build (hooks, loops, guards, CI, ports) and what works instead (fk dont)"}],
        "entry": [{"cmd": f"fieldkit emerge plan {recipe}", "what": "what a build would do"},
                  {"cmd": f"fieldkit emerge status {recipe}", "what": "the last run, stage by stage"}],
        "tests": [{"cmd": f"fieldkit emerge run {recipe}", "paths": ["."]}],
        "platforms": plats, "plan_words": [name], "cwd_markers": [github.split("/")[-1]],
    }
    record["look"] = {"icon_description": None, "colours": [], "must": []}   # write what the icon looks like: fieldkit icons crisp describe --name NAME
    if len(plats) == 1:
        record["platforms_why"] = why
    book = {
        "schema": 1, "project": pid,
        "params": {"name": "a short branch name for the change"},
        "programs": {"git": "Git; every clone already has it"},
        "procedures": [{"id": "change", "title": f"Change {name} and get it merged", "steps": [
            {"id": "C1", "does": "Start a branch from the newest main.", "run": "git switch -c feat/{name} origin/main",
             "check": "git rev-parse --verify --quiet refs/heads/feat/{name}", "systems": plats, "next": "C2", "enforced_by": ["gate:ship-push"]},
            {"id": "C2", "does": "Build and test it the way a release does.", "run": f"fieldkit emerge run {recipe}",
             "check": f"fieldkit emerge status {recipe}", "systems": plats, "next": "C3", "enforced_by": ["gate:emerge-stages"]},
            {"id": "C3", "does": "Push the branch; the pull request merges by itself on green CI.",
             "run": "fieldkit ship push --auto", "check": "fieldkit ship status", "systems": plats, "next": None,
             "enforced_by": ["gate:ship-push", "loop:batch_join"]}]}],
    }
    head = (f"# The {name} cookbook, written by `fieldkit cookbook new {pid}` in the one form (fieldkit/cookbook/schema.py).\n"
            "# Add a procedure for every job done on this project: setup, build, patches, release, roll back.\n")
    return {"project.yaml": yaml.safe_dump(record, sort_keys=False, width=118),
            "cookbook.yaml": head + yaml.safe_dump(book, sort_keys=False, width=118)}


def new(pid, name, purpose, github, recipe, platforms=("linux", "windows"), root=None, why=None):
    """Write projects/ID/{project,cookbook}.yaml. -> the folder. Refuses a bad id, an existing project, or a skeleton
    that would not pass its own schema."""
    if not ID.match(pid or ""):
        raise ValueError(f"the id {pid!r} must be lower-case letters, digits and dashes")
    if not re.match(r"^[\w.-]+/[\w.-]+$", github or ""):
        raise ValueError("--github wants OWNER/REPOSITORY: a cookbook a new user cannot read is refused")
    if len(list(platforms)) == 1 and not (why or "").strip():
        raise ValueError("a project on one system needs --platforms-why (rules: Windows and Linux parity)")
    folder = Path(root or registry.PROJECTS) / pid
    if folder.exists():
        raise ValueError(f"{folder.as_posix()} already exists")
    out = files(pid, name, purpose, github, recipe, platforms, why=why)
    bad = schema.problems(load_yaml(out["cookbook.yaml"]), pid)
    if bad:
        raise ValueError("the skeleton is not valid: " + "; ".join(bad))
    folder.mkdir(parents=True)
    for fn, text in out.items():
        (folder / fn).write_text(text, encoding="utf-8")
    return folder
