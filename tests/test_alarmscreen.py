"""G19.470: an alarm for the person is shown on the screen, in three plain lines, with the sentence to say to the AI.
Owner, 2026-12-27: a spoken alarm does not reach a person who cannot hear."""
import pytest

from fieldkit.github import alarmladder as L
from fieldkit.github import alarmscreen as A

NUMBERS = "2 of 8 job places busy for 20 minutes, the AI was told 1 time"


@pytest.mark.parametrize("lang", A.LANGS)
@pytest.mark.parametrize("cause", ["slots-idle", "a-cause-with-no-words-of-its-own"])
def test_every_alarm_has_three_short_lines_in_every_language(lang, cause):
    title, lines = A.three_lines(cause, NUMBERS, lang)
    w = A.words()
    assert title == w["title"][lang] and len(title) <= A.TITLE_MAX
    assert len(lines) == 3 and lines[1] == NUMBERS
    assert lines[2].startswith(w["say_label"][lang]) and len(lines[2]) > len(w["say_label"][lang]) + 10, "the sentence to say"
    assert all(len(x.split()) <= 25 for x in lines), "25 words or fewer a line"
    assert len("\n".join(lines)) <= A.BODY_MAX, "all three lines fit a Windows tray notice"


def test_the_words_are_in_all_five_languages_for_every_cause():
    w = A.words()
    for c in w["causes"].values():
        assert set(c["what"]) == set(c["say"]) == set(A.LANGS)
    assert set(w["title"]) == set(w["say_label"]) == set(A.LANGS)


SYSTEMS = [("win32", lambda n: None, "powershell"), ("linux", lambda n: "/usr/bin/" + n, "/usr/bin/notify-send"),
           ("darwin", lambda n: "/usr/bin/" + n, "osascript")]


@pytest.mark.parametrize("platform,which,program", SYSTEMS)
def test_each_system_is_asked_to_show_the_notice_with_the_words_as_data(platform, which, program):
    got = []
    said = A.show("Title", ["what", "", "say this"], platform, start=lambda args, **k: got.append((args, k)), which=which)
    args, k = got[0]
    assert said == "shown" and args[0] == program
    assert k["env"]["FK_ALARM_TITLE"] == "Title" and k["env"]["FK_ALARM_BODY"] == "what\nsay this"
    if platform == "win32":
        assert "what" not in " ".join(args), "the words never enter the script text"
    else:
        assert args[-2:] == ["Title", "what\nsay this"]


def test_a_system_with_no_notice_program_or_a_failed_start_says_so_and_never_raises():
    assert A.show("t", ["a"], "linux", which=lambda n: None).startswith("not-shown: this system has no notice program")
    assert A.show("t", ["a"], "win32", start=lambda *a, **k: 1 / 0).startswith("not-shown: ZeroDivisionError")


def _tick(tmp_path, minutes, show):
    return L.tick({"slots-idle": "2 of 8 job places busy"}, minutes * 60, lambda w: None, lambda *a: None, tmp_path, show=show)


def test_the_alarm_the_owner_is_told_of_is_shown_too_and_the_diary_says_what_happened(tmp_path):
    seen = []

    def show(cause, words):
        seen.append((cause, words))
        return "shown"
    assert _tick(tmp_path, 0, show) == [] and seen == [], "not before the owner is due to hear of it"
    assert _tick(tmp_path, 20, show) == ["slots-idle"]
    assert seen == [("slots-idle", "2 of 8 job places busy for 20 minutes, the AI could not be told")]
    text = L.log_path(tmp_path).read_text(encoding="utf-8")
    assert "owner-shown" in text and "owner-not-shown" not in text
    assert L.chain(tmp_path)["ok"], "the diary chain still holds with the new line"


def test_a_screen_that_fails_is_written_down_and_costs_nothing_else(tmp_path):
    assert _tick(tmp_path, 0, lambda c, w: 1 / 0) == []
    assert _tick(tmp_path, 20, lambda c, w: 1 / 0) == ["slots-idle"]
    text = L.log_path(tmp_path).read_text(encoding="utf-8")
    assert "owner-not-shown" in text and "ZeroDivisionError" in text
    assert "owner-told" in text or "owner-not-told" in text, "the voice and inbox line is still written"


def test_g19_470_the_switch_keeps_the_notice_off_and_no_test_starts_a_real_one(monkeypatch):
    assert A.show("t", ["a"], "linux", which=lambda n: n).startswith("not-shown: switched off"), "tests/conftest.py sets the switch"
    started = []
    monkeypatch.delenv("FIELDKIT_ALARM_SCREEN")
    assert A.show("t", ["a"], platform="linux", start=lambda *a, **k: started.append(a), which=lambda n: n) == "shown"
    assert len(started) == 1


def test_g19_470_keeper_status_shows_the_same_three_lines(monkeypatch):
    from fieldkit.lifecycle import keeper
    monkeypatch.setattr(keeper, "slots_alarm_text", lambda: "")
    assert keeper.alarm_screen_lines() == ""
    monkeypatch.setattr(keeper, "slots_alarm_text", lambda: "SLOTS EMPTY: 2 free slot(s)")
    out = keeper.alarm_screen_lines()
    assert out.startswith("!! ") and "SLOTS EMPTY: 2 free slot(s)" in out
    assert A.words()["say_label"]["en"] in out, "the sentence to say to the model is there"


def test_g19_470_inbox_list_screen_carries_the_alarm_lines(monkeypatch):
    from fieldkit import inbox_index
    from fieldkit.lifecycle import keeper
    monkeypatch.setattr(keeper, "slots_alarm_text", lambda: "")
    assert inbox_index.alarm_lines() == []
    monkeypatch.setattr(keeper, "slots_alarm_text", lambda: "SLOTS EMPTY: 2 free slot(s)")
    got = inbox_index.alarm_lines()
    assert got and got[0].startswith("!! ") and any(A.words()["say_label"]["en"] in x for x in got)
