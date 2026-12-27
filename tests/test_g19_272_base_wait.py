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
