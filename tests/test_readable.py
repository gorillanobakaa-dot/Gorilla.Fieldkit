"""G15.34: the NEXT line is highlighted at a terminal, plain in a pipe or with NO_COLOR; long blocks are found."""
import io

from fieldkit import pager, readable


def test_next_is_coloured_only_at_a_terminal():
    assert readable.highlight("NEXT: fk review", True).startswith("\x1b[")
    assert readable.highlight("NEXT: fk review", False) == "NEXT: fk review"
    assert readable.highlight("plain", True) == "plain"


def test_no_color_and_pipe_keep_plain_text():
    assert not readable.color_wanted(True, {"NO_COLOR": "1"})
    assert not readable.color_wanted(False, {})
    assert readable.color_wanted(True, {"TERM": "xterm"})


def test_budget_highlights_next_at_a_terminal(monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm")
    raw = io.StringIO()
    out = pager.Budget(raw, True)
    out.write("done\nNEXT: fk ship\n")
    out.close_page()
    assert readable.unhighlighted_next(raw.getvalue()) == []


def test_budget_plain_with_no_color(monkeypatch):
    monkeypatch.setenv("NO_COLOR", "1")
    raw = io.StringIO()
    out = pager.Budget(raw, True)
    out.write("NEXT: fk ship\n")
    out.close_page()
    assert raw.getvalue() == "NEXT: fk ship\n"


def test_long_block_is_found():
    text = "\n".join(["x"] * 13) + "\n\nshort\nblock\n"
    assert readable.long_blocks(text) == [(1, 13)]
    assert readable.long_blocks("a\nb\n\nc") == []


def test_heading_is_coloured_only_at_a_terminal():
    assert readable.highlight("WHAT TO DO", True).startswith(readable.CYAN)
    assert readable.highlight("WHAT TO DO", False) == "WHAT TO DO"
    assert readable.highlight("Not a heading", True) == "Not a heading"
