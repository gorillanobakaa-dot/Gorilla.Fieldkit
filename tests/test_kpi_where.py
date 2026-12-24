"""G18.106: the narrowest place, before/after and one batch, read from files made here. No network, no real ledger."""
import json
import time

import pytest

from fieldkit.github import kpi, where

A = time.mktime((2026, 12, 23, 10, 0, 0, 0, 0, -1))
B = A + 2 * 3600


def at(minutes):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(A + minutes * 60))


def row(minutes, kind, **kw):
    return dict(kw, kind=kind, at=at(minutes), t=A + minutes * 60)


def job(start, end=None, pr="", status="done"):
    return {"at": at(start), "status": status, "pr": pr, **({"reported": at(end)} if end is not None else {})}


def src(batch=(), jobs=(), singles=(), keeper=(), places=2, cut=0, pushes=()):
    return {"batch": list(batch), "jobs": list(jobs), "singles": list(singles), "keeper": list(keeper), "places": places,
            "cut": cut, "pushes": list(pushes)}


def test_a_batch_counts_by_its_members_and_a_single_merge_by_one():
    n = where.measure(src([row(10, "built", branch="b", members=[1, 2, 3], left=[4]), row(30, "ci", branch="b", pr=9),
                           row(31, "merged", members=[1, 2, 3], pr=9)], singles=[A + 60, B + 60]), A, B)
    assert (n["merged"], n["merged_per_hour"], n["batch_ci_minutes"], n["waiting"]) == (4, 2.0, 20.0, 1)


def test_a_batch_that_did_not_merge_still_waits():
    n = where.measure(src([row(10, "built", branch="b", members=[1] * 60, left=[4]), row(40, "closed-batch", pr=9)]), A, B)
    place, why = where.verdict(n)
    assert (n["waiting"], n["batches_lost"], place) == (61, 1, "merging") and "61 finished requests" in why


def test_empty_places_are_the_limit_when_nothing_waits():
    n = where.measure(src(jobs=[job(0, 60, pr="x")]), A, B)
    assert (n["places_used"], n["jobs_with_pr"], where.verdict(n)[0]) == (0.25, 1, "starting jobs")


def test_full_places_make_the_job_length_the_limit():
    n = where.measure(src(jobs=[job(0, 119), job(0, 119), job(-60, 1), job(100, status="started")]), A, B)
    assert n["places_used"] == 1.0 and where.verdict(n) == ("job length", "the places are full and a job takes 119.0 minutes")


def test_a_job_with_no_end_is_not_counted_and_nothing_measured_says_so():
    n = where.measure(src(jobs=[job(5, status="died")], places=0), A, B)
    assert (n["jobs_started"], n["places_used"], n["job_minutes"], where.verdict(n)[0]) == (0, None, None, "not measured")


def test_the_pass_is_timed_from_one_to_the_next():
    n = where.measure(src(keeper=[{"t": A}, {"t": A}, {"t": A + 600}, {"t": A + 2400}]), A, B)
    assert n["pass_minutes"] == 20.0


def test_only_the_end_of_a_long_journal_is_read_and_the_table_says_so(tmp_path, monkeypatch):
    f = tmp_path / "j.jsonl"
    f.write_text("".join(json.dumps({"at": at(i), "kind": "joined"}) + "\n" for i in range(50)) + "not json\n", encoding="utf-8")
    assert len(where.rows_of(f)[0]) == 50 and where.rows_of(f)[1] == 0
    monkeypatch.setattr(where, "TAIL", 500)
    rows, cut = where.rows_of(f)
    assert 0 < len(rows) < 12 and cut == rows[0]["t"]
    assert "too low" in where.table([where.measure(src(cut=cut), A, B)])[-1]
    assert where.rows_of(tmp_path / "none") == ([], 0)


def test_one_batch_step_by_step():
    rows = [row(0, "joined", branch="b", pr=1), row(1, "joined", branch="b", pr=2),
            row(2, "left-out", branch="b", pr=3, why="a real conflict"), row(3, "hook-once", branch="b", members=1, ok=True),
            row(4, "built", branch="b", members=[1, 2], left=[3]), row(24, "ci", branch="b", pr=9, state="merged"),
            row(25, "merged", pr=9, members=[1, 2]), row(26, "merged", pr=8, members=[7])]
    branch, steps, joined = where.batch_steps(rows)
    assert (branch, joined) == ("b", 2)
    assert steps == [(2.0, "#3 left out: a real conflict"), (1.0, "hook-once: fine"), (1.0, "built: 2 in, 1 left out"),
                     (20.0, "tests ended: merged"), (1.0, "merged: 2")]


def test_a_red_batch_names_its_failed_tests():
    from fieldkit.method import batch
    tests = batch.failed_names({"log": ["x", "FAILED tests/test_a.py::test_b - boom"]})
    assert tests == ["tests/test_a.py::test_b"] and batch.failed_names({}) == []
    _, steps, _ = where.batch_steps([row(0, "built", branch="b"), row(9, "ci", branch="b", pr=9, state="red", tests=tests),
                                     row(9, "red-twice", branch="b", pr=9, tests=tests)])
    assert steps[1:] == [(9.0, "tests ended: red; tests/test_a.py::test_b"),
                         (0.0, "the same test failed twice: tests/test_a.py::test_b")]


def test_the_seconds_of_a_job_start_and_of_a_push(tmp_path, monkeypatch):
    from fieldkit.method import mergeproof, ship
    monkeypatch.setattr(mergeproof, "state_dir", lambda repo: tmp_path)
    ship.note_push(".", "fix/x", time.monotonic() - 40)
    pushed, _ = where.rows_of(tmp_path / "pushes.jsonl")
    assert pushed[0]["branch"] == "fix/x" and 40 <= pushed[0]["s"] < 45
    n = where.measure(src(jobs=[dict(job(1, 5), start_s=3.0), dict(job(2, 5), start_s=5.0), dict(job(-9, 5), start_s=99), job(3, 5)],
                          pushes=[{"t": A + 1, "s": 40.0}, {"t": B, "s": 9.0}]), A, B)
    assert (n["start_seconds"], n["push_seconds"]) == (4.0, 40.0)
    assert any("one push with its checks" in line and "40.0" in line for line in where.table([n]))


def test_a_batch_on_main_is_not_counted_twice(monkeypatch):
    from fieldkit import proc
    out = ("100 Merge pull request #5 from me/fix/a\n200 Merge pull request #6 from me/night/batch-20261223-1\n"
           "300 Merge pull request #7 from me/feat/b\n")
    monkeypatch.setattr(proc, "run", lambda *a, **k: type("R", (), {"stdout": out})())
    assert where.single_merges(".", 0) == [100, 300]


@pytest.fixture
def fixed(monkeypatch):
    now = time.time()
    monkeypatch.setattr(where, "sources", lambda repo, since: src(jobs=[{"at": time.strftime(
        "%Y-%m-%d %H:%M:%S", time.localtime(now - 1800)), "status": "started"}]))


def test_the_command_a_person_types(fixed, capsys):
    assert kpi.main(["where"]) == 0
    assert "THE LIMIT NOW: starting jobs" in capsys.readouterr().out
    moment = time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time() - 3600))
    assert kpi.main(["compare", "--at", moment, "--hours", "1", "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert len(got["windows"]) == 2 and got["windows"][0]["to"] == got["windows"][1]["from"]
    assert kpi.main(["compare"]) == 2 and "needs a past moment" in capsys.readouterr().out


def test_the_batch_command_reads_the_journal(tmp_path, monkeypatch, capsys):
    from fieldkit.method import mergeproof
    monkeypatch.setattr(mergeproof, "state_dir", lambda repo: tmp_path)
    assert kpi.main(["batch"]) == 1
    (tmp_path / "batch.jsonl").write_text(json.dumps({"at": at(1), "kind": "built", "branch": "b", "members": [1]}) + "\n",
                                          encoding="utf-8")
    capsys.readouterr()
    assert kpi.main(["batch"]) == 0 and "built: 1 in, 0 left out" in capsys.readouterr().out


def test_slow_rules_come_longest_first_and_done_rows_need_proof(tmp_path):
    from fieldkit.github import wherecheck
    assert wherecheck.pass_steps({"slow_walls": {"a": 5, "b": 90}, "slow_rules": {"a": 1.5, "c": 3.0}}) == [
        (90, None, "b"), (5, 1.5, "a"), (None, 3.0, "c")]
    (tmp_path / "X1.md").write_text("---\nstate: DONE\nplan: x\n---\n", encoding="utf-8")
    (tmp_path / "X2.md").write_text("---\nstate: DONE (PR 12)\nplan: x\n---\n", encoding="utf-8")
    (tmp_path / "X3.md").write_text("---\nstate: OPEN\nplan: x\n---\n", encoding="utf-8")
    assert wherecheck.done_without_proof(tmp_path) == ["X1"]


def test_the_last_keeper_rounds_show_their_cost_and_its_cause():
    from fieldkit.github import wherecheck
    row = lambda cpu, **k: {"name": "keeper tick", "t": 0, "cpu_s": cpu, "mb": 70, "parts": {"look": 1.2, "wake": 0.1}, **k}
    got = wherecheck.rounds([row(9.0), row(3.0), row(4.0), row(1.0, name="hog watch"), row(2.0, parts=None)], last=2)
    assert len(got) == 3 and "last 2: median 4.00" in got[0] and "most 4.00" in got[0]
    assert "3.00 s" in got[1] and got[1].endswith("look 1.2, wake 0.1")
    assert wherecheck.rounds([]) == []


def _log(path, rows):
    """One session log: rows of (day, id, refusal text or None)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for day, i, why in rows:
            stamp = day + "T12:00:00Z"
            f.write(json.dumps({"timestamp": stamp, "message": {"content": [{"type": "tool_use", "id": i}]}}) + "\n")
            if why:
                f.write(json.dumps({"timestamp": stamp, "message": {"content": [
                    {"type": "tool_result", "tool_use_id": i, "is_error": True, "content": "PreToolUse:Bash hook error: " + why}]}}) + "\n")


def test_refusals_are_compared_with_the_days_before(tmp_path):
    """2026-12-24: the owner was given one day's number, which says nothing about whether a repair helped."""
    from fieldkit.github import refusalrate as rr
    slow, line = "TOOL ROUTER: sleeping refused (sleep-to-wait). Do this", "HARD LINE 1: pushing is the job (x)"
    old = [("2026-12-20", f"a{i}", slow if i < 4 else None) for i in range(10)]
    _log(tmp_path / "logs/p/one.jsonl", old + [("2026-12-21", f"b{i}", line if i < 2 else None) for i in range(10)])
    _log(tmp_path / "logs/p/copy.jsonl", old)                                  # a continued session holds the same calls
    (tmp_path / "logs/p/half.jsonl").write_text('{"message": {"content": [{"type": "tool_use"', encoding="utf-8")
    store = tmp_path / "kpi/refusals-daily.json"
    days = rr.history(tmp_path / "logs", store, "2026-12-22")
    assert [(d, r["calls"], r["refused"]) for d, r in days.items()] == [("2026-12-20", 10, 4), ("2026-12-21", 10, 2)]
    c = rr.compare(days, "2026-12-21", "2026-12-22")
    assert (c["before"], c["after"]) == (400.0, 200.0) and "50% fewer" in rr.verdict(c)
    assert c["kinds"] == [(400.0, 0, "sleep-to-wait"), (0, 200.0, "HARD LINE 1: pushing is the job")]
    assert "no comparison" in rr.verdict(rr.compare(days, "2026-12-20", "2026-12-22"))
    for f in (tmp_path / "logs/p").iterdir():                                  # old logs are deleted; the history stays
        f.unlink()
    _log(tmp_path / "logs/p/two.jsonl", [("2026-12-22", "c1", slow), ("2026-12-20", "late", None)])
    days = rr.history(tmp_path / "logs", store, "2026-12-22")
    assert days["2026-12-20"]["calls"] == 10 and days["2026-12-22"]["refused"] == 1
    assert "2026-12-22" not in json.loads(store.read_text(encoding="utf-8"))    # a day that is not over is not kept
    assert rr.compare(days, "2026-12-21", "2026-12-22")["after"] == 200.0       # nor compared
    assert "(not over)" in rr.screen(days, c, "2026-12-22", 14)


def test_kpi_refusals_is_a_word_of_the_kpi_tool(tmp_path, monkeypatch, capsys):
    from fieldkit.tokens import session_cost
    monkeypatch.setenv("FIELDKIT_KPI_DIR", str(tmp_path / "kpi"))
    monkeypatch.setattr(session_cost, "CLAUDE_PROJECTS", tmp_path / "none")
    assert kpi.main(["refusals"]) == 0 and "no comparison" in capsys.readouterr().out
