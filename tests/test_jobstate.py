"""The state of the job file (fieldkit/reports/jobstate.py): evidence decides the status, staleness is detected,
the gate refuses only for folders bound to the session, and the written file passes the state schema."""
import json
import os
import time

import yaml

from fieldkit.reports import jobstate


def _job(tmp_path, items, **extra):
    d = tmp_path / "job"
    d.mkdir()
    (d / "state.of.the.job.yaml").write_text(yaml.safe_dump(dict({"job": "demo", "items": items,
                                                                   "next": "Ship it."}, **extra)), encoding="utf-8")
    return d


def _reg(monkeypatch, tmp_path):
    f = tmp_path / "reg" / "jobs.json"
    monkeypatch.setattr(jobstate, "_reg_file", lambda: f)
    return f


def fake_run(answers):
    def run(cmd, timeout=30):
        for key, ans in answers.items():
            if key in " ".join(cmd):
                return ans
        return None, ""
    return run


def test_is_abs_on_both_systems():
    assert jobstate.is_abs("C:\\jobs\\x y\\f.md") and jobstate.is_abs("C:/x") and jobstate.is_abs("/srv/x")
    assert jobstate.is_abs("\\\\server\\share")
    assert not jobstate.is_abs("rel/x") and not jobstate.is_abs("x.md")


def test_evidence_decides_never_the_claim(tmp_path):
    f = tmp_path / "here.txt"
    f.write_text("x", encoding="utf-8")
    run = fake_run({"#1 ": None, "view 1 ": (0, json.dumps({"state": "MERGED", "mergedAt": "x", "title": "t"})),
                    "view 2 ": (0, json.dumps({"state": "OPEN"})), "view 3 ": (1, "")})
    assert jobstate.verify({"claim": "done"})[0] == "not verified"
    assert jobstate.verify({"evidence": [{"file": str(f)}]}, run)[0] == "done"
    assert jobstate.verify({"evidence": [{"file": str(tmp_path / "no")}]}, run)[0] == "not done"
    assert jobstate.verify({"evidence": [{"pr": "o/r#1"}]}, run)[0] == "done"
    assert jobstate.verify({"evidence": [{"pr": "o/r#2"}]}, run)[0] == "not done"
    assert jobstate.verify({"evidence": [{"pr": "o/r#3"}]}, run)[0] == "not verified"
    assert jobstate.verify({"evidence": [{"pr": "o/r#1"}, {"pr": "o/r#2"}]}, run)[0] == "not done"
    assert jobstate.verify({"evidence": [{"absent": str(tmp_path / "no")}]}, run)[0] == "done"


def test_commit_evidence(tmp_path):
    run = fake_run({"aaa": (0, ""), "bbb": (1, "")})
    assert jobstate.check_evidence({"commit": "aaa", "repo": str(tmp_path)}, run)[0] is True
    assert jobstate.check_evidence({"commit": "bbb", "repo": str(tmp_path)}, run)[0] is False
    assert jobstate.check_evidence({"commit": "aaa", "repo": str(tmp_path / "none")}, run)[0] is None


def test_write_then_fresh_then_stale(tmp_path, monkeypatch):
    _reg(monkeypatch, tmp_path)
    proof = tmp_path / "proof.txt"
    proof.write_text("x", encoding="utf-8")
    d = _job(tmp_path, [{"title": "A thing", "claim": "done", "paths": [str(proof)], "evidence": [{"file": str(proof)}]},
                        {"title": "Another", "claim": "done", "paths": [str(proof)]}])
    r = jobstate.write(d, session="s1")
    assert r["ok"], r
    assert r["counts"] == {"done": 1, "not done": 0, "not verified": 1}
    assert jobstate.check(d)["ok"]
    assert jobstate.refusal("s1") is None
    later = time.time() + 30
    (d / "work.txt").write_text("new", encoding="utf-8")
    os.utime(d / "work.txt", (later, later))
    assert "work.txt changed" in jobstate.staleness(d, now=later)
    assert jobstate.refusal("s2", now=later) is None              # another session's folder does not block
    real = jobstate.write
    monkeypatch.setattr(jobstate, "write", lambda *a, **k: (_ for _ in ()).throw(OSError("held")))
    assert "JOB STATE STALE" in jobstate.refusal("s1", now=later)   # the refresh failed: the refusal stays
    monkeypatch.setattr(jobstate, "write", real)
    assert jobstate.refusal("s1", now=later) is None              # G18.32.23: the gate refreshes the state itself
    assert jobstate.staleness(d, now=later) is None


def test_items_change_and_age_make_it_stale(tmp_path, monkeypatch):
    _reg(monkeypatch, tmp_path)
    d = _job(tmp_path, [{"title": "A", "paths": [str(tmp_path)]}])
    jobstate.write(d)
    (d / "state.of.the.job.yaml").write_text(yaml.safe_dump({"items": []}), encoding="utf-8")
    st = os.stat(d / jobstate.README).st_mtime
    os.utime(d / "state.of.the.job.yaml", (st, st))
    assert "changed after" in jobstate.staleness(d)
    jobstate.write(d)
    assert "older than" in jobstate.staleness(d, now=time.time() + 25 * 3600)


def test_missing_or_hand_written_file_fails(tmp_path):
    d = tmp_path / "j"
    d.mkdir()
    assert "missing" in jobstate.staleness(d)
    (d / jobstate.README).write_text("# hand made\n", encoding="utf-8")
    assert "refresh mark" in jobstate.staleness(d)
    assert not jobstate.check(d)["ok"]


def test_relative_paths_are_refused(tmp_path, monkeypatch):
    _reg(monkeypatch, tmp_path)
    d = _job(tmp_path, [{"title": "A", "paths": ["rel/x"]}])
    try:
        jobstate.write(d)
    except ValueError as e:
        assert "not absolute" in str(e)
    else:
        raise AssertionError("a relative path was accepted")


def test_import_turns_a_hand_table_into_items(tmp_path):
    d = tmp_path / "j"
    d.mkdir()
    (d / jobstate.README).write_text(
        "# x\n\n## SITREP\n\n- Hand made.\n\n## Items\n\n| # | Item | Status | Path | Evidence |\n|---|---|---|---|---|\n"
        "| 1 | Thing one | done | C:\\a b\\c.md | https://github.com/o/r/pull/12 |\n"
        "| 2 | Thing two | not verified | /x/y | - |\n\n## Next step\n\nCheck.\n", encoding="utf-8")
    r = jobstate.import_readme(d)
    data = yaml.safe_load((d / "state.of.the.job.yaml").read_text(encoding="utf-8"))
    assert r["items"] == 2
    assert data["items"][0]["evidence"] == [{"pr": "o/r#12"}] and data["items"][0]["paths"] == ["C:\\a b\\c.md"]
    assert data["items"][1]["evidence"] == [] and data["items"][1]["claim"] == "not verified"


def test_write_passes_its_own_check_with_a_long_kpi_line_and_an_item_without_paths(tmp_path, monkeypatch):
    """P109: the writer's own output must pass the state schema: a long KPI blocker and a pathless item were FAILs."""
    from fieldkit.github import kpi
    _reg(monkeypatch, tmp_path)
    long_line = ("KPI: merges today 128 / 2000 · machines 19/34 · main red 5 min · top blocker: CI machines in use: "
                 "19 of 34 working (40 max), 0 jobs queued; cause: our concurrency (0 jobs held by max-parallel) "
                 "(acts: the CI plan (fieldkit ci plan, shard width)) (read 40 min ago)")
    monkeypatch.setattr(kpi, "saved_line", lambda now=None: long_line)
    d = _job(tmp_path, [{"title": "No path", "claim": "done"}, {"title": "With path", "paths": [str(tmp_path)]}])
    r = jobstate.write(d, run=fake_run({}))
    assert r["ok"], r["problems"]
    assert len(jobstate.short_kpi(long_line).split()) <= 25


_FILLED = """<!-- report: state -->
# State of the job

## SITREP

- The fix is merged.

## Items

| # | Item | Status | Claimed | Paths | Evidence |
|---|---|---|---|---|---|
| 1 | Fix the writer | done | merged | C:\\\\jobs\\\\x | gorillanobakaa-dot/Fieldkit#1517 |

## Next step

Nothing is left.
"""


def test_g14_93_write_accepts_a_readme_filled_from_its_own_template(tmp_path, monkeypatch):
    _reg(monkeypatch, tmp_path)
    for name in (jobstate.README, "README.md"):
        d = tmp_path / name.replace(".", "_")
        d.mkdir()
        (d / name).write_text(_FILLED, encoding="utf-8")
        res = jobstate.write(d, run=fake_run({}))
        assert res["ok"], res
        assert jobstate.items_path(d).is_file() and (d / jobstate.README).is_file()
        assert jobstate.staleness(d) is None


def test_g14_93_a_foreign_readme_md_is_left_alone(tmp_path, monkeypatch):
    _reg(monkeypatch, tmp_path)
    d = tmp_path / "job"
    d.mkdir()
    (d / "README.md").write_text("# My project\n", encoding="utf-8")
    try:
        jobstate.write(d, run=fake_run({}))
        raise AssertionError("expected a refusal")
    except FileNotFoundError:
        pass
    assert (d / "README.md").is_file()


def test_a_folder_over_the_walk_cap_is_not_called_fresh(tmp_path, monkeypatch):
    _reg(monkeypatch, tmp_path)
    d = _job(tmp_path, [{"title": "A", "claim": "done"}])
    assert jobstate.write(d, session="s1")["ok"]
    for i in range(3):
        (d / f"f{i}.txt").write_text("x", encoding="utf-8")
        old = time.time() - 100
        os.utime(d / f"f{i}.txt", (old, old))
    monkeypatch.setattr(jobstate, "cfg", lambda: {"walk_max_entries": 1, "max_age_hours": 24})
    why = jobstate.staleness(d)
    assert why and jobstate.TOO_LARGE in why
    assert jobstate.refusal("s1") is None                          # shown by `check`, never a stop on its own


def test_a_gh_timeout_is_its_own_answer_not_a_failed_check():
    def run(cmd):
        return None, jobstate.TIMED_OUT
    ok, words = jobstate.check_evidence({"pr": "o/r#5"}, run)
    assert ok is None and "timed out" in words and "next write" in words
