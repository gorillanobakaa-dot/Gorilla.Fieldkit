"""P59 (owner 2026-12-18): release-order mistakes are refused BEFORE the call, and one command does the steps in order.

Mistakes (Gorilla OpenCode 0.1.184), each cost a red check and a rerun:
  1. `gh workflow run release-inputs.yml --ref vX` before the draft release (with LOCAL-BUILD-SHA256SUMS.txt) existed.
  2. The LOCAL-BUILD-SHA256SUMS.txt asset deleted while a release-inputs run for the same commit was not green.
  3. Publishing inside the 24 h window without --hotfix.

`refusal(command)` is the tool router's row (never raises, fails open when GitHub cannot be read); `red_hint(...)` names
the failing workflow in "CI not green"; `plan(...)`/`main` is `fieldkit ship release-order`, the one command in order.
"""
import json
import re
import shlex
import subprocess

from .. import proc as fkproc
import sys

LOCAL_SUMS = "LOCAL-BUILD-SHA256SUMS.txt"
WORKFLOW = "release-inputs.yml"

_GH = r"(?:^|[;&|(]\s*|\b(?:then|do)\s+)(?:\w+=\S*\s+)*(?:[\"']?[^\s\"';&|]*[\\/])?gh(?:\.exe)?[\"']?\s+"
DISPATCH = re.compile(_GH + r"workflow\s+run\s+(?:[\"']?[\w./-]*)release-inputs(?:\.ya?ml)?[\"']?(?P<args>[^;&|\n]*)", re.I | re.M)
DELETE = re.compile(_GH + r"release\s+delete-asset\b(?P<args>[^;&|\n]*" + re.escape(LOCAL_SUMS) + r"[^;&|\n]*)", re.I | re.M)


def _words(args):
    try:
        return shlex.split(args, posix=True)
    except ValueError:
        return args.split()


def _flag(words, *names):
    for i, w in enumerate(words):
        for n in names:
            if w == n and i + 1 < len(words):
                return words[i + 1]
            if w.startswith(n + "=") and n.startswith("--"):
                return w.split("=", 1)[1]
    return ""


def _gh(args, run=fkproc.run):
    """-> parsed JSON of a read-only gh call, or None when gh or the network cannot answer."""
    try:
        r = run(["gh", *args], capture_output=True, text=True, timeout=60)
        return json.loads(r.stdout) if r.returncode == 0 and (r.stdout or "").strip() else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def create_command(tag, repo=""):
    r = f" -R {repo}" if repo else ""
    return (f"fieldkit ship release-order {tag}{(' --repo ' + repo) if repo else ''} --notes NOTES.md --asset {LOCAL_SUMS} "
            f"--candidate FILE (step 1 is: gh release create {tag} --draft --verify-tag{r} {LOCAL_SUMS} ...)")


def dispatch_refusal(tag, repo="", gh=_gh):
    """-> a refusal text when release `tag` has no draft carrying the LOCAL sums asset, else None (also None if unreadable)."""
    tag = tag.strip()
    if not tag:
        return None
    extra = ["-R", repo] if repo else []
    rel = gh(["release", "view", tag, "--json", "isDraft,assets", *extra])
    if rel is None:
        err = gh(["release", "list", "--limit", "100", "--json", "tagName", *extra])
        if err is None:
            return None                                       # gh unreadable: fail open
        if not any(x.get("tagName") == tag for x in err):
            return (f"release {tag} does not exist yet: release-inputs would fail 'release not found' and that red check blocks "
                    f"ship gh-release. Create the draft with its {LOCAL_SUMS} first: {create_command(tag, repo)}")
        return None
    if not any(a.get("name") == LOCAL_SUMS for a in rel.get("assets", [])):
        return (f"release {tag} has no {LOCAL_SUMS} asset: release-inputs would fail "
                f"'sha256sum: {LOCAL_SUMS}: No such file'. Add it first: {create_command(tag, repo)}")
    return None


def delete_refusal(tag, repo="", gh=_gh):
    """-> a refusal text when a release-inputs run for tag's commit is not green (it may still need the asset), else None."""
    extra = ["-R", repo] if repo else []
    slug = repo or (gh(["repo", "view", "--json", "nameWithOwner"]) or {}).get("nameWithOwner", "")
    if not slug:
        return None
    sha = (gh(["api", f"repos/{slug}/commits/{tag}"]) or {}).get("sha", "")
    if not sha:
        return None
    runs = gh(["api", f"repos/{slug}/actions/workflows/{WORKFLOW}/runs?head_sha={sha}&per_page=50"])
    bad = [r for r in (runs or {}).get("workflow_runs", []) if r.get("conclusion") != "success"]
    if not bad:
        return None
    ids = ", ".join(f"{r.get('id')} ({r.get('conclusion') or r.get('status')})" for r in bad[:3])
    return (f"a release-inputs run for {tag}'s commit is not green: {ids}. A rerun needs {LOCAL_SUMS} "
            f"('sha256sum: No such file'). Get it green first (fieldkit ship release-order {tag} --rerun), then delete the asset")


def refusal(command, gh=_gh):
    """The tool router's row: -> {"route","use","example"} or None."""
    command = command or ""
    if WORKFLOW[:-4] not in command and LOCAL_SUMS not in command:
        return None                                           # cheap exit: nearly every command
    m = DISPATCH.search(command)
    if m:
        w = _words(m.group("args"))
        why = dispatch_refusal(_flag(w, "--ref", "-r"), _flag(w, "-R", "--repo"), gh)
        if why:
            return {"route": "release-inputs-before-draft", "use": why, "example": "fieldkit ship release-order TAG --dry-run"}
    m = DELETE.search(command)
    if m:
        w = [x for x in _words(m.group("args")) if not x.startswith("-") and x != LOCAL_SUMS]
        why = delete_refusal(w[0] if w else "", _flag(_words(m.group("args")), "-R", "--repo"), gh) if w else None
        if why:
            return {"route": "delete-local-sums-while-inputs-red", "use": why, "example": "fieldkit ship release-order TAG --dry-run"}
    return None


def red_hint(bad, runs=None):
    """The line `CI not green` appends: WHICH workflow, and the one fix for a release-inputs red. `runs`: workflow runs
    ([{name, conclusion, status, id}]) of the commit, when known."""
    out = []
    reds = [r for r in (runs or []) if r.get("conclusion") not in ("success", "skipped", None) or r.get("status") not in ("completed", None)]
    if reds:
        out.append("workflow: " + ", ".join(f"{r.get('name')} (run {r.get('id')}, {r.get('conclusion') or r.get('status')})" for r in reds[:4]))
    if "local-build" in bad or any("release-inputs" in str(r.get("name", "")).lower() or WORKFLOW in str(r.get("path", "")) for r in reds):
        rid = next((r.get("id") for r in reds if "release-inputs" in str(r.get("name", "")).lower() or WORKFLOW in str(r.get("path", ""))), "RUN_ID")
        out.append(f"release-inputs red: if it says 'release not found' or '{LOCAL_SUMS}: No such file', re-add the {LOCAL_SUMS} "
                   f"asset to the draft (fieldkit ship release-order TAG --dry-run shows how), then `fieldkit ship release-order TAG --rerun` (run {rid})")
    return "; ".join(out)


# ---- the one command -------------------------------------------------------------------------------------------------

def plan(tag, repo="", notes="", candidate="", assets=(), sums="", screens=(), hotfix=""):
    """-> the ordered steps [(name, argv)]; --hotfix WHY is carried through every ship step."""
    hf = ["--hotfix", hotfix] if hotfix else []
    rep = ["-R", repo] if repo else []
    srep = ["--repo", repo] if repo else []
    cand = candidate or "CANDIDATE.json"
    steps = [
        ("draft+assets", ["gh", "release", "create", tag, "--draft", "--verify-tag", "--title", tag, "--notes-file", notes or "NOTES.md",
                          *rep, *[str(a) for a in assets]]),
        ("inputs", ["gh", "workflow", "run", WORKFLOW, "--ref", tag, *rep]),
        ("proofs", ["fieldkit", "ship", "ci-wait", "--main", *srep]),
        ("candidate", ["fieldkit", "ship", "gh-release", tag, *srep, *hf, "--", "--check-candidate", cand]),
        ("drop-local-sums", ["gh", "release", "delete-asset", tag, LOCAL_SUMS, "--yes", *rep]),
        ("publish", ["fieldkit", "ship", "gh-release", tag, *srep, *hf, "--", "--candidate", cand]),
    ]
    if sums:
        steps.append(("upload-sums", ["fieldkit", "ship", "gh-release", tag, *srep, *hf, "--add", sums]))
    if screens:
        steps.append(("screenshots", ["fieldkit", "ship", "gh-release", tag, *srep, *hf, "--add", *screens]))
    return steps


def rerun(tag, repo="", gh_run=fkproc.run):
    """Re-run the failed release-inputs runs of the tag's commit (a hand-typed rerun is a hard line; this is the door).
    -> the run ids re-run."""
    slug = repo or (_gh(["repo", "view", "--json", "nameWithOwner"]) or {}).get("nameWithOwner", "")
    sha = (_gh(["api", f"repos/{slug}/commits/{tag}"]) or {}).get("sha", "") if slug else ""
    runs = ((_gh(["api", f"repos/{slug}/actions/workflows/{WORKFLOW}/runs?head_sha={sha}&per_page=50"]) or {})
            .get("workflow_runs", []) if sha else [])
    done = []
    for r in runs:
        if r.get("conclusion") not in ("success", None) and gh_run(
                ["gh", "run", "rerun", str(r["id"]), "--failed", "-R", slug], capture_output=True, text=True).returncode == 0:
            done.append(r["id"])
    return done


def run_plan(steps, run=fkproc.run, gh=_gh, out=print):
    """Run the steps in order; every gh command goes through `refusal` first, so a wrong order cannot happen by hand."""
    for name, argv in steps:
        line = " ".join(shlex.quote(a) for a in argv)
        why = refusal(line, gh)
        if why:
            out(f"refused before {name}: {why['use']}")
            return 3, name
        out(f"[{name}] {line}")
        if run(argv).returncode:
            out(f"failed at {name}; fix it, then run the same command again (finished steps are safe to repeat)")
            return 1, name
    return 0, ""


def main(argv=None, prog="fieldkit ship release-order"):
    import argparse
    ap = argparse.ArgumentParser(prog=prog, description="the release steps in the one right order; --hotfix goes to every ship step")
    ap.add_argument("tag")
    ap.add_argument("--repo", default="")
    ap.add_argument("--notes", default="")
    ap.add_argument("--candidate", default="", help="candidate file for proofs and publish")
    ap.add_argument("--asset", action="append", default=[], help="a file for the draft (LOCAL-BUILD-SHA256SUMS.txt first)")
    ap.add_argument("--sums", default="", help="the final SHA256SUMS file, uploaded after publish")
    ap.add_argument("--screens", nargs="*", default=[], help="screenshot files, uploaded last")
    ap.add_argument("--hotfix", default="", metavar="WHY")
    ap.add_argument("--rerun", action="store_true", help="only re-run the failed release-inputs runs of TAG's commit")
    ap.add_argument("--dry-run", action="store_true", help="print the steps, run nothing")
    a = ap.parse_args(argv)
    if a.rerun:
        ids = rerun(a.tag, a.repo)
        print(f"re-ran release-inputs runs: {ids}" if ids else "no failed release-inputs run to re-run")
        return 0 if ids else 3
    if not any(re.split(r"[\\/]", x)[-1] == LOCAL_SUMS for x in a.asset):
        ap.error(f"--asset {LOCAL_SUMS} is required: the draft must carry it before release-inputs runs")
    steps = plan(a.tag, a.repo, a.notes, a.candidate, a.asset, a.sums, a.screens, a.hotfix)
    if a.dry_run:
        for i, (name, argv_) in enumerate(steps, 1):
            print(f"{i}. [{name}] " + " ".join(shlex.quote(x) for x in argv_))
        print("NEXT: run the same command without --dry-run")
        return 0
    code, _ = run_plan(steps)
    return code


if __name__ == "__main__":
    sys.exit(main())
