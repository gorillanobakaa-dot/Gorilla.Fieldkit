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


@pytest.fixture
def person(monkeypatch):
    """A person at a real terminal: the only place the offer may ask."""
    monkeypatch.setattr(switch, "at_screen", lambda: True)


def test_piped_stdin_never_feeds_the_offer(sw, monkeypatch):
    """PR 1803 red main: `fk` read the e2e search sentence as the Y/N answer. A pipe is never asked."""
    from fieldkit.capture import cleanslate
    monkeypatch.setattr(cleanslate, "real_terminal", lambda: False)
    assert switch.offer(ask=lambda p: pytest.fail("a pipe must never be read for the offer")) is False
    assert not sw.exists() and switch.enabled() is False      # nothing recorded: a person is still asked later


@pytest.mark.parametrize("env", [("FIELDKIT_AUTOPILOT", "1"), ("FIELDKIT_TASK_ID", "T-1"), ("FIELDKIT_JOB_DIR", "x"),
                                 ("CI", "true")])
def test_no_person_env_is_never_asked(sw, monkeypatch, env):
    from fieldkit.capture import cleanslate
    monkeypatch.setattr(cleanslate, "real_terminal", lambda: True)
    for k in ("FIELDKIT_AUTOPILOT",) + switch.NO_PERSON_ENV:
        monkeypatch.delenv(k, raising=False)
    assert switch.at_screen() is True
    monkeypatch.setenv(*env)
    assert switch.offer(ask=lambda p: pytest.fail(f"{env[0]} has nobody to answer")) is False
    assert not sw.exists()


def test_offer_once_no_answer_is_off(sw, person):
    assert switch.offer(ask=lambda p: "") is True
    assert switch.enabled() is False
    assert switch.offer(ask=lambda p: pytest.fail("never asked twice")) is False


def test_offer_yes_turns_on(sw, person):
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


def test_seat_found_once_then_one_file_check(tmp_path, monkeypatch):
    """G18.20: has_seat runs at every hook; after the first find it must not walk every project folder again."""
    home = tmp_path / "home"
    for i in range(30):
        (home / ".claude" / "projects" / f"p{i}").mkdir(parents=True)
    (home / ".claude" / "projects" / "p29" / "abc.jsonl").write_text("{}", encoding="utf-8")
    perm = tmp_path / "perm.json"
    perm.write_text(json.dumps({"transcripts": ["abc"]}), encoding="utf-8")
    monkeypatch.setenv("FIELDKIT_PERMANENT_ZERO", str(perm))
    monkeypatch.setenv("FIELDKIT_ZERO_SWITCH", str(tmp_path / "z" / "switch.json"))
    monkeypatch.setattr(switch.Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr(net, "load_net", lambda: {})
    assert switch.has_seat() is True
    import os as _os
    monkeypatch.setattr(_os, "scandir", lambda *a: pytest.fail("the folder scan must not run again"))
    assert switch.has_seat() is True


def test_open_net_answers_before_any_scan(tmp_path, monkeypatch):
    monkeypatch.setattr(net, "load_net", lambda: {"open": True})
    monkeypatch.setattr(net, "is_open", lambda n: True)
    import os as _os
    monkeypatch.setattr(_os, "scandir", lambda *a: pytest.fail("an open net answers without the folder scan"))
    assert switch.has_seat() is True
