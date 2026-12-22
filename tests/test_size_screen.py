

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
