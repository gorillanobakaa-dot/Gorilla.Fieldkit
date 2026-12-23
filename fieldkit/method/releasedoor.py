"""The one release door (G12.11, owner 2026-12-19): a release goes through its project's written procedure
(`fieldkit cookbook next PROJECT release`), and a release that will stop stops in seconds, not after a queue.

    project_of(slug)              -> (project id, release procedure) of the repository, or (None, None)
    door(repo, tag, publish=True) -> None when open, else {"ok": False, "state": "use-the-procedure", "error", "next"}
    door(repo, tag, draft=True)   -> the same for `--draft-inputs`: open only at a step that runs it, never for publishing
    refusal_for_command(command, cwd) -> the same refusal for the tool router (a hand-typed ship release/gh-release)
    quick(repo, tag, base)        -> [] or the cheap preconditions that fail (clean main, version, notes, tag free)

A project has a door when the first repository of its project.yaml is this repository and its cookbook `release`
procedure has a step that runs `ship gh-release`. `ship gh-release` needs the run to be AT that step; `ship release`
(the tag) needs a run in progress. `--hotfix` only skips the 24 h window: it never opens the door."""
import re
from pathlib import Path

# G17.20 (2026-12-20): `gh-release vX --hotfix`, typed to correct a published page, was turned back naming no route that does
PAGE_ROUTE = "To correct the page of a release already published instead: fieldkit ship gh-release {tag} --page FILE --why WORDS"
DRAFT = re.compile(r"ship\s+gh-release\b.*\s--draft-inputs\b")
PUBLISH = re.compile(r"ship\s+gh-release\b(?!.*\s--draft-inputs\b)")     # a draft step never opens publishing


def project_of(slug):
    """-> (project id, release procedure dict) of the project whose first repository is SLUG, else (None, None)."""
    from ..cookbook import registry, schema, steps
    if not slug:
        return None, None
    for p in registry.load_all():
        first = (p.get("repos") or [{}])[0]
        if str(first.get("github") or "").casefold() != slug.casefold() or not p.get("id"):
            continue
        try:
            proc = schema.procedure(steps.load(p["id"]), "release")
        except Exception:  # noqa: BLE001 - no valid cookbook: no door
            continue
        if proc and any(PUBLISH.search(s.get("run", "")) for s in proc["steps"]):
            return p["id"], proc
    return None, None


def _slug(repo):
    from ..core import sync
    try:
        return sync._slug(repo)
    except Exception:  # noqa: BLE001
        return ""


def folder_clash(repo, tag=""):
    """G17.18: -> the refusal dict when the folder a release command NAMES (--repo) is another repository than the
    session's own folder, else None. The named folder is the one judged, but a release run from the wrong folder
    reads the wrong project, so the command stops and says which two disagree."""
    import os
    if os.path.abspath(str(repo or ".")) == os.path.abspath("."):
        return None
    named, here = _slug(repo), _slug(".")
    if not named or not here or named == here:
        return None
    return {"ok": False, "state": "folder-mismatch", "tag": tag,
            "error": f"--repo names {named} but this session's folder is {here}: a release of one project is never run "
                     f"from another project's folder",
            "next": f"cd to the {named} folder and run the same command with --repo ."}


def door(repo, tag, publish=True, slug=None, draft=False):
    """None when the release may go on; else the refusal dict with the exact next command."""
    from ..cookbook import steps
    pid, proc = project_of(_slug(repo) if slug is None else slug)
    if not pid:
        return None
    nxt = f"fieldkit cookbook next {pid} release --set v={tag.lstrip('v')}"
    try:
        _, _, step, _ = steps.where(pid, "release")
        have = steps.values(pid, "release")
    except Exception:  # noqa: BLE001 - an unreadable journal fails closed
        step, have = None, {}
    started = any(r.get("event") in ("done", "values") for r in steps.history(pid, "release"))
    verb = "gh-release" if publish else "release"
    at_publish = step is not None and PUBLISH.search(step.get("run", ""))
    ok = at_publish if publish else (started and step is not None)
    if draft:
        verb, ok = "gh-release --draft-inputs", step is not None and bool(DRAFT.search(step.get("run", "")))
    if ok and have.get("v") and have["v"].lstrip("v") != tag.lstrip("v"):
        return {"ok": False, "state": "use-the-procedure", "tag": tag,
                "error": f"the {pid} release procedure is running for v{have['v'].lstrip('v')}, not {tag}", "next": nxt}
    if ok:
        return None
    where = f"step {step['id']}" if step else "no run in progress"
    need = "at its draft step" if draft else "at its publish step" if publish else "a run in progress"
    return {"ok": False, "state": "use-the-procedure", "tag": tag,
            "error": f"ship {verb} goes only through the {pid} release procedure ({need}; now: {where})", "next": nxt,
            "page": PAGE_ROUTE.format(tag=tag)}


_CMD = re.compile(r"\bfieldkit(?:\.exe)?[\"']?\s+(?:ship\s+(release|gh-release)|fk\s+ship)|\bship\s+(release|gh-release)\b")


def _where(command, at, cwd):
    """The folder the release runs in: its --repo, else the last `cd` before it, else the session's folder. A release
    of another project typed after a `cd` to it was judged as Fieldkit's own (OpenCode 0.1.189, 2026-12-21)."""
    import os
    unq = lambda s: s[1:-1] if s[:1] in "\"'" and s[-1:] == s[:1] else s  # noqa: E731
    m = re.search(r"--repo[ =](\"[^\"]+\"|'[^']+'|[^\s;&|]+)", command[at:])
    if m:
        return os.path.join(cwd or ".", unq(m.group(1)))
    cds = re.findall(r"(?:^|[;&|\n(])\s*(?:cd|pushd)\s+(\"[^\"]+\"|'[^']+'|[^\s;&|)]+)", command[:at])
    where = cwd or "."
    for d in cds:                                   # each cd moves from where the one before it left
        where = os.path.join(where, unq(d))
    return where


def refusal_for_command(command, cwd=""):
    """-> a router route dict when COMMAND is a hand-typed ship release/gh-release that the procedure's state does not
    allow, else None (fails open: no repo, no project, no tag)."""
    m = re.search(r"\bship\s+(release|gh-release)\s+(v?\d[\w.+-]*)", command or "")
    if not m or "--check-candidate" in command or "--scaffold" in command:
        return None
    if re.search(r"\s--page\b", command):    # a published page corrected: its own checks (gh_release_page), no new release
        return None
    try:
        r = door(_where(command, m.start(), cwd), m.group(2) if m.group(2).startswith("v") else "v" + m.group(2), publish=m.group(1) == "gh-release",
                 draft=bool(DRAFT.search(command)))
    except Exception:  # noqa: BLE001
        return None
    if not r:
        return None
    return {"route": "release-outside-the-procedure", "use": r["next"], "example": r["next"], "then": r.get("page", "")}


def quick(repo, tag, base="main"):
    """-> [(check, say)] for each cheap precondition of a tag-and-release that fails now. Local reads, after one fetch of the base."""
    from . import releasecandidate
    from . import shiprelease as sr
    bad = []
    if not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        return [("tag", f"{tag!r} is not vX.Y.Z")]
    git = sr.git
    branch = git(repo, "branch", "--show-current").stdout.strip()
    dirty = [x for x in git(repo, "status", "--porcelain").stdout.splitlines() if x and not x.startswith("??")]
    git(repo, "fetch", "--quiet", "origin", base)        # G18.32.21: a stale origin/<base> must not read as equal
    if branch not in (base, "") or dirty or sr._rev(repo, "HEAD") != sr._rev(repo, f"origin/{base}"):
        bad.append(("checkout", f"not a clean {base} equal to origin/{base}"))
    notes = Path(repo) / "releases" / "notes" / tag
    if (Path(repo) / "releases" / "notes").is_dir():
        miss = [n for n in ("opening", "layman", "developer") if not (notes / f"{n}.md").is_file()]
        if miss:
            bad.append(("notes", f"missing {', '.join(miss)} in {notes}"))
    if sr._rev(repo, f"refs/tags/{tag}"):
        bad.append(("tag-free", f"{tag} already exists"))
    return bad
