"""A job with many plan rows is not over while a row has no outcome (2026-12-22: 19 rows, 7 steps, none touched, "done")."""
from fieldkit.autopilot import job
from fieldkit.lifecycle import batchrows, slotfill

BRIEF = slotfill.BATCH_HEAD.format(rows="G1.1, P41, G1.3", first="G1.1", second="P41")
TASK = {"brief": "state/briefs/row-G1.1-P41-G1.3.md", "status": "started"}
LONG = "x" * 400                                     # the outcome line stands at the end of a long answer


def _run(tmp_path, answers, brief=BRIEF, reported=(), monkeypatch=None):
    prompts, status = [], {"T-1-2-abc": {"status": "started"}}
    monkeypatch.setattr("fieldkit.lifecycle.tasks.ledger", lambda *a, **k: status)

    def claude(prompt, **kw):
        prompts.append(prompt)
        n = len(prompts)
        assert n < 6, "the job never stops"
        if n in reported:
            status["T-1-2-abc"]["status"] = "done"
        return {"ok": True, "rc": 0, "seconds": 1,
                "result": {"subtype": "success", "result": answers[min(n, len(answers)) - 1], "num_turns": 7}}
    out = job._run_job(tmp_path / "job", brief, str(tmp_path), job_id="T-1-2-abc-work", claude=claude,
                       say=lambda m: None, stop_file=tmp_path / "none")
    return out, prompts


def test_the_rows_of_a_batch_brief_are_read_from_its_heading():
    assert batchrows.ids(BRIEF) == ["G1.1", "P41", "G1.3"]
    assert batchrows.ids("# Row G1.1 of the master plan\n") == ["G1.1"] and batchrows.ids("# Fix the icon") == []


def test_a_job_that_stops_early_goes_on_until_every_row_has_an_outcome(tmp_path, monkeypatch):
    out, prompts = _run(tmp_path, ["nothing yet", f"{LONG}\nROWS: G1.1=done P41=blocked:owner-test", "ROWS: G1.3=partly:2345."],
                        monkeypatch=monkeypatch)
    assert out["status"] == "done" and len(prompts) == 3
    assert "3 rows of this job have no outcome yet: G1.1 P41 G1.3" in prompts[1]
    assert "1 rows of this job have no outcome yet: G1.3" in prompts[2] and "report T-1-2-abc " in prompts[2]


def test_it_stops_when_a_round_moved_no_row(tmp_path, monkeypatch):
    out, prompts = _run(tmp_path, ["nothing", "still nothing"], monkeypatch=monkeypatch)
    assert out["status"] == "done" and len(prompts) == 2


def test_a_job_that_reported_or_has_no_batch_is_left_alone(tmp_path, monkeypatch):
    assert len(_run(tmp_path / "a", ["ok"], reported=(1,), monkeypatch=monkeypatch)[1]) == 1
    assert len(_run(tmp_path / "b", ["ok"], brief="# Fix the icon", monkeypatch=monkeypatch)[1]) == 1


def test_done_is_refused_while_a_row_has_no_outcome():
    why = batchrows.refusal(TASK, "ROWS: G1.1=done P41=open")
    assert "2 of 3 rows have no outcome: P41 G1.3" in why and "Work on P41 now" in why
    assert batchrows.refusal(TASK, "ROWS: G1.1=done P41=partly:2345 G1.3=blocked:owner-test") == ""
    assert batchrows.refusal({"brief": "row-G1.1.md"}, "") == "" and batchrows.refusal(None, "") == ""


def test_the_report_command_asks_the_rows(monkeypatch, capsys):
    from fieldkit import lifecycle
    from fieldkit.lifecycle import tasks
    monkeypatch.setattr(tasks, "ledger", lambda *a, **k: {"T-1-2-abc": TASK})
    monkeypatch.setattr(tasks, "report", lambda *a, **k: (_ for _ in ()).throw(AssertionError("reported")))
    monkeypatch.setattr("fieldkit.refusals.record", lambda *a, **k: None)
    assert lifecycle.cmd_task(["report", "T-1-2-abc", "--status", "done", "--note", "all good"]) == 3
    assert "3 of 3 rows have no outcome" in capsys.readouterr().out


def test_partly_without_a_new_request_and_blocked_without_a_reason_do_not_count():
    rows = ["G1.1", "P41", "G1.3"]
    assert batchrows.left(rows, "ROWS: G1.1=partly P41=blocked G1.3=partly:#2345") == ["G1.1", "P41"]
    assert batchrows.left(rows, "ROWS: G1.1=partly:2018 P41=done G1.3=done", "row text: PR 2018 merged") == ["G1.1"]


def test_a_row_that_is_only_compared_with_main_needs_no_request():
    from fieldkit.lifecycle import slotfill
    brief = "# Rows G1.1, P41 of the master plan" + slotfill.VERIFY_HITS_TEXT.format(rows="G1.1", hits="G1.1: abc")
    assert batchrows.check_only(brief) == {"G1.1"}
    assert batchrows.left(["G1.1", "P41"], "ROWS: G1.1=partly P41=partly", brief) == ["P41"]
    assert batchrows.left(["G1.1"], "ROWS: G1.1=open", brief) == ["G1.1"]


def test_the_report_reads_the_brief_on_disk(tmp_path):
    b = tmp_path / "row-G1.1-P41.md"
    b.write_text("# Rows G1.1, P41 of the master plan\nPR 2018 merged", encoding="utf-8")
    assert "P41" in batchrows.refusal({"brief": str(b)}, "ROWS: G1.1=done P41=partly:2018")


def test_a_hyphenated_single_row_brief_is_not_split_into_fake_rows(tmp_path):
    f = tmp_path / "row-G11.45-skill-trash-9a96cb.md"
    f.write_text("x", encoding="utf-8")
    assert batchrows.refusal({"brief": str(f)}, "done") == ""
