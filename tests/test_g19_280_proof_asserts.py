"""G19.280: the proof step meant to fail on the dirty fixture must have a later step that asserts its outcome."""
from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "action-proof.yml"


def test_g19_280_the_proof_job_asserts_the_dirty_fixture_failed():
    steps = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["action"]["steps"]
    ids = [s.get("id") for s in steps]
    assert "dirty" in ids
    dirty = steps[ids.index("dirty")]
    assert dirty.get("continue-on-error") is True
    later = steps[ids.index("dirty") + 1:]
    checks = [s for s in later if "steps.dirty.outcome" in str(s.get("env", {})) and 'failure' in s.get("run", "")]
    assert checks, "no step after the dirty fixture asserts its outcome is failure"
