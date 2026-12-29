"""The scorecard audit with made-up records: every counting rule, the joins, the adapters on three systems and the
standalone copy. The same file runs in the standalone folder (no Fieldkit there)."""
import csv
import datetime as dt
import json
import subprocess
import sys

import pytest
import yaml

try:
    from fieldkit.lifecycle import scorecard as sc
except ImportError:
    import scorecard as sc

CFG = sc.config()
SINCE = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)
TODAY = dt.datetime(2026, 6, 1, tzinfo=dt.timezone.utc)


def commit(ci, parents=1, failed=None, at="2026-03-01T10:00:00Z"):
    c = {"at": at, "parents": parents, "ci": ci}
    if failed is not None:
        c["failed"] = failed
    return c


def pr(number=1, state="MERGED", commits=None, branch="fix/a", title="fix a bug"):
    return {"repo": "o/r", "number": number, "title": title, "branch": branch, "state": state,
            "created": "2026-03-01T09:00:00Z", "commits": commits or [commit("SUCCESS")]}


RED_THEN_FIX = [commit("FAILURE", failed=["test"]), commit("SUCCESS")]
MAIN_RED = [{"at": "2026-03-01T09:00:00Z", "ci": "FAILURE", "failed": ["test"]}]


@pytest.mark.parametrize("commits, main, outcome", [
    ([commit("SUCCESS")], [], sc.SUCCESS),
    (RED_THEN_FIX, [], sc.MODEL_FAILURE),
    (RED_THEN_FIX, MAIN_RED, sc.SUCCESS),                                        # main failed the same check
    (RED_THEN_FIX, [dict(MAIN_RED[0], failed=["other"])], sc.MODEL_FAILURE),     # main was red on something else
    (RED_THEN_FIX, MAIN_RED + [{"at": "2026-03-01T09:30:00Z", "ci": "SUCCESS"}], sc.MODEL_FAILURE),  # main green again
    ([commit("FAILURE", failed=[]), commit("SUCCESS")], [], sc.SUCCESS),         # only cancelled checks
    ([commit("FAILURE", failed=["test"]), commit("SUCCESS", parents=2)], [], sc.SUCCESS),   # only a merge followed
    ([commit(None)], [], sc.NOT_JUDGED),
])
def test_first_ci_run_decides(commits, main, outcome):
    assert sc.ci_verdict(pr(commits=commits), main)[0] == outcome


@pytest.mark.parametrize("job, outcome", [
    ({"status": "blocked", "note": "the hook refused the push"}, sc.HARNESS_STOP),
    ({"status": "failed", "note": "I wrote the wrong file"}, sc.MODEL_FAILURE),
    ({"status": "blocked", "note": "CI red twice on my new test; push refused"}, sc.MODEL_FAILURE),
    ({"status": "done", "second": "T-2", "prs": [pr()]}, sc.MODEL_FAILURE),
    ({"status": "done", "second": "T-2", "note": "usage limit reached"}, sc.HARNESS_STOP),
    ({"status": "done", "prs": [pr()]}, sc.SUCCESS),
    ({"status": "done", "prs": [pr(state="OPEN")]}, sc.NOT_JUDGED),
    ({"status": "done"}, sc.NOT_JUDGED),
])
def test_judge(job, outcome):
    assert sc.judge(job, CFG, {})[0] == outcome


def test_second_job_needs_more_than_a_shared_plan_id():
    def task(n, title, **more):
        return dict(id=f"T-20260101-00000{n}-aaaaaa", title=title, at=f"2026-01-01 00:0{n}", plan="W3", **more)
    other = [task(1, "speed up the merge train"), task(2, "write the threat model")]
    assert sc.second_jobs(other) == {}
    retry = [task(1, "speed up the merge train"), task(2, "finish the rows", again="try 2: rows left open")]
    assert sc.second_jobs(retry) == {retry[0]["id"]: retry[1]["id"]}
    same = [task(1, "[A] probe the runners"), task(2, "[B] probe the runners")]
    assert sc.second_jobs(same) == {same[0]["id"]: same[1]["id"]}


def test_model_names_are_never_merged():
    assert sc.model_name("claude-sonnet-5-5[1m]") == "sonnet-5-5"
    assert sc.model_name("claude-sonnet-5") == "sonnet-5"
    assert sc.model_name("sonnet") == "sonnet-unversioned"
    assert sc.model_name("claude-haiku-4-5-20251001") == "haiku-4-5"
    assert sc.model_name("<synthetic>") == sc.UNKNOWN
    assert sc.model_name(None) == sc.UNKNOWN


def test_kinds_title_first():
    assert sc.kind_of("main red: fix it", "", CFG) == "ci-repair"
    assert sc.kind_of("Merge the open PRs", "fix a bug", CFG) == "pr-merge-and-github"
    assert sc.kind_of("hello", "please audit the folder", CFG) == "read-and-report"
    assert sc.kind_of("hello", "", CFG) == "other"


def test_cells_mark_too_few_and_keep_harness_apart():
    rows = [{"kind": "x", "model": "m", "effort": "low", "outcome": o}
            for o in [sc.SUCCESS] * 3 + [sc.MODEL_FAILURE, sc.HARNESS_STOP, sc.NOT_JUDGED]]
    cell = next(c for c in sc.cells(rows, 10) if c["kind"] == "x")
    assert (cell["jobs"], cell["judged"], cell["rate"], cell["harness_stops"], cell["too_few"]) == (6, 4, 0.75, 1, True)
    assert sc.cells(rows, 4)[0]["too_few"] is False


def transcript(path, first, model="claude-sonnet-5-5", effort="low", branch="fix/a", extra=()):
    lines = [{"type": "user", "timestamp": "2026-03-01T08:00:00Z", "gitBranch": branch,
              "message": {"content": first}},
             {"type": "assistant", "effort": effort, "gitBranch": branch,
              "message": {"model": model, "content": []}}, *extra]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")


def test_joins_job_transcript_and_pr(tmp_path):
    tid = "T-20260301-000001-abcdef"
    transcript(tmp_path / ".claude/projects/p/s1.jsonl", f"Run job {tid}", branch="main")
    transcript(tmp_path / ".claude/projects/p/s2.jsonl", "chat", model="claude-opus-5-5", effort="medium",
               branch="main", extra=[{"type": "assistant", "message": {"model": "claude-opus-5-5", "content": [
                   {"type": "tool_use", "input": {"command": "git checkout -b feat/new-thing"}}]}}])
    sessions, _, _, found = sc.read_agents(CFG, SINCE, platform="linux", home=tmp_path, env={})
    assert found["claude"] == 2 and found["codex"] == "not found"
    records = {"tasks": {tid: {"id": tid, "title": "fix a bug", "status": "done", "at": "2026-03-01 08:00:00",
                               "branch": "fix/a", "pr": "https://github.com/o/r/pull/1"}},
               "sessions": sessions, "github": {"prs": [pr(), pr(2, branch="feat/new-thing"), pr(3, branch="x/none")]}}
    rows, _ = sc.build(records, CFG, SINCE)
    got = {r["id"]: (r["model"], r["effort"]) for r in rows}
    assert got == {tid: ("sonnet-5-5", "low"), "o/r#2": ("opus-5-5", "medium"),
                   "o/r#3": (sc.UNKNOWN, sc.NOEFFORT)}


def test_a_session_with_many_prs_wrote_none_of_them(tmp_path):
    links = [{"type": "pr-link", "prRepository": "o/r", "prNumber": n} for n in (1, 2)]
    transcript(tmp_path / ".claude/projects/p/s.jsonl", "coordinate", branch="main", extra=links)
    sessions, _, _, _ = sc.read_agents(CFG, SINCE, platform="linux", home=tmp_path, env={})
    github = {"prs": [pr(1, branch="b/1"), pr(2, branch="b/2")]}
    rows, _ = sc.build({"sessions": sessions, "github": github}, CFG, SINCE)
    assert [r["model"] for r in rows] == [sc.UNKNOWN, sc.UNKNOWN]


def test_records_that_are_not_jobs_are_left_out():
    base = {"at": "2026-03-01 08:00:00", "title": "t"}
    tasks = {"a": dict(base, id="a", status="not-started"), "b": dict(base, id="b", status="done", how="run (no AI)"),
             "c": dict(base, id="c", status="failed", note="test record, never real work")}
    rows, skipped = sc.build({"tasks": tasks}, CFG, SINCE)
    assert rows == [] and sum(skipped.values()) == 3


@pytest.mark.parametrize("platform, pattern, expected", [
    ("win32", "windows", "APPDATA"), ("linux", "linux", ".config"), ("darwin", "darwin", "Library")])
def test_log_paths_per_system(tmp_path, platform, pattern, expected):
    sub = {"win32": tmp_path / "APPDATA/Claude", "linux": tmp_path / ".config/Claude",
           "darwin": tmp_path / "Library/Application Support/Claude"}[platform]
    record = sub / "claude-code-sessions/a/b/local_1.json"
    record.parent.mkdir(parents=True)
    record.write_text(json.dumps({"cliSessionId": "s", "model": "claude-opus-5-5", "effort": "high"}))
    env = {"APPDATA": str(tmp_path / "APPDATA")} if platform == "win32" else {}
    files = sc.files_of(CFG["agents"]["claude"], "desktop", platform, tmp_path, env)
    assert expected in files[0]
    assert sc.read_desktop(files)["s"]["effort"] == "high"
    assert sc.files_of(CFG["agents"]["claude"], "desktop", platform, tmp_path / "empty", {}) == []


def test_another_agent_is_only_a_yaml_block(tmp_path):
    log = tmp_path / "newagent/one.jsonl"
    log.parent.mkdir()
    log.write_text(json.dumps({"at": "2026-03-02T00:00:00Z", "info": {"m": "gpt-9", "r": "high"}}) + "\n")
    cfg = {"agents": {"new": {"format": "jsonl", "paths": {"all": ["~/newagent/*.jsonl"]}, "model": "info.m",
                              "effort": "info.r", "time": "at"}}}
    _, _, others, found = sc.read_agents(cfg, SINCE, platform="linux", home=tmp_path, env={})
    assert found == {"new": 1} and others[0]["models"] == {"gpt-9": 1} and others[0]["efforts"] == {"high": 1}


def test_github_is_read_and_main_keeps_only_its_own_line():
    history = [{"oid": "m2", "parents": {"nodes": [{"oid": "m1"}]}}, {"oid": "branch", "parents": {"nodes": []}},
               {"oid": "m1", "parents": {"nodes": []}}]
    assert [c["oid"] for c in sc.first_parent_line(history)] == ["m2", "m1"]


def test_a_momentary_github_failure_is_tried_again():
    class Flaky:
        calls = 0

        def json(self, *args):
            Flaky.calls += 1
            return (None, "busy") if Flaky.calls == 1 else ({"data": 1}, "")

    assert sc._ask(Flaky(), [], pause=lambda s: None) == {"data": 1}
    with pytest.raises(sc.GitHubError):
        sc._ask(type("Down", (), {"json": lambda self, *a: (None, "no")})(), [], tries=2, pause=lambda s: None)


def test_three_files_and_the_yaml_loads(tmp_path):
    records = {"github": {"prs": [pr(n, branch=f"b/{n}") for n in range(1, 13)]}}
    sc.measure(records, CFG, TODAY, SINCE, tmp_path)
    profile = yaml.safe_load((tmp_path / sc.OUT_NAME).read_text(encoding="utf-8"))
    assert {"measured", "window", "sources", "rules", "kinds", "cells"} <= set(profile)
    assert any(c["kind"] == "all" and c["jobs"] == 12 and not c["too_few"] for c in profile["cells"])
    with open(tmp_path / "raw.csv", encoding="utf-8") as f:
        assert len(list(csv.DictReader(f))) == 12
    assert "| " in (tmp_path / "README.md").read_text(encoding="utf-8")


def test_the_standalone_copy_runs_alone(tmp_path):
    if not (sc.DATA.parent / "scorecard_standalone").is_dir():
        pytest.skip("this is the standalone copy")
    names = sc.export(tmp_path / "copy")
    assert {"scorecard.py", "scorecard.yaml", "scorecard.cmd", "scorecard.sh", "card.yaml", "README.md"} <= set(names)
    out = tmp_path / "copy"
    out.joinpath("out").mkdir()
    out.joinpath("out/github.json").write_text(json.dumps({"prs": [pr()]}), encoding="utf-8")
    r = subprocess.run([sys.executable, "-I", str(out / "scorecard.py"), "--offline", "--out", str(out / "out")],
                       capture_output=True, text=True, timeout=300, cwd=out,
                       env={"HOME": str(tmp_path), "USERPROFILE": str(tmp_path), "PATH": "",
                            "SYSTEMROOT": __import__("os").environ.get("SYSTEMROOT", "")})
    assert r.returncode == 0, r.stderr
    assert (out / "out" / sc.OUT_NAME).is_file()


def test_weekly_timer_is_a_valid_calendar(capsys):
    pytest.importorskip("fieldkit")
    from fieldkit.zero import schedule as zs
    job = {"task": "t", "unit": "u", "label": "l", "args": ["x"], "every": 10080, "what": "w"}
    assert "OnCalendar=weekly" in zs.systemd_units("py", "/r", every=10080, job=job)[1]
    assert sc.main(["--schedule"]) == 0 and "Nothing changed" in capsys.readouterr().out


def test_a_kept_read_of_another_version_of_the_reader_is_read_again(tmp_path, monkeypatch):
    log = tmp_path / "s.jsonl"
    log.write_text("{}\n")
    opened = []

    def fake(path):
        opened.append(path)
        return {"at": None, "prs": set(), "usage_rows": b"", "models": {}, "efforts": {}, "branches": {}}

    monkeypatch.setattr(sc, "read_transcript", fake)
    store = sc.open_kept(tmp_path / "reads.sqlite")
    assert store is not None
    sc.read_transcript_kept(log, store, version="v1")
    sc.read_transcript_kept(log, store, version="v1")
    assert len(opened) == 1                      # same version: the kept result is used
    sc.read_transcript_kept(log, store, version="v2")
    assert len(opened) == 2                      # another version of the reader: opened again
    store.close()
