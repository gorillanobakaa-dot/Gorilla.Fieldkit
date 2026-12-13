"""G12.7: the local GitHub corpus, the cause -> effect rules, and the audit that applies them."""
from fieldkit.github import audit, ghdocs
from test_github_audit import Fake, _run


def test_every_entry_has_address_words_facts():
    for e in ghdocs.corpus()["entries"]:
        assert e["url"].startswith("https://docs.github.com/"), e["id"]
        assert e["facts"] and e["words"] and e["topic"], e["id"]


def test_search_finds_by_word_and_ranks():
    ids = [e["id"] for e in ghdocs.search(["merge", "queue"])]
    assert ids[0] == "merge-queue"
    assert ghdocs.search(["zzzznothing"]) == []


def test_every_rule_names_known_settings_and_docs():
    sp = audit.speed()["settings"]
    docs = {e["id"] for e in ghdocs.corpus()["entries"]}
    for r in ghdocs.rules():
        assert set(r["when"]) <= set(sp), r["id"]
        assert set(r["when"].values()) <= {"gap", "ok"}, r["id"]
        assert r["docs"] and set(r["docs"]) <= docs, r["id"]
        assert r["cap"] in ("serial", "person", "batch", "none"), r["id"]


def test_interactions_need_every_condition():
    assert [r["id"] for r in ghdocs.interactions({"checks_up_to_date": "gap", "merge_queue": "gap"})] == ["serial-merges"]
    assert ghdocs.interactions({"checks_up_to_date": "gap", "merge_queue": "ok"}) == []
    assert ghdocs.interactions({"checks_up_to_date": "gap"}) == []


def test_queue_of_one_needs_group_size_one():
    st = {"merge_queue": "gap"}
    assert any(r["id"] == "queue-of-one" for r in ghdocs.interactions(st, 1))
    assert not any(r["id"] == "queue-of-one" for r in ghdocs.interactions(st, 5))


def test_audit_reports_settings_together_and_measured_first(monkeypatch):
    f = Fake()
    f.ruleset([{"type": "required_status_checks", "parameters": {
        "strict_required_status_checks_policy": True, "required_status_checks": [{"context": "test"}]}}])
    r = _run(f, monkeypatch)
    assert "green-waits-for-a-person" in {t["id"] for t in r["together"]}
    text = audit.render(r)
    assert "TOGETHER (green-waits-for-a-person)" in text
    assert text.index("Merges actually made, measured") < text.index("Combined:")


def test_cli_docs_runs(capsys):
    assert ghdocs.main(["concurrency"]) == 0
    assert "concurrency-groups" in capsys.readouterr().out
    assert ghdocs.main(["--effects"]) == 0
    assert ghdocs.main(["zzzznothing"]) == 3
