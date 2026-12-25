"""G17.57 round 2: the repairs the reviewer found untested or wrong. Each test fails on the old code."""
import json
import subprocess
import time
from types import SimpleNamespace

import pytest

from fieldkit.lifecycle import (board, counsel, donegate, modelauth, onestart, roles, runtrace, scorecard,
                                scorecard_cost, transcriptlines, tune, waiting, workers, worktrees)

LONG = "reason " * 200 + "THE LAST WORD"           # about 1,400 characters: over the old 400 and 300 cuts


def _fake_run(stdout, rc=0):
    return lambda cmd, **k: SimpleNamespace(returncode=rc, stdout=stdout, stderr="")


def test_the_reviewers_whole_reasoning_reaches_the_caller(monkeypatch):        # B020-22, B020-29
    rows = []
    monkeypatch.setattr(counsel, "journal", lambda *a, **k: rows.append(k))
    monkeypatch.setattr(counsel, "ask_cmd", lambda m, p: ["fake"])
    got = counsel.ask("opus", "q", run=_fake_run(LONG + "\nVERDICT: YES"), pol={})
    assert got["yes"] and got["why"].endswith("THE LAST WORD") and got["answer"].endswith("YES")
    assert rows and rows[0]["why"].endswith("THE LAST WORD")


def test_a_no_verdict_answer_keeps_its_start_and_end(monkeypatch):
    monkeypatch.setattr(counsel, "journal", lambda *a, **k: None)
    monkeypatch.setattr(counsel, "ask_cmd", lambda m, p: ["fake"])
    monkeypatch.setattr(counsel, "mark_if_gone", lambda *a, **k: "")
    got = counsel.ask("opus", "q", run=_fake_run("BEGIN " + "x" * 3000 + " END", rc=1), pol={})
    assert "BEGIN" in got["why"] and "END" in got["why"] and "left out" in got["why"]


def _git_repo(tmp_path):
    def sh(*a, cwd):
        subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True,
                       env={**__import__("os").environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})
    origin, clone = tmp_path / "origin", tmp_path / "clone"
    origin.mkdir()
    sh("init", "-q", "-b", "main", cwd=origin)
    (origin / "a").write_text("1")
    sh("add", "a", cwd=origin)
    sh("commit", "-qm", "one", cwd=origin)
    sh("clone", "-q", str(origin), str(clone), cwd=tmp_path)
    return origin, clone, sh


def test_a_side_branch_fetch_does_not_count_as_a_fresh_main(tmp_path):         # B024-06
    origin, clone, sh = _git_repo(tmp_path)
    assert not worktrees._fetched_lately(clone)
    sh("checkout", "-q", "-b", "side", cwd=origin)
    sh("fetch", "-q", "origin", "side", cwd=clone)             # moves FETCH_HEAD, not origin/main
    assert (clone / ".git" / "FETCH_HEAD").is_file()
    assert not worktrees._fetched_lately(clone)
    worktrees._fetch_origin(clone)
    assert worktrees._fetched_lately(clone)
    assert not worktrees._fetched_lately(clone, now=time.time() + 3600)


def test_a_long_provider_error_keeps_its_end_and_is_marked():                   # B023-30
    err = "BEGIN " + "e" * 5000 + " THE END"
    got = runtrace.summarize(json.dumps({"error": err}))
    assert got["errors"] and got["errors"][0].endswith("THE END") and "left out" in got["errors"][0]


def test_a_failed_apply_shows_both_streams_and_names_the_whole_file(tmp_path, monkeypatch):    # B022-24
    from fieldkit.core import settings
    monkeypatch.setattr(settings, "state_root", lambda *a, **k: tmp_path)
    run = lambda argv, **k: SimpleNamespace(returncode=2, stdout="fine output " * 200, stderr="THE REAL ERROR")
    ok, line = onestart._run_apply({"id": "x1", "apply": ["python", "-c", "pass"]}, run=run)
    assert not ok and "THE REAL ERROR" in line and "whole output" in line
    assert (tmp_path / "state" / "lifecycle" / "apply-x1.log").read_text(encoding="utf-8").endswith("THE REAL ERROR")


def test_the_login_answer_of_a_minute_ago_is_used_and_unknown_is_not(tmp_path, monkeypatch):    # B022-09
    monkeypatch.setattr(modelauth, "state_file", lambda: tmp_path / "a.json")
    f = tmp_path / "a.json"
    f.write_text(json.dumps({"ok": True, "at": 1000.0, "why": "logged in"}), encoding="utf-8")
    assert modelauth.cached(now=1010.0) is True
    assert modelauth.cached(now=1000.0 + modelauth.OK_TTL + 1) is None
    f.write_text(json.dumps({"ok": True, "at": 1000.0, "why": "status unknown (x); the job itself decides"}), encoding="utf-8")
    assert modelauth.cached(now=1010.0) is None             # unknown is never a login
    f.write_text(json.dumps({"ok": False, "at": 1000.0, "why": "the claude CLI is not logged in"}), encoding="utf-8")
    assert modelauth.cached(now=1010.0) is False


def test_claude_cli_login_uses_the_cache_before_starting_a_program(monkeypatch):
    monkeypatch.setattr(onestart.shutil, "which", lambda n: "claude")
    monkeypatch.setattr(modelauth, "cached", lambda now=None: True)
    monkeypatch.setattr(onestart.fkproc, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("started a program")))
    assert onestart.claude_cli_login() is True


def test_the_scorecard_reads_a_transcript_once(tmp_path):                       # B023-10
    f = tmp_path / "s.jsonl"
    rec = {"type": "assistant", "timestamp": "2026-12-01T10:00:00Z", "uuid": "u1",
           "message": {"id": "m1", "model": "claude-sonnet-5-5", "usage": {"input_tokens": 5, "output_tokens": 7}}}
    f.write_text(json.dumps(rec) + "\n", encoding="utf-8")
    s = scorecard.read_transcript(str(f))
    assert len(list(scorecard.usage_rows(s["usage_rows"]))) == 1
    f.unlink()                                                  # a second parse of the file would find nothing
    assert len(scorecard_cost.messages(scorecard, str(f), s["usage_rows"])) == 1


def test_one_line_reader_serves_both_session_readers(tmp_path):                 # B023-23
    f = tmp_path / "t.jsonl"
    f.write_text('{"a": 1}\nnot json\n[1]\n{"b": 2}\n', encoding="utf-8")
    assert list(transcriptlines.lines(str(f))) == [(1, {"a": 1}), (2, None), (3, None), (4, {"b": 2})]
    assert list(transcriptlines.lines(str(tmp_path / "missing"))) == []


def test_a_board_note_keeps_a_long_reason(tmp_path):                            # B020-24
    plan = tmp_path / "PLAN.md"
    plan.write_text("| Board |\n", encoding="utf-8")
    assert board.note("what", LONG, plan=plan)
    assert "THE LAST WORD" in plan.read_text(encoding="utf-8")


def test_a_github_error_keeps_its_start_and_its_end():                           # B020-28
    err = "FIRST WORDS " + "z" * 2000 + " LAST WORDS"

    def run(argv, cwd=None):
        if argv[:3] == ["gh", "pr", "view"]:
            return 1, "", err
        return 0, "0", ""
    out = donegate.refusal("b", pr="1", run=run)
    assert "FIRST WORDS" in out and "LAST WORDS" in out


def test_a_waiting_reason_is_kept_whole(tmp_path, monkeypatch):                 # B024-29
    monkeypatch.setattr(waiting, "folder", lambda: tmp_path)
    b = tmp_path / "b.md"
    b.write_text("brief", encoding="utf-8")
    key = waiting.add(str(b), LONG, now=1.0, cwd=str(tmp_path))
    assert json.loads((tmp_path / f"{key}.json").read_text(encoding="utf-8"))["why"].endswith("THE LAST WORD")


def test_an_interruption_note_is_kept_whole(tmp_path):                          # B024-24
    log = tmp_path / "o.jsonl"
    workers.log_defect("s1", LONG, path=log, cause=LONG)
    row = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
    assert row["what"].endswith("THE LAST WORD") and row["cause"].endswith("THE LAST WORD")


def test_llama_server_is_started_when_lms_is_missing(monkeypatch):              # B024-10
    monkeypatch.setattr(tune, "find_lms", lambda: None)
    monkeypatch.setattr(tune, "find_llama_server", lambda: "llama-server")
    monkeypatch.setattr(tune, "build_llama_server", lambda g, s: ["-m", g, "--port", "8080"])
    monkeypatch.setattr(time, "sleep", lambda s: None)
    started = []
    proc = SimpleNamespace(pid=77, poll=lambda: None)
    ok, lines = tune.apply("m", {}, rules={}, gguf_path="m.gguf", start=lambda argv: started.append(argv) or proc)
    assert ok and started and "STARTED" in lines[0] and "/health" in lines[0]
    dead = SimpleNamespace(pid=78, poll=lambda: 1)
    ok, lines = tune.apply("m", {}, rules={}, gguf_path="m.gguf", start=lambda argv: dead)
    assert not ok and "ended at once" in lines[0]


def test_roles_ends_marks_the_gap():
    assert "characters left out" in roles.ends("a" * 5000, 10, 10)
    with pytest.raises(AssertionError):
        assert "left out" in roles.ends("short", 10, 10)


def test_task_truth_passes_since_to_the_reader(monkeypatch):                    # B020-13
    from fieldkit.lifecycle import cmd_task, jobtruth
    seen = []
    monkeypatch.setattr(jobtruth, "main", lambda argv=None: seen.append(argv) or 0)
    assert cmd_task(["truth", "--since", "2026-12-20", "--json"]) == 0
    assert seen == [["--json", "--since", "2026-12-20"]]


def test_the_two_red_notes_differ_only_in_their_ends():                         # B013-20
    from fieldkit.method import batchwatch
    a, b = batchwatch.red_note_auto(5, "abc" * 5, ["t1"]), batchwatch.red_note(5, "abc" * 5, ["t1"])
    assert "merges by itself when green" in a and "joins the next batch" in b
    assert a.split("Failing tests:")[1].split(";")[0] == b.split("Failing tests:")[1].split(";")[0]


def test_the_zero_seat_refusal_is_one_sentence_in_both_places():                # B022-26
    from fieldkit.lifecycle import nested
    line = nested.zero_seat_line("S1", "Zero")
    assert line == "ZERO: S1 holds the Zero seat now (Zero); Zero leaves only through fieldkit zero retire"
    import inspect
    assert inspect.getsource(nested).count("zero_seat_line(") == 3


def test_the_started_model_server_is_recorded_so_the_process_check_knows_whose_it_is(monkeypatch):
    # main red 2026-12-22: the start was added with no record, and the pull request did not run the test that asks
    from fieldkit.core import procs
    seen = []
    monkeypatch.setattr(tune.fkproc, "Popen", lambda argv, **kw: SimpleNamespace(pid=4321))
    monkeypatch.setattr(procs, "record", lambda pid, cls, why="", source="spawn": seen.append((pid, cls)) or True)
    assert tune._start_detached(["llama-server"]).pid == 4321
    assert seen == [(4321, "model-server")]
