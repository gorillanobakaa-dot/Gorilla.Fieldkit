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


def test_summary_streams_the_log_and_skips_other_lines(tmp_path, monkeypatch):
    # G18.60: the summary read every day's log whole into memory; it now reads line by line
    d = tmp_path / "measure"
    d.mkdir()
    (d / "2026-12-23.jsonl").write_text('{"at":"x","merged_today":3}\nnot json "ship-job"\n'
                                        '{"kind":"ship-job","repo":"o/r","job":"a","to":"merged","age_s":5}\n', encoding="utf-8")
    from pathlib import Path
    monkeypatch.setattr(Path, "read_text", lambda *a, **k: (_ for _ in ()).throw(AssertionError("whole-file read")))
    assert findings.ship_job_summary(d) == {"jobs": 1, "merged": 1, "median_merge_s": 5, "stuck": []}


def _git(repo, *args):
    import subprocess
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.org", *args],
                   check=True, capture_output=True)


def test_status_logs_a_stage_change_once_and_a_repeat_poll_not_at_all(tmp_path, monkeypatch):
    origin, repo = tmp_path / "origin.git", tmp_path / "repo"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    _git(tmp_path, "clone", "-q", str(origin), str(repo))
    (repo / "a.txt").write_text("a")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base")
    _git(repo, "push", "-q", "origin", "HEAD:main")
    _git(repo, "switch", "-q", "-c", "work/x")
    root = tmp_path / "jobs"
    assert shipjob.plan(repo, "j", root=root)["ok"]
    calls = []
    monkeypatch.setattr(shipjob, "measure", lambda rec, before, stage, root=None: calls.append((before, stage)))
    gh = lambda *a, **k: type("R", (), {"returncode": 0, "stdout": "[]", "stderr": ""})()  # noqa: E731
    assert shipjob.status(repo, "j", root=root, run=gh)["state"] == "planned"
    assert calls == []                                    # nothing changed: nothing is logged
    (repo / "b.txt").write_text("b")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "work")
    assert shipjob.status(repo, "j", root=root, run=gh)["state"] == "committed"
    assert shipjob.status(repo, "j", root=root, run=gh)["state"] == "committed"
    assert calls == [("planned", "committed")]
