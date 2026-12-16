"""G13.11 part 10: Zero is offered to a new user, never imposed."""
import json

import pytest

from fieldkit.zero import hooks, net, switch


@pytest.fixture
def sw(tmp_path, monkeypatch):
    f = tmp_path / "switch.json"
    monkeypatch.setenv("FIELDKIT_ZERO_SWITCH", str(f))
    monkeypatch.setenv("FIELDKIT_PERMANENT_ZERO", str(tmp_path / "none.json"))
    monkeypatch.setattr(switch, "has_seat", lambda: False)
    return f


def test_new_install_is_off_and_hook_is_silent(sw, monkeypatch):
    assert switch.enabled() is False
    monkeypatch.setattr(net, "load_net", lambda: pytest.fail("the net must not be read when Zero is off"))
    assert net._net_line({"session_id": "abcdef12345678"}, "UserPromptSubmit") == ""
    got = hooks.receive("codex", "UserPromptSubmit", {"session_id": "abcdef12345678", "prompt": "hi"},
                        receive_line=lambda *a: pytest.fail("no Zero check-in when off"))
    assert "Zero" not in json.dumps(got)


def test_on_then_off(sw):
    assert switch.main("on") == 0 and switch.enabled() is True
    assert switch.main("off") == 0 and switch.enabled() is False


def test_hook_checks_in_when_on(sw):
    switch.main("on")
    seen = []
    hooks.receive("codex", "UserPromptSubmit", {"session_id": "abcdef12345678", "prompt": "hi"},
                  receive_line=lambda *a: seen.append(a) or "NET: line")
    assert seen


def test_machine_with_seat_stays_on(sw, monkeypatch):
    monkeypatch.setattr(switch, "has_seat", lambda: True)
    assert switch.enabled() is True
    switch.main("off")                      # an explicit off still wins
    assert switch.enabled() is False


def test_permanent_zero_transcript_on_disk_means_seat(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".claude" / "projects" / "p").mkdir(parents=True)
    (home / ".claude" / "projects" / "p" / "abc.jsonl").write_text("{}", encoding="utf-8")
    perm = tmp_path / "perm.json"
    perm.write_text(json.dumps({"transcripts": ["abc"]}), encoding="utf-8")
    monkeypatch.setenv("FIELDKIT_PERMANENT_ZERO", str(perm))
    monkeypatch.setattr(switch.Path, "home", classmethod(lambda cls: home))
    assert switch.has_seat() is True


def test_offer_once_no_answer_is_off(sw):
    assert switch.offer(ask=lambda p: "") is True
    assert switch.enabled() is False
    assert switch.offer(ask=lambda p: pytest.fail("never asked twice")) is False


def test_offer_yes_turns_on(sw):
    switch.offer(ask=lambda p: "y")
    assert switch.enabled() is True


def test_tip_once_only_when_off(sw):
    assert switch.tip() == switch.TIP
    assert switch.tip() == ""
    switch.main("on")
    assert switch.tip() == ""


def test_help_flag_exits_zero(sw, monkeypatch, capsys):
    monkeypatch.setattr(switch.sys, "argv", ["fieldkit", "zero", "on", "--help"])
    assert switch.main("on") == 0
    assert "usage" in capsys.readouterr().out
    assert not sw.exists()                  # --help changes nothing
