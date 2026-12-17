"""G15.49: every screen colour pair is readable (>= 4.5:1), the picker works, NO_COLOR gives plain text."""
import io
from pathlib import Path

from fieldkit import inboxmsg, review
from fieldkit.ui import theme

ROOT = Path(theme.__file__).resolve().parents[1]


def test_every_theme_passes_the_contrast_audit():
    assert len(theme.themes()) == 9 and theme.DEFAULT in theme.themes()
    assert [p for t in theme.themes() for p in theme.audit_theme(t)] == []


def test_no_fieldkit_screen_writes_an_unreadable_colour_pair():
    assert theme.audit_tree(ROOT) == []


def test_the_audit_can_fail():
    bad = theme.audit_text(r"x = '\x1b[1;30;42m'", "x.py")          # the owner's green band: bold black is grey
    assert bad and "under 4.5" in bad[0]
    assert theme.audit_text(r"x = '\x1b[1;30;47m'")
    assert not theme.audit_text("\x1b[38;2;0;0;0;48;2;255;255;255m")


def test_the_key_box_passes_7_to_1_in_every_theme():
    for t in theme.themes():
        fg, bg = theme.pair("key", t)
        assert theme.contrast(fg, bg) >= 7, t


def test_plain_text_without_colour(monkeypatch):
    monkeypatch.setenv("NO_COLOR", "1")
    assert theme.paint("hi", "press") == "hi" and not theme.enabled(io.StringIO())
    lines = review.paint([inboxmsg.PRESS + "1. WHAT TO PRESS:  [ a ]"], color=False)
    assert lines == ["1. WHAT TO PRESS:  [ a ]"]


def test_painted_review_line_has_the_key_box():
    out = review.paint([inboxmsg.PRESS + "1. WHAT TO PRESS:  [ a ]"], color=True)[0]
    assert theme.sgr("key") + " a " in out and "\x1b[1;30;42m" not in out


def test_picker_saves_on_enter_and_keeps_on_esc(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_HOME", str(tmp_path))
    monkeypatch.delenv("FK_THEME", raising=False)
    keys = iter(["down", "enter"])
    got = theme.pick(read_key=lambda: next(keys), out=io.StringIO())
    ids = list(theme.themes())
    assert got == ids[(ids.index(theme.DEFAULT) + 1) % len(ids)] and theme.current() == got
    keys = iter(["down", "esc"])
    assert theme.pick(read_key=lambda: next(keys), out=io.StringIO()) is None and theme.current() == got
