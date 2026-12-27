from fieldkit.method import funcdiff

BEFORE = "def a(x):\n    return x + 1\n\ndef b(y):\n    return len(y) * 2\n\ndef gone():\n    pass\n"


def _v(after):
    return {r["name"]: r for r in funcdiff.compare(BEFORE, after)}


def test_a_planted_changed_constant_is_found():
    r = _v(BEFORE.replace("x + 1", "x + 2"))
    assert r["a"]["verdict"] == "CHANGED"          # the case is there
    assert "-const 1 x1" in r["a"]["parts"] and "+const 2 x1" in r["a"]["parts"]
    assert r["b"]["verdict"] == "SAME"


def test_a_pure_move_and_rename_shows_no_changed_part():
    r = _v(BEFORE.replace("def b(y)", "def c(y)"))
    assert r["b"] == {"name": "b", "verdict": "MOVED", "to": "c"}


def test_lost_and_added_are_named():
    r = _v(BEFORE.replace("def gone():\n    pass", "def fresh():\n    return 5"))
    assert r["gone"]["verdict"] == "LOST" and r["fresh"]["verdict"] == "ADDED"


def test_cli_exit_three_on_change(tmp_path, capsys):
    a, b = tmp_path / "a.py", tmp_path / "b.py"
    a.write_text(BEFORE, encoding="utf-8")
    b.write_text(BEFORE.replace("* 2", "* 3"), encoding="utf-8")
    assert funcdiff.main([str(a), str(b)]) == 3
    assert "CHANGED  b" in capsys.readouterr().out


def test_help_is_help(capsys):
    assert funcdiff.main(["--help"]) == 0 and "MOVED" in capsys.readouterr().out
    assert funcdiff.main(["only-one"]) == 2
