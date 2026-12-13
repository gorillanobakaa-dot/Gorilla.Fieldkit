"""The chain of command (master plan G11.20): one level up at a time, the owner only through the inbox."""
from fieldkit.zero import chain

ZERO, ME, BOSS = "claude:zero@a", "claude:worker@a", "local_boss"
RECS = {"local_me": {"cliSessionId": "worker-sid", "spawnedFrom": {"sessionId": BOSS}}, BOSS: {}}


def names(rows):
    return [level for level, _station in rows]


def test_levels_are_data():
    assert [row["id"] for row in chain.levels()] == ["worker", "coordinator", "site_zero", "global_zero", "owner"]


def test_worker_has_every_level_above_and_the_owner_last():
    got = chain.above("worker-sid", ME, ZERO, top="claude:top@b", recs=RECS, env={})
    assert names(got) == ["coordinator", "site_zero", "global_zero", "owner"]


def test_one_site_has_no_separate_global_zero():
    assert names(chain.above("worker-sid", ME, ZERO, recs=RECS, env={})) == ["coordinator", "site_zero", "owner"]


def test_a_proven_gone_level_is_passed_over():
    recs = dict(RECS, **{BOSS: {"isArchived": True}})
    assert names(chain.above("worker-sid", ME, ZERO, recs=recs, env={})) == ["site_zero", "owner"]
    assert names(chain.above("worker-sid", ME, ZERO, recs=recs, gone={ZERO}, env={})) == ["owner"]


def test_zero_goes_to_the_global_zero_then_the_owner():
    assert names(chain.above("z", ZERO, ZERO, top="claude:top@b", recs={}, env={})) == ["global_zero", "owner"]
    assert names(chain.above("z", ZERO, ZERO, recs={}, env={})) == ["owner"]


def test_only_a_hard_line_reaches_the_owner(monkeypatch):
    filed, sent = [], []
    monkeypatch.setattr(chain, "_chain", lambda as_name=None: (ZERO, ZERO, [("owner", "inbox")]))
    monkeypatch.setattr(chain, "_inbox", lambda text, command: filed.append((text, command)) or 0)
    monkeypatch.setattr(chain.N, "send", lambda *a, **k: sent.append(a))
    assert chain.escalate("which colour?")[0] == 0
    assert filed == [] and sent == []
    assert chain.escalate("needs the key", "fieldkit x")[0] == 0
    assert filed == [("needs the key", "fieldkit x")] and sent == []


def test_a_question_goes_to_the_nearest_level(monkeypatch):
    sent = []
    monkeypatch.setattr(chain, "_chain", lambda as_name=None: (ME, ZERO, [("coordinator", BOSS), ("owner", "inbox")]))
    monkeypatch.setattr(chain.N, "send", lambda me, text, to="*": sent.append((me, text, to)))
    assert chain.escalate("which file?")[0] == 0
    assert sent == [(ME, "which file?", BOSS)]
