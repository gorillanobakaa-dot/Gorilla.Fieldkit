"""G12.9: self-hosted runners stay behind a switch that is off until the threat model is merged; fork code never reaches one."""
from pathlib import Path

import yaml

from fieldkit.github import runners

ROOT = Path(__file__).resolve().parents[1]
COND = "github.event.pull_request.head.repo.full_name == github.repository"


def _cfg(**over):
    c = runners.load()
    c.update(over)
    return c


def _wf(on="pull_request", **job):
    j = {"runs-on": ["self-hosted", "l15"], "if": COND, "timeout-minutes": 30}
    j.update(job)
    return {"on": on, "jobs": {"t": j}}


def test_shipped_state_is_off_and_clean():
    c = runners.load()
    assert c["enabled"] is False
    assert runners.check(ROOT, c) == []


def test_threat_model_has_every_required_section():
    text = (ROOT / runners.load()["threat_model"]).read_text(encoding="utf-8").lower()
    for s in runners.load()["required_sections"]:
        assert s.lower() in text


def test_switch_on_needs_the_merged_threat_model_ref():
    f = runners.check(ROOT, _cfg(enabled=True, threat_model_ref=None))
    assert any("threat_model_ref" in x for x in f)
    assert runners.check(ROOT, _cfg(enabled=True, threat_model_ref="PR 1")) == []


def test_switch_on_needs_the_threat_model_file(tmp_path):
    f = runners.check(tmp_path, _cfg(enabled=True, threat_model_ref="PR 1"))
    assert any("does not exist" in x for x in f)


def test_off_switch_forbids_any_self_hosted_job():
    assert runners.check_workflow("a.yml", _wf(), runners.load(), False)


def test_fork_condition_is_required():
    f = runners.check_workflow("a.yml", _wf(**{"if": "true"}), runners.load(), True)
    assert any("same-repo" in x for x in f)
    assert runners.check_workflow("a.yml", _wf(), runners.load(), True) == []


def test_timeout_is_required():
    j = _wf()
    del j["jobs"]["t"]["timeout-minutes"]
    assert any("timeout" in x for x in runners.check_workflow("a.yml", j, runners.load(), True))


def test_trusted_context_triggers_are_banned():
    for t in ("pull_request_target", "workflow_run"):
        assert any(t in x for x in runners.check_workflow("a.yml", _wf(on={t: {}}), runners.load(), True))


def test_hosted_runner_job_is_untouched():
    wf = {"on": "push", "jobs": {"t": {"runs-on": "ubuntu-latest"}}}
    assert runners.check_workflow("a.yml", wf, runners.load(), False) == []


def test_real_workflow_is_caught_when_the_switch_is_off(tmp_path):
    d = tmp_path / ".github" / "workflows"
    d.mkdir(parents=True)
    (d / "x.yml").write_text(yaml.safe_dump(_wf()), encoding="utf-8")
    assert runners.check(tmp_path, _cfg())


def test_cli_exit_code_is_zero_when_clean():
    assert runners.main([]) == 0


def test_a_label_github_does_not_list_is_a_finding():
    wf = {"jobs": {"a": {"runs-on": ["self-hosted", "fieldkit-release-inputs"]}, "b": {"runs-on": "ubuntu-latest"}}}
    f = runners.check_labels("r.yml", wf, ["l15", "Linux"])
    assert len(f) == 1 and "fieldkit-release-inputs" in f[0]
    assert runners.check_labels("r.yml", wf, ["fieldkit-release-inputs"]) == []
    assert runners.check_labels("r.yml", wf, None) == []


def test_unread_runner_labels_are_a_finding(monkeypatch, capsys):
    monkeypatch.setattr(runners, "listed_labels", lambda slug: None)
    assert runners.main(["--repo", "o/r"]) == 3
    assert "could not be read" in capsys.readouterr().out
    monkeypatch.setattr(runners, "listed_labels", lambda slug: [])
    assert runners.main(["--repo", "o/r"]) == 0
