"""Conduct slips (G15.46): an agent's own mistake seen twice must name a gate that exists, like a CI signature."""
import json
from pathlib import Path

import pytest

from fieldkit.method import lessons

ROOT = Path(__file__).resolve().parents[1]


def sigs(gate=""):
    return {"x-slip": {"id": "x-slip", "gate": gate}}


def test_slip_records_a_sighting_and_refuses_an_unknown_id(tmp_path):
    p = tmp_path / "c.jsonl"
    row = lessons.slip("x-slip", "pushed by hand", path=p, sigs=sigs(), now=lambda: 100)
    assert row["sig"] == "x-slip" and json.loads(p.read_text())["evidence"] == "pushed by hand"
    with pytest.raises(ValueError):
        lessons.slip("nope", "e", path=p, sigs=sigs())
    with pytest.raises(ValueError):
        lessons.slip("x-slip", "  ", path=p, sigs=sigs())


def test_seen_twice_without_a_gate_fails_but_once_or_with_a_gate_passes():
    two = [{"sig": "x-slip", "at": 1}, {"sig": "x-slip", "at": 2}]
    f = lessons.conduct_check(two, sigs(""), gates=set(), root=ROOT)
    assert f and f[0]["sig"] == "x-slip" and f[0]["seen"] == 2
    assert lessons.conduct_check(two[:1], sigs(""), gates=set(), root=ROOT) == []
    assert lessons.conduct_check(two, sigs("tests/test_lessons_conduct.py"), gates=set(), root=ROOT) == []
    assert lessons.conduct_check(two, sigs("tests/no_such_file.py"), gates=set(), root=ROOT)


def test_every_seeded_gate_exists():
    s = lessons.conduct_signatures()
    assert len(s) >= 14
    for sid, row in s.items():
        assert row.get("plain") and row.get("spot") and row.get("source"), sid
        if row.get("gate"):
            assert lessons.gate_exists(row["gate"], root=ROOT), (sid, row["gate"])


def test_the_cli_slip_then_check_exits_3_for_a_repeat_without_a_gate(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FIELDKIT_LESSONS_DIR", str(tmp_path))
    assert lessons.main(["slip", "model-rule-contradiction", "--evidence", "first"]) == 0
    assert lessons.main(["check"]) == 0
    assert lessons.main(["slip", "model-rule-contradiction", "--evidence", "second"]) == 0
    assert lessons.main(["check"]) == 3
    assert "model-rule-contradiction" in capsys.readouterr().out


def test_repeat_count_shows_in_the_notice_and_the_review(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LESSONS_DIR", str(tmp_path))
    assert lessons.conduct_notice() == ""                      # target 0: quiet
    lessons.slip("hand-typed-push-in-background", "again")     # a gated signature seen again: the gate did not hold
    assert "CONDUCT REPEATS" in lessons.conduct_notice()
    assert any("Conduct repeats" in x for x in lessons.review_lines())


REUSE = ("ci-tests: nothing reused from 2 earlier result file(s) of heads abc1234 - "
         "other runner image or packages: 2\n")


def test_the_counter_ignores_a_lesson_found_only_outside_the_failing_lines(tmp_path):
    """G18.44: a line every first run prints must not count as a sighting of a red that names its failing test."""
    led = tmp_path / "s.jsonl"
    r = lessons.record(REUSE + "FAILED tests/test_x.py::test_y - AssertionError: nothing\n", sha="a", path=led)
    assert "ci-reuse-stays-zero" not in r["matched"]
    r = lessons.record(REUSE + "the job ended\n", sha="b", path=led)
    assert "ci-reuse-stays-zero" in r["matched"]


def test_the_review_reads_each_ledger_once(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LESSONS_DIR", str(tmp_path))
    reads, real = [], lessons.sightings
    monkeypatch.setattr(lessons, "sightings", lambda path=None: (reads.append(path), real(path))[1])
    lessons.review_lines()
    assert len(reads) == 2           # the CI ledger and the conduct ledger, once each (was five reads)
