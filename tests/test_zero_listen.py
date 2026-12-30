"""G19.469: a keeper alarm starts a Zero that has stopped. 2026-12-27 20:44: SLOTS IDLE was raised while Zero waited
for GitHub with its turn ended; nothing started a turn and the owner asked why the warning was ignored."""
import json
import os

import pytest

from fieldkit.zero import listen


@pytest.fixture
def diary(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    f = tmp_path / "keeper.jsonl"
    f.write_text(json.dumps({"rule": "slot_fill", "what": "woke Zero: an OLD alarm"}) + "\n", encoding="utf-8")
    return f


def say(diary, rule, what):
    with open(diary, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"rule": rule, "what": what}) + "\n")


def run(diary, during, rounds=3):
    """One listener; `during[i]` runs in its i-th pause, as the keeper would write while it waits."""
    said, pauses = [], []

    def sleep(_):
        if len(pauses) < len(during):
            during[len(pauses)]()
        pauses.append(1)
    return listen.listen(out=said.append, sleep=sleep, rounds=rounds), said


def test_an_alarm_written_while_it_listens_ends_the_listener_and_is_printed(diary):
    code, said = run(diary, [lambda: say(diary, "slot_fill", "woke Zero: SLOTS IDLE (keeper): a job slot is free")])
    assert code == 0 and said[0].startswith("ORDER:"), "the order to show it comes first (G19.477)"
    assert "SLOTS IDLE" in " ".join(said[1:]) and "OLD alarm" not in " ".join(said)
    assert "zero listen" in said[-1], "it says how to listen again"


def test_an_alarm_from_before_it_started_and_other_keeper_lines_do_not_end_it(diary):
    code, said = run(diary, [lambda: say(diary, "timer", "ran"), lambda: say(diary, "slot_fill", "free slot: task T-1 started")])
    assert code == 3 and said == []


def test_a_half_written_line_is_read_when_it_is_whole(diary):
    def half():
        with open(diary, "ab") as f:
            f.write(b'{"rule": "slot_fill", "what": "woke Zero: SLO')

    def rest():
        with open(diary, "ab") as f:
            f.write(b'TS IDLE"}\n')
    code, said = run(diary, [half, rest])
    assert code == 0 and "SLOTS IDLE" in " ".join(said) and said[0].startswith("ORDER:")


def test_the_mark_says_a_listener_runs_only_while_it_runs(diary, tmp_path):
    seen = []
    code, _ = run(diary, [lambda: seen.append(listen.listening())], rounds=1)
    assert seen == [True] and code == 3
    assert not listen.listening() and listen.refusal().startswith("NO ALARM LISTENER")
    (tmp_path / listen.MARK).write_text(json.dumps({"pid": os.getpid()}), encoding="utf-8")
    assert listen.listening() and listen.refusal() == ""
    assert not listen.listening(pid_lives=lambda pid: False), "a mark whose process is gone is no listener"


def test_no_diary_yet_and_a_diary_that_shrank_are_no_error(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    assert listen.listen(out=lambda w: None, sleep=lambda s: None, rounds=1) == 3
    f = tmp_path / "keeper.jsonl"
    f.write_bytes(b"x" * 500 + b"\n")
    lines, at = listen.added(f, 9000)
    assert at == 501 and len(lines) == 1, "a diary cut short is read from its start"


def test_zero_stopping_with_no_listener_is_sent_back_once(tmp_path, monkeypatch, capsys):
    from test_zero_owed import plan, record, stop
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    done = record(tmp_path, plan("completed", "completed"), name="done.jsonl")
    out = json.loads(stop(monkeypatch, capsys, done, listener=False))
    assert out["decision"] == "block" and "NO ALARM LISTENER" in out["reason"]
    assert stop(monkeypatch, capsys, done, active=True, listener=False) == "", "the second stop passes"
    (tmp_path / listen.MARK).write_text(json.dumps({"pid": os.getpid()}), encoding="utf-8")
    assert stop(monkeypatch, capsys, done, listener=False) == "", "a listener runs: the turn ends"


def test_g19_477_listener_prints_the_three_plain_lines():
    from fieldkit.github import alarmscreen
    from fieldkit.zero import listen
    said = ["KEEPER ALARM: CI machines in use: 8 of 34"]
    got = listen.alarm_lines(said)
    _, three = alarmscreen.three_lines("default", said[-1])
    assert three[0] and three[1] in " ".join(got)
    for line in three:
        assert line in " ".join(got).replace("   ", "")
    assert got[0].startswith("ORDER: show these three lines")


def test_g19_477_step3_a_hook_agent_gets_the_three_lines_once(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    assert listen.hook_order() == ""                     # nothing waiting
    listen.alarm_lines(["KEEPER ALARM: CI machines in use: 8 of 34"])
    assert (tmp_path / listen.SHOWN).is_file()           # the case is there
    first = listen.hook_order()
    assert first.startswith("ORDER: show these three lines") and "8 of 34" in first
    assert listen.hook_order() == ""                     # told once


def test_the_listener_runs_without_the_cli_and_its_refusal_names_that_command(monkeypatch, tmp_path):
    src = (tmp_path / "x").with_suffix(".py")
    assert 'if __name__ == "__main__"' in open(listen.__file__, encoding="utf-8").read()      # the case is there
    monkeypatch.setattr(listen, "listening", lambda pid_lives=None: False)
    assert "python -m fieldkit.zero.listen" in listen.refusal()
    assert src.suffix == ".py"
