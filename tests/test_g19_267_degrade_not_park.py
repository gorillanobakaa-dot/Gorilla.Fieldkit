from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_g19_267_a_job_that_needs_a_stronger_model_runs_on_the_highest_allowed():
    skill = (ROOT / "skills/fieldkit-lifecycle/SKILL.md").read_text(encoding="utf-8")
    code = (ROOT / "fieldkit/lifecycle/tasks.py").read_text(encoding="utf-8")
    assert "needs Fable is parked in the owner inbox" not in skill
    assert "runs on the highest model the ladder allows" in skill
    assert "never parked" in code and 'action="degrade"' in code
