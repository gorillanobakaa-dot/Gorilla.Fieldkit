"""E10: no message leaves a reader with an open question (owner 2026-12-19). Runs in CI on Windows and Linux."""
import os
import re

import pytest

from fieldkit.autopilot import inbox
from fieldkit.method import tester_path
from fieldkit.ui import message

SHARDS = 6


def test_say_has_the_four_parts_in_order():
    t = message.say("There is no plan here", "this folder is not a Fieldkit project", "nothing is lost", "type: fk next")
    assert t.splitlines() == ["There is no plan here.", "this folder is not a Fieldkit project.", "nothing is lost.", "type: fk next."]
    assert message.problems(t) == []
    with pytest.raises(ValueError):
        message.say("", "why")


@pytest.mark.parametrize("text,word", [
    ("Traceback (most recent call last):\n  boom", "traceback"),
    ("docs/HARNESS-PLAN.md is missing here", "bare-path-missing"),
    ("this is a trun...ated word", "cut-word"),
    ("files: ?", "unknown-count"),
    ("more to come", "more-to-come"),
    ("see G15.5 for the rest", "internal-code"),
    ("Cannot open the plan.", "no next step"),
    ("Cannot open the plan. Type: fk next.", "no word on whether"),
])
def test_the_check_can_fail(text, word):
    """Each bad message is caught: the proof the sweep bites (fieldkit mutate on message_rules.yaml)."""
    assert any(word in p for p in message.problems(text)), message.problems(text)


def test_a_menu_is_not_a_failure():
    assert message.problems("Short names: wa, has, sw.\nType fk man NAME for a page.") == []


def test_every_banned_rule_is_exercised():
    names = {b["name"] for b in message.rules()["banned"]}
    assert names >= {"traceback", "bare-path-missing", "cut-word", "unknown-count", "more-to-come", "internal-code"}


def test_the_skip_list_gives_a_reason_for_each_name():
    assert all(str(v).strip() for v in tester_path.skipped().values())


def test_a_tester_command_is_judged_from_an_empty_home():
    r = tester_path.judge("fieldkit tester-path")
    assert r["problems"] == [], r


def test_hand_over_refused_while_a_question_is_left(monkeypatch, capsys):
    monkeypatch.setattr(tester_path, "judge", lambda c, timeout=60: {"command": c, "exit": 1, "output": "x is missing",
                                                                      "problems": ["no next step"]})
    assert tester_path.main(["fk next"]) == 3
    assert "HAND OVER" not in capsys.readouterr().out


def test_hand_over_when_clean(monkeypatch, capsys):
    monkeypatch.setattr(tester_path, "judge", lambda c, timeout=60: {"command": c, "exit": 0, "output": "ok", "problems": []})
    assert tester_path.main(["fk next"]) == 0
    assert "HAND OVER: fk next" in capsys.readouterr().out


@pytest.mark.parametrize("shard", range(SHARDS))
def test_sweep_every_short_name_with_no_arguments(shard):
    res = tester_path.sweep((shard, SHARDS))
    assert not res["offenders"], "\n".join(
        f"{o['command']}: {'; '.join(o['problems'])}\n   {o['output']}" for o in res["offenders"])


def test_inbox_refuses_settings_without_a_place(tmp_path, monkeypatch):
    assert "no place" in inbox.place_problem("Tick two boxes in GitHub settings")
    assert inbox.place_problem("Open https://github.com/settings/emails and tick 'Keep my email addresses private'") == ""
    assert inbox.place_problem("Settings > Privacy > General, tick 'Let apps show me ads'") == ""
    assert inbox.place_problem("Sign the release") == ""
    monkeypatch.setattr(inbox, "INBOX", tmp_path / "inbox")
    monkeypatch.setattr(inbox, "leak_reason", lambda *a: "")
    r = inbox.add("Tick two boxes", "in GitHub settings", kind="hardline")
    assert r["routed"] == "refused" and "settings" in r["why"]
