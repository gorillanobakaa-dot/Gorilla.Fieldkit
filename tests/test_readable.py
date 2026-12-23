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


def test_terminal_breaks_a_wall_of_text(monkeypatch):
    """Stage 3: at a terminal no block runs longer than BLOCK_LIMIT lines; the words and their order stay the same."""
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setattr(pager.Pages, "add", lambda self, line: False)   # no page stop in this test
    raw = io.StringIO()
    out = pager.Budget(raw, True)
    out.write("".join(f"line {i}\n" for i in range(30)))
    assert readable.long_blocks(raw.getvalue()) == []
    assert [x for x in raw.getvalue().split("\n") if x] == [f"line {i}" for i in range(30)]


def test_next_in_any_case_is_highlighted():
    """Stage 4: commands that print `Next:` or `next:` (setup_exam, leftovers) get the same highlight."""
    for word in ("Next: run it", "next: fk leftovers clean", "  NEXT: fk ship"):
        assert "\x1b[" in readable.highlight(word, True), word
        assert readable.highlight(word, False) == word
    assert readable.highlight("The next step is long", True) == "The next step is long"
    assert readable.unhighlighted_next("Next: x\n") == ["Next: x"]


def test_stderr_next_is_coloured_at_a_terminal_and_plain_in_a_pipe():
    class Tty(io.StringIO):
        def isatty(self):
            return True
    t = Tty()
    readable.err("no kit\nNEXT: fieldkit kit list", stream=t, env={})
    assert not readable.unhighlighted_next(t.getvalue())
    p = io.StringIO()
    readable.err("no kit\nNEXT: fieldkit kit list", stream=p, env={})
    assert p.getvalue() == "no kit\nNEXT: fieldkit kit list\n"
    n = Tty()
    readable.err("NEXT: x", stream=n, env={"NO_COLOR": "1"})
    assert n.getvalue() == "NEXT: x\n"


def test_no_family_prints_a_raw_next_line_to_stderr():
    """G15.34 stage 4: a NEXT line on stderr goes through readable.err, so it stands out like stdout's."""
    import pathlib
    import re
    root = pathlib.Path(readable.__file__).parent
    keep = {"cli.py"}      # the damaged-install message: printed when Fieldkit's own files may be missing
    raw = re.compile(r'NEXT:[^\n]*file=sys\.stderr\)')
    bad = [p.relative_to(root).as_posix() for p in root.rglob("*.py")
           if p.relative_to(root).as_posix() not in keep and raw.search(p.read_text(encoding="utf-8", errors="replace"))]
    assert bad == []


def test_the_fk_launcher_own_lines_highlight_next_at_a_terminal(monkeypatch):
    """G15.34 stage 5, the fk launcher family: its refusal and its missing-argument lines carry a Next line that stands
    out at a terminal and stays plain in a pipe."""
    import sys
    from fieldkit import aliases

    class Tty(io.StringIO):
        def isatty(self):
            return True
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm")
    monkeypatch.setattr(aliases, "_spoken_screen", lambda *a, **k: None)
    t = Tty()
    monkeypatch.setattr(sys, "stdout", t)
    assert aliases.main(["zzqxunknownname"]) == 2
    out = t.getvalue()
    assert "Next:" in out and not readable.unhighlighted_next(out) and "\x1b[" in out
    p = io.StringIO()
    monkeypatch.setattr(sys, "stdout", p)
    assert aliases.main(["zzqxunknownname"]) == 2
    assert "\x1b[" not in p.getvalue() and "Next: type fk" in p.getvalue()


def test_stage6_accept_compileonce_deadend_highlight_next():
    """G15.34 stage 6: these three families print NEXT through readable.err on stdout, not a raw print."""
    import pathlib
    root = pathlib.Path(readable.__file__).parent
    for name in ("accept.py", "compileonce.py", "deadend.py"):
        text = (root / name).read_text(encoding="utf-8")
        assert 'print("NEXT:' not in text and 'print(f"NEXT:' not in text, name


def _at_a_terminal(monkeypatch):
    import sys

    class Tty(io.StringIO):
        def isatty(self):
            return True
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm")
    monkeypatch.setenv("FIELDKIT_BUDGET", "on")
    monkeypatch.setattr(pager, "is_terminal", lambda stream: True)
    t = Tty()
    monkeypatch.setattr(sys, "stdout", t)
    return t


def test_a_raw_next_line_of_any_command_stands_out_at_a_terminal(monkeypatch):
    """G15.34, every command family at once: whatever a command prints passes the one screen wrapper of cli.main."""
    from fieldkit import cli
    t = _at_a_terminal(monkeypatch)
    monkeypatch.setattr(cli, "_main", lambda argv: print("done\nNEXT: fk ship") or 0)
    assert cli.main(["any-family"]) == 0
    assert "NEXT: fk ship" in t.getvalue() and readable.unhighlighted_next(t.getvalue()) == []


def test_the_short_name_leaves_the_screen_to_the_command_it_runs(monkeypatch):
    """`fk NAME` must not switch the wrapper off for its child (FIELDKIT_BUDGET=off), or every NEXT line is grey again."""
    import os
    from types import SimpleNamespace
    from fieldkit import aliases
    _at_a_terminal(monkeypatch)
    monkeypatch.setenv("FIELDKIT_PLAIN_USAGE", "1")            # main() sets it for its child; put back after the test
    monkeypatch.setattr(aliases, "person_at_console", lambda: False)
    seen = []
    aliases.main(["weaken"], run=lambda argv, **k: seen.append((k.get("env") or os.environ).get("FIELDKIT_BUDGET"))
                 or SimpleNamespace(returncode=0))
    assert seen == ["on"]
