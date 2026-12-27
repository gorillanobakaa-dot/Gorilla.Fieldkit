"""The code gate (fieldkit/method/codegate.py): judges only what a change touches (G18.87)."""
import subprocess

from fieldkit.method import codegate


def _branchy(n, name="f"):
    return f"def {name}(x):\n" + "".join(f"    if x == {i}:\n        return {i}\n" for i in range(n)) + "    return 0\n"


def _git(repo, *a):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=noreply", *a],
                   check=True, capture_output=True)


def _repo(tmp_path, files):
    _git(tmp_path, "init", "-q", "-b", "main")
    _write(tmp_path, files)
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    _git(tmp_path, "checkout", "-qb", "work")
    return tmp_path


def _write(repo, files):
    for p, text in files.items():
        f = repo / p
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8", newline="\n")


def _commit(repo):
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "work")


def test_a_grown_function_is_refused_with_file_and_function(tmp_path):
    repo = _repo(tmp_path, {"fieldkit/a.py": _branchy(5)})
    _write(repo, {"fieldkit/a.py": _branchy(12)})
    _commit(repo)
    found = codegate.check(repo, "main")
    assert len(found) == 1 and "fieldkit/a.py" in found[0] and "function f" in found[0] and "13 branches" in found[0]


def test_an_old_large_function_that_did_not_grow_passes(tmp_path):
    repo = _repo(tmp_path, {"fieldkit/a.py": _branchy(15)})
    _write(repo, {"fieldkit/a.py": _branchy(15).replace("return 0\n", "return 1\n") + "\nZ = 1\n"})
    _commit(repo)
    assert codegate.check(repo, "main") == []


def test_a_new_function_over_the_limit_is_refused(tmp_path):
    repo = _repo(tmp_path, {"hooks/h.py": "X = 1\n"})
    _write(repo, {"hooks/h.py": "X = 1\n" + _branchy(11, "g")})
    _commit(repo)
    assert "function g" in codegate.check(repo, "main")[0]


def test_every_kind_of_branch_counts():
    src = "def f(a):\n    for i in a:\n        pass\n    while a:\n        pass\n    try:\n        pass\n" \
          "    except E:\n        pass\n    with a:\n        pass\n    y = [i for i in a if i]\n    z = 1 if a else 2\n" \
          "    return a and y and z\n"
    import ast
    assert codegate.branches(ast.parse(src).body[0]) == 1 + 1 + 1 + 1 + 1 + 1 + 1 + 2


def test_an_unused_new_import_is_refused_and_a_used_one_passes(tmp_path):
    repo = _repo(tmp_path, {"fieldkit/a.py": "import os\nprint(os.name)\n"})
    _write(repo, {"fieldkit/a.py": "import os\nimport json\nimport re\nprint(os.name, re.I)\n"})
    _commit(repo)
    found = codegate.check(repo, "main")
    assert len(found) == 1 and "import json" in found[0]


def test_a_file_outside_the_roots_is_not_read(tmp_path):
    repo = _repo(tmp_path, {"tools/a.py": "X = 1\n"})
    _write(repo, {"tools/a.py": _branchy(20)})
    _commit(repo)
    assert codegate.check(repo, "main") == []


def test_a_new_request_says_its_lines_and_what_a_large_one_removes(tmp_path):
    repo = _repo(tmp_path, {"fieldkit/a.py": "X = 1\n"})
    _write(repo, {"fieldkit/a.py": "X = 1\n" + "Y = 2\n" * 301, "tests/test_a.py": "A = 1\n" * 5})
    _commit(repo)
    assert codegate.lines(repo, "main") == {"added": 301, "removed": 0, "net": 301, "tests_added": 5,
                                            "tests_removed": 0}
    assert codegate.line(repo, "main") == "Lines: +301 -0 (net 301) source; +5 -0 tests"
    count = codegate.line(repo, "main")
    assert count in codegate.body(repo, "main") and "names what this removes" in codegate.body(repo, "main")
    _git(repo, "commit", "-q", "--amend", "-m", "one reader", "-m", "Removes: the old reader, replaced here")
    said = codegate.body(repo, "main")
    assert said.startswith("one reader") and said.endswith(count)
    assert codegate.fill(repo, "main", "HEAD") == ["--fill", "--body", said]
    assert codegate.fill(repo, "main", "a" * 40) == ["--fill"]          # a commit git does not know: gh fills the text itself


def test_a_merge_batch_is_never_judged_only_a_jobs_own_push(tmp_path):
    repo = _repo(tmp_path, {"fieldkit/a.py": _branchy(5)})
    _write(repo, {"fieldkit/a.py": _branchy(12)})
    _commit(repo)
    _git(repo, "update-ref", "refs/remotes/origin/main", "main")
    assert "function f" in codegate.gate(repo)
    _git(repo, "checkout", "-qb", "night/batch-20261223-2014")
    assert codegate.gate(repo) is None


def _proven(tmp_path, **changed):
    import yaml
    row = {"folder": "fieldkit/big/", "from": "a tool", "clean": "c", "sane": "s", "working": "w", "other_way": "o",
           "approved": "inbox 1", "shorten": "G1"}
    row.update(changed)
    f = tmp_path / "proven.yaml"
    f.write_text(yaml.safe_dump({"proven": [row]}), encoding="utf-8")
    return codegate.proven_folders(f)


def test_a_proven_tool_moved_in_whole_is_not_judged_for_length(tmp_path):
    proven = _proven(tmp_path)
    assert proven == ("fieldkit/big/",)
    assert codegate.review("fieldkit/big/a.py", None, _branchy(40), proven) == []
    assert codegate.review("fieldkit/other/a.py", None, _branchy(40), proven)        # not listed: the rule stays on
    assert codegate.review("fieldkit/big/a.py", None, _branchy(40))                  # no list: the rule stays on


def test_proven_code_may_not_grow_after_it_arrived(tmp_path):
    assert codegate.review("fieldkit/big/a.py", _branchy(40), _branchy(41), _proven(tmp_path))


def test_a_half_filled_entry_is_no_entry(tmp_path):
    assert _proven(tmp_path, working="") == ()
    assert _proven(tmp_path, approved=None) == ()
    assert _proven(tmp_path, folder="fieldkit/big") == ()
    assert codegate.proven_folders(tmp_path / "no-such-file.yaml") == ()


def test_the_gate_reads_the_list_of_the_checkout_it_judges(tmp_path):
    import yaml
    row = {"folder": "fieldkit/big/", "from": "a tool", "clean": "c", "sane": "s", "working": "w", "other_way": "o",
           "approved": "inbox 1", "shorten": "G1"}
    repo = _repo(tmp_path, {"fieldkit/a.py": "X = 1\n"})
    _write(repo, {"fieldkit/big/a.py": _branchy(40), "fieldkit/new/a.py": _branchy(40),
                  "fieldkit/method/codegate_proven.yaml": yaml.safe_dump({"proven": [row]})})
    _commit(repo)
    found = codegate.check(repo, "main")
    assert len(found) == 1 and "fieldkit/new/a.py" in found[0]


def test_the_shipped_list_is_complete_and_names_real_folders():
    import re
    import yaml
    rows = yaml.safe_load(codegate.PROVEN.read_text(encoding="utf-8"))["proven"]
    assert rows and len(codegate.proven_folders()) == len(rows)
    for r in rows:
        assert (codegate.PROVEN.parents[2] / r["folder"]).is_dir(), r["folder"]
        assert re.fullmatch(r"inbox \d+", r["approved"]) and re.fullmatch(r"[A-Z]\d+\.\d+", r["shorten"])
