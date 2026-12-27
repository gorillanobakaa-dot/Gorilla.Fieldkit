import subprocess

from fieldkit.method import ship


def _repo(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    return str(tmp_path)


def test_g19_273_a_push_the_network_refused_is_tried_again_by_the_keeper(tmp_path):
    repo = _repo(tmp_path)
    line = ship.note_retry(repo, "branch", "fix/x", "abc", now=1000.0, after=300)
    assert "by the keeper" in line and "tried again at" in line
    ship.note_retry(repo, "tag", "v1", now=1000.0, after=300)
    assert ship.due_retries(repo, now=1100.0) == []              # the case is there: two records, none due yet
    due = ship.due_retries(repo, now=1301.0)
    assert {(r["kind"], r["ref"]) for r in due} == {("branch", "fix/x"), ("tag", "v1")}
    ship.clear_retry(repo, "branch", "fix/x")                    # the send succeeded: the record goes
    assert [r["ref"] for r in ship.due_retries(repo, now=1301.0)] == ["v1"]
    ship.note_retry(repo, "tag", "v1", now=2000.0, after=300)     # a second failure replaces, never doubles
    assert len(ship.due_retries(repo, now=9999.0)) == 1


def test_g19_321_a_due_retry_is_run_by_the_keeper_rule(tmp_path):
    from fieldkit.lifecycle import keeper
    repo = _repo(tmp_path)
    ship.note_retry(repo, "tag", "v9", now=1.0, after=1)
    assert [r["ref"] for r in ship.due_retries(repo)] == ["v9"]       # the case is there: one due record
    seen = []
    res = ship.run_due_retries(repo, tag_fn=lambda r, t: seen.append(t) or {"ok": True})
    assert seen == ["v9"] and res == [("tag", "v9", True)]

    class P:
        ship_retries = staticmethod(lambda: res)
    acts = keeper.rule_ship_retry(P(), {}, {}, {"now": 0})
    assert len(acts) == 1 and "v9" in str(acts)
    assert "ship_retry" in keeper.RULES
