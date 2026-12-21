"""G17.10: an owner step names the exact place (link or path), and a test sent to the owner has passed the tester path."""
import pytest

from fieldkit.autopilot import inbox


@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.setattr(inbox, "INBOX", tmp_path / "inbox")
    monkeypatch.setattr(inbox, "_refresh", lambda: None)
    return tmp_path


def test_settings_without_place_refused(box):
    r = inbox.add("Tick two boxes in GitHub settings", "the push is refused", kind="hardline")
    assert r["routed"] == "refused" and "settings" in r["why"]


@pytest.mark.parametrize("why", ["open https://github.com/settings/emails and tick 'Keep my email private'",
                                 "Settings > Privacy > General, switch 'Let apps show me ads' off"])
def test_settings_with_place_passes(why):
    assert inbox.place_problem("GitHub settings", why) == ""


def test_settings_file_is_not_the_word():
    assert inbox.place_problem("the hook edits .claude/settings.json") == ""


def test_owner_test_needs_tester_pass(box):
    assert "tester-path" in inbox.untested_problem("Try the new menu", "", "fk menu")
    inbox.mark_tested("menu")
    assert inbox.untested_problem("Try the new menu", "", "fk menu") == ""


def test_not_a_test_or_not_fk_is_left_alone(box):
    assert inbox.untested_problem("Sign the release", "", "fk ship release v1") == ""
    assert inbox.untested_problem("Test the stick", "", "notepad x.txt") == ""
