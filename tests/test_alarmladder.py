"""The keeper's alarm ladder (G19.229): an alarm an AI left alone reaches the owner by voice and inbox, no model."""
import argparse
import json

from fieldkit.github import alarmladder as L

CAUSE = "slots"
TEXT = "9 of 34 machines"
MIN = 60


def _open(tmp_path, bare_ack=True):
    L.told(CAUSE, TEXT, "M1", 0, tmp_path)
    if bare_ack:
        assert L.answered("M1", "acknowledged", 1 * MIN, tmp_path) == "bare"


def _tick(tmp_path, minutes, said, filed):
    return L.tick({CAUSE: TEXT}, minutes * MIN, said.append, lambda *a: filed.append(a), tmp_path)


def test_a_bare_ack_leaves_the_alarm_open_and_the_owner_is_told_at_20_minutes(tmp_path):
    _open(tmp_path)
    said, filed = [], []
    assert _tick(tmp_path, 19, said, filed) == []
    assert said == []
    assert _tick(tmp_path, 20, said, filed) == [CAUSE]
    assert said == ["9 of 34 machines for 20 minutes, the AI was told 1 times"]
    assert len(filed) == 1 and "20 minutes" in filed[0][2]


def test_an_action_and_a_cause_that_goes_away_closes_the_alarm_and_nothing_is_said(tmp_path):
    L.told(CAUSE, TEXT, "M1", 0, tmp_path)
    assert L.answered("M1", "plan row G19.229 opened", MIN, tmp_path) == "action"
    said, filed = [], []
    assert L.tick({}, 30 * MIN, said.append, lambda *a: filed.append(a), tmp_path) == []
    assert said == [] and filed == []
    assert L.counts(0, tmp_path) == {"raised": 1, "acted": 1, "ignored": 0}
    assert json.loads(L.log_path(tmp_path).read_bytes().splitlines()[-1])["event"] == "cleared"


def test_a_row_number_named_buys_20_minutes_then_a_cause_that_still_stands_reaches_the_owner(tmp_path):
    """2026-12-27: a row number is cheap to type. The cause decides, not the words of the ack."""
    L.told(CAUSE, TEXT, "M1", 0, tmp_path)
    assert L.answered("M1", "G19.229", MIN, tmp_path) == "action"
    said, filed = [], []
    assert _tick(tmp_path, 20, said, filed) == []     # 19 minutes after the action: still inside what the action bought
    assert said == []
    assert _tick(tmp_path, 21, said, filed) == [CAUSE]
    assert said == ["9 of 34 machines for 21 minutes, the AI was told 1 times and named an action, the cause still stands"]
    assert len(filed) == 1 and "named an action, and the slow-down still stands after 21 minutes" in filed[0][2]


def test_only_a_row_or_a_commit_is_an_action():
    for ok in ("G12.3", "fixed in commit 77d4910f9", "g19.229"):
        assert L.is_action(ok), ok
    for bad in ("acknowledged", "ok", "looking into it", "deadbeef", "", None):
        assert not L.is_action(bad), bad


def test_a_removed_or_changed_line_breaks_the_chain_and_names_the_line(tmp_path):
    _open(tmp_path)
    L.cleared(CAUSE, 5 * MIN, tmp_path)
    assert L.chain(tmp_path) == {"ok": True, "lines": 4, "bad_line": 0}
    p = L.log_path(tmp_path)
    lines = p.read_bytes().splitlines(keepends=True)
    assert len(lines) == 4                            # the case is there: alarm, told, answer, cleared
    p.write_bytes(b"".join(lines[:1] + lines[2:]))   # line 2 removed: the line after it (now 2) names the break
    assert L.chain(tmp_path) == {"ok": False, "lines": 2, "bad_line": 2}
    changed = json.loads(lines[1])
    changed["note"] = "other"
    p.write_bytes(lines[0] + json.dumps(changed, sort_keys=True, separators=(",", ":")).encode() + b"\n" + b"".join(lines[2:]))
    assert L.chain(tmp_path) == {"ok": False, "lines": 3, "bad_line": 3}


def test_the_same_cause_is_spoken_again_no_sooner_than_one_hour(tmp_path):
    _open(tmp_path)
    said, filed = [], []
    _tick(tmp_path, 20, said, filed)
    assert _tick(tmp_path, 79, said, filed) == []
    assert len(said) == 1
    assert _tick(tmp_path, 80, said, filed) == [CAUSE]
    assert len(said) == 2 and len(filed) == 1         # spoken again, filed once per episode


def test_a_mute_machine_never_stops_the_ladder(tmp_path):
    _open(tmp_path)

    def mute(_):
        raise OSError("no voice")
    assert L.tick({CAUSE: TEXT}, 20 * MIN, mute, lambda *a: None, tmp_path) == [CAUSE]
    assert "not spoken" in json.loads(L.log_path(tmp_path).read_bytes().splitlines()[-1])["text"]


def test_the_first_line_of_the_sitrep_gather_carries_the_three_counts(tmp_path, monkeypatch, capsys):
    from fieldkit.github import kpi
    from fieldkit.sitrep import gather
    import time
    monkeypatch.setattr(kpi, "home", lambda: tmp_path)
    now = time.time()
    L.told(CAUSE, TEXT, "M1", now - 100, tmp_path)
    L.told("main_red", "main red", "M2", now - 90, tmp_path)
    L.answered("M2", "G12.3", now - 80, tmp_path)
    monkeypatch.setattr(gather, "collect", lambda **kw: {"x": 1})
    a = argparse.Namespace(action="gather", json=False, words=False, render=False, hours=1, lang="en", order="classic",
                           md=False, out=None)
    monkeypatch.setattr(gather, "show", lambda f, text, a: None, raising=False)
    monkeypatch.setattr(gather, "render", lambda *x: ("t", {"ok": True}), raising=False)
    a.render = True
    gather.main(a)
    assert capsys.readouterr().out.splitlines()[0] == "ALARMS: 2 raised, 1 acted on, 1 ignored"
