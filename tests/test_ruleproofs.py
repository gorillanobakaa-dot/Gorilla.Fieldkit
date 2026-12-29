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
