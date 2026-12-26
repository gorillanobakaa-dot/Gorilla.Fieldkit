"""G19.161 (2026-12-25): two jobs built the same plan row because the brief named it and --plan did not."""
from fieldkit.lifecycle import slotfill, tasks


def _rows(tmp_path, **states):
    d = tmp_path / "docs" / "plan" / "rows"
    d.mkdir(parents=True)
    for r, s in states.items():
        (d / f"{r.replace('_', '.')}.md").write_text(f'---\nstate: "{s}"\n---\n', encoding="utf-8")


def test_a_row_in_the_text_and_not_after_plan_is_refused_with_the_whole_command(tmp_path):
    _rows(tmp_path, G1_1="OPEN: x", G1_2="OPEN: y", G1_3="DONE: z")
    text = "Do G1.1 and G1.2. G1.3 is finished. G9.9 has no file."
    assert tasks.rows_named(text, tmp_path) == ["G1.1", "G1.2"]
    said = tasks.unnamed_rows_refusal("b.md", text, ["G1.1"], tmp_path)
    assert "G1.2" in said and "fieldkit task start b.md --plan G1.1,G1.2" in said and "G1.3" not in said
    assert tasks.unnamed_rows_refusal("b.md", text, ["G1.1", "G1.2"], tmp_path) == ""


def test_slot_fill_leaves_a_row_out_when_a_running_job_names_it():
    led = {"T-1": {"id": "T-1", "status": "started", "brief": "b.md", "plan": "G1.1", "rows": ["G1.1", "G1.2"]}}
    assert [t["id"] for t in slotfill.jobs_of_row(led, "G1.2")] == ["T-1"]
    assert slotfill.taken_now(None, led, "G1.2") == f"{slotfill.WAITS_RUNNING}: T-1", "the reason names the job"
    assert slotfill.taken_now(None, led, "G1.3") == ""


def test_status_marks_two_running_jobs_on_one_row():
    live = [{"id": "T-1", "status": "started", "plan": "G1.1", "rows": ["G1.1", "G1.2"]},
            {"id": "T-2", "status": "started", "plan": "G1.2"}]
    assert tasks.twin_row_lines(live) == ["TWO JOBS ON ROW G1.2: T-1, T-2; stop one with `fieldkit task stop JOB`"]
    assert tasks.twin_row_lines(live[:1]) == []


def test_idle_line_counts_every_running_job_under_one_reason():
    st = {"slot_waits": {"G1.1": f"{slotfill.WAITS_RUNNING}: T-1", "G1.2": f"{slotfill.WAITS_RUNNING}: T-2"}}

    class P:
        def plan_rows(self):
            return [{"row": "G1.1", "state": "OPEN"}, {"row": "G1.2", "state": "OPEN"}]
    assert slotfill.idle_reasons(P(), st, {"led": {}, "now": 0}) == f"2 {slotfill.WAITS_RUNNING}"


class _GH:
    slug = "o/r"
    repo = "."


def _held_head(monkeypatch, road):
    """The verdict_head of the ledger line of a sent-back job, on the road `road` (close | refuse)."""
    from fieldkit.method import train
    lines = []
    monkeypatch.setattr(train, "ready", lambda *a, **k: {"ok": True, "head": "aaa111", "state": "", "next": ""})
    monkeypatch.setattr(tasks, "_gh_of", lambda slug: _GH())
    monkeypatch.setattr(tasks, "_append", lines.append)
    monkeypatch.setattr(tasks, "_room", lambda *a, **k: None)
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    pr = "https://github.com/o/r/pull/7"
    if road == "refuse":
        rec = {"id": "T-1", "status": "failed", "pr": pr, "verdict": "send_back", "verdict_why": "x", "reported": "now"}
        tasks.sent_back(rec, {"pr": pr})
    else:
        tasks._close({"id": "T-1", "accept": "x", "pr": pr}, "done", "n", pr, "local",
                     lambda *a: {"kind": "send_back", "why": "x"})
    return lines[-1].get("verdict_head")


def test_both_roads_record_the_commit_the_verdict_judged(monkeypatch):
    assert _held_head(monkeypatch, "close") == "aaa111"
    assert _held_head(monkeypatch, "refuse") == "aaa111"
