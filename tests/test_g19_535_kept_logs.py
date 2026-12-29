from pathlib import Path

from fieldkit.method import workflowgates as wg

ROOT = Path(__file__).resolve().parents[1]


def test_standard_loads_and_names_every_pytest_workflow():
    std = wg.kept_logs_standard(ROOT)
    assert std and std["folder"] and "{os}" in std["name"] and "{attempt}" in std["name"]
    assert wg.kept_logs_unlisted(ROOT) == []


def test_missing_workflow_is_named(tmp_path):
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    (tmp_path / ".github" / "workflows" / "x.yml").write_text("run: pytest\n")
    (tmp_path / ".github" / "kept_logs.yaml").write_text("folder: a\nname: b\nworkflows: {}\n")
    assert wg.kept_logs_unlisted(tmp_path) == ["x.yml"]
