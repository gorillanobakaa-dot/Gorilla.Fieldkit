"""G12.10: findings are data that cannot be half recorded, stay visible, and every measurement is kept."""
import calendar
import json
import time

import pytest

from fieldkit.github import findings

ROW = "findings:\n- {id: F1, date: 2026-12-13, status: %s, what: w, evidence: e, cause: c%s}\n"
AT = calendar.timegm(time.strptime("2026-12-13", "%Y-%m-%d"))


def test_the_shipped_file_loads_and_ids_are_unique():
    rows = findings.load()
    assert {"F1", "F16", "F17"} <= {r["id"] for r in rows}


@pytest.mark.parametrize("status,extra", [("tool", ""), ("verified", ", by: PR 1"), ("done", "")])
def test_a_status_without_what_backs_it_is_refused(tmp_path, status, extra):
    f = tmp_path / "f.yaml"
    f.write_text(ROW % (status, extra), encoding="utf-8")
    with pytest.raises(ValueError):
        findings.load(f)


def test_an_open_finding_older_than_a_day_exits_3_and_a_fresh_one_does_not(tmp_path, capsys):
    f = tmp_path / "f.yaml"
    f.write_text(ROW % ("open", ""), encoding="utf-8")
    assert findings.main([], now=AT + 3600, path=f) == 0
    assert findings.main([], now=AT + 30 * 3600, path=f) == 3
    out = tmp_path / "review.md"
    findings.main(["--review", str(out)], now=AT, path=f)
    assert "| F1 | w | e | open |" in out.read_text(encoding="utf-8")


def test_every_sample_is_appended_never_replaced(tmp_path):
    for n in (1, 2):
        f = findings.log_sample({"merged_today": n}, now=AT + n, folder=tmp_path)
    got = [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines()]
    assert [r["merged_today"] for r in got] == [1, 2] and f.name == "2026-12-13.jsonl"
