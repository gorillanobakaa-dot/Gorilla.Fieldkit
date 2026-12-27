"""G19.304 (first stage): the CI rate reader never fails a job; the slots comment says where the headroom is."""
import importlib.util
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _rate():
    spec = importlib.util.spec_from_file_location("ci_rate_under_test", ROOT / ".github" / "ci_rate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_g19_304_a_missing_gh_or_a_timeout_ends_the_rate_reader_soft(monkeypatch, capsys):
    mod = _rate()
    for err in (FileNotFoundError("gh"), subprocess.TimeoutExpired("gh", 60)):
        def boom(*a, **k):
            raise err
        monkeypatch.setattr(mod.subprocess, "run", boom)
        assert mod.main(["start"]) == 0
        assert "budget unreadable" in capsys.readouterr().out


def test_g19_304_the_slots_comment_does_not_promise_a_reserve_that_is_zero():
    text = (ROOT / ".github" / "ci.yaml").read_text(encoding="utf-8")
    assert "reserve: 0" in text and "is the headroom for small jobs" not in text
