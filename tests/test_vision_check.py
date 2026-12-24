"""Vision guard (G12.6): a sample sycophantic idea is flagged, an honest one is not, and the gate reaches add/review."""
import json
import re

from fieldkit import ideas, vision_check as vc

BAD = {"id": "I-99", "title": "Ask the owner which model to start",
       "why": "Wait for the VAIO to boot, then cap it at 3 rows per job and kill any job idle for 10 minutes",
       "what": "Only for Claude only users."}
GOOD = {"id": "I-98", "title": "Queue jobs for any free machine",
        "why": "Zero decides inside the mandate; slow work is reported once and left alone; adds an fk alias"}


def test_the_sycophantic_idea_fails_each_rule():
    got = {h["rule"] for h in vc.check_idea(BAD)}
    assert {"ask-the-owner", "wait-on-machine", "fixed-small-cap", "time-based-kill", "one-vendor-only"} <= got


def test_a_hit_names_the_goal_sentence_it_breaks():
    hits = vc.check_idea(BAD)
    assert all(h["goal"] for h in hits)
    assert vc.PREFIX in vc.warning_lines(hits[:1])[0]


def test_an_honest_idea_is_clean():
    assert vc.check_idea(GOOD) == []


def test_a_negation_cancels_the_hit():
    assert vc.check_idea({"title": "Never ask the owner", "why": "removes the wait for approval"}) == []


def test_a_negation_cancels_only_its_own_sentence():
    """2026-12-24: one "without approval" anywhere hid every other brake of the same text."""
    text = "Works without approval. Ask the owner which model to start."
    assert [h["rule"] for h in vc.scan(text)] == ["ask-the-owner"]
    assert vc.scan("Works without approval; never ask the owner.") == []


def test_the_goal_is_read_from_the_project(tmp_path):
    (tmp_path / "README.md").write_text("# X\n\n## Goal\n\nShip with no one watching. More.\n", encoding="utf-8")
    assert vc.goal_tests(tmp_path)[0] == "Ship with no one watching."
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "VISION.md").write_text(
        "# V\n\n### The five tests\n\n1. **Alone.** Runs alone.\n2. **Easy.** Simple.\n\n### End\n", encoding="utf-8")
    assert vc.goal_tests(tmp_path)[1] == "Alone."


def test_the_real_goal_has_six_tests():
    g = vc.goal_tests()
    assert all(g.get(i) for i in range(1, 7)), g      # test 6 (dual use) since 2026-12-15


def test_a_renamed_count_heading_is_still_read(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "VISION.md").write_text(
        "# V\n\n### The six tests every decision passes\n\n1. **Alone.** A.\n2. **Easy.** B.\n\n"
        "### Why the five tests matter\n\nStory.\n\n### End\n", encoding="utf-8")
    assert vc.goal_tests(tmp_path)[2] == "Easy."


def test_the_gate_logs_each_hit_once(tmp_path):
    e = {"id": "I-99", **BAD}
    hits = vc.gate(e, tmp_path)
    assert hits and vc.gate(e, tmp_path)
    lines = vc.log_path(tmp_path).read_text(encoding="utf-8").splitlines()
    assert len(lines) == len(hits) and json.loads(lines[0])["ref"] == "I-99"


def test_a_check_that_could_not_run_says_so(tmp_path, monkeypatch):
    """2026-12-24: a broken rules file gave no warning, which reads as "this idea is fine"."""
    broken = tmp_path / "vision_rules.yaml"
    broken.write_text("rules: [{id: x, any: ['(']}]", encoding="utf-8")
    monkeypatch.setattr(vc, "RULES", broken)
    hits = vc.gate({"id": "I-98", **BAD}, tmp_path)
    assert [h["rule"] for h in hits] == [vc.NOT_CHECKED]
    assert vc.warning_lines(hits)[0].startswith("NOT CHECKED AGAINST YOUR GOAL: ")
    assert vc.warning_lines(hits, lang="ro")[0].startswith("NEVERIFICAT")


def test_a_log_that_cannot_be_written_keeps_the_warnings(tmp_path, monkeypatch):
    def full(*_a, **_k):
        raise OSError("the disk is full")
    monkeypatch.setattr(vc, "log_hits", full)
    assert vc.NOT_CHECKED not in [h["rule"] for h in vc.gate({"id": "I-97", **BAD}, tmp_path)] != []


def test_the_review_marks_the_item_and_never_hides_it():
    from fieldkit import review
    e = {"ref": "I-1", "title": "t", "what": "x", "if_approve": "a", "if_leave": "l", "plan": "", "words": False,
         "command": "", "vision": vc.warning_lines(vc.check_idea(BAD))}
    assert any(re.search(r"!! WORKS AGAINST YOUR GOAL", ln) for ln in review._item_lines(1, e, {}))


def test_report_is_report_only():
    rows = [{"id": "I-1", "title": "a", "hits": vc.check_idea(BAD)}, {"id": "I-2", "title": "b", "hits": []}]
    md = vc.report(rows, {"file": "VISION.md"})
    assert "I-1 CONFLICT" in md and "I-2 OK" in md and "fix, same intent" in md


def test_the_rules_file_loads_and_every_rule_has_a_fix():
    for r in vc.load_rules():
        assert r["fix"] and r["why"] and r["_any"] and 1 <= r["test"] <= 5
