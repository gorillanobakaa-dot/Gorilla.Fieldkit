"""G19.304 (W136): every e2e job time limit has a source in .github/ci_job_limits.yaml."""
import re
from pathlib import Path

from fieldkit.core.settings import load_yaml

ROOT = Path(__file__).resolve().parents[1]


def _jobs():
    cur, out = None, {}
    for line in (ROOT / ".github" / "workflows" / "e2e.yml").read_text(encoding="utf-8").splitlines():
        m = re.match(r"  (e2e[\w-]*):\s*$", line)
        if m:
            cur = m.group(1)
        m = re.match(r"    timeout-minutes: (\d+)", line)
        if m and cur:
            out[cur] = int(m.group(1))
    return out


def test_g19_304_every_e2e_job_limit_has_a_source():
    data = load_yaml((ROOT / ".github" / "ci_job_limits.yaml").read_text(encoding="utf-8"))
    jobs = _jobs()
    assert len(jobs) > 100 and data["default_source"].strip()
    named = {}
    for minutes, row in data["longer"].items():
        assert row["source"].strip()
        for j in row["jobs"]:
            named[j] = int(minutes)
    for job, minutes in jobs.items():
        assert minutes == named.get(job, data["default_minutes"]), job
    assert set(named) <= set(jobs)
