"""G19.533: a test machine keeps its report and its own log also when a test failed (owner, inbox 759)."""
from pathlib import Path

from fieldkit.core.settings import load_yaml

ROOT = Path(__file__).resolve().parent.parent
JOBS = load_yaml((ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8"))["jobs"]
SHARDS = [n for n, j in JOBS.items() if any("junit-" in str((s.get("with") or {}).get("name", "")) for s in j.get("steps") or [])]


def test_both_test_jobs_save_a_report():
    assert len(SHARDS) == 2


def test_the_report_is_saved_after_a_failed_test_too():
    for name in SHARDS:
        step = next(s for s in JOBS[name]["steps"] if "junit-" in str((s.get("with") or {}).get("name", "")))
        assert "always()" in str(step.get("if", "")), f"{name}: the report is saved only when every test passed"


def test_every_test_job_keeps_its_own_log():
    for name in SHARDS:
        logs = [s for s in JOBS[name]["steps"] if "keep the shard log" in str(s.get("name", ""))]
        assert len(logs) == 1 and str(logs[0].get("if")) == "always()", f"{name}: no kept log after a failed or cancelled job"
