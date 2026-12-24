# Version: 1.0.0 · updated 26-12-24-20-25
"""Name a workflow that ended red and that GitHub does not wait for (`ship push --auto`, `ship release-ready`).

2026-12-22 to 24: the install proof of Gorilla OpenCode was red on two pull requests. Only the tests are required
there, so GitHub merged both; the release check read the CI of the tagged commit, where that proof had not run, said
OK, and v0.1.192 got its tag with an installer that would have moved the new program aside on Debian.
"""

from fieldkit import proc as fkproc

RED = ("failure", "timed_out", "startup_failure")
FIELDS = "{name, id, sha: .head_sha, event, conclusion}"


def newest_red(runs):
    """-> the workflows whose NEWEST ended run is red. `runs`: newest first, as GitHub lists them. A run still going,
    cancelled or skipped is no answer: the one before it counts. A release event tests published files, not a commit."""
    seen, out = set(), []
    for r in runs:
        name = r.get("name")
        if name in seen or r.get("event") == "release" or r.get("conclusion") not in ("success", *RED):
            continue
        seen.add(name)
        if r["conclusion"] in RED:
            out.append(r)
    return out


def words(red):
    return ", ".join(f"{r.get('name') or 'a workflow'} (run {r.get('id') or r.get('databaseId')})" for r in red)


def auto_line(runs, required):
    """For `ship push --auto` where GitHub itself merges: "" or the sentence that names what it will not wait for."""
    red = newest_red(runs)
    if not red:
        return ""
    return (f" LAST RUN RED on this branch: {words(red)}. GitHub merges on {', '.join(required)} alone: wait for the "
            "others yourself, a merge with one of them red also stops the next release")


def _git(repo, *a):
    r = fkproc.run(["git", "-C", str(repo), *a], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def _added(repo, commit):
    """-> (the tag before `commit`, the commits since it, "&created=>=DAY" for GitHub's list)."""
    old = _git(repo, "describe", "--tags", "--abbrev=0", "--match", "v[0-9]*", f"{commit}^")
    if not old:
        return "the first commit", set((_git(repo, "rev-list", commit) or "").split()), ""
    day = _git(repo, "log", "-1", "--format=%cs", old)
    return old, set((_git(repo, "rev-list", f"{old}..{commit}") or "").split()), f"&created=>={day}"


def row(repo, commit, slug, run=fkproc.run):
    """-> (ok, say) for a release: among the runs on the commits this release adds, no workflow's newest run is red."""
    old, mine, since = _added(repo, commit)
    if not mine or not slug:
        return False, "the commits of this release or its GitHub repository could not be read"
    r = run(["gh", "api", "--paginate", f"repos/{slug}/actions/runs?status=completed&per_page=100{since}", "--jq",
             f"[.workflow_runs[] | {FIELDS}]"], capture_output=True, text=True)
    if r.returncode:
        return False, f"GitHub's runs could not be read: {(r.stderr or '').strip()[:160]}"
    from ..core.sync import check_runs
    ran = [x for x in check_runs(r.stdout) if x.get("sha") in mine]
    red = newest_red(ran)
    if red:
        return False, f"red since {old} and never green again: {words(red)}"
    return True, f"no workflow is left red since {old} ({len(ran)} runs read)"
