"""G15.3: every memory slug is traced to a repo file that really holds its token."""
import yaml

from fieldkit import memory_trace
from fieldkit.memory_trace import ROOT

TRACE = yaml.safe_load((ROOT / "rules" / "memory_trace.yaml").read_text(encoding="utf-8"))


def test_every_memory_is_traced_into_source():
    assert len(TRACE) >= 81
    assert memory_trace.problems() == []


def test_a_missing_token_is_caught(tmp_path):
    (tmp_path / "f.md").write_text("hello", encoding="utf-8")
    assert memory_trace.problems(tmp_path, {"a": {"where": "f.md", "token": "nope"}})
    assert memory_trace.problems(tmp_path, {"a": {"where": "g.md", "token": "x"}})
    assert memory_trace.problems(tmp_path, {"a": {}})
    assert not memory_trace.problems(tmp_path, {"a": {"where": "f.md", "token": "HELLO"}})


def test_a_memory_note_with_no_trace_is_listed(tmp_path):
    (tmp_path / "MEMORY.md").write_text("- index\n", encoding="utf-8")
    (tmp_path / "kept.md").write_text("---\nname: kept-one\n---\nbody\n", encoding="utf-8")
    (tmp_path / "new.md").write_text("---\nname: brand-new\n---\nbody\n", encoding="utf-8")
    (tmp_path / "bare.md").write_text("no front matter\n", encoding="utf-8")
    trace = {"kept-one": {"where": "x", "token": "y"}}
    assert memory_trace.untraced(tmp_path, trace=trace) == ["bare", "brand-new"]
    assert memory_trace.untraced(tmp_path, trace={**trace, "brand-new": {}, "bare": {}}) == []


def test_the_eleven_notes_of_2026_12_19_to_22_are_traced():
    for slug in ["everything-left-open-is-normal", "evidence-before-training-prior", "five-languages-only",
                 "help-zero-check-his-logic", "neurodivergent-research-base", "never-stop-work-on-my-reading",
                 "never-sweep-commands-on-a-real-computer", "owner-is-the-nd-tester", "run-tester-path-first",
                 "streamline-audit-authority", "take-screenshots-myself"]:
        assert slug in TRACE, slug


def test_a_lost_lesson_stops_the_push():
    from fieldkit.method import shippreflight
    assert [g for g in shippreflight.load() if g["id"] == "owner-lessons" and g["fn"] == "fieldkit.memory_trace:problems"
            and not g.get("when")]


def test_say_the_cost_is_traced_to_its_dont_rule():
    assert TRACE["say-the-cost-before-obeying"]["where"] == "fieldkit/method/dont.yaml"


def test_the_park_order_of_2026_12_29_is_traced_to_the_park_switch():
    assert "park-switch" in TRACE["no-new-jobs-park-as-ideas"]["token"]


def test_g11_45_the_2010_laptop_note_is_traced_to_its_rule():
    assert TRACE["count-for-the-2010-laptop"]["token"] == "code.the-developers-computer-proves-nothing"
