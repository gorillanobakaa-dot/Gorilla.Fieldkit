import yaml

from fieldkit.method import ruleproofs


def _tree(tmp_path, proof):
    (tmp_path / "fieldkit/method").mkdir(parents=True)
    (tmp_path / "projects/fieldkit").mkdir(parents=True)
    (tmp_path / "t.py").write_text("")
    (tmp_path / "fieldkit/method/dont.yaml").write_text(yaml.dump({"rules": [
        {"id": "a.one", "proof": "t.py"}, {"id": "a.two", "proof": proof}]}))
    (tmp_path / "fieldkit/method/mistakes.yaml").write_text(yaml.dump({"entries": [
        {"id": "m.one", "barriers": {"ci_test": ""}}]}))
    (tmp_path / "projects/fieldkit/cookbook.yaml").write_text(yaml.dump({"procedures": [
        {"id": "p", "steps": [{"id": "S1", "does": "x"}, {"id": "S2", "does": "y", "check": "c"}]}]}))


def test_entries_without_a_check_are_named(tmp_path):
    _tree(tmp_path, "open: nothing")
    res = ruleproofs.count(tmp_path)
    assert res["dont"] == [2, ["a.two"]]
    assert res["cookbook"] == [2, ["p/S1"]]
    assert res["mistakes"] == [1, ["m.one"]]
    assert ruleproofs.main(root=tmp_path) == 3


def test_all_checked_exits_zero(tmp_path):
    _tree(tmp_path, "t.py")
    (tmp_path / "fieldkit/method/mistakes.yaml").write_text(yaml.dump({"entries": []}))
    (tmp_path / "projects/fieldkit/cookbook.yaml").write_text(yaml.dump({"procedures": []}))
    assert ruleproofs.main(root=tmp_path) == 0


def test_a_new_rule_without_a_proof_file_is_refused(tmp_path):
    import subprocess
    _tree(tmp_path, "t.py")
    g = ["git", "-C", str(tmp_path)]
    subprocess.run(g + ["init", "-q"], check=True)
    subprocess.run(g + ["add", "."], check=True)
    subprocess.run(g + ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"], check=True)
    subprocess.run(g + ["update-ref", "refs/remotes/origin/main", "HEAD"], check=True)
    assert ruleproofs.new_rules_gate(tmp_path) == ""
    (tmp_path / "fieldkit/method/dont.yaml").write_text(yaml.dump({"rules": [
        {"id": "a.one", "proof": "open: x"}, {"id": "a.two", "proof": "t.py"}, {"id": "a.new", "proof": "open: later"}]}))
    out = ruleproofs.new_rules_gate(tmp_path)
    assert "a.new" in out and "a.one" not in out and "a.two" not in out


def test_each_project_cookbook_is_counted(tmp_path):
    _tree(tmp_path, "t.py")
    (tmp_path / "projects/other").mkdir()
    (tmp_path / "projects/other/cookbook.yaml").write_text(yaml.dump({"procedures": [
        {"id": "q", "steps": [{"id": "T1", "does": "x", "enforced_by": "t.py"}, {"id": "T2", "does": "y"}]}]}))
    res = ruleproofs.count_projects(tmp_path)
    assert res == {"fieldkit": [2, ["p/S1"]], "other": [2, ["q/T2"]]}
    assert ruleproofs.main(root=tmp_path) == 3


def test_one_lesson_of_each_kind_is_counted_by_its_own_check(tmp_path):
    """G19.559 step 2: a rule, a cookbook step and a mistake record, each once with a check and once without."""
    (tmp_path / "fieldkit/method").mkdir(parents=True)
    (tmp_path / "projects/fieldkit").mkdir(parents=True)
    (tmp_path / "t.py").write_text("")
    (tmp_path / "fieldkit/method/dont.yaml").write_text(yaml.dump({"rules": [
        {"id": "r.proved", "proof": "t.py::test_x"}, {"id": "r.open", "proof": "open: later"},
        {"id": "r.missing", "proof": "gone.py"}]}))
    (tmp_path / "fieldkit/method/mistakes.yaml").write_text(yaml.dump({"entries": [
        {"id": "m.test", "barriers": {"ci_test": "t.py"}}, {"id": "m.hook", "barriers": {"hook": "h"}},
        {"id": "m.words", "barriers": {"note": "be careful"}}]}))
    (tmp_path / "projects/fieldkit/cookbook.yaml").write_text(yaml.dump({"procedures": [
        {"id": "p", "steps": [{"id": "E", "enforced_by": "t.py"}, {"id": "C", "check": "c"},
                              {"id": "W", "does": "words only"}, {"id": "U", "uses": "p/E"}]}]}))
    res = ruleproofs.count(tmp_path)
    assert res["dont"] == [3, ["r.open", "r.missing"]]
    assert res["mistakes"] == [3, ["m.words"]]
    assert res["cookbook"] == [3, ["p/W"]]
    assert ruleproofs.count_projects(tmp_path) == {"fieldkit": [3, ["p/W"]]}


def test_a_proof_that_only_says_open_is_no_check_even_when_a_file_has_that_name(tmp_path):
    """The word open means "not built yet": a file that happens to be called open does not make the rule learned."""
    _tree(tmp_path, "open")
    (tmp_path / "open").write_text("")
    assert ruleproofs.count(tmp_path)["dont"] == [2, ["a.two"]]
