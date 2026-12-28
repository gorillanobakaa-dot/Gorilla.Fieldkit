"""G19.288: each brake number of the audit stands on its line with a reason beside it."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BRAKES = [("fieldkit/autopilot/goal.py", "MAX_WORKERS = "), ("fieldkit/github/ghcore.py", "RATE_FLOOR = "),
          ("fieldkit/lifecycle/batchrows.py", "WHY_MAX = ")]


def test_g19_288_every_brake_number_of_the_audit_is_on_the_list_with_a_reason():
    for path, head in BRAKES:
        lines = [x for x in (ROOT / path).read_text(encoding="utf-8").splitlines() if x.startswith(head)]
        assert lines, f"{head!r} is gone from {path}: update this list"
        assert re.search(r"#\s*\S+\s+\S+\s+\S+", lines[0]), f"{path}: {head} has no reason beside it"
    text = (ROOT / "fieldkit/method/batch.py").read_text(encoding="utf-8")
    at = text.index("budget = max(2 * limit, 4)")
    assert "reads stop at a budget" in text[max(0, at - 400):at], "the CI read budget names no reason"
