from fieldkit.method import train


def _wf(tmp_path, name):
    d = tmp_path / ".github" / "workflows"
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text("on: push\n", encoding="utf-8")


def test_a_repository_with_only_ci_yml_waits_on_ci_yml(tmp_path):
    _wf(tmp_path, "ci.yml")
    assert train.main_workflow(str(tmp_path)) == "ci.yml"


def test_tests_yml_wins_when_both_exist_and_is_the_default(tmp_path):
    assert train.main_workflow(str(tmp_path)) == "tests.yml"
    _wf(tmp_path, "ci.yml")
    _wf(tmp_path, "tests.yml")
    assert train.main_workflow(str(tmp_path)) == "tests.yml"
