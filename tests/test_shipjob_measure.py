"""G13.6: every stage change of a ship job is logged to the measure log; the summary names the stuck ones."""
import json

from fieldkit.github import findings
from fieldkit.method import shipjob


def test_measure_logs_one_line_per_stage_change(tmp_path):
    rec = {"job": "j1", "repo": "o/r", "created": 1000, "updated": 1000}
    shipjob.measure(rec, "planned", "pushed", root=tmp_path)
    shipjob.measure(rec, "pushed", "merged", root=tmp_path)
    lines = [json.loads(x) for f in (tmp_path / "measure").glob("*.jsonl") for x in f.read_text().splitlines()]
    assert [(r["kind"], r["from"], r["to"]) for r in lines] == [("ship-job", "planned", "pushed"), ("ship-job", "pushed", "merged")]


def test_summary_counts_merged_and_names_stuck(tmp_path):
    for job, to in (("a", "merged"), ("b", "pr-open")):
        shipjob.measure({"job": job, "repo": "o/r", "created": 1, "updated": 1}, "planned", to, root=tmp_path)
    d = findings.ship_job_summary(tmp_path / "measure")
    assert (d["jobs"], d["merged"], d["stuck"]) == (2, 1, ["b"])


def test_measure_never_raises(tmp_path):
    (tmp_path / "measure").write_text("a file where the folder should be")
    shipjob.measure({"job": "j", "repo": "o/r"}, "planned", "pushed", root=tmp_path)
