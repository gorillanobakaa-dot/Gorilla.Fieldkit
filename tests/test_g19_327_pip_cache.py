"""G19.327: every job step that runs the pip install restores the pip cache first."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = "./.github/actions/pip-cache"


def test_g19_327_every_workflow_job_that_runs_pip_install_has_the_cache_step_before_it():
    seen = 0
    for name in ("e2e.yml", "message-sweep.yml"):
        lines = (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8").splitlines()
        for i, line in enumerate(lines):
            if re.match(r"^\s*- run: .*pip install", line):
                seen += 1
                assert i > 0 and CACHE in lines[i - 1], f"{name}:{i + 1} installs with no pip cache step before it"
    assert seen >= 190, "the case was not there: the install lines were not found"
