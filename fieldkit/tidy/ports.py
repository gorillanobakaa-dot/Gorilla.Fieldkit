"""Import CI evidence for the trial merge of a branch into a published release."""
import json
import os
import tempfile
from pathlib import Path

from .inventory import Unverified, call


def record(repo, run_id, release, build_job, test_job):
    if not release or run_id <= 0 or not build_job or not test_job or build_job == test_job:
        raise Unverified("port evidence requires a release, a run ID and distinct build and release-test jobs")
    slug = call(repo, ["gh", "repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner"]).strip()
    run = json.loads(call(repo, ["gh", "run", "view", str(run_id), "-R", slug, "--json",
                                 "headSha,status,conclusion,jobs,url"]))
    if (run["status"], run["conclusion"]) != ("completed", "failure"):
        raise Unverified("trial merge CI has no completed failure")
    jobs = []
    for name, outcome in ((build_job, "success"), (test_job, "failure")):
        matches = [j for j in run["jobs"] if j["name"] == name]
        if len(matches) != 1 or matches[0]["conclusion"] != outcome:
            raise Unverified(f"CI does not confirm {name} = {outcome}")
        jobs.append(matches[0])
    merge = run["headSha"]
    parents = json.loads(call(repo, ["gh", "api", f"repos/{slug}/commits/{merge}", "--jq",
                                     "[.parents[].sha]"]))
    if len(parents) != 2 or parents[0] != release or parents[1] == release:
        raise Unverified("CI did not run on a trial merge into this release")
    tip = parents[1]
    files = call(repo, ["git", "diff", "--no-renames", "--name-only", "-z", f"{release}...{tip}"]).split("\0")
    receipt = dict(tip=tip, release=release, merge=merge, build="passed", release_tests="failed",
                   files=[f for f in files if f], evidence=" ".join([run["url"], *(j["url"] for j in jobs)]))
    if not receipt["files"]:
        raise Unverified("trial merge has no branch changes")
    common = Path(call(repo, ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"]).strip())
    root = common / "fieldkit/tidy/ports"
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=root, delete=False) as stream:
        json.dump(receipt, stream)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(stream.name, root / f"{tip}-{release}.json")
