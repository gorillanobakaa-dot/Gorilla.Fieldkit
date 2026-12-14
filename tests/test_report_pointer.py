"""G14.63 (I-65): a long report is a file; chat gets three lines, the absolute path and the open command."""
import os

from fieldkit.reports import pointer

LONG = "# Title line\n\nFirst point.\nSecond point.\n" + "\n".join(f"more {i}" for i in range(20)) + "\n"


def test_a_long_report_gives_three_lines_the_absolute_path_and_the_open_command(tmp_path):
    f = tmp_path / "r.md"
    f.write_text(LONG, encoding="utf-8")
    p = pointer.pointer(str(f), LONG, platform="win32")
    assert p["long"] is True
    assert p["lines"][:3] == ["Title line", "First point.", "Second point."]
    assert os.path.isabs(p["path"]) and str(f) in p["lines"][3]
    assert p["lines"][-1] == f'Open it: notepad "{p["path"]}"'
    assert len(p["lines"]) == 5


def test_a_short_report_stays_in_chat():
    assert pointer.pointer("x.md", "one\ntwo\n")["long"] is False


def test_the_open_command_follows_the_system():
    assert pointer.open_command("/a/b.md", "linux").startswith("xdg-open")
    assert pointer.open_command("/a/b.md", "darwin").startswith("open")


def test_the_cli_verb_prints_the_pointer(tmp_path, capsys):
    from fieldkit import cli
    f = tmp_path / "r.md"
    f.write_text(LONG, encoding="utf-8")
    cli.main(["sitrep", "open", str(f)])
    out = capsys.readouterr().out
    assert "Title line" in out and "Open it:" in out
