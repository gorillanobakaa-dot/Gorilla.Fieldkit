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
    assert slotfill.taken_now(None, led, "G1.2") == slotfill.WAITS_RUNNING
    assert slotfill.taken_now(None, led, "G1.3") == ""


def test_status_marks_two_running_jobs_on_one_row():
    live = [{"id": "T-1", "status": "started", "plan": "G1.1", "rows": ["G1.1", "G1.2"]},
            {"id": "T-2", "status": "started", "plan": "G1.2"}]
    assert tasks.twin_row_lines(live) == ["TWO JOBS ON ROW G1.2: T-1, T-2; stop one with `fieldkit task stop JOB`"]
    assert tasks.twin_row_lines(live[:1]) == []
