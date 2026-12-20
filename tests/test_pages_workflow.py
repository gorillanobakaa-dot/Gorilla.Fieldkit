"""Main red 2026-12-20: the pages workflow ran Fieldkit before installing it (No module named 'yaml')."""
from pathlib import Path

import yaml

WF = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "pages.yml"


def test_pages_installs_fieldkit_before_it_runs_it():
    runs = [s.get("run", "") for s in yaml.safe_load(WF.read_text(encoding="utf-8"))["jobs"]["deploy"]["steps"]]
    first = next(i for i, r in enumerate(runs) if "-m fieldkit" in r)
    assert any("pip install" in r for r in runs[:first])
