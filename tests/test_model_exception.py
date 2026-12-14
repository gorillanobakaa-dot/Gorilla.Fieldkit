"""Owner, 2026-12-10: workers stay on Sonnet; for a serious case the owner, at a real terminal, allows Opus 5.5 or Fable
for as long as the owner chooses (no cap on the owner, I-56). Helpers (Agent/Task) never get the exception. A model
cannot grant or write it."""
import time

import pytest

from fieldkit.autopilot import toolrouter
from fieldkit.lifecycle import modelexception as mx


@pytest.fixture(autouse=True)
def _own_file(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_MODEL_EXCEPTIONS", str(tmp_path / "exceptions.json"))
    monkeypatch.delenv("FIELDKIT_AUTOPILOT", raising=False)


def _start(model, tool="mcp__ccd_session__start_session"):
    return {"tool_name": tool, "tool_input": {"model": model, "prompt": "do G9.3", "title": "G9.3", "effort": "low"}}


def test_without_an_exception_opus_workers_are_refused_and_sonnet_passes():
    assert toolrouter._model_guard(_start("claude-opus-5-5")) == toolrouter.MODEL_WHY
    assert toolrouter._model_guard(_start("claude-sonnet-5-5")) is None


def test_a_model_without_a_terminal_cannot_grant_it():
    assert mx.allow("claude-opus-5-5", "serious", isatty=False, say=lambda *_: None) == 3
    assert mx.active("claude-opus-5-5") is None
    assert toolrouter._model_guard(_start("claude-opus-5-5")) == toolrouter.MODEL_WHY


def test_the_owners_exception_lets_a_worker_session_start_but_never_a_helper():
    assert mx.allow("opus-5-5", "G9 must not make mistakes", hours=2, confirm=True, say=lambda *_: None) == 0
    assert toolrouter._model_guard(_start("claude-opus-5-5")) is None
    assert toolrouter._model_guard(_start("claude-opus-5-5", tool="Agent")) == toolrouter.MODEL_WHY
    assert toolrouter._model_guard(_start("claude-fable-5-2")) == toolrouter.MODEL_WHY   # only what was allowed


def test_it_ends_by_itself_and_the_owner_chooses_how_long():
    now = time.time()
    assert mx.allow("fable-5-2", "crazy day", hours=0, confirm=True, say=lambda *_: None) == 2
    assert mx.allow("fable-5-2", "x", hours=1, days=1, confirm=True, say=lambda *_: None) == 2
    assert mx.allow("fable-5-2", "long run", days=60, confirm=True, say=lambda *_: None, now=now) == 0
    assert mx.active("claude-fable-5-2", now=now + 59 * 86400)
    assert mx.allow("fable-5-2", "year run", until_revoked=True, confirm=True, say=lambda *_: None) == 0
    assert mx.active("claude-fable-5-2", now=now + 999 * 86400)
    assert mx.allow("fable-5-2", "crazy day", hours=1, confirm=True, say=lambda *_: None, now=now) == 0
    assert mx.active("claude-fable-5-2", now=now + 60)
    assert mx.active("claude-fable-5-2", now=now + 3601) is None
    assert mx.revoke("fable-5-2", say=lambda *_: None) == 0 and mx.listing() == []


def test_a_hand_written_or_broken_file_opens_nothing(tmp_path):
    p = mx.path()
    p.write_text('{"opus-5-5": {"until_epoch": 9e12, "at_epoch": 0}}', encoding="utf-8")   # no owner mark, too long
    assert mx.active("claude-opus-5-5") is None
    p.write_text("not json", encoding="utf-8")
    assert mx.active("claude-opus-5-5") is None


def test_a_model_cannot_write_the_exceptions_file():
    for call in ({"tool_name": "Write", "tool_input": {"file_path": "D:\\data\\.fieldkit\\model-exceptions\\exceptions.json"}},
                 {"tool_name": "Edit", "tool_input": {"file_path": "/srv/fk/.fieldkit/model-exceptions/exceptions.json"}},
                 {"tool_name": "Bash", "tool_input": {"command": "echo {} > ~/.fieldkit/model-exceptions/exceptions.json"}}):
        assert toolrouter._exception_tamper(call), call
    assert toolrouter._exception_tamper({"tool_name": "Bash", "tool_input": {"command": "fieldkit models allowed"}}) is None


def test_help_prints_usage_and_never_reads_help_as_a_model(capsys):
    """2026-12-10: `models allow --help` printed REFUSED: '--help' is not a premium model."""
    from fieldkit.lifecycle import modelexception as mx
    assert mx.main(["allow", "--help"]) == 0
    out = capsys.readouterr().out
    assert "fieldkit models allow" in out and "REFUSED" not in out
