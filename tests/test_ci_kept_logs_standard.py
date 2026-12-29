"""G19.535 step 1: .github/kept_logs.yaml names every workflow that runs tests, and the `yes` ones really keep a file."""
import re
from pathlib import Path

from fieldkit.core.settings import load_yaml

ROOT = Path(__file__).resolve().parent.parent
RUNS_TESTS = re.compile(r"pytest|ci_e2e|ci_proofs|ci_tests")


def _standard():
    return load_yaml((ROOT / ".github" / "kept_logs.yaml").read_text(encoding="utf-8"))["workflows"]


def test_every_workflow_that_runs_tests_is_in_the_standard():
    std = _standard()
    running = {f.name for f in (ROOT / ".github" / "workflows").glob("*.yml")
               if RUNS_TESTS.search(f.read_text(encoding="utf-8"))}
    assert running, "the case: some workflow runs tests"
    assert sorted(running - set(std)) == []


def test_each_line_has_folder_and_name_and_a_yes_keeps_a_file():
    for wf, row in _standard().items():
        assert (ROOT / ".github" / "workflows" / wf).exists(), wf
        assert row["folder"] and "OS" in row["name"] and "ATTEMPT" in row["name"], wf
        if row["kept"] is True:
            assert "upload-artifact" in (ROOT / ".github" / "workflows" / wf).read_text(encoding="utf-8"), wf
