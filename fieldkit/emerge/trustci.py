"""Tests once (owner rule, 2026-12-13): a recipe stage marked `tests: ci` is not run on this machine when GitHub CI
already ran the same commit. The answer is one of:

    green    every check run of the commit passed        -> the stage is skipped: TRUSTED-CI <url>
    red      a check run failed                          -> the stage fails with the run link
    waiting  no check run yet, or some still running     -> emerge waits (bounded); it never runs the suite here,
                                                            and its heavy-work slot goes to the next job meanwhile
    nocheck  CI cannot be read at all (no gh, no net)    -> treated as waiting, then fails closed

`tests: local` (with `tests_why`) marks a stage whose repository has no CI. `--local-tests` runs a `ci` stage here
anyway (owner order). A dirty tree has no CI result: the stage is skipped and the report says NOT tested.
"""
import json
import os
import time
from contextlib import ExitStack

from .. import admission
from .. import proc as fkproc
from ..core import sync

MODES = ("ci", "local")


def _runs(slug, sha, run=fkproc.run, public=sync._public_check_runs):
    """-> (check runs, why-not): each {name, status, conclusion, url}; gh first, the public API as the fallback."""
    try:
        r = run(sync.check_runs_cmd(slug, sha, "name, status, conclusion, url: .html_url"), capture_output=True, text=True)
        if r.returncode == 0:
            return sync.check_runs(r.stdout), ""
        err = (r.stderr or "").strip()[:120]
    except OSError as e:
        err = str(e)[:120]
    try:
        return public(slug, sha), ""
    except Exception as e:  # noqa: BLE001 - fail closed, say both
        return None, f"gh: {err}; public API: {str(e)[:100]}"


def ci_state(slug, sha, run=fkproc.run, public=sync._public_check_runs, ignore=(), only=()):
    """-> (state, text, url) for the commit; state is green | red | waiting | nocheck. `only`: judge just the check runs
    whose name holds one of these words (recipe `ci_only`)."""
    runs, why = _runs(slug, sha, run, public)
    if runs is not None and ignore:   # recipe `ci_ignore`: a job that waits for this very build (release-inputs local-build)
        runs = [x for x in runs if x.get("name") not in ignore]
    if runs is not None and only:     # recipe `ci_only`: a program's own tests; an unrelated red test never blocks it
        runs = [x for x in runs if any(o in str(x.get("name") or "") for o in only)]
    if runs is None:
        return "nocheck", f"CI unreadable ({why})", ""
    if not runs:
        return "waiting", f"no CI run yet for {sha[:10]}" + (f" ({', '.join(only)})" if only else ""), ""
    red = [x for x in runs if x.get("status") == "completed" and x.get("conclusion") not in ("success", "skipped", "neutral")]
    if red:
        return "red", f"CI red for {sha[:10]}: {', '.join(str(x.get('name')) for x in red[:4])}", red[0].get("url") or ""
    busy = [x for x in runs if x.get("status") != "completed"]
    if busy:
        return "waiting", f"CI still running for {sha[:10]}: {', '.join(str(x.get('name')) for x in busy[:4])}", ""
    return "green", f"{len(runs)} check run(s) green for {sha[:10]}", runs[0].get("url") or f"https://github.com/{slug}/commit/{sha}"


def gate(repo, git, local_tests=False, env=None, **kw):
    """What emerge asks. Inside GitHub Actions this run IS the CI run: waiting for it would wait for itself."""
    if (os.environ if env is None else env).get("GITHUB_ACTIONS") == "true":
        return "run-local", "inside GitHub CI: the tests run here"
    return decide(repo, git, local_tests=local_tests, **kw)

def decide(repo, git, local_tests=False, wait_s=3600, every_s=30, state=ci_state, sleep=time.sleep, clock=time.monotonic, ignore=(),
           only=()):
    """The verdict for one `tests: ci` stage of the checkout `repo`. `git(*args)` -> text or None.
    -> (verdict, line): verdict is run-local | skip | fail; line is the report text."""
    if local_tests:
        return "run-local", "--local-tests (owner order): the stage runs on this machine"
    sha = git("rev-parse", "HEAD")
    if not sha:
        return "run-local", f"no git checkout at {repo}: nothing for CI to have tested, the stage runs here"
    if git("status", "--porcelain", "--untracked-files=no"):
        return "skip", "NOT tested: dirty tree (CI has no result for uncommitted changes)"
    # 2026-12-22: a fix the autopilot committed in the build tree left the tree clean and the commit only here; CI never
    # runs for such a commit, so the stage waited the whole hour (3600 s) for a run that cannot come (G17.29 round 3).
    # `git branch -r --contains` prints nothing (exit 0) when no remote branch holds it; None (git failed) keeps the old way.
    if git("branch", "-r", "--contains", sha) == "":
        return "skip", f"NOT tested: {sha[:10]} is not on any remote branch (CI has no run for a commit that is only here)"
    try:
        slug = sync._slug(repo)
    except RuntimeError:
        slug = ""
    if not slug or "/" not in slug:
        return "run-local", "no GitHub remote: no CI for this repository, the stage runs here"
    t0, resting = clock(), False
    with ExitStack() as wait:
        while True:
            kw = {k: tuple(v) for k, v in (("ignore", ignore), ("only", only)) if v}
            st, text, url = state(slug, sha, **kw)
            if st == "green":
                return "skip", f"TRUSTED-CI {url} ({text})"
            if st == "red":
                return "fail", f"{text}: {url} (fix and push; do not repeat the suite here)"
            if clock() - t0 >= wait_s:
                return "fail", f"{text}; waited {int((clock() - t0) // 60)} min and it is not run here: build again when CI ends (or --local-tests)"
            if not resting:                   # this job does no work now: the next heavy job may run
                resting = True
                wait.enter_context(admission.resting(f"GitHub CI on {sha[:10]}"))
            sleep(every_s)
