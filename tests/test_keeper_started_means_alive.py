"""Row G19.236 (2026-12-27). Two faults of the keeper. A row whose `state:` value stands between quotation marks was
read as a row with no state, so no job ever got it (row G19.132). A job whose process had ended stayed `started` in the
ledger file for ever (`keeper status`: 37 older jobs). Made-up ledger and made-up process answers: no test here reads,
starts or stops a real program."""
from fieldkit.lifecycle import keeper, slotfill, tasks

# the first lines of docs/plan/rows/G19.132.md as main had them, the long value cut short
ROW = ('---\n'
       'state: "OPEN: built and tested: time zone (tests/test_proc_gh_zone.py), git worktree list once"\n'
       'plan: one keeper round reads GitHub once, not once per part\n'
       '---\n'
       'Found on 2026-12-25, as soon as the loop cost counted the programs a loop starts.\n')
BORN = 1000.0


def test_a_state_between_quotation_marks_is_read_and_the_row_can_start(tmp_path):
    (tmp_path / "G19.132.md").write_text(ROW, encoding="utf-8")
    rows = slotfill.file_rows(tmp_path)
    assert rows[0]["state"] == "OPEN"
    assert slotfill.startable(rows) == rows
    assert slotfill.row_of_text("G1.1", ROW.replace('"', "'").replace("\n", "\r\n"))["state"] == "OPEN"


def test_a_row_with_no_readable_state_is_named():
    rows = [{"row": "G1.1", "state": "OPEN"}, {"row": "G1.2", "state": ""}]
    said = keeper.unread_rows_line(rows)
    assert "1 plan row(s)" in said and "G1.2" in said and "G1.1" not in said
    assert "NEXT: fieldkit plan row G1.2" in said
    assert keeper.unread_rows_line(rows[:1]) == ""


class Port:
    """Made-up process answers: pid 1 is gone, pid 2 is the job's own, pid 3 now belongs to another program."""

    def job_records(self):
        return tasks.ledger()

    def job_alive(self, pid):
        return pid != 1

    def job_born(self, pid, how):
        return BORN + 500 if pid == 3 else BORN


def _job(i, **kw):
    tasks._append({"id": i, "status": "started", "on": "here", "born": {"create_time": BORN, "how": "made-up"}, **kw})


def test_only_a_job_with_proof_that_its_process_is_gone_is_marked_died(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path))
    _job("T-gone", pid=1)
    _job("T-alive", pid=2)
    _job("T-reused", pid=3)
    _job("T-nopid")
    _job("T-peer", pid=1, on="vaio")
    _job("T-checked", pid=1, checking=True)
    _job("T-pr", pid=1, pr="https://github.com/o/r/pull/7")      # gone, but its pull request may still merge
    acts = keeper.rule_dead_jobs(Port(), {}, {}, {})
    led = tasks.ledger()
    assert {i for i, t in led.items() if t["status"] == "died"} == {"T-gone", "T-reused"}
    assert {i for i, t in led.items() if t["status"] == "started"} == {"T-alive", "T-nopid", "T-peer", "T-checked", "T-pr"}
    assert len(acts) == 1 and "2 job(s) marked died" in acts[0]["what"]
    assert keeper.rule_dead_jobs(Port(), {}, {}, {}) == []          # said and written once
    said = keeper.left_marked_line(led, {"T-alive", "T-checked"})
    assert "T-nopid" in said and "no process id" in said
    assert "T-peer" in said and "vaio" in said
    assert "T-pr" in said and "pull request that is not merged yet" in said
    assert "T-alive" not in said and "T-gone" not in said


def test_no_older_job_is_counted_after_the_mark(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path))
    for n in range(12):
        _job(f"T-{n}", pid=1)
    assert "12 older job(s)" in keeper.places_line(tasks.ledger(), cap=4, live=0)
    said = keeper.rule_dead_jobs(Port(), {}, {}, {})[0]["what"]
    assert "and 4 more" in said
    assert keeper.places_line(tasks.ledger(), cap=4, live=0) == "0 of 4 job place(s) busy"


def test_a_port_that_reads_no_ledger_marks_nothing():
    assert keeper.rule_dead_jobs(object(), {}, {}, {}) == []


def test_the_rule_is_in_the_table_and_switched_on():
    assert keeper.RULES["dead_jobs"] is keeper.rule_dead_jobs
    assert keeper.load()["rules"]["dead_jobs"]["enabled"]
