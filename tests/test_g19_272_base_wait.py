import subprocess

from fieldkit.method import ship


def test_g19_272_a_pull_request_merges_once_its_base_requires_the_checks(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    repo = str(tmp_path)
    line = ship.note_base_wait(repo, "main", 77, now=1000.0)
    ship.note_base_wait(repo, "main", 77, now=9000.0)            # held again: the first time stays
    waits = ship.base_waits(repo)
    assert len(waits) == 1 and waits[0] == line and "PR #77 waits for a required check on main since" in line
    ship.clear_base_wait(repo, 77)                               # the base requires the checks: the PR goes its way
    assert ship.base_waits(repo) == []


def test_g19_272_rearm_merges_a_waiting_pull_request_once_the_base_requires_both(tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    repo = str(tmp_path)
    ship.note_base_wait(repo, "main", 77, now=1000.0)
    calls = []
    state = {"missing": ["a", "b"]}
    monkeypatch.setattr(ship, "unrequired", lambda run, r, b: (state["missing"], ""))
    monkeypatch.setattr("fieldkit.method.batch.train_on", lambda slug: False)
    monkeypatch.setattr("fieldkit.method.batch.keeper_runs_train", lambda slug: False)
    monkeypatch.setattr("fieldkit.method.shiprelease.repo_slug", lambda r: "o/r")

    def gh(run, r, *a):
        calls.append(a)
        return True, '{"headRefOid": "abc", "state": "OPEN"}', ""
    monkeypatch.setattr(ship, "_gh", gh)
    assert ship.rearm_base_waits(repo) == [] and len(ship.base_waits(repo)) == 1 and not calls   # still unrequired
    state["missing"] = []
    out = ship.rearm_base_waits(repo)
    assert len(out) == 1 and ship.base_waits(repo) == []
    assert ("pr", "merge", "77", "--auto", "--merge", "--match-head-commit", "abc") in calls
