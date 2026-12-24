"""An old plan row shows what already happened to it before anybody works on it (2026-12-24, the Recycle Bin row)."""
import json

from fieldkit import masterplan, planrows, rowhistory
from fieldkit.lifecycle import slotfill

ROW = ("Install the size and trash programs for terminal use. Put the command on the first right-click menu of the "
       "actual Recycle Bin icon. Keep its confirmation.")
OWNER = "i just right click on the recycle bin and it seems to be working i have not emptied the recycle yet."


def _line(text, day="2026-12-11", **more):
    return json.dumps({"type": "user", "timestamp": f"{day}T10:10:11Z", "message": {"content": text}, **more},
                      separators=(",", ":")) + "\n"


def _said(tmp_path, *lines):
    (tmp_path / "logs").mkdir(exist_ok=True)
    (tmp_path / "logs/a.jsonl").write_text("".join(lines), encoding="utf-8")
    return rowhistory.said(tmp_path, [tmp_path / "logs"], tmp_path / "said.json")


def test_the_owners_own_words_about_the_row_are_found(tmp_path):
    said = _said(tmp_path, _line("please look at the printer, it is done now"), _line(OWNER))
    assert rowhistory.about(ROW, said) == [("2026-12-11", OWNER)]


def test_a_sentence_that_says_it_does_not_work_is_no_confirmation():
    assert rowhistory.confirmations("the recycle bin menu is not working for me") == []
    assert rowhistory.confirmations("tell me when the recycle bin menu is done") == []
    assert rowhistory.confirmations("the recycle bin menu is working for me")


def test_a_pasted_brief_is_not_the_owner_speaking():
    assert rowhistory.confirmations("Run `fk size` first. The recycle bin menu is done.") == []
    assert rowhistory.confirmations("word " * 401 + ". The recycle bin menu is done.") == []


def test_a_long_story_that_touches_three_words_is_not_about_the_row():
    story = ("yesterday someone near the garden told another friend about click sounds, icon paintings, menu prices, "
             "holiday plans, football scores, broken bicycles, weather reports and everything was finished")
    assert rowhistory.about(ROW, [["2026-12-01", story]]) == []


def test_a_log_is_read_once_and_only_its_new_lines_after_that(tmp_path):
    _said(tmp_path, _line(OWNER))
    kept = json.loads((tmp_path / "said.json").read_text(encoding="utf-8"))
    kept["said"] = []
    (tmp_path / "said.json").write_text(json.dumps(kept), encoding="utf-8")
    assert _said(tmp_path, _line(OWNER)) == []
    later = "the printer page is fixed on this computer"
    assert _said(tmp_path, _line(OWNER), _line(later, "2026-12-12")) == [["2026-12-12", later]]


def test_a_line_still_being_written_is_read_the_next_time(tmp_path):
    assert _said(tmp_path, _line(OWNER)[:-1]) == []
    assert _said(tmp_path, _line(OWNER)) == [["2026-12-11", OWNER]]


def _plan(monkeypatch, state, hits=()):
    monkeypatch.setattr(masterplan, "entries", lambda root=None: {"P41": {"state": state, "text": ROW, "plan": planrows.DEFAULT}})
    monkeypatch.setattr(rowhistory, "_log", lambda root, *a: ["2026-11-30 abc1234 the row"])
    monkeypatch.setattr(slotfill, "git_row_hits", lambda root, row: list(hits))


def test_an_open_row_with_the_owners_words_says_write_no_code(monkeypatch, tmp_path):
    _plan(monkeypatch, "PARTIAL: #636 merged", ["d12fac460"])
    out = "\n".join(rowhistory.history("P41", tmp_path, [["2026-12-11", OWNER]]))
    assert "last changed 2026-11-30" in out and "merged commit: d12fac460" in out
    assert OWNER in out and "write no code yet" in out and "ask the owner once" in out


def test_merged_commits_alone_also_stop_the_work_and_nothing_found_does_not(monkeypatch, tmp_path):
    _plan(monkeypatch, "OPEN", ["d12fac460"])
    assert "write no code yet" in rowhistory.history("P41", tmp_path, [])[-1]
    _plan(monkeypatch, "OPEN")
    assert "it is open work" in rowhistory.history("P41", tmp_path, [])[-1]


def test_a_finished_row_has_no_history_to_print(monkeypatch, tmp_path):
    _plan(monkeypatch, "DONE (PR #1)")
    assert rowhistory.history("P41", tmp_path, [["2026-12-11", OWNER]]) == []


def test_reading_a_row_prints_its_history(monkeypatch, tmp_path, capsys):
    planrows.put("P41", "OPEN", ROW, root=tmp_path)
    monkeypatch.setattr(rowhistory, "history", lambda ident, root: [f"HISTORY of {ident}"])
    args = type("A", (), {"repo": str(tmp_path), "state": None, "text": None})()
    assert planrows.cli("row", "P41", args) == 0
    assert "HISTORY of P41" in capsys.readouterr().out


def test_a_job_brief_sends_the_worker_to_the_history_first():
    text = slotfill.brief_text({"row": "P41", "repo": "Fieldkit", "what": ROW, "state": "OPEN"})
    assert "1. Run `fieldkit plan row P41` first" in text
