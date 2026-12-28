"""G19.304 (W131): the snapshot producer step in e2e-l15.yml must not be continue-on-error,
so a failed snapshot shows red; its fallback warning runs only on that failure."""
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "e2e-l15.yml"


def _step_block(text: str, step_id: str) -> str:
    start = text.index(f"id: {step_id}\n")
    end = text.index("      - ", start)
    return text[start:end]


def test_snapshot_step_is_not_continue_on_error():
    text = WORKFLOW.read_text(encoding="utf-8")
    block = _step_block(text, "snap")
    assert "continue-on-error" not in block


def test_snapshot_fallback_runs_only_on_failure():
    text = WORKFLOW.read_text(encoding="utf-8")
    idx = text.index("say it when the snapshot failed")
    line = text[idx:text.index("\n", text.index("if:", idx))]
    assert "failure()" in line and "steps.snap.outcome == 'failure'" in line
