"""Long lines break between words on a person's screen, and stay whole in a pipe (`fk dont`, `fk row`, 2026-12-24)."""
import io

from fieldkit.method import mistakes
from fieldkit.ui import layout

LONG = "  DO     " + "a sentence about work that already happened " * 6


class Screen(io.StringIO):
    encoding = "utf-8"

    def __init__(self, tty):
        super().__init__()
        self.tty = tty

    def isatty(self):
        return self.tty


def _said(monkeypatch, tty, columns="80"):
    monkeypatch.setenv("COLUMNS", columns)
    monkeypatch.setenv("TERM", "xterm")
    monkeypatch.delenv("FK_LAYOUT_FORCE", raising=False)
    out = Screen(tty)
    layout.say([LONG], out)
    return out.getvalue().splitlines()


def test_a_person_never_sees_a_word_cut_by_the_edge(monkeypatch):
    lines = _said(monkeypatch, True)
    assert len(lines) > 1 and max(map(len, lines)) < 80
    assert " ".join(lines).split() == LONG.split()


def test_a_pipe_gets_the_line_as_it_is(monkeypatch):
    assert _said(monkeypatch, False) == [LONG]


def test_a_letter_the_screen_cannot_show_stops_nothing():
    out = Screen(False)
    out.encoding = "cp1252"
    layout.say(["row \u0219 done"], out)
    assert out.getvalue() == "row ? done\n"


def test_the_short_list_cuts_between_words():
    rule = {"id": "guard.x", "dont": "stop a program " * 20, "cost": "c", "do": "d", "proof": "p"}
    line = mistakes.dont_lines((), [rule])[1]
    assert line.endswith("\u2026")
    assert line[:-1].split()[-1] in ("stop", "a", "program")
    assert layout.cut("short", 110) == "short"
    assert len(layout.cut("x" * 300, 110)) == 110
