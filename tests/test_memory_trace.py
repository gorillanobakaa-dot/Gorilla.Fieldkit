"""G15.3: each memory note traced in rules/memory_trace.yaml still has its enforcer in the source."""
from fieldkit import memory_trace


def test_every_traced_memory_has_its_enforcer():
    assert memory_trace.problems() == []


def test_a_missing_enforcer_is_found(tmp_path):
    (tmp_path / "rules").mkdir()
    (tmp_path / "rules" / "principles.yaml").write_text("- id: a\n", encoding="utf-8")
    (tmp_path / "rules" / "memory_trace.yaml").write_text(
        "x: {principle: b}\ny: {file: nope.py, needle: z}\nz: {}\nok: {principle: a}\n", encoding="utf-8")
    got = memory_trace.problems(tmp_path)
    assert len(got) == 3 and not any(g.startswith("ok") for g in got)
