"""G15.3: every memory slug is traced to a repo file that really holds its token."""
import yaml

from fieldkit import memory_trace
from fieldkit.memory_trace import ROOT

TRACE = yaml.safe_load((ROOT / "rules" / "memory_trace.yaml").read_text(encoding="utf-8"))


def test_every_memory_is_traced_into_source():
<<<<<<< HEAD
    assert len(TRACE) >= 81
    assert problems(TRACE) == []
=======
    assert len(TRACE) >= 79
    assert memory_trace.problems() == []
>>>>>>> origin/main


def test_a_missing_token_is_caught(tmp_path):
    (tmp_path / "f.md").write_text("hello", encoding="utf-8")
    assert memory_trace.problems(tmp_path, {"a": {"where": "f.md", "token": "nope"}})
    assert memory_trace.problems(tmp_path, {"a": {"where": "g.md", "token": "x"}})
    assert memory_trace.problems(tmp_path, {"a": {}})
    assert not memory_trace.problems(tmp_path, {"a": {"where": "f.md", "token": "HELLO"}})
