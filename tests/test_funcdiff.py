import json
import subprocess

import pytest

from fieldkit.method import funcdiff

BEFORE = "def a(x):\n    return x + 1\n\ndef b(y):\n    return len(y) * 2\n\ndef gone():\n    pass\n"
PROPERTY = ("class C:\n    @property\n    def p(self):\n        return 1\n\n"
            "    @p.setter\n    def p(self, v):\n        self.v = v\n")


def _rows(before, after):
    return {r["name"]: r for r in funcdiff.compare({"m.py": before}, {"m.py": after})}


def _v(after):
    return _rows(BEFORE, after)


def _tool(root, **files):
    for name, text in files.items():
        path = root / f"{name}.py"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return str(root)


def _json(capsys, *args):
    code = funcdiff.main([*args, "--json"])
    return code, json.loads(capsys.readouterr().out)


def test_a_planted_changed_constant_is_found():
    r = _v(BEFORE.replace("x + 1", "x + 2"))
    assert r["a"]["verdict"] == "CHANGED"          # the case is there
    assert r["a"]["parts"] == ["+const 2 x1", "-const 1 x1"]
    assert r["b"]["verdict"] == "SAME"


def test_a_pure_move_and_rename_shows_no_changed_part():
    r = _v(BEFORE.replace("def b(y)", "def c(y)"))
    assert r["b"] == {"file": "m.py", "name": "b", "verdict": "MOVED", "to": "m.py:c"}


def test_lost_and_added_are_named():
    r = _v(BEFORE.replace("def gone():\n    pass", "def fresh():\n    return 5"))
    assert r["gone"]["verdict"] == "LOST" and r["fresh"]["verdict"] == "ADDED"


def test_a_changed_getter_is_not_hidden_by_its_setter():
    assert {r["verdict"] for r in _rows(PROPERTY, PROPERTY).values()} == {"SAME"}
    r = _rows(PROPERTY, PROPERTY.replace("return 1", "return 2"))
    assert r["C.p"]["verdict"] == "CHANGED" and "+const 2 x1" in r["C.p"]["parts"]
    assert r["C.p#2"]["verdict"] == "SAME"


def test_two_definitions_of_one_name_that_change_places_are_changed():
    one, two = "def f():\n    return 1\n", "def f():\n    return 2\n"
    assert _rows(one + two, two + one)["f"]["verdict"] == "CHANGED"


@pytest.mark.parametrize("before, after, part", [
    ("LIMIT = 5\n", "LIMIT = 9\n", "+const 9 x1"),
    ("class C:\n    size = 5\n", "class C:\n    size = 9\n", "+const 9 x1"),
    ("import os\n", "import re\n", "+import re x1"),
])
def test_code_outside_functions_is_compared(before, after, part):
    r = _rows(before + BEFORE, after + BEFORE)
    assert r["<module>"]["verdict"] == "CHANGED" and part in r["<module>"]["parts"]
    assert r["a"]["verdict"] == "SAME"


def test_a_function_that_leaves_its_if_changes_the_module_code():
    r = _rows("if W:\n    def f():\n        return 1\nelse:\n    pass\n", "if W:\n    pass\nelse:\n    def f():\n        return 1\n")
    assert r["<module>"]["verdict"] == "CHANGED" and r["<module>"]["parts"]


@pytest.mark.parametrize("before, after, part", [
    ("return a < b", "return b < a", "same parts, different order or form: before `return a < b`, after `return b < a`"),
    ("return a", "return b", "+name b x1"),
    ("return f(k=a)", "return f(j=a)", "+keyword j x1"),
])
def test_changed_always_says_what(before, after, part):
    r = _rows(f"def f(a, b):\n    {before}\n", f"def f(a, b):\n    {after}\n")
    assert r["f"]["verdict"] == "CHANGED" and part in r["f"]["parts"]


def test_a_function_moved_to_another_file_of_a_folder_is_moved(tmp_path, capsys):
    b = _tool(tmp_path / "b", **{"m": BEFORE, "sub/n": "def z():\n    return 0\n"})
    a = _tool(tmp_path / "a", **{"m": BEFORE.replace("def b(y):\n    return len(y) * 2\n", ""),
                                 "sub/n": "def z():\n    return 0\n\ndef b(y):\n    return len(y) * 2\n"})
    code, out = _json(capsys, b, a)
    assert code == 0 and out["state"] == "checked"
    assert [r for r in out["rows"] if r["verdict"] != "SAME"] == [
        {"file": "m.py", "name": "b", "verdict": "MOVED", "to": "sub/n.py:b"}]


def test_a_constant_changed_in_one_file_of_a_folder(tmp_path, capsys):
    b = _tool(tmp_path / "b", m=BEFORE, n=BEFORE)
    a = _tool(tmp_path / "a", m=BEFORE, n=BEFORE.replace("* 2", "* 3"))
    assert funcdiff.main([b, a]) == 3
    out = capsys.readouterr().out
    assert "CHANGED  n.py:b\n" in out and "7 same, 1 not" in out


def test_a_folder_read_from_git(tmp_path, capsys, monkeypatch):
    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t", *args], cwd=tmp_path, check=True,
                       capture_output=True)
    _tool(tmp_path / "tool", **{"m": BEFORE, "sub/n": "LIMIT = 5\n"})
    git("init", "-q")
    git("add", ".")
    git("commit", "-q", "-m", "one")
    monkeypatch.chdir(tmp_path)
    assert funcdiff.main(["HEAD:tool", "tool"]) == 0
    _tool(tmp_path / "tool", **{"sub/n": "LIMIT = 9\n"})
    capsys.readouterr()
    assert funcdiff.main(["HEAD:tool/", "tool"]) == 3
    assert "CHANGED  sub/n.py:<module>" in capsys.readouterr().out
    assert funcdiff.main(["HEAD:tool/m.py", "tool/m.py"]) == 0          # one file from git still works
    capsys.readouterr()
    code, out = _json(capsys, "HEAD:nope", "tool")
    assert code == 3 and out["state"] == "not-checked" and "HEAD:nope" in out["why"]


def test_an_unreadable_file_is_not_checked_by_name(tmp_path, capsys):
    b, a = _tool(tmp_path / "b", m=BEFORE, n=BEFORE), _tool(tmp_path / "a", m=BEFORE, n="def (:\n")
    code, out = _json(capsys, b, a)
    assert code == 3 and out["state"] == "not-checked" and "n.py" in out["why"]
    assert {(r["file"], r["verdict"]) for r in out["rows"]} == {("m.py", "SAME"), ("n.py", "NOT CHECKED")}


def test_a_folder_without_python_is_not_a_pass(tmp_path, capsys):
    code, out = _json(capsys, str(tmp_path), str(tmp_path))
    assert code == 3 and out["state"] == "not-checked"


def test_a_refusal_in_json_is_json(tmp_path, capsys):
    code, out = _json(capsys, "nope.py", "nope.py")
    assert code == 3 and out["state"] == "not-checked" and "nope.py" in out["why"]
    bad = tmp_path / "bad.py"
    for content in (b"x = '\xff'\n", b"x = 1\0\n"):                      # not UTF-8, a null byte
        bad.write_bytes(content)
        code, out = _json(capsys, str(bad), str(bad))
        assert code == 3 and out["state"] == "not-checked" and "bad.py" in out["why"]
    code, out = _json(capsys, "only-one")
    assert code == 2 and out["state"] == "usage"


def test_cli_exit_three_on_change(tmp_path, capsys):
    a, b = tmp_path / "a.py", tmp_path / "b.py"
    a.write_text(BEFORE, encoding="utf-8")
    b.write_text(BEFORE.replace("* 2", "* 3"), encoding="utf-8")
    assert funcdiff.main([str(a), str(b)]) == 3
    assert "CHANGED  a.py:b" in capsys.readouterr().out


def test_help_is_help(capsys):
    with pytest.raises(SystemExit) as e:
        funcdiff.main(["--help"])
    assert e.value.code == 0 and "MOVED" in capsys.readouterr().out
    assert funcdiff.main(["only-one"]) == 2


def _repo_with_proven(tmp_path, edit, message):
    """A repo whose origin/main holds a proven tool; HEAD edits its function and commits with MESSAGE."""
    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.email=t@t", "-c", "user.name=t", *a], check=True,
                       capture_output=True)
    (tmp_path / "fieldkit" / "method").mkdir(parents=True)
    (tmp_path / "fieldkit" / "tool").mkdir()
    (tmp_path / "fieldkit" / "method" / "codegate_proven.yaml").write_text(
        "proven:\n  - folder: fieldkit/tool/\n    from: a\n    clean: a\n    sane: a\n    working: a\n    other_way: a\n    approved: a\n    shorten: a\n", encoding="utf-8")
    (tmp_path / "fieldkit" / "tool" / "t.py").write_text("def f():\n    return 10\n", encoding="utf-8")
    git("init", "-q", "-b", "main")
    git("add", "-A")
    git("commit", "-qm", "base")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    (tmp_path / "fieldkit" / "tool" / "t.py").write_text(edit, encoding="utf-8")
    git("commit", "-qam", message)
    return tmp_path


def test_the_push_gate_refuses_a_changed_function_of_a_proven_tool(tmp_path):
    root = _repo_with_proven(tmp_path, "def f():\n    return 11\n", "repair")
    assert (tmp_path / "fieldkit" / "tool" / "t.py").read_text().count("11") == 1      # the planted change is there
    assert "CHANGED fieldkit/tool/t.py:f" in funcdiff.gate(root)


def test_the_push_gate_passes_a_moved_function_or_a_cited_change(tmp_path):
    assert funcdiff.gate(_repo_with_proven(tmp_path / "a", "def f():\n    return 10\n\n\ndef g():\n    pass\n", "x")) is None
    assert funcdiff.gate(_repo_with_proven(tmp_path / "b", "def f():\n    return 11\n", "x\n\nFuncs-changed: the fault")) is None
