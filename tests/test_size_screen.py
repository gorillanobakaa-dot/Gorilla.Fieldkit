"""The screen for finding, sorting and recycling files (fk space): errors, help, no flicker."""
from fieldkit.desk import size_screen as ss

def test_a_failing_size_program_shows_its_error_and_exits_non_zero(monkeypatch, capsys):
    class R:
        returncode, stdout, stderr = 2, '{"error": "gorilla-size find: X does not exist", "exit": 2}', ""
    monkeypatch.setattr(ss, "_size", lambda a: R())
    w = ss.words("en")
    for verb in ("files", "recycle", "types"):
        assert ss.run_plain(verb, [], w, "X") == 2
    assert ss.recycle_screen("X", w) == 2
    out = capsys.readouterr()
    assert "does not exist" in out.err and "Nothing found" not in out.out


def test_help_shows_the_words_and_ends_well_without_running_anything(monkeypatch, capsys):
    monkeypatch.setattr(ss, "_size", lambda a: (_ for _ in ()).throw(AssertionError("help must not scan the disk")))
    for argv in (["--help"], ["-h"], ["biggest", "--help"]):
        assert ss.main(argv) == 0
        out = capsys.readouterr().out
        assert all(f"fk space {verb}" in out for verb, _ in ss.MENU)


def test_the_screen_never_wipes_the_terminal_inside_its_loop():
    from pathlib import Path
    from fieldkit.ui import audit
    assert not [p for p in audit.audit_source(Path(ss.__file__).read_text(encoding="utf-8"), "size_screen.py") if "clear-loop" in p]
