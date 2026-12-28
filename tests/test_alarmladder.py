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
    assert said == ["9 of 34 machines for 20 minutes, the AI was told 1 time"]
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
    assert said == ["9 of 34 machines for 21 minutes, the AI was told 1 time and named an action, the cause still stands"]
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


def _said_filed(tmp_path, minutes, cause=CAUSE, text=TEXT, say=None, add=None, **kw):
    return L.tick({cause: text}, minutes * MIN, say or (lambda w: None), add or (lambda *a: None), tmp_path, **kw)


def test_the_end_of_the_diary_is_guarded_too(tmp_path):
    _open(tmp_path)
    L.cleared(CAUSE, 5 * MIN, tmp_path)
    p = L.log_path(tmp_path)
    lines = p.read_bytes().splitlines(keepends=True)
    assert len(lines) == 4
    p.write_bytes(b"".join(lines[:3]))                       # last line removed
    assert not L.chain(tmp_path)["ok"]
    changed = json.loads(lines[3])
    changed["at"] = 1
    p.write_bytes(b"".join(lines[:3]) + json.dumps(changed, sort_keys=True, separators=(",", ":")).encode() + b"\n")
    assert not L.chain(tmp_path)["ok"]
    p.unlink()                                               # the diary deleted
    assert not L.chain(tmp_path)["ok"]


def test_each_episode_has_its_own_inbox_title_and_count(tmp_path):
    titles = []
    _open(tmp_path)
    _said_filed(tmp_path, 20, add=lambda t, *a: titles.append(t))
    L.cleared(CAUSE, 30 * MIN, tmp_path)
    L.told(CAUSE, TEXT, "M2", 100 * MIN, tmp_path)
    said = []
    _said_filed(tmp_path, 120, say=said.append, add=lambda t, *a: titles.append(t))
    assert len(titles) == 2 and titles[0] != titles[1] and CAUSE in titles[1]
    assert said == ["9 of 34 machines for 20 minutes, the AI was told 1 time"]
    other = []
    L.tick({"main_red": "main red"}, 200 * MIN, lambda w: None, lambda t, *a: other.append(t), tmp_path)
    L.tick({"main_red": "main red", CAUSE: TEXT}, 221 * MIN, lambda w: None, lambda t, *a: other.append(t), tmp_path)
    assert len(set(other)) == len(other)


def test_an_unreadable_measurement_does_not_end_the_alarm(tmp_path):
    _open(tmp_path)
    L.tick({}, 15 * MIN, lambda w: None, lambda *a: None, tmp_path, green=set())     # unknown, not green
    said = []
    assert _said_filed(tmp_path, 30, say=said.append) == [CAUSE] and said


def test_no_note_ever_sent_still_reaches_the_owner_and_says_so(tmp_path):
    said = []
    assert _said_filed(tmp_path, 0, say=said.append) == []             # a standing alarm with no episode gets one
    assert _said_filed(tmp_path, 20, say=said.append) == [CAUSE]
    assert said == ["9 of 34 machines for 20 minutes, the AI could not be told"]


def test_a_refused_inbox_is_tried_again_and_a_silent_voice_is_written_down(tmp_path):
    _open(tmp_path)

    def refuse(*a):
        raise RuntimeError("inbox refused")
    _said_filed(tmp_path, 20, say=lambda w: "not-spoken", add=refuse)
    last = json.loads(L.log_path(tmp_path).read_bytes().splitlines()[-1])
    assert last["event"] == "owner-not-told" and last["spoken"] is False and last["filed"] is False
    filed = []
    _said_filed(tmp_path, 80, add=lambda *a: filed.append(a))
    assert len(filed) == 1



def test_an_action_named_while_the_owner_is_told_survives(tmp_path):
    _open(tmp_path)

    def say(w):
        L.answered("M1", "G19.229", 21 * MIN, tmp_path)
    _said_filed(tmp_path, 20, say=say)
    assert L._state(tmp_path)[CAUSE]["acted"] == 21 * MIN
    assert L.chain(tmp_path)["ok"]


def test_the_third_alarm_with_one_cause_files_one_plan_row_by_itself(tmp_path, monkeypatch):
    from fieldkit.lifecycle import keeper
    rows = []
    monkeypatch.setattr(keeper, "write_gap_row", lambda name, state, text: rows.append((name, text)))
    for i in range(4):
        L.opened(CAUSE, TEXT, i * 1000, tmp_path)
        assert len(rows) == (1 if i >= 2 else 0)          # the case is there: nothing before the third, one after
        L.cleared(CAUSE, i * 1000 + 1, tmp_path)
    assert rows[0][0] == "G19.229-alarm-slots" and TEXT in rows[0][1]

def test_an_alarm_nobody_read_because_zero_is_stopped_reaches_the_owner_at_20_minutes(tmp_path):
    said, filed = [], []
    assert _tick(tmp_path, 0, said, filed) == []           # the alarm stands, no note was ever read or answered
    assert L._state(tmp_path)[CAUSE]["open"] is not None   # the case is there: an episode with no answer
    assert _tick(tmp_path, 19, said, filed) == []
    assert _tick(tmp_path, 20, said, filed) == [CAUSE]
    assert said == ["9 of 34 machines for 20 minutes, the AI could not be told"]
    assert len(filed) == 1


def test_g19_471_an_answer_to_an_alarm_that_already_ended_is_not_called_bare(tmp_path):
    """2026-12-27 21:08: Zero answered a note with a plan row; the alarm had ended two minutes before, and the program
    said "ALARM STAYS OPEN: a bare ack is no action". Both halves were wrong."""
    from fieldkit.zero import net
    L.told(CAUSE, TEXT, "M1", 0, tmp_path)
    assert L.tick({}, 5 * MIN, [].append, lambda *a: None, tmp_path) == []          # the cause went away
    assert L.answered("M1", "G19.461", 7 * MIN, tmp_path) == "ended"
    assert L.answered("M1", "ok", 8 * MIN, tmp_path) == "ended", "nothing stands open, so nothing is asked again"
    last = json.loads(L.log_path(tmp_path).read_bytes().splitlines()[-2])
    assert (last["event"], last["did"]) == ("answer", "G19.461"), "what was done is kept all the same"
    said = " ".join(net.ack_lines("M1", "me", {"seq": 1, "alarm": "ended"}))
    assert "ENDED" in said and "STAYS OPEN" not in said
    assert "STAYS OPEN" in " ".join(net.ack_lines("M1", "me", {"seq": 1, "alarm": "bare"}))
