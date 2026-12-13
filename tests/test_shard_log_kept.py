"""G10.4 (d): a cancelled or frozen Windows shard keeps no run log, so the log file ci_tests.py writes is uploaded."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_windows_shard_uploads_its_log_even_when_cancelled():
    jobs = yaml.safe_load((ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8"))["jobs"]
    steps = jobs["shard-windows-latest"]["steps"]
    kept = [s for s in steps if str(s.get("uses", "")).startswith("actions/upload-artifact")
            and "fieldkit-pytest-" in str(s.get("with", {}).get("path", ""))]
    assert kept, "no step keeps the shard log"
    assert str(kept[0]["if"]).strip() == "always()"
