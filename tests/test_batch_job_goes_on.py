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


GAP = "G11.45-skill-trash-9a96cb"


def test_a_row_with_a_name_after_its_number_is_one_row_everywhere():
    """2026-12-22: read as the row G11.45, it was never found in the ledger and its finished work started again."""
    assert slotfill._row_ids_of_brief(f"x/row-G17.29-{GAP}-P41.md") == ["G17.29", GAP, "P41"]
    assert slotfill._row_ids_of_brief(f"x/row-{GAP}.md") == [GAP] and slotfill._row_ids_of_brief("x/other.md") == []
    assert batchrows.ids(slotfill.BATCH_HEAD.format(rows=f"G17.29, {GAP}", first="G17.29", second=GAP)) == ["G17.29", GAP]
    assert batchrows.outcomes(f"ROWS: {GAP}=done G17.29=blocked:owner-test") == {GAP: ("done", ""), "G17.29": ("blocked", "owner-test")}
    led = {"T-1": {"id": "T-1", "status": "done", "brief": f"row-G17.29-{GAP}.md", "at": "2026-12-22 12:52:30",
                   "note": f"ROWS: {GAP}=done G17.29=blocked:owner-test"}}
    assert slotfill.ledger_says(led, GAP) == (False, 1, True) and slotfill.ledger_says(led, "G11.45")[1] == 0
    led["T-1"]["note"] = ""                                 # G19.494: a job of two rows that named neither answered none
    assert slotfill.ledger_says(led, GAP) == (False, 1, False)


def test_a_job_that_found_nothing_to_build_can_say_so(monkeypatch, capsys):
    """2026-12-22: `--branch none` was refused as an unknown branch and `--branch main` as one with no pull request."""
    from fieldkit import lifecycle
    from fieldkit.lifecycle import donegate, tasks
    job, sent = {"brief": f"row-G17.29-{GAP}.md", "status": "started"}, []
    plan = {GAP: "---\nstate: DONE: abc1234\n---\nx\n", "G17.29": "---\nstate: OPEN\n---\nx\n"}
    monkeypatch.setattr(tasks, "ledger", lambda *a, **k: {"T-1-2-abc": job})
    monkeypatch.setattr(tasks, "report", lambda *a, **k: sent.append(a) or {"id": a[0], "status": a[1]})
    monkeypatch.setattr(tasks, "board", lambda *a, **k: None)
    monkeypatch.setattr("fieldkit.refusals.record", lambda *a, **k: None)
    monkeypatch.setattr(slotfill, "git_main_text", lambda repo, path: plan[path.stem])
    monkeypatch.setattr(donegate, "old_rows_lines", lambda *a, **k: [])
    say = lambda note: lifecycle.cmd_task(["report", "T-1-2-abc", "--status", "done", "--branch", "none", "--note", note])  # noqa: E731
    say(f"ROWS: {GAP}=done G17.29=blocked:more-rounds")
    assert len(sent) == 1 and not sent[0][2]
    assert say(f"ROWS: {GAP}=done G17.29=done") == 3 and len(sent) == 1        # the plan still calls that one open
    assert "G17.29" in capsys.readouterr().out
    assert "without --branch" in donegate.refusal("zzz", run=lambda argv, cwd=None: (1, "", ""))
