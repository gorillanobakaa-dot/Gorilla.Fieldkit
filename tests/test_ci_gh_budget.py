"""The GITHUB_TOKEN installation limit (about 1,000 REST calls an hour per repository): CI reads GitHub through one
snapshot per run, not once per job. These tests keep it that way (owner 2026-11-23: no more hour-long waits)."""
from pathlib import Path

import yaml

from fieldkit.method import train

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"

# Jobs that may carry the token: the snapshot job, and each job below with its reason. A new job with a token is a
# new door on the quota: add it here with its reason (and use the snapshot if it reads the open PRs).
ALLOWED = {
    ("tests.yml", "selection"): "the one ci-durations fetch of the run, handed on as an artifact; and the nightly "
                                "coverage map for the selection (one list call, one download, no loop)",
    ("tests.yml", "durations"): "fallback fetch only when selection handed none on",
    ("tests.yml", "shard-ubuntu-latest"): "FIELDKIT_CI_READ_TOKEN: reuse-CI evidence reads per shard (next to cut: hand them over in the selection artifact)",
    ("tests.yml", "shard-windows-latest"): "same as the Linux shard",
    ("tests.yml", "e2e-pack"): "owner, inbox 751: one release-list read by auditbin_fetch.py, only after GitHub refused "
                               "a read without a pass (ci_e2e_run.pack_env keeps it from every other script)",
    ("proofs.yml", "pick"): "the one coverage map fetch of a proof run, handed to its shards as an artifact",
    ("e2e-l15.yml", "snapshot"): "the one read of the open PRs for the ship-batch jobs",
}
# own workflow, one run a day, not part of the PR run; the two data packs (G9.7 win-kb, G9.13 lex) are started by hand
# and hold the token only for `gh release create` when a person sets publish=true
OWN_WORKFLOWS = ("leakgate-linux.yml", "release.yml", "lex-pack.yml", "win-kb-pack.yml")
SNAPSHOT_USERS = [f"e2e-ship-batch-{k}-{o}" for k in ("collect", "select") for o in ("linux", "windows")]
SNAPSHOT_JOB = "snapshot"


def _jobs():
    for f in sorted(WORKFLOWS.glob("*.yml")):
        for name, job in (yaml.safe_load(f.read_text(encoding="utf-8")).get("jobs") or {}).items():
            yield f.name, name, job


def has_token(job):
    text = yaml.safe_dump(job)
    return "github.token" in text or "GITHUB_TOKEN" in text


def unknown_token_jobs(jobs):
    """(file, job) pairs that hold the shared token and are neither allowed nor a snapshot user."""
    return [(f, n) for f, n, job in jobs
            if has_token(job) and (f, n) not in ALLOWED and f not in OWN_WORKFLOWS
            and not (f == "e2e-l15.yml" and (n in SNAPSHOT_USERS or n.startswith("e2e-ship-batch-")))]


def snapshot_problems(name, job):
    text = yaml.safe_dump(job)
    out = []
    if job.get("needs") != SNAPSHOT_JOB:
        out.append("needs: snapshot missing")
    if "name: gh-snapshot" not in text or "FIELDKIT_GH_SNAPSHOT" not in text:
        out.append("does not download and use the snapshot")
    if "continue-on-error: true" not in text:
        out.append("a missing snapshot must read live, never skip")
    return out


def test_only_known_jobs_carry_the_token():
    assert not unknown_token_jobs(list(_jobs())), unknown_token_jobs(list(_jobs()))


def test_the_guard_can_fail():
    bad = [("tests.yml", "coverage", {"steps": [{"run": "gh api x", "env": {"GH_TOKEN": "${{ github.token }}"}}]})]
    assert unknown_token_jobs(bad) == [("tests.yml", "coverage")]
    assert snapshot_problems("x", {"steps": [{"run": "python .github/e2e/ship_batch_collect.py"}]})


def test_ship_batch_read_jobs_use_the_snapshot():
    jobs = {n: j for f, n, j in _jobs() if f == "e2e-l15.yml"}
    for name in SNAPSHOT_USERS:
        assert snapshot_problems(name, jobs[name]) == [], name


def test_the_snapshot_job_runs_exactly_when_a_job_that_needs_it_runs(monkeypatch):
    """G18.58: the snapshot job had no condition, so every call of e2e-l15 paid for it."""
    monkeypatch.chdir(WORKFLOWS.parents[1])
    monkeypatch.syspath_prepend(str(WORKFLOWS.parent))
    import ci_e2e
    jobs = {n: j for f, n, j in _jobs() if f == "e2e-l15.yml"}
    assert jobs[SNAPSHOT_JOB]["if"] == ci_e2e.CONDITION.format(name=SNAPSHOT_JOB)
    for script, needs_it in (("collect", True), ("select", True), ("status", False)):
        chosen = ci_e2e.select([f".github/e2e/ship_batch_{script}.py"])["e2e_l15"]
        assert chosen and (SNAPSHOT_JOB in chosen) == needs_it, chosen


def _fake_gh(calls, rc=0, out='[{"number": 1}]'):
    def run(argv, **kw):
        calls.append(argv)
        return type("R", (), {"returncode": rc, "stdout": out, "stderr": "HTTP 403" if rc else ""})()
    gh = train.GH.__new__(train.GH)
    gh.repo, gh.run, gh.slug = ".", run, "o/r"
    return gh


def test_snapshot_replays_reads_and_never_replays_writes(tmp_path, monkeypatch):
    monkeypatch.setenv(train.SNAPSHOT_ENV, str(tmp_path))
    calls = []
    gh = _fake_gh(calls)
    assert gh.prs() == [{"number": 1}] and gh.prs() == [{"number": 1}]
    assert len(calls) == 1                                    # the second read came from the snapshot
    gh.comment(5, "hi")
    gh.comment(5, "hi")
    assert len(calls) == 3                                    # a write is never replayed


def test_a_failed_read_is_not_kept(tmp_path, monkeypatch):
    monkeypatch.setenv(train.SNAPSHOT_ENV, str(tmp_path))
    calls = []
    gh = _fake_gh(calls, rc=1, out="")
    assert gh._gh("pr", "list")[0] == 1 and gh._gh("pr", "list")[0] == 1
    assert len(calls) == 2 and not list(tmp_path.iterdir())


def test_no_snapshot_folder_means_live_reads(monkeypatch):
    monkeypatch.delenv(train.SNAPSHOT_ENV, raising=False)
    assert train._snapshot_read(("pr", "list")) is None


def test_durations_job_skips_instead_of_failing_when_history_is_unreadable():
    """G12.1: 16 of 36 red PR runs on 2026-12-13 were this job failing after the hourly API budget ran out. A failed
    fetch must skip the upload (the history stays) and never turn the run red."""
    job = yaml.safe_load((WORKFLOWS / "tests.yml").read_text(encoding="utf-8"))["jobs"]["durations"]
    steps = {s.get("id"): s for s in job["steps"] if s.get("id")}
    run = steps["merge"]["run"]
    assert "|| true" in run and "skip=1" in run and "exit 0" in run
    up = [s for s in job["steps"] if s.get("with", {}).get("name") == "ci-durations"][0]
    assert "steps.merge.outputs.skip" in up["if"]
