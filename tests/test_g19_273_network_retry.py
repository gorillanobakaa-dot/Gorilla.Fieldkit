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


def test_g19_273_the_keeper_rule_sends_a_due_tag_again(tmp_path, monkeypatch):
    from fieldkit.lifecycle import keeper
    repo = _repo(tmp_path)
    ship.note_retry(repo, "tag", "v9", now=1000.0, after=300)
    sent = []
    monkeypatch.setattr(ship, "push_tag", lambda r, t, **k: sent.append(t) or {"ok": True, "state": "tag-pushed"})
    port = type("P", (), {"repo": repo})()
    assert keeper.rule_push_retry(port, {}, {}, {"now": 1100.0}) == [] and sent == []   # not due yet
    acts = keeper.rule_push_retry(port, {}, {}, {"now": 1400.0})
    assert sent == ["v9"] and acts
