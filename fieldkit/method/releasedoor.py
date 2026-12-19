"""One door for a release (plan G12.11): a project with a written `release` procedure (projects/*/cookbook.yaml)
publishes only through it.

    refusal(repo, action)   -> None, or {"ok": False, "state": "release-procedure-required", "error", "next"} for
                               `ship release` / `ship gh-release` when the repository's project has a `release`
                               procedure whose current step does not run that very command
    guarded(cmd)            -> the refusal (or a failed cheap precondition) for a command line `fieldkit ship release|
                               gh-release TAG ...`, else None: the guard and the tool router call it BEFORE any
                               admission slot, so a release that must stop stops in seconds, not after a queue

Why: 2026-12-19 a hand-typed `ship release` waited 2170 s in the admission queue and then stopped on a rule the
procedure (`fieldkit cookbook next gorilla-opencode release`) would have shown at step one. Data, not code: the
step a command belongs to is the step whose `run` names it, so a new project needs no change here."""
import re
import shlex
from pathlib import Path

ACTIONS = ("release", "gh-release")
SHIP = re.compile(r"(?:^|[\s\"'])(?:fieldkit|fk)(?:\.exe)?[\"']?\s+ship\s+(release|gh-release)\b(?P<rest>[^;&|\n]*)", re.I)


def project_of(repo, root=None):
    """-> the project (a registry dict) whose release procedure governs the checkout REPO, else None. Matched by the
    origin's GitHub slug against the project's own repos (a project that merely lists the harness repo does not claim
    it), then by a folder marker."""
    from ..cookbook import registry
    try:
        slug = registry.remote_slug(repo)
    except Exception:                                   # noqa: BLE001 - no git, no slug: fall back to the folder
        slug = None
    docs = registry.load_all(root)
    if slug:
        own = [d for d in docs for r in d.get("repos") or []
               if str(r.get("github", "")).lower() == slug and (r.get("name") != "fieldkit" or d.get("id") == "fieldkit")]
        if own:
            return own[0]
    try:
        return registry.by_cwd(Path(repo).resolve(), root)
    except OSError:
        return None


def refusal(repo, action, root=None):
    if action not in ACTIONS:
        return None
    from ..cookbook import schema, steps
    proj = project_of(repo, root)
    if not proj or not proj.get("id"):
        return None
    pid = proj["id"]
    try:
        doc = steps.load(pid, root)
        if not schema.procedure(doc, "release"):
            return None
        step = steps.where(pid, "release", root)[2]
    except steps.CookbookError:
        return None                                      # no valid procedure written: nothing to hold it to
    if step and f"ship {action}" in (step.get("run") or ""):
        return None
    nxt = f"fieldkit cookbook next {pid} release"
    at = f"step {step['id']}" if step else "no step (the run is finished or not started)"
    return {"ok": False, "state": "release-procedure-required",
            "error": f"{pid} has a written release procedure and its run is at {at}, not at the step that runs "
                     f"`fieldkit ship {action}`; a release goes through the procedure only (--hotfix skips the 24 h "
                     f"window, never the procedure)",
            "next": nxt}


def parse(cmd):
    """-> (action, tag) for a command line or argv naming `fieldkit ship release|gh-release TAG`, else (None, '')."""
    text = cmd if isinstance(cmd, str) else " ".join(shlex.quote(str(x)) for x in cmd)
    m = SHIP.search(text)
    if not m:
        return None, ""
    tag = next((w for w in m.group("rest").split() if re.fullmatch(r"v\d+\.\d+\.\d+\S*", w.strip("\"'"))), "")
    return m.group(1).lower(), tag.strip("\"'")


def guarded(cmd, repo=".", base="main", root=None):
    """-> None (let it run) or {"ok": False, "error", "next"} for a release command that cannot succeed now."""
    action, tag = parse(cmd)
    if not action:
        return None
    r = refusal(repo, action, root)
    if r:
        return r
    if action == "release" and tag:
        from . import shiprelease
        rows = shiprelease.precheck(tag, repo, base)
        bad = [x for x in rows if x["state"] != "OK"]
        if bad:
            return {"ok": False, "state": "precondition", "error": "; ".join(f"{x['check']}: {x['say']}" for x in bad),
                    "next": "fix that, then run the release step again"}
    return None


def lines(r):
    return [f"RELEASE REFUSED ({r.get('state')}): {r.get('error')}", f"NEXT: {r.get('next')}"]
