"""W3: a free job slot with open plan rows is filled by the keeper with no model; the plan flips by itself on merge."""
from pathlib import Path

import pytest
from test_lifecycle_keeper import NOW, Fake, ledger_row

from fieldkit.lifecycle import keeper, slotfill

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")

CFG = {"every_min": 5, "hours": 24, "rules": {
    "queue_start": {"enabled": True, "file": "q"}, "slot_fill": {"enabled": True, "rows_per_job": 1}, "plan_flip": {"enabled": True}}}

STATUS = """# State of the job

- original plan (stages A-F): 3 left
- added (stage G): 1 left

## Open rows (x)

| Row | Repository | State | Line | What |
|---|---|---|---|---|
| E10 | Fieldkit | OWNER | 3 | Trials by people |
| F4 | Fieldkit | TODO | 4 | One home for each project |
| F5 | Fieldkit | STARTED | 5 | Run each harness |
| G11.9 | Fieldkit | NOTED | 6 | Fan-out note |
"""
PLAN = """# plan
| Step | What | State |
|---|---|---|
| E10 | Trials | OWNER |
| F4 | One home | TODO |
| F5 | Run each | STARTED |
"""


class SlotFake(Fake):
    def __init__(self, tmp):
        super().__init__(tmp)
        self.master, self.status = tmp / "plan.md", tmp / "status.md"
        self.master.write_text(PLAN, encoding="utf-8")
        self.status.write_text(STATUS, encoding="utf-8")
        self.merged, self.woken = {}, []
        self.free = 1                                # free slots at the start of the pass; each start takes one

    def admit(self, led, on=None): return (self.slot and len(self.started) < self.free, "")
    def opus_allowed(self): return getattr(self, "opus", False)

    def plan_files(self): return str(self.master), str(self.status)
    def plan_rows(self): return slotfill.open_rows(self.status.read_text(encoding="utf-8"))
    def plan_row_text(self, row): return "| F4 | One home | TODO |"

    def write_brief(self, name, text):
        p = self.master.parent / name
        p.write_text(text, encoding="utf-8")
        return p

    def pr_merged(self, n): return self.merged.get(n, {"merged": False, "sha": ""})
    def on_main(self, commit="", paths=()): return getattr(self, "main_says", "yes")     # G17.78: the proof is asked of main
    def wake_zero(self, text): self.woken.append(text)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "k"))
    monkeypatch.setenv("FIELDKIT_KEEPER_NO_SCHEDULE", "1")
    monkeypatch.setattr(keeper, "_pause", lambda: None)
    return SlotFake(tmp_path)


def test_free_slot_and_queued_brief_starts_the_queue_first(env):
    env.queue_items = ["state/briefs/a.md"]
    keeper.tick(env, CFG, NOW)
    assert [b.name for b, _ in env.started] == ["a.md"], "a plain path line in the queue file is a brief"


def test_free_slot_and_empty_queue_starts_the_oldest_open_row_from_a_brief(env):
    keeper.tick(env, CFG, NOW)
    assert [b.name for b, _ in env.started] == ["row-F4.md"], "E10 is OWNER and skipped; F4 is the first startable"
    text = (env.master.parent / "row-F4.md").read_text(encoding="utf-8")
    assert "PLAN ITEM: F4" in text and "Fieldkit" in text and "five tests" in text and "ship push --auto" in text
    env.led = {"T-new1": ledger_row("T-new1", "started", env.master, env.master.parent, title="F4 One home")}
    env.free = 2                                     # the first job still runs; one more slot is free
    keeper.tick(env, CFG, NOW + 300)
    assert [b.name for b, _ in env.started] == ["row-F4.md", "row-F5.md"], "F4 is not started twice"


def test_an_owner_row_is_never_started(env):
    env.status.write_text(STATUS.replace("| F4 | Fieldkit | TODO |", "| F4 | Fieldkit | OWNER |")
                          .replace("| F5 | Fieldkit | STARTED |", "| F5 | Fieldkit | HELD |"), encoding="utf-8")
    keeper.tick(env, CFG, NOW)
    assert env.started == []


def test_parked_noted_owner_rows_are_skipped_and_one_row_starts_per_tick(env):
    env.status.write_text(STATUS.replace("| F4 | Fieldkit | TODO |", "| F4 | Fieldkit | PARKED |")
                          .replace("| F5 | Fieldkit | STARTED |", "| F5 | Fieldkit | TODO |"), encoding="utf-8")
    keeper.tick(env, CFG, NOW)
    assert [b.name for b, _ in env.started] == ["row-F5.md"], "PARKED, OWNER and NOTED are skipped; one free slot, one start"


def test_three_free_slots_and_five_rows_start_three_jobs_in_one_pass(env):
    rows = "".join(f"| R{i} | Fieldkit | TODO | {i} | Row {i} |\n" for i in range(1, 6))
    env.status.write_text(STATUS.split("| E10")[0] + rows, encoding="utf-8")
    env.free = 3
    r = keeper.tick(env, CFG, NOW)
    assert [b.name for b, _ in env.started] == ["row-R1.md", "row-R2.md", "row-R3.md"], "oldest first, one per free slot"
    assert sum(a["rule"] == "slot_fill" and a["ok"] for a in r["actions"]) == 3
    keeper.tick(env, CFG, NOW + 300)
    assert len(env.started) == 3, "the room is full: the next pass starts none"


def test_a_full_room_starts_none_even_with_many_rows(env):
    env.free = 0
    keeper.tick(env, CFG, NOW)
    assert env.started == []


def test_a_full_pool_starts_nothing_and_does_not_wake_zero(env):
    env.slot = False
    keeper.tick(env, CFG, NOW)
    assert env.started == [] and env.woken == []


def test_nothing_startable_wakes_zero_once_per_empty_period(env):
    env.status.write_text("## Open rows\n\n| Row | Repository | State | Line | What |\n|---|---|---|---|---|\n"
                          "| E10 | Fieldkit | OWNER | 3 | x |\n", encoding="utf-8")
    keeper.tick(env, CFG, NOW)
    keeper.tick(env, CFG, NOW + 300)
    assert len(env.woken) == 1, "once per empty period"
    env.slot = False
    keeper.tick(env, CFG, NOW + 600)
    env.slot = True
    keeper.tick(env, CFG, NOW + 900)
    assert len(env.woken) == 2, "a full pool ends the period; the next empty one is said again"


def test_a_row_with_a_live_job_naming_it_is_not_started_again(env, tmp_path):
    env.led = {"T-x": ledger_row("T-x", "started", tmp_path / "b.md", tmp_path, title="F4 One home")}
    keeper.tick(env, CFG, NOW)
    assert [b.name for b, _ in env.started] == ["row-F5.md"]


def test_a_merged_job_flips_its_row_and_the_counts(env, tmp_path):
    keeper.tick(env, CFG, NOW)
    env.led = {"T-new1": ledger_row("T-new1", "done", tmp_path / "b.md", tmp_path, pr="https://github.com/o/r/pull/77")}
    env.merged = {77: {"merged": True, "sha": "abcdef1234567", "text": "F4: one home\nbranch fix/f4"}}
    keeper.tick(env, CFG, NOW + 300)
    plan = env.master.read_text(encoding="utf-8")
    assert "| F4 | One home | DONE: PR 77 (merge abcdef12), NOT verified until released |" in plan
    assert "| F5 | Run each | STARTED |" in plan, "other rows are untouched"
    st = env.status.read_text(encoding="utf-8")
    assert "| F4 |" not in st
    assert "original plan (stages A-F): 2 left" in st and "added (stage G): 1 left" in st


def _ship_env(env, tmp_path, ship):
    """G15.19: plan files live in the tracked docs/ of the checkout; the fake ships flips instead of writing them."""
    docs = tmp_path / "docs" / "plan"
    docs.mkdir(parents=True)
    env.repo = str(tmp_path)
    env.master, env.status = docs / "plan.md", docs / "status.md"
    env.master.write_text(PLAN, encoding="utf-8")
    env.status.write_text(STATUS, encoding="utf-8")
    env.ship_flips = ship
    return env


def test_g15_19_a_merged_job_flips_the_row_through_the_ship_path_not_the_checkout(env, tmp_path):
    shipped = []
    _ship_env(env, tmp_path, lambda files, rows: (shipped.append((files, rows)) or (True, "PR opened")))
    keeper.tick(env, CFG, NOW)
    env.led = {"T-new1": ledger_row("T-new1", "done", tmp_path / "b.md", tmp_path, pr="https://github.com/o/r/pull/77")}
    env.merged = {77: {"merged": True, "sha": "abcdef1234567", "text": "F4: one home"}}
    keeper.tick(env, CFG, NOW + 300)
    assert env.master.read_text(encoding="utf-8") == PLAN, "the main checkout is never written"
    assert env.status.read_text(encoding="utf-8") == STATUS
    (files, rows), = shipped
    assert rows == ["F4"] and "DONE: PR 77" in files["docs/plan/plan.md"]


def test_g15_19_the_write_to_the_checkout_would_fail_the_test(env, tmp_path):
    """Mutation check: without ship_flips (the old direct write) the checkout is changed, so the test above can fail."""
    _ship_env(env, tmp_path, None)
    del env.ship_flips
    keeper.tick(env, CFG, NOW)
    env.led = {"T-new1": ledger_row("T-new1", "done", tmp_path / "b.md", tmp_path, pr="https://github.com/o/r/pull/77")}
    env.merged = {77: {"merged": True, "sha": "abcdef1234567", "text": "F4: one home"}}
    keeper.tick(env, CFG, NOW + 300)
    assert env.master.read_text(encoding="utf-8") != PLAN


def test_a_merged_pr_that_names_another_row_does_not_close_this_one(env, tmp_path):
    """G15.19: PR for F5 must not close F4."""
    keeper.tick(env, CFG, NOW)
    env.led = {"T-new1": ledger_row("T-new1", "done", tmp_path / "b.md", tmp_path, pr="https://github.com/o/r/pull/77")}
    env.merged = {77: {"merged": True, "sha": "abcdef1234567", "text": "F5: run each\nfix/f5-run F45 F4.1"}}
    keeper.tick(env, CFG, NOW + 300)
    assert env.master.read_text(encoding="utf-8") == PLAN
    assert env.master.read_text(encoding="utf-8").count("DONE") == 0


def test_names_row_is_a_whole_word_match():
    assert slotfill.names_row("fix G14.62 now", "G14.62")
    assert not slotfill.names_row("G14.621 done", "G14.62")
    assert not slotfill.names_row("G14.62.1 done", "G14.62")
    assert not slotfill.names_row("XG14.62", "G14.62")
    assert slotfill.names_row("(G14.62).", "G14.62")


def test_an_unmerged_job_does_not_flip_its_row(env, tmp_path):
    keeper.tick(env, CFG, NOW)
    env.led = {"T-new1": ledger_row("T-new1", "done", tmp_path / "b.md", tmp_path, pr="https://github.com/o/r/pull/77")}
    keeper.tick(env, CFG, NOW + 300)
    assert env.master.read_text(encoding="utf-8") == PLAN


def test_doctor_row_when_the_step_is_off_and_a_slot_is_free(env):
    off = {"rules": {"slot_fill": {"enabled": False}}}
    row = slotfill.idle_row(cfg=off, ports=env, led={})
    assert row and not row["ok"] and "slot_fill" in row["detail"]
    assert slotfill.idle_row(cfg=CFG, ports=env, led={}) is None
    env.slot = False
    assert slotfill.idle_row(cfg=off, ports=env, led={}) is None


def test_fk_queue_adds_lists_and_removes(tmp_path, capsys):
    assert slotfill.main(["add", "a.md"], repo=tmp_path) == 0
    slotfill.main(["add", "b.md"], repo=tmp_path)
    slotfill.main(["remove", "a.md"], repo=tmp_path)
    capsys.readouterr()
    slotfill.main(["list"], repo=tmp_path)
    out = capsys.readouterr().out
    assert "1. [waits] b.md" in out and "a.md" not in out      # G17.95: every brief says its state
    assert "1 brief(s) wait, 0 already started or refused" in out
    slotfill.main(["remove", "b.md"], repo=tmp_path)
    capsys.readouterr()
    slotfill.main(["list"], repo=tmp_path)
    out = capsys.readouterr().out
    assert "queue is empty" in out and "brief(s) wait" not in out


def test_fk_queue_takes_every_brief_it_is_given(tmp_path, capsys):
    """2026-12-23: four briefs were given in one command; the queue kept the first and said "queue: 1 brief(s)"."""
    assert slotfill.main(["add", "a.md", "b.md", "c.md"], repo=tmp_path) == 0
    assert "queue: 3 brief(s)" in capsys.readouterr().out
    assert slotfill.read_lines(slotfill._file(tmp_path)) == ["a.md", "b.md", "c.md"]
    slotfill.main(["add", "--first", "x.md", "y.md"], repo=tmp_path)
    assert slotfill.read_lines(slotfill._file(tmp_path)) == ["x.md", "y.md", "a.md", "b.md", "c.md"], "in the order given"
    slotfill.main(["remove", "a.md", "y.md"], repo=tmp_path)
    assert slotfill.read_lines(slotfill._file(tmp_path)) == ["x.md", "b.md", "c.md"]


def test_a_refused_row_waits_a_day_and_is_tried_again_never_dropped(env):
    start, refuse = env.start, [True]

    def maybe(brief, **kw):
        if refuse[0]:
            raise ValueError("refused")
        return start(brief, **kw)

    env.start = maybe
    keeper.tick(env, CFG, NOW)                      # F4 refused
    refuse[0] = False
    keeper.tick(env, CFG, NOW + 300)                # the slot goes to the next row meanwhile
    env.free = 3
    keeper.tick(env, CFG, NOW + slotfill.REFUSED_AGAIN_S + 600)
    names = [b.name for b, _ in env.started]
    # every free slot is filled in one tick now (roadblock 11): the rows refused together are tried again together,
    # after the wait; neither is dropped
    assert "row-F4.md" in names and "row-F5.md" in names


def test_an_empty_pool_with_open_rows_wakes_zero_again_every_hour_and_retries_a_failed_note(env, monkeypatch):
    """P112: one missed note must not leave the pool empty for hours. (The refused rows are held for the whole test,
    so only the wake cadence is measured; a refused row itself is tried again after REFUSED_AGAIN_S.)"""
    monkeypatch.setattr(slotfill, "REFUSED_AGAIN_S", 86400)
    env.start = lambda brief, **kw: (_ for _ in ()).throw(ValueError("refused"))
    keeper.tick(env, CFG, NOW)                       # rows refused; Zero is told at once or on the next tick
    keeper.tick(env, CFG, NOW + 300)                 # one refused row per tick; the third finds nothing startable
    keeper.tick(env, CFG, NOW + 600)
    first = len(env.woken)
    assert first == 1
    keeper.tick(env, CFG, NOW + 1800)
    assert len(env.woken) == first, "not again inside the hour"
    keeper.tick(env, CFG, NOW + 4300)
    assert len(env.woken) == first + 1, "the pool stayed empty: Zero hears it again"
    assert "plan row(s) are open" in env.woken[-1]
    env.woken.clear()
    ok = env.wake_zero
    def boom(text): raise OSError("down")
    env.wake_zero = boom
    keeper.tick(env, CFG, NOW + 8000)
    env.wake_zero = ok
    keeper.tick(env, CFG, NOW + 8300)
    assert len(env.woken) == 1, "a note that failed is retried on the next tick"


# --- P59: the rows come from the one master plan and docs/plan/rows, not from a status file ----------------------

MASTER = """# plan
| Stage | Row | What |
|---|---|---|
| A | P53 | order table, not a row |

| Step | What | Roadmap | Repo | State |
|---|---|---|---|---|
| G1.1 | Timeout | 1.1 | G | DONE: PR 210 |
| G1.2 | Stall timer | 1.2 | G | TODO |
| **G1.3** | Keep answer | 1.3 | F | PARTLY (PR 5) |
| G1.4 | Owner thing | 1.4 | F | OWNER |
| G1.2 | duplicate id | x | F | DONE |
"""


def _ports(tmp_path, monkeypatch, master):
    monkeypatch.setattr(keeper.Ports, "plan_files", lambda self: (str(master), ""))
    # the gap rows of the computer the test runs on are not this test's rows (2026-12-23: two tests here failed in a
    # work folder of a computer whose daily look had found gaps; green in CI, where there are none)
    monkeypatch.setattr("fieldkit.core.settings.state_root", lambda root=None: tmp_path)
    return keeper.Ports(tmp_path)


def test_master_rows_read_the_plan_table_itself():
    rows = {r["row"]: r for r in slotfill.master_rows(MASTER)}
    assert set(rows) == {"G1.1", "G1.2", "G1.3", "G1.4"}, "order-table lines and duplicate ids are not rows"
    assert rows["G1.3"]["state"] == "PARTLY" and rows["G1.3"]["repo"] == "F"
    assert [r["row"] for r in slotfill.startable(slotfill.master_rows(MASTER))] == ["G1.2", "G1.3"]


def test_every_open_state_word_is_startable_and_only_parking_words_are_not():
    """Zero 2026-12-16: 20 of the oldest rows said PLANNED, PARTIAL, IN PROGRESS, BUILT or TEST; a list of startable
    words skipped them for a week. Only a parking word keeps a row from a job."""
    table = "| Step | What | Roadmap | Repo | State |\n|---|---|---|---|---|\n" + "".join(
        f"| P{i} | row {i} | {i} | F | {st} |\n" for i, st in enumerate(
            ["PLANNED", "PARTIAL: PR 3", "IN PROGRESS", "BUILT, CI not verified", "TEST 2", "TODO",
             "OWNER", "HELD: x", "WAITING: x", "NOTED", "PARKED", "BLOCKED", "DONE", "DROPPED"], start=300))
    assert [r["row"] for r in slotfill.startable(slotfill.master_rows(table))] == [
        "P300", "P301", "P302", "P303", "P304", "P305"]


def test_a_row_file_wins_over_the_table_row(tmp_path):
    d = tmp_path / "rows"
    d.mkdir()
    (d / "G1.2.md").write_text("---\nstate: DONE (PR 9)\n---\nStall timer\n", encoding="utf-8")
    (d / "P200.md").write_text("---\nstate: OPEN\n---\nNew row\n", encoding="utf-8")
    (d / "README.md").write_text("not a row", encoding="utf-8")
    rows = slotfill.merge_rows(slotfill.master_rows(MASTER), slotfill.file_rows(d))
    assert [r["row"] for r in slotfill.startable(rows)] == ["G1.3", "P200"]


def test_ports_plan_rows_need_no_status_file(tmp_path, monkeypatch):
    master = tmp_path / "plan.md"
    master.write_text(MASTER, encoding="utf-8")
    (tmp_path / "docs" / "plan" / "rows").mkdir(parents=True)
    (tmp_path / "docs" / "plan" / "rows" / "P200.md").write_text("---\nstate: TODO\n---\nNew\n", encoding="utf-8")
    p = _ports(tmp_path, monkeypatch, master)
    assert [r["row"] for r in slotfill.startable(p.plan_rows())] == ["G1.2", "G1.3", "P200"]
    assert p.plan_problem() == ""


def test_a_moved_plan_file_is_a_named_problem(tmp_path, monkeypatch):
    gone = tmp_path / "moved.md"
    p = _ports(tmp_path, monkeypatch, gone)
    assert p.plan_rows() == [] and str(gone) in p.plan_problem()
    empty = tmp_path / "empty.md"
    empty.write_text("# nothing here\n", encoding="utf-8")
    assert "no plan row" in _ports(tmp_path, monkeypatch, empty).plan_problem()


def test_a_moved_plan_wakes_zero_once_with_the_path_and_again_after_a_fix(env):
    env.plan_problem = lambda: "the master plan file is missing or moved: C:/x/plan.md"
    keeper.tick(env, CFG, NOW)
    keeper.tick(env, CFG, NOW + 300)
    alarms = [w for w in env.woken if "PLAN NOT READABLE" in w]
    assert len(alarms) == 1 and "C:/x/plan.md" in alarms[0], "once, with the path"
    env.plan_problem = lambda: ""
    keeper.tick(env, CFG, NOW + 600)
    env.plan_problem = lambda: "the master plan file is missing or moved: C:/x/plan.md"
    keeper.tick(env, CFG, NOW + 900)
    assert len([w for w in env.woken if "PLAN NOT READABLE" in w]) == 2, "a fixed plan that breaks again is said again"


def test_a_row_file_with_no_text_keeps_the_master_plan_text():
    master = [{"row": "G9.2", "repo": "Fieldkit", "state": "STARTED", "line": "1", "what": "Every card names its harness"}]
    files = [{"row": "G9.2", "repo": "Fieldkit", "state": "STARTED", "line": "", "what": ""}]
    assert slotfill.merge_rows(master, files)[0]["what"] == "Every card names its harness"


def test_a_row_title_is_never_the_bare_id():
    assert slotfill.row_title({"row": "G9.2", "what": ""}) == "G9.2: work on this row of the master plan"
    assert slotfill.row_title({"row": "G9.2", "what": "Every card names its harness"}).startswith("G9.2 Every card")


def test_rows_per_job_puts_three_rows_of_one_repo_in_one_job(env):
    rows = "".join(f"| R{i} | Fieldkit | TODO | {i} | Row number {i} of the plan |\n" for i in range(1, 6))
    env.status.write_text(STATUS.split("| E10")[0] + rows, encoding="utf-8")
    env.free = 2
    cfg = {**CFG, "rules": {**CFG["rules"], "slot_fill": {"enabled": True, "rows_per_job": 3}}}
    keeper.tick(env, cfg, NOW)
    assert [b.name for b, _ in env.started] == ["row-R1-R2-R3.md", "row-R4-R5.md"], "3 rows per job, oldest first"
    text = env.started[0][0].read_text(encoding="utf-8")
    assert "one PR per row" in text and "R1" in text and "R3" in text


def test_group_rows_never_mixes_repositories():
    rs = [{"row": "A", "repo": "x"}, {"row": "B", "repo": "y"}, {"row": "C", "repo": "y"}]
    assert [[r["row"] for r in g] for g in slotfill.group_rows(rs, 3)] == [["A"], ["B", "C"]]


def test_an_already_done_row_is_closed_and_the_slot_goes_to_the_next_row(env):
    start = env.start

    def maybe(brief, **kw):
        if str(brief).replace("\\", "/").endswith("/row-F4.md"):
            raise ValueError("AlreadyDone: already done: T-old")
        return start(brief, **kw)

    env.start = maybe
    env.free = 1
    keeper.tick(env, CFG, NOW)
    assert [b.name for b, _ in env.started] == ["row-F5.md"], "a done row never holds the free slot"
    env.free = 2
    keeper.tick(env, CFG, NOW + 600)
    assert "row-F4.md" not in [b.name for b, _ in env.started], "a closed row is never started again"


def test_a_batch_note_flips_only_the_rows_it_says_are_done():
    mates = ["G13.3", "G13.7", "G13.8"]
    note = "G13.3 slice F3.4 in; F2.11 open. G13.8 already on main (cd6cf8d9). G13.7 not done (no bounded slice)."
    assert [slotfill.row_done_in_note(note, r, mates) for r in mates] == [False, False, True]
    said = note + " ROWS: G13.3=partly G13.7=open G13.8=done"
    assert [slotfill.row_done_in_note(said, r, mates) for r in mates] == [False, False, True]


def test_the_batch_brief_asks_for_the_rows_line(env):
    rows = "".join(f"| R{i} | Fieldkit | TODO | {i} | Row number {i} of the plan |\n" for i in range(1, 3))
    env.status.write_text(STATUS.split("| E10")[0] + rows, encoding="utf-8")
    cfg = {**CFG, "rules": {**CFG["rules"], "slot_fill": {"enabled": True, "rows_per_job": 3}}}
    keeper.tick(env, cfg, NOW)
    assert "ROWS: R1=done:PR_NUMBER R2=partly:PR_NUMBER" in env.started[0][0].read_text(encoding="utf-8")


def test_the_brief_sends_github_reads_to_the_keeper_not_zero_or_the_owner_inbox():
    """G17.80 (3): inbox 649 asked the owner for a GitHub download Zero's session could make."""
    text = slotfill.brief_text({"row": "R1", "repo": "Fieldkit", "what": "a row", "state": "TODO"})
    assert "need: run N" in text and "needs-answers.txt" in text and "ask Zero" not in text
    assert "the keeper reads GitHub with its own sign-in" in text, "the job is told who reads it: the keeper, not Zero"


def test_a_retry_brief_differs_from_the_first_so_it_is_not_refused_as_already_done(env):
    keeper.tick(env, CFG, NOW)
    first = env.started[0][0]
    assert first.name == "row-F4.md" and "## Try" not in first.read_text(encoding="utf-8")
    for t in env.led.values():
        t["status"] = "failed"                       # the first job ended without a PR
    env.free = 2
    keeper.tick(env, CFG, NOW + 300)
    again = [b for b, _ in env.started[1:] if b.name == "row-F4.md"]
    assert again and "## Try 2" in again[0].read_text(encoding="utf-8")
    kw = [k for b, k in env.started[1:] if b.name == "row-F4.md"][0]
    assert "try 2" in kw.get("again", ""), "a retry passes --again WHY, so the first finished job does not refuse it"


def test_default_rows_per_job_is_fifty():
    from fieldkit.lifecycle import slotfill
    assert slotfill.ROWS_PER_JOB == 50, "owner 2026-12-14: up to 50 rows per job; big means over 100"


def test_few_rows_are_split_over_every_free_slot(env):
    """Owner 2026-12-14: 20 rows per job, but 6 open rows and 3 free slots give 3 jobs of 2, not 1 job of 6."""
    rows = "".join(f"| R{i} | Fieldkit | TODO | {i} | Row number {i} of the plan |\n" for i in range(1, 7))
    env.status.write_text(STATUS.split("| E10")[0] + rows, encoding="utf-8")
    env.free = 3
    env.free_slots = lambda led: 3
    cfg = {**CFG, "rules": {**CFG["rules"], "slot_fill": {"enabled": True, "rows_per_job": 20}}}
    keeper.tick(env, cfg, NOW)
    assert [b.name for b, _ in env.started] == ["row-R1-R2.md", "row-R3-R4.md", "row-R5-R6.md"]


def test_free_slots_reads_cap_minus_running(monkeypatch):
    from fieldkit.lifecycle import routing
    monkeypatch.setattr(routing, "admit", lambda led, on=None: (True, "multi mode, 2 of 6 running"))
    assert keeper.Ports.free_slots(keeper.Ports.__new__(keeper.Ports), {}) == 4


def test_a_row_of_another_repository_starts_in_that_checkout(tmp_path):
    src = tmp_path / "Gorilla.Opencode"
    src.mkdir()
    projects = [{"id": "gorilla-opencode", "name": "Gorilla OpenCode",
                 "repos": [{"name": "source", "github": "o/Gorilla.Opencode", "local": str(src)}]}]
    assert slotfill.repo_cwd("Gorilla.Opencode", projects) == str(src)
    assert slotfill.repo_cwd("G", projects) == str(src), "the master plan's short code G is Gorilla.Opencode"
    assert slotfill.repo_cwd("Fieldkit", projects) == "" and slotfill.repo_cwd("F", projects) == ""
    assert slotfill.repo_cwd("Unknown.Repo", projects) == ""


def test_a_row_naming_a_plan_id_is_owned_by_that_ids_live_job(env, tmp_path):
    """P77: row G15.8 said "(plan row P77)" while a job already owned P77; the slot filler started a second job."""
    env.status.write_text(STATUS.replace("One home for each project", "One home (plan row P77)"), encoding="utf-8")
    env.led = {"T-x": ledger_row("T-x", "started", tmp_path / "b.md", tmp_path, title="[L15-WIN] master adopt", plan="P77")}
    keeper.tick(env, CFG, NOW)
    assert [b.name for b, _ in env.started] == ["row-F5.md"], "F4 names P77, which a live job owns: the next row starts"


def test_a_named_plan_with_no_live_job_does_not_hold_the_row(env, tmp_path):
    env.status.write_text(STATUS.replace("One home for each project", "One home (plan row P77)"), encoding="utf-8")
    env.led = {"T-x": ledger_row("T-x", "done", tmp_path / "b.md", tmp_path, plan="P77")}
    keeper.tick(env, CFG, NOW)
    assert [b.name for b, _ in env.started] == ["row-F4.md"]


# 2026-12-14: Windows stopped the keeper pass at 5 minutes while it was starting jobs, before it saved its state; the
# next pass started the same rows again (P49 three times, P39 twice). The ledger, the start-ahead record and an atomic
# state file each stop it on their own.

def test_a_row_whose_row_brief_job_is_done_without_a_pr_is_not_started_again_when_keeper_state_was_lost(env, tmp_path):
    env.led = {"T-a": ledger_row("T-a", "done", tmp_path / "row-F4.md", tmp_path, plan="")}
    keeper.tick(env, CFG, NOW)                       # keeper.json is empty: only the ledger remembers F4
    assert [b.name for b, _ in env.started] == ["row-F5.md"]


def test_a_row_whose_row_brief_job_still_runs_is_not_started_again(env, tmp_path):
    env.led = {"T-a": ledger_row("T-a", "started", tmp_path / "row-F4-E10.md", tmp_path, title="x", plan="")}
    keeper.tick(env, CFG, NOW)
    assert [b.name for b, _ in env.started] == ["row-F5.md"]


def test_ledger_tries_count_when_keeper_state_was_lost(env, tmp_path):
    env.led = {f"T-{n}": ledger_row(f"T-{n}", "done", tmp_path / "row-F4.md", tmp_path, plan="",
                                    pr=f"https://github.com/o/r/pull/{n}", at=f"2026-12-14 1{n}:00:00") for n in (1, 2, 3, 4)}
    keeper.tick(env, CFG, NOW)
    assert [b.name for b, _ in env.started] == ["row-F5.md"], "four tries are used: F4 waits a day"


def test_a_job_zero_started_by_hand_for_the_row_is_not_a_used_try(env, tmp_path):
    env.led = {f"T-z{n}": ledger_row(f"T-z{n}", "done", tmp_path / "zero-brief.md", tmp_path, plan="F4",
                                     pr=f"https://github.com/o/r/pull/{n}") for n in (1, 2)}
    keeper.tick(env, CFG, NOW)
    assert [b.name for b, _ in env.started] == ["row-F4.md"]


def test_a_pass_cut_off_during_the_start_already_counted_the_try(env):
    class Killed(BaseException):
        pass

    def killed(brief, **kw):
        raise Killed()                               # the pass dies inside the start (Windows stopped the task)
    env.start = killed
    with pytest.raises(Killed):
        keeper.tick(env, CFG, NOW)
    assert keeper.load_state()["rows"]["F4"]["tries"] == 1, "the try is on disk before the start"


def test_a_refused_start_does_not_use_a_try(env):
    from fieldkit.lifecycle import routing

    def refused(brief, **kw):
        raise routing.ModeRefused("multi mode runs 6 job(s) at once")
    env.start = refused                              # admit said yes, the start itself found the room full
    keeper.tick(env, CFG, NOW)
    assert "F4" not in (keeper.load_state().get("rows") or {})


def test_a_start_refused_for_heat_is_tried_at_the_next_pass_and_marks_no_row(env):
    """2026-12-27 11:29: the computer read 86 °C during one pass. Thirteen rows were marked refused, which is a wait of
    one hour; eleven minutes later it was 63 °C, seven of eight job places stood free and nothing started. Heat is the
    computer's state, not a fault of the row."""
    from fieldkit.lifecycle import routing

    def hot(brief, **kw):
        raise routing.ModeRefused("Job row F4 waits: the computer is hot (86 °C). It starts when it cools.")
    env.start = hot
    keeper.tick(env, CFG, NOW)
    assert "refused" not in ((keeper.load_state().get("rows") or {}).get("F4") or {})


def test_the_state_file_is_written_whole_or_not_at_all(env):
    keeper.save_state({"rows": {"F4": {"tries": 1}}})
    d = keeper._state_path().parent
    assert keeper.load_state()["rows"]["F4"]["tries"] == 1
    assert not list(d.glob("keeper.json.*.tmp")), "no temporary file is left behind"


def test_the_keeper_timer_never_stops_a_pass_on_time():
    from fieldkit.zero import schedule
    x = schedule.task_xml(r"C:\py\python.exe", r"C:\fk", user=r"PC\someone", job=keeper.JOB)
    assert "<ExecutionTimeLimit>PT0S</ExecutionTimeLimit>" in x and "<MultipleInstancesPolicy>IgnoreNew<" in x
    assert "TimeoutStartSec=infinity" in schedule.systemd_units("/usr/bin/python3", "/opt/fk", job=keeper.JOB)[0]
    # G14.47: the comms check is never stopped on time either (this line asserted the 5 minute stop); a job that sets no
    # limit of its own still gets the old default
    assert "<ExecutionTimeLimit>PT0S</ExecutionTimeLimit>" in schedule.task_xml(r"C:\py\python.exe", r"C:\fk", user="u")
    assert "TimeoutStartSec=infinity" in schedule.systemd_units("/usr/bin/python3", "/opt/fk")[0]
    # G19.277: no default limit at all; only a job that names one gets it
    assert "<ExecutionTimeLimit>PT0S</ExecutionTimeLimit>" in schedule.task_xml(
        r"C:\py\python.exe", r"C:\fk", user="u", job={k: v for k, v in schedule.NET.items() if k != "limit"})
    assert "<ExecutionTimeLimit>PT5M</ExecutionTimeLimit>" in schedule.task_xml(
        r"C:\py\python.exe", r"C:\fk", user="u", job={**schedule.NET, "limit": 5})


def test_an_older_installed_timer_is_rewritten_by_an_update(tmp_path):
    f = tmp_path / "fieldkit-keeper.xml"
    plan = lambda: [("write-utf16", f, "<new/>"), ("run", ["schtasks"])]          # noqa: E731
    assert keeper.timer_stale(plan), "missing files: write them"
    f.write_text("<old PT5M/>", encoding="utf-16")
    assert keeper.timer_stale(plan)
    f.write_text("<new/>", encoding="utf-16")
    assert not keeper.timer_stale(plan)


def test_a_tick_refreshes_a_stale_timer(env):
    env.timer_stale = lambda: True
    env.timer_state = lambda: True
    calls = []
    env.timer_on = lambda: calls.append(1) or "installed"
    r = keeper.tick(env, CFG, NOW)
    if r.get("open"):
        assert calls and any(a["key"] == "refresh" for a in r["actions"])


# Owner 2026-12-14: a dynamic risk assessment picks the model once, at the start of each row; a failed row goes up to
# opus at once (never a day per rung); no row is ever parked or dropped for its model or its tries.

def test_an_easy_row_starts_on_sonnet_medium_never_on_a_default_effort(env):
    env.opus = True
    keeper.tick(env, CFG, NOW)
    (b, kw), = env.started
    assert b.name == "row-F4.md" and (kw["agent"], kw["model"], kw["thinking"], kw["pin"]) == ("claude", "sonnet", "medium", True)


def test_a_hard_row_starts_on_opus_from_the_first_try(env):
    env.opus = True
    env.plan_row_text = lambda row: "| F4 | security migration of the schema, a race in the rewrite |"
    keeper.tick(env, CFG, NOW)
    (b, kw), = env.started
    assert (kw["model"], kw["thinking"], kw["allow_expensive"]) == ("opus", "low", True)
    assert "opus, effort low" in b.read_text(encoding="utf-8")


def test_g14_32_opus_starts_low_and_a_failed_try_reruns_high():
    """G14.32: opus starts at low; the first failed try re-runs at high (a new job, so a new session)."""
    hard = "| F4 | security migration of the schema, a race in the rewrite |"
    assert slotfill.triage({"what": hard}, hard, 0, True)[:2] == ("opus", "low")
    assert slotfill.triage({"what": hard}, hard, 1, True)[:2] == ("opus", "high")


def test_g14_32_an_outside_stop_reruns_on_the_same_rung_not_higher():
    """G14.32: only a real failure of the model climbs; a try stopped by an outside cause re-runs at the start rung."""
    hard = "| F4 | security migration of the schema, a race in the rewrite |"
    assert slotfill.triage({"what": hard}, hard, 1, True, outside=1)[:2] == ("opus", "low")
    assert slotfill.triage({"what": hard}, hard, 2, True, outside=1)[:2] == ("opus", "high")


def test_g14_32_outside_stops_reads_the_ledger_verdict():
    brief = "state/jobs/x/row-G9.md"
    led = {"a": {"brief": brief, "status": "failed", "note": "push refused by the hook"},
           "b": {"brief": brief, "status": "failed", "note": "tests red, my bug"},
           "c": {"brief": brief, "status": "started"}}
    assert slotfill.outside_stops(led, "G9") == 1


def test_a_failed_row_climbs_at_once_sonnet_high_then_opus_high(env):
    env.opus = True
    keeper.save_state({"rows": {"F4": {"tries": 1, "at": NOW - 600}}})
    keeper.tick(env, CFG, NOW)
    kw = env.started[0][1]
    assert (kw["model"], kw["thinking"]) == ("sonnet", "high"), "try 2 thinks harder, at once, not a day later"
    env.started.clear()
    keeper.save_state({"rows": {"F4": {"tries": 2, "at": NOW - 600}}})
    keeper.tick(env, CFG, NOW + 300)
    kw = env.started[0][1]
    assert (kw["model"], kw["thinking"]) == ("opus", "high"), "try 3 goes up to opus"


def test_without_opus_allowed_a_hard_row_still_starts_on_sonnet(env):
    env.plan_row_text = lambda row: "| F4 | security migration of the schema, a race in the rewrite |"
    keeper.save_state({"rows": {"F4": {"tries": 2, "at": NOW - 600}}})   # try 3 would be opus
    keeper.tick(env, CFG, NOW)
    kw = env.started[0][1]
    assert [b.name for b, _ in env.started] == ["row-F4.md"] and (kw["model"], kw["thinking"]) == ("sonnet", "high")


def test_easy_and_hard_rows_never_share_one_job(env):
    env.opus = True
    rows = "".join(f"| R{i} | Fieldkit | TODO | {i} | Row number {i} of the plan |\n" for i in range(1, 5))
    env.status.write_text(STATUS.split("| E10")[0] + rows, encoding="utf-8")
    env.plan_row_text = lambda row: ("| security migration rewrite race |" if row["row"] in ("R2", "R4") else "| a typo |")
    env.free = 2
    cfg = {**CFG, "rules": {**CFG["rules"], "slot_fill": {"enabled": True, "rows_per_job": 50}}}
    keeper.tick(env, cfg, NOW)
    got = {b.name: kw.get("model") for b, kw in env.started}
    assert got == {"row-R1-R3.md": "sonnet", "row-R2-R4.md": "opus"}


def test_a_row_past_every_try_is_tried_again_a_day_later_never_dropped(env):
    keeper.save_state({"rows": {"F4": {"tries": slotfill.MAX_TRIES, "at": NOW}}})
    env.free = 2
    keeper.tick(env, CFG, NOW + 600)
    assert "row-F4.md" not in [b.name for b, _ in env.started]
    keeper.tick(env, CFG, NOW + slotfill.AGAIN_AFTER_TRIES_S + 600)
    assert "row-F4.md" in [b.name for b, _ in env.started]


def test_an_idle_slot_takes_a_row_whose_tries_are_used_instead_of_waiting_a_day(env):
    """2026-12-15: slots idle 17:55-22:00, 56 open rows, 33 "all tries used" waiting a whole day each. With a free slot
    and nothing else startable, the oldest such row gets a fresh look (tries given back, the brief says read the reports)."""
    import re as _re
    ids = sorted(set(_re.findall(r"^\| ([A-Z]\w*(?:\.\w+)?) \|", env.status.read_text(encoding="utf-8"), _re.M)))
    keeper.save_state({"rows": {i: {"tries": slotfill.MAX_TRIES, "at": NOW - (100 if i == "F4" else 50)} for i in ids}})
    env.free = 1
    keeper.tick(env, CFG, NOW + 600)
    names = [b.name for b, _ in env.started]
    assert names and "F4" in names[0], names
    assert "fresh look" in Path(env.started[0][0]).read_text(encoding="utf-8")
    cfg = {**CFG, "rules": {**CFG["rules"], "slot_fill": {**CFG["rules"].get("slot_fill", {}), "idle_takes_used_rows": False}}}
    env.started.clear()
    keeper.save_state({"rows": {i: {"tries": slotfill.MAX_TRIES, "at": NOW} for i in ids}})
    keeper.tick(env, cfg, NOW + 600)
    assert env.started == []                                          # switched off: the day's wait stands


def test_triage_never_chooses_fable():
    for tries in range(8):
        m, _, _ = slotfill.triage({"row": "X"}, "security " * 50 + "x" * 40000, tries, True)
        assert m == "opus"


# 2026-12-14: rows P12-P30 say "row missing from the file; definition not recoverable"; a 15-row job closed 1 row in two
# minutes ("nothing to build") and said the big rows were too big. Undefined rows are never started; the brief says a big
# row gets its first stage.

def test_a_row_with_no_definition_is_never_started(env):
    env.status.write_text(STATUS.replace("One home for each project",
                                         "row missing from the file; definition not recoverable from the repo"), encoding="utf-8")
    keeper.tick(env, CFG, NOW)
    assert [b.name for b, _ in env.started] == ["row-F5.md"]


def test_a_row_nobody_changed_gets_one_fresh_look_not_one_per_idle_slot(env):
    """2026-12-20: G14.101 got its tries back 22 times from an idle slot, 93 jobs for a row that was finished."""
    import re as _re
    ids = sorted(set(_re.findall(r"^\| ([A-Z]\w*(?:\.\w+)?) \|", env.status.read_text(encoding="utf-8"), _re.M)))
    used = {i: {"tries": slotfill.MAX_TRIES, "at": NOW} for i in ids}
    keeper.save_state({"rows": dict(used)})
    env.free = 1
    keeper.tick(env, CFG, NOW + 600)
    assert env.started
    looked = {r["row"]: slotfill.row_mark(env, r) for r in env.plan_rows()}
    env.started.clear()
    keeper.save_state({"rows": {i: {**v, "looked": looked.get(i)} for i, v in used.items()}})
    keeper.tick(env, CFG, NOW + 1200)
    assert env.started == [], "the same text was looked at already"
    assert set(slotfill.stuck_rows(env, keeper.load_state())) & set(ids)
    keeper.save_state({"rows": {i: {**v, "looked": "an older text"} for i, v in used.items()}})
    keeper.tick(env, CFG, NOW + 1800)
    assert env.started, "a changed row is new work"


def test_the_idle_note_names_the_rows_with_no_definition(env):
    env.status.write_text(STATUS.replace("One home for each project", "definition not recoverable")
                          .replace("Run each harness", "definition not recoverable"), encoding="utf-8")
    keeper.tick(env, CFG, NOW)
    assert env.started == [] and "F4, F5" in env.woken[-1] and "no definition" in env.woken[-1]


def test_the_brief_says_a_big_row_gets_its_first_stage(env):
    keeper.tick(env, CFG, NOW)
    text = (env.master.parent / "row-F4.md").read_text(encoding="utf-8")
    assert "EVERY open step" in text and "never skipped" in text      # G19.565: every step in one job, not the first stage


# 2026-12-14, real money per FINISHED job (fk scorecard cost.routing.md, 460 chains): sonnet medium first is 4-6x
# cheaper than opus medium first for every kind, retries included. The start follows the money.

@pytest.mark.parametrize("what", ["Rebase and merge the open PRs", "Fix the crash in the keeper",
                                  "Audit and report the inbox", "Add tests for the slot filler"])
def test_every_kind_starts_on_sonnet_medium_by_real_money(what):
    assert slotfill.triage({"what": what}, what, 0, True)[:2] == ("sonnet", "medium")


def _with_kind(kind, start):
    import copy
    from fieldkit.lifecycle import routing
    d = copy.deepcopy(routing.load())
    d["triage"]["by_kind"] = {kind: start}
    return d


def test_a_kind_set_to_opus_starts_there_and_degrades_without_opus():
    d = _with_kind("python-fix", ["opus", "medium"])
    assert slotfill.triage({"what": "Fix the crash"}, "Fix the crash", 0, True, d)[:2] == ("opus", "medium")
    assert slotfill.triage({"what": "Fix the crash"}, "Fix the crash", 0, False, d)[:2] == ("sonnet", "high")


def test_a_failed_row_of_an_opus_kind_climbs_to_opus_high():
    d = _with_kind("python-fix", ["opus", "medium"])
    assert slotfill.triage({"what": "Fix the crash"}, "Fix the crash", 1, True, d)[:2] == ("opus", "high")


def test_a_failed_sonnet_row_climbs_to_sonnet_high():
    assert slotfill.triage({"what": "Fix the crash"}, "Fix the crash", 1, True)[:2] == ("sonnet", "high")


def test_fk_queue_refuses_an_option_as_a_brief_and_puts_first_at_the_front(tmp_path, capsys):
    assert slotfill.main(["add", "-h"], repo=tmp_path) == 0          # help, not a brief named -h
    assert slotfill.main(["add", "-x"], repo=tmp_path) == 2
    slotfill.main(["add", "a.md"], repo=tmp_path)
    slotfill.main(["add", "b.md"], repo=tmp_path)
    slotfill.main(["add", "b.md", "--first"], repo=tmp_path)
    assert slotfill.read_lines(slotfill._file(tmp_path)) == ["b.md", "a.md"]


def _run(env, rows, dt):
    st = {"rows": rows, "queue": [], "done": []}
    env.free = len(env.started) + 1                  # one free slot at every pass
    ctx = {"now": NOW + dt, "led": env.led, "actions": [], "own": {}}
    slotfill.rule_slot_fill(env, CFG["rules"]["slot_fill"], st, ctx)
    return st


def test_g15_20_a_plan_flip_closed_row_is_open_again_after_the_recheck(env):
    rows = {"F4": {"closed": NOW, "job": "J1"}}
    st = _run(env, rows, 60)
    assert "row-F4.md" not in [b.name for b, _ in env.started] and st["rows"]["F4"].get("closed")
    st = _run(env, rows, slotfill.CLOSED_RECHECK_S + 1)
    assert "row-F4.md" in [b.name for b, _ in env.started] and not st["rows"]["F4"].get("closed")


def test_g15_20_a_done_with_no_pr_row_gets_one_verify_job(env):
    rows = {"F4": {"closed": NOW, "kind": "nopr", "why": "job done with no PR: already on main"}}
    _run(env, rows, slotfill.CLOSED_RECHECK_S + 1)
    brief = [b for b, _ in env.started if b.name == "row-F4.md"][0].read_text(encoding="utf-8")
    assert "Verify first" in brief and "commit on main" in brief


def test_g15_20_an_already_done_refusal_gets_a_new_brief_text(env):
    texts = []
    start = env.start

    def maybe(brief, **kw):
        if str(brief).replace("\\", "/").endswith("/row-F4.md"):
            texts.append(Path(brief).read_text(encoding="utf-8"))   # the keeper may pass a str
            if len(texts) == 1:
                raise ValueError("AlreadyDone: already done: T-old")
        return start(brief, **kw)
    env.start = maybe
    keeper.tick(env, CFG, NOW)
    env.free = 3                                     # a slot is free again for the second pass
    keeper.tick(env, CFG, NOW + slotfill.CLOSED_RECHECK_S + 600)
    assert len(texts) == 2 and texts[0] != texts[1] and "## Try 2" in texts[1]


def test_g15_20_the_idle_line_counts_rows_by_reason(env):
    st = {"rows": {"F4": {"closed": NOW, "kind": "nopr"}, "F5": {"closed": NOW}}}
    msg = slotfill.idle_reasons(env, st, {"now": NOW + 5, "led": env.led})
    assert "1 closed: done with no PR" in msg and "1 closed: plan_flip" in msg


def _idle_line(env, at):
    asked, look = [], env.pr_merged
    env.pr_merged = lambda n: asked.append(n) or look(n)
    msg = slotfill.idle_reasons(env, keeper.load_state(), {"now": at, "led": env.led})
    assert asked == [], "the line repeats what the rule wrote down: it asks GitHub nothing"
    return msg


def test_g17_87_the_idle_line_names_a_row_whose_pull_request_waits_for_the_merge(env, tmp_path):
    """2026-12-23: "51 other" of 80 open rows. Most were done rows whose pull request stood in the merge train."""
    env.free = 20                                            # slots are never the reason below
    keeper.tick(env, CFG, NOW)
    env.led = {"T-new1": ledger_row("T-new1", "done", tmp_path / "b.md", tmp_path, pr="https://github.com/o/r/pull/77")}
    env.merged = {77: {"merged": False, "state": "OPEN", "sha": ""}}
    keeper.tick(env, CFG, NOW + 300)
    msg = _idle_line(env, NOW + 300)
    assert "1 " + slotfill.WAITS_MERGE in msg, msg       # F5 of the fake plan has a job the fake ledger never lists
    env.merged = {77: {"merged": False, "state": "CLOSED", "sha": ""}}
    keeper.tick(env, CFG, NOW + 600)
    assert slotfill.WAITS_MERGE not in _idle_line(env, NOW + 600), "closed without a merge: it waits for nothing"


def test_g17_87_the_idle_line_names_a_row_two_jobs_called_blocked(env, tmp_path):
    _blocked_twice(env)
    keeper.tick(env, CFG, NOW + 600)
    msg = _idle_line(env, NOW + 600)
    assert "1 " + slotfill.blocked_on("owner-command") in msg and "waits for the owner" in msg, msg   # G19.527: the door is named


def test_a_merged_part_pr_notes_the_row_and_leaves_it_open(env, tmp_path):
    """G15.21: 'stage 2 of 4' names the row but does not close it."""
    rowfile = tmp_path / "F4.md"
    rowfile.write_text("---\nstate: TODO\n---\nOne home.\n", encoding="utf-8")
    env.row_file = lambda row: rowfile
    keeper.tick(env, CFG, NOW)
    env.led = {"T-new1": ledger_row("T-new1", "done", tmp_path / "b.md", tmp_path, pr="https://github.com/o/r/pull/77")}
    env.merged = {77: {"merged": True, "sha": "abcdef1234567", "text": "F4: one home, stage 2 of 4\nfix/f4"}}
    keeper.tick(env, CFG, NOW + 300)
    assert env.master.read_text(encoding="utf-8") == PLAN
    assert "stage 2 merged, PR 77" in rowfile.read_text(encoding="utf-8")


def test_says_part_words():
    for t in ("stage 2 of 4", "a slice", "part 3", "step 1 of 5", "partial fix", "first half", "WIP: x",
              "first stage only", "remaining work: relay", "enroll CLI still left", "next stages follow"):
        assert slotfill.says_part(t), t
    assert not slotfill.says_part("F4: one home, done")


def test_reset_at_and_gate_deaths_are_not_tries():
    led = {f"T-{i}": ledger_row(f"T-{i}", "failed", "state/briefs/row-F4.md", "w") for i in range(4)}
    assert slotfill.ledger_says(led, "F4")[1] == 4
    assert slotfill.ledger_says(led, "F4", since=4102444800)[1] == 0, "jobs before reset_at do not count"
    gate = {"T-g": ledger_row("T-g", "died", "state/briefs/row-F4.md", "w", note="prepare gate refused: not-this-platform")}
    assert slotfill.ledger_says(gate, "F4")[1] == 0, "died before a model ran: never a try"


def test_queue_retry_resets_tries(env):
    keeper.tick(env, CFG, NOW)
    assert slotfill.retry(["F4"]) == 2, "needs --why"
    in_flight = keeper.load_state()                 # a keeper tick holds this copy while the retry is asked
    assert slotfill.retry(["F4", "--why", "gate bug"]) == 0
    keeper.save_state(in_flight)                    # ...and saves it afterwards: the old direct write was lost here
    keeper.tick(env, CFG, NOW + 1)
    r = keeper.load_state()["rows"]["F4"]
    assert r["reset_at"] > 0 and r["reset_why"] == "gate bug", "a retry survives a tick that held old state"
    assert not (keeper.state_dir() / slotfill.RETRY_FILE).exists(), "applied once, then the request is gone"


def test_the_short_line_never_ends_inside_a_command():
    """Row G15.17: a cut at 70 characters left `(fieldkit in`, and the brief command check refused the job."""
    what = ("THREE CONDITIONS FOR EVERY TOOL, EVERY PROJECT: one check (fieldkit integration check / sweep, "
            "CI in every Gorilla repo) fails")
    short = slotfill.short_what(what)
    assert "fieldkit in" not in short and "(" not in short
    assert short.startswith("THREE CONDITIONS") and len(short) <= 70
    assert slotfill.short_what("a short row") == "a short row"


def test_a_batch_never_mixes_repositories(env):
    """2026-12-15: G14.101 (Gorilla.Opencode) rode in a Fieldkit batch, ran in the Fieldkit tree and stayed open."""
    rows = ("| R1 | Fieldkit | TODO | 1 | Row number 1 of the plan |\n"
            "| R2 | Gorilla.Opencode | TODO | 2 | Row number 2 of the plan |\n"
            "| R3 | Fieldkit | TODO | 3 | Row number 3 of the plan |\n")
    env.status.write_text(STATUS.split("| E10")[0] + rows, encoding="utf-8")
    env.free = 2
    cfg = {**CFG, "rules": {**CFG["rules"], "slot_fill": {"enabled": True, "rows_per_job": 3}}}
    keeper.tick(env, cfg, NOW)
    names = [b.name for b, _ in env.started]
    assert "row-R1-R3.md" in names and "row-R2.md" in names, names


def test_a_queue_retry_restart_is_a_new_brief_with_again(env):
    """2026-12-15: rows given their tries back were refused AlreadyDone (same brief text, no --again)."""
    keeper.tick(env, CFG, NOW)
    for t in env.led.values():
        t["status"] = "failed"
    st = keeper.load_state()
    st["rows"]["F4"].update(tries=0, reset_at=NOW + 10, reset_why="gate bug fixed")
    keeper.save_state(st)
    env.free = 2
    keeper.tick(env, CFG, NOW + 300)
    again = [(b, kw) for b, kw in env.started[1:] if b.name == "row-F4.md"]
    assert again, env.started
    assert "fk queue retry" in again[0][0].read_text(encoding="utf-8")
    assert "gate bug fixed" in str(again[0][1].get("again", ""))


def test_a_row_behind_a_closed_or_merged_pr_starts_again():
    """2026-12-15: rows whose job PR was CLOSED unmerged were never started again; a merged one waits for plan_flip."""
    class P:
        def __init__(self, state):
            self.state = state

        def pr_merged(self, n):
            return {"merged": self.state == "MERGED", "state": self.state}
    assert slotfill.pr_waits(P("OPEN"), 5) is True
    assert slotfill.pr_waits(P("CLOSED"), 5) is False
    assert slotfill.pr_waits(P("MERGED"), 5) is True

    class Down:
        def pr_merged(self, n):
            raise OSError("gh down")
    assert slotfill.pr_waits(Down(), 5) is True, "unreadable: wait, never a second job on a guess"


def test_the_brief_names_only_branch_prefixes_the_mandate_lets_a_session_push():
    """G15.4 (owner correction): a brief that says `g/` sent jobs to a refused push; the advice follows the mandate."""
    import re
    import yaml
    pushable = yaml.safe_load((Path(slotfill.__file__).parents[1] / "mandate" / "owner-wide.yaml").read_text(encoding="utf-8"))["defaults"]["push"]
    text = Path(slotfill.__file__).read_text(encoding="utf-8")
    line = next(ln for ln in text.splitlines() if ln.startswith("2. Do the row on a"))
    named = re.findall(r"`(\w+/)`", line.split("(the mandate")[0])
    assert named and all(any(p.startswith(n) for p in pushable) for n in named), (named, pushable)


# ---- W8: a job never starts on a row that is already done on GitHub ------------------------------------------------
import subprocess  # noqa: E402

W8_PLAN = "| Step | What | State |\n|---|---|---|\n| G14.35 | Hub spoke | TODO |\n| G14.3 | Other | TODO |\n"


def _git(cwd, *a):
    return subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@t", *a],
                          capture_output=True, text=True, check=True).stdout


def _w8_repo(tmp_path):
    """origin (bare) with a plan whose row G14.35 is TODO but merged under a commit naming it."""
    origin, clone = tmp_path / "origin.git", tmp_path / "clone"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    _git(tmp_path, "clone", "-q", str(origin), str(clone))
    _git(clone, "checkout", "-q", "-b", "main")
    (clone / "plan.md").write_text(W8_PLAN, encoding="utf-8")
    _git(clone, "add", "-A")
    _git(clone, "commit", "-qm", "plan")
    (clone / "x.txt").write_text("x", encoding="utf-8")
    _git(clone, "add", "-A")
    _git(clone, "commit", "-qm", "Fix hub spoke (G14.35)")
    _git(clone, "push", "-q", "origin", "main")
    return clone


def _w8_ports(clone, monkeypatch):
    monkeypatch.setattr(keeper.Ports, "plan_files", lambda self: (str(clone / "plan.md"), ""))
    return keeper.Ports(repo=clone)


def test_w8_row_hits_match_the_id_as_a_whole_word(tmp_path, monkeypatch):
    p = _w8_ports(_w8_repo(tmp_path), monkeypatch)
    assert p.row_hits("G14.35") and not p.row_hits("G14.3") and not p.row_hits("G14.99")


def test_w8_the_commit_that_wrote_the_row_down_is_not_work_on_it(tmp_path, monkeypatch):
    clone = _w8_repo(tmp_path)
    row = clone / "docs" / "plan" / "rows" / "P7.md"
    row.parent.mkdir(parents=True)

    def commit(text, message):
        row.write_text(text, encoding="utf-8")
        _git(clone, "add", "-A")
        _git(clone, "commit", "-qm", message)
        _git(clone, "push", "-q", "origin", "main")

    commit("state: OPEN", "An idea the owner accepted is a row (P7)")
    assert _w8_ports(clone, monkeypatch).row_hits("P7") == []
    commit("state: PARTLY", "The first half (P7)")
    assert len(_w8_ports(clone, monkeypatch).row_hits("P7")) == 1


def test_w8_a_dirty_behind_checkout_does_not_change_what_is_started(tmp_path, monkeypatch):
    clone = _w8_repo(tmp_path)
    (clone / "plan.md").write_text(W8_PLAN.replace("| G14.35 | Hub spoke | TODO |", "| G14.35 | Hub spoke | DONE |"), encoding="utf-8")
    p = _w8_ports(clone, monkeypatch)
    assert {r["row"]: r["state"] for r in p.plan_rows()}["G14.35"] == "TODO", "main says TODO; the dirty local edit is ignored"


def test_w8_a_row_named_in_a_merged_commit_goes_to_a_haiku_verify_job(env):
    env.row_hits = lambda row: ["abc1234"] if row == "F4" else []
    keeper.tick(env, CFG, NOW)
    assert [b.name for b, _ in env.started] == ["row-F4.md"]
    text = (env.master.parent / "row-F4.md").read_text(encoding="utf-8")
    assert "Verify first (W8)" in text and "abc1234" in text and "Do NOT build" in text
    assert env.started[0][1]["model"] == "haiku"


def test_w8_a_row_with_no_hits_goes_to_a_worker(env):
    env.row_hits = lambda row: []
    keeper.tick(env, CFG, NOW)
    assert env.started[0][1]["model"] != "haiku"
    assert "Verify first (W8)" not in (env.master.parent / "row-F4.md").read_text(encoding="utf-8")
def test_a_gap_row_of_fk_gaps_is_an_open_row(tmp_path):
    """G15.2: `fieldkit gaps` names its rows G11.45-<kind>-<key>-<hash>; the keeper must read them, or a gap never runs."""
    from fieldkit import gaps
    g = gaps._gap("skill", "fieldkit-x", "a skill only here", "ship it")
    (tmp_path / f"{g['id']}.md").write_text(gaps.row_text(g), encoding="utf-8")
    (tmp_path / "notes.md").write_text("---\nstate: OPEN\n---\nnot a row\n", encoding="utf-8")
    rows = slotfill.file_rows(tmp_path)
    assert [r["row"] for r in rows] == [g["id"]]
    assert slotfill._open(rows[0]["state"])               # STARTABLE is gone (e4c94f1a): open = not a parking word


def _note_job(env, tmp_path, note):
    keeper.tick(env, CFG, NOW)
    env.led = {"T-new1": {**ledger_row("T-new1", "done", tmp_path / "b.md", tmp_path), "note": note}}
    keeper.tick(env, CFG, NOW + 300)


def test_g15_2_done_with_evidence_and_no_pr_flips_the_row(env, tmp_path):
    _note_job(env, tmp_path, "ROWS: F4=done verified: merge commit abcdef1234 on main")
    plan = env.master.read_text(encoding="utf-8")
    assert "DONE: verified already on main (" in plan and "by job T-new1" in plan


def test_g17_78_done_with_a_commit_main_does_not_have_stays_open_and_wakes_zero_once(env, tmp_path):
    env.main_says = "no"
    _note_job(env, tmp_path, "ROWS: F4=done verified: merge commit abcdef1234 on main")
    assert env.master.read_text(encoding="utf-8") == PLAN, "the row is not closed on a commit main does not have"
    assert sum("abcdef1234 is not on main" in w for w in env.woken) == 1
    keeper.tick(env, CFG, NOW + 600)
    assert sum("abcdef1234 is not on main" in w for w in env.woken) == 1
    assert [b.name for b, _ in env.started].count("row-F4.md") == 1, "skipped for 24 h, not restarted"


def test_g17_78_done_while_main_cannot_be_asked_waits_and_then_closes(env, tmp_path):
    env.main_says = "later"
    _note_job(env, tmp_path, "ROWS: F4=done verified: merge commit abcdef1234 on main")
    assert env.master.read_text(encoding="utf-8") == PLAN and not any("abcdef1234" in w for w in env.woken)
    env.main_says = "yes"
    keeper.tick(env, CFG, NOW + 600)
    assert "DONE: verified already on main (" in env.master.read_text(encoding="utf-8")


def _starts(env, name="row-F4.md"):
    return [b.name for b, _ in env.started].count(name)


def _real_ledger(env):
    """The real start writes the job into the ledger; from here on the fake's start does too."""
    real = env.start

    def start(brief, **kw):
        rec = real(brief, **kw)
        env.led[rec["id"]] = ledger_row(rec["id"], "started", brief, "w", at=f"2026-11-12 11:{len(env.started):02d}:00")
        return rec
    env.start = start


def _f4_jobs(env):
    return [i for i, t in env.led.items() if Path(t["brief"]).name == "row-F4.md"]


def _says(env, job, note):
    env.led[job] = {**env.led[job], "status": "done", "note": note}


def _blocked_twice(env, why="owner-command"):
    """Row F4: one job calls it blocked, the second job the keeper gives it says the same. -> (first, second)."""
    env.free = 20                                            # slots are never the reason below
    _real_ledger(env)
    keeper.tick(env, CFG, NOW)
    first = _f4_jobs(env)[-1]
    _says(env, first, f"Filed for the owner. ROWS: F4=blocked:{why}")
    keeper.tick(env, CFG, NOW + 300)
    second = _f4_jobs(env)[-1]
    _says(env, second, f"Checked again, still true. ROWS: F4=blocked:{why}")
    return first, second


def test_g17_79_a_row_its_job_calls_blocked_gets_one_second_job_then_one_look_a_day(env, tmp_path):
    """Row G17.55 (2026-12-22) waits for a command only the owner types: four jobs in two hours, three said so again.
    2026-12-27: the repair of that left eight rows waiting up to five days for one reader. Now: one second job that
    checks the reason, then one look a day, and at once when the row's text changes."""
    first, second = _blocked_twice(env)
    assert first != second and _starts(env) == 2, "one job said blocked: a second job checks it, no person in between"
    brief = (tmp_path / "row-F4.md").read_text(encoding="utf-8")
    assert "## Second look" in brief and f"job {first} said: owner-command" in brief, "the second job is told it is the reader"
    assert not any("F4" in w and "blocked" in w for w in env.woken), "Zero is not the reader of the first answer"
    for later in (600, 7200, 80000):                         # minutes, hours, most of a day
        keeper.tick(env, CFG, NOW + later)
    assert _starts(env) == 2, "two jobs agree: a third would only say blocked again"
    assert sum("two jobs in a row" in w and "F4" in w and "owner-command" in w for w in env.woken) == 1, "Zero hears it once"
    keeper.tick(env, CFG, NOW + 600 + slotfill.AGAIN_AFTER_TRIES_S)
    assert _starts(env) == 3, "a day later the reason is checked again: a blocked row is never left to one reader"
    _says(env, _f4_jobs(env)[-1], "ROWS: F4=blocked:owner-command")
    keeper.tick(env, CFG, NOW + 900 + slotfill.AGAIN_AFTER_TRIES_S)
    assert _starts(env) == 3
    env.status.write_text(STATUS.replace("One home for each project", "One home for each project; the owner typed it"),
                          encoding="utf-8")
    keeper.tick(env, CFG, NOW + 1200 + slotfill.AGAIN_AFTER_TRIES_S)
    assert _starts(env) == 4, "the row's text changed: it is given out again"
    last = (tmp_path / "row-F4.md").read_text(encoding="utf-8")
    assert "Verify first" not in last, "a new try on the changed row, never a job that checks it is on main already"


def test_g19_231_a_blocked_row_starts_again_when_the_pull_request_it_names_is_merged(env, tmp_path):
    """Row G19.181 waited two days for a pull request that had merged on the first. The keeper reads the number."""
    env.merged = {77: {"merged": False, "state": "OPEN", "sha": ""}}
    _blocked_twice(env, "waits for pull request 77")
    keeper.tick(env, CFG, NOW + 600)
    keeper.tick(env, CFG, NOW + 900)
    assert _starts(env) == 2, "the pull request is open: the row waits"
    env.merged = {77: {"merged": True, "state": "MERGED", "sha": "abc"}}
    keeper.tick(env, CFG, NOW + 1200)
    assert _starts(env) == 3, "merged: the row starts in the same pass, nobody had to read a note"
    _says(env, _f4_jobs(env)[-1], "ROWS: F4=blocked:waits for pull request 77")
    for later in (1500, 1800, 9000):
        keeper.tick(env, CFG, NOW + later)
    assert _starts(env) == 3, "a job that calls it blocked on a merged pull request is not answered with a job a pass"


def test_g17_79_a_changed_row_is_new_work_also_when_the_blocked_word_was_only_a_number(env):
    """Proofs run 52182376296 (2026-12-28): no test saw the line that makes a changed row a new try. `F4=blocked:77`
    reads as a pull request number: with the old job still written on the row, the row waits for request 77."""
    env.merged = {77: {"merged": False, "state": "OPEN", "sha": ""}}
    _blocked_twice(env, "77")
    keeper.tick(env, CFG, NOW + 600)
    assert _starts(env) == 2, "two jobs agree and the request is open: the row waits"
    env.status.write_text(STATUS.replace("One home for each project", "One home for each project; the owner typed it"),
                          encoding="utf-8")
    keeper.tick(env, CFG, NOW + 900)
    assert _starts(env) == 3, "the row's text changed: a new try, it does not wait on the number the old job named"


def test_g19_231_what_a_blocked_reason_names_is_read_without_a_job(env):
    env.merged = {77: {"merged": True, "state": "MERGED", "sha": "abc"}, 78: {"merged": False, "state": "OPEN", "sha": ""}}
    assert slotfill.released(env, "F4", "waits for pull request 77") == "pull request 77 is merged"
    assert slotfill.released(env, "F4", "needs PR #77 first") == "pull request 77 is merged"
    assert slotfill.released(env, "F4", "waits for pull request 78") == "", "open: still there"
    assert slotfill.released(env, "F4", "waits for row G11.9") == "", "NOTED is parked, not done"
    assert slotfill.released(env, "F4", "waits for row G19.999") == "row G19.999 is done", "a done row left the open rows"
    assert slotfill.released(env, "F4", "F4 itself is not ready; version 0.12.3") == "", "its own id and a version are no release"
    assert slotfill.released(env, "F4", "only the owner types it") == ""


def test_g19_231_a_retry_order_frees_a_blocked_row(env, tmp_path):
    """`fk queue retry` gave the tries back and left the blocked mark: the order of Zero or the owner changed nothing."""
    _blocked_twice(env)
    keeper.tick(env, CFG, NOW + 600)
    assert _starts(env) == 2
    assert slotfill.retry(["F4", "--why", "the owner typed the command"]) == 0
    keeper.tick(env, CFG, NOW + 900)
    assert _starts(env) == 3, "the order is obeyed in the next pass"


def test_g17_79_only_the_word_blocked_about_this_row_holds_it(env, tmp_path):
    env.free = 3
    _note_job(env, tmp_path, "ROWS: F5=blocked:owner-command F4=partly:77")
    assert not any("blocked" in w and "F4" in w for w in env.woken)
    assert slotfill.said_blocked(("J", {"note": "ROWS: F4=blocked:week-of-logs"}), "F4") == "week-of-logs"
    assert slotfill.said_blocked(("J", {"note": "ROWS: F4=blocked"}), "F4") == "no reason given"
    assert slotfill.said_blocked(("J", {"note": "F4 is blocked, I think"}), "F4") == ""
    assert slotfill.said_blocked(None, "F4") == ""
    alone = {"status": "blocked", "brief": "row-F4.md", "note": "F4 stays PARTLY: a Linux start is missing. No edit"}
    assert slotfill.said_blocked(("J", alone), "F4") == "F4 stays PARTLY: a Linux start is missing"
    assert slotfill.said_blocked(("J", {**alone, "note": ""}), "F4") == "no reason given"
    for other in ({"brief": "row-F4-F5.md"}, {"status": "done"}, {"note": "ROWS: F4=partly:9"}):
        assert slotfill.said_blocked(("J", {**alone, **other}), "F4") == "", other


def test_g17_79_the_newest_ended_job_of_a_row_is_found_in_one_pass(tmp_path):
    led = {"T1": {"status": "done", "at": "2026-12-22 21:00:00", "brief": "row-F4-F5.md", "note": "ROWS: F4=blocked:x"},
           "T2": {"status": "done", "at": "2026-12-22 23:00:00", "brief": "row-F4.md", "note": "ROWS: F4=partly:9"},
           "T3": {"status": "started", "at": "2026-12-22 23:30:00", "brief": "row-F5.md"},
           "T4": {"status": "done", "at": "2026-12-22 23:40:00", "brief": "by-hand.md", "note": "ROWS: F4=blocked:y"}}
    assert slotfill.ledger_look(led, "F4")[3][0] == "T2", "the newest row brief that ended"
    assert slotfill.ledger_look(led, "F4", job="T4")[3][0] == "T4", "or the job the keeper recorded for the row"
    assert slotfill.ledger_look(led, "F5")[3][0] == "T1" and slotfill.ledger_look(led, "F5")[0] is True
    assert slotfill.ledger_says(led, "F4") == slotfill.ledger_look(led, "F4")[:3]


def _g17_71_ledger(tmp_path):
    """The two real ledger lines of row G17.71 on 2026-12-23, with the row called F4."""
    return {"J1": {"status": "blocked", "at": "2026-12-22 23:15:52", "brief": str(tmp_path / "row-F5-F4.md"), "plan": "F5",
                   "note": "ROWS: F5=blocked:owner-test-2 F4=partly:77", "pr": "https://example.invalid/pull/77",
                   "branch": "fix/keep-work"},
            "J2": {"status": "failed", "at": "2026-12-22 23:47:47", "brief": str(tmp_path / "round-2.md"), "plan": "F4",
                   "verdict": "send_back", "note": "verdict send_back: three mistakes", "note_file": "C:/reports/J2.md",
                   "pr": "", "branch": ""}}


def test_g17_83_the_next_job_of_a_row_gets_the_open_pull_request_and_the_review(env, tmp_path):
    """Row G17.71, 2026-12-23: an open pull request and a three-point review; the next job got a plain row brief, wrote
    the same function again and opened a second pull request."""
    env.led = _g17_71_ledger(tmp_path)
    env.merged = {77: {"merged": False, "state": "OPEN", "sha": ""}}
    _run(env, {}, 60)
    brief, kw = [(b, k) for b, k in env.started if b.name == "row-F4.md"][0]
    text = brief.read_text(encoding="utf-8")
    assert "Continue this work: do not start over" in text
    assert "https://example.invalid/pull/77 (branch fix/keep-work) is open" in text and "open no second one" in text
    assert "job J2 ended `failed`, and the reviewer sent it back" in text and "C:/reports/J2.md" in text
    assert text.index("job J2") < text.index("job J1"), "the newest first"
    assert "continue pull request 77" in kw["again"]


def test_g17_83_a_job_names_a_pull_request_only_for_the_row_it_was_for(tmp_path):
    led = _g17_71_ledger(tmp_path)
    assert [w["job"] for w in slotfill.earlier_work(led, "F5")] == [], "blocked:owner-test-2 is no pull request 2, nor is 77 F5's"
    assert [(w["job"], w["pr"], w["verdict"]) for w in slotfill.earlier_work(led, "F4")] == [("J2", 0, "send_back"), ("J1", 77, "")]
    led["J3"] = {"status": "done", "at": "2026-12-22 22:00:00", "brief": str(tmp_path / "row-F4.md"), "note": "sent",
                 "pr": "https://example.invalid/pull/9", "branch": "fix/first"}
    led["J4"] = {"status": "started", "at": "2026-12-22 23:59:00", "brief": str(tmp_path / "row-F4.md"), "pr": "x/pull/5"}
    assert [(w["job"], w["pr"], w["branch"]) for w in slotfill.earlier_work(led, "F4")][-1] == ("J3", 9, "fix/first")
    assert slotfill.earlier_work({}, "F4") == [] and slotfill.continue_text(None, {}, ["F4"]) == ("", [])


def test_g17_83_a_merged_or_closed_pull_request_is_said_as_it_is(tmp_path):
    class P:
        def __init__(self, state): self.state = state
        def pr_merged(self, n): return {"state": self.state}
    led = _g17_71_ledger(tmp_path)
    text, open_prs = slotfill.continue_text(P("MERGED"), led, ["F4"])
    assert "is merged: that part is on main" in text and open_prs == []
    text, open_prs = slotfill.continue_text(P("CLOSED"), led, ["F4"])
    assert "was closed without a merge" in text and open_prs == []
    text, open_prs = slotfill.continue_text(P(""), led, ["F4"])
    assert "its state could not be read: look first" in text and open_prs == []
    assert slotfill.continue_text(P("OPEN"), led, ["F4"])[1] == [77]


def test_g15_2_done_without_evidence_stays_open_and_wakes_zero_once(env, tmp_path):
    _note_job(env, tmp_path, "ROWS: F4=done")
    assert env.master.read_text(encoding="utf-8") == PLAN
    assert sum("no merge commit" in w for w in env.woken) == 1
    keeper.tick(env, CFG, NOW + 600)
    assert sum("no merge commit" in w for w in env.woken) == 1
    assert [b.name for b, _ in env.started].count("row-F4.md") == 1, "skipped for 24 h, not restarted"


def test_g15_2_a_batch_the_lint_refuses_for_a_missing_e2e_line_is_split():
    rows = [{"row": "A1", "what": "port the thing to Linux parity"}, {"row": "A2", "what": "plain fix"}]
    keep, skipped = slotfill.e2e_split([rows], lambda r: r["what"])
    assert skipped == ["A1"] and keep == [[rows[1]]]
    rows[0]["what"] += "\nE2E: e2e-x"
    keep, skipped = slotfill.e2e_split([rows], lambda r: r["what"])
    assert skipped == [] and keep == [rows]


# --- G12.3: the SLOTS line and the regenerated brief ---------------------------------------------------------------

def _line(env, **kw):
    return slotfill.slots_line(env, led=env.led, st=kw.pop("st", {}), now=NOW, waiting=0, unhandled=0, **kw)


def test_g12_3_an_idle_slot_is_shown_with_what_starts_next(env):
    env.admit = lambda led, on=None: (True, "multi mode, 1 of 4 running")
    keeper.tick(env, CFG, NOW)                       # the pass writes what it would do; the hook only reads it
    env.admit = lambda led, on=None: (True, "multi mode, 1 of 4 running")
    st = keeper.load_state()
    line = _line(env, st=st)
    assert line.startswith("SLOTS 0 of 4 busy") and "IDLE SLOT" in line and "slot_fill starts row F4 next" in line
    line = slotfill.slots_line(env, led=env.led, st=st, now=NOW, waiting=2, unhandled=0)
    assert "IDLE SLOT: the keeper starts a waiting job" in line            # a queue never hides a free slot


def test_g12_3_the_line_counts_the_briefs_that_wait_for_a_slot(env, monkeypatch):
    from fieldkit.lifecycle import waiting
    monkeypatch.setattr(waiting, "items", lambda: [{"key": "a"}, {"key": "b"}])
    assert "; 2 waiting; " in slotfill.slots_line(env, led=env.led, st={}, now=NOW, unhandled=0)


def test_g12_3_a_full_pool_shows_no_idle_note(env):
    env.admit = lambda led, on=None: (False, "multi mode runs 4 job(s) at once and 4 still run (a, b, c, d)")
    line = slotfill.slots_line(env, led=env.led, st={}, now=NOW, waiting=2, unhandled=1)
    assert "of 4 busy" in line and "2 waiting; 1 ended unhandled" in line and "IDLE" not in line


def test_g12_3_a_hot_machine_says_why_it_cannot_start(env):
    env.admit = lambda led, on=None: (False, "no new job: starts when it cools")
    keeper.tick(env, CFG, NOW)
    assert "IDLE SLOT: cannot start now: no new job: starts when it cools" in _line(env, st=keeper.load_state())


def test_g12_3_an_old_brief_refused_by_the_newer_lint_is_regenerated(env):
    from fieldkit.lifecycle import tasks
    start, calls = env.start, []

    def lint(brief, **kw):
        calls.append(Path(brief).read_text(encoding="utf-8"))
        if len(calls) == 1:
            raise tasks.BriefRefused("the brief has no acceptance command")
        return start(brief, **kw)

    env.start = lint
    keeper.tick(env, CFG, NOW)
    assert len(calls) == 2 and "ACCEPT:" not in calls[-1] and "THE REAL QUESTION:" in calls[-1]
    assert [b.name for b, _ in env.started] == ["row-F4.md"]


def test_g12_3_mend_brief_adds_every_missing_line():
    out = slotfill.mend_brief("# F4\n\nDo the thing.\n", "F4", "one home")
    assert "THE REAL QUESTION:" in out and "PLAN ITEM: F4" in out and "ACCEPT:" not in out
    assert slotfill.mend_brief(out, "F4") == out


# ---- the row files come from main, wherever the plan table lives (2026-12-22: done rows went to new jobs) -------------
def _row(folder, row, state, what="What the row asks for."):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{row}.md").write_text(f"---\nstate: {state}\n---\n{what}\n", encoding="utf-8")


def _behind_checkout(tmp_path, monkeypatch):
    """A checkout whose rows say OPEN while main, merged from another computer, says DONE / DROPPED / a new row;
    the plan table is a file OUTSIDE the repository, as on the owner's laptop."""
    clone = _w8_repo(tmp_path)
    rows = clone / "docs" / "plan" / "rows"
    _row(rows, "G18.21", "OPEN")
    _row(rows, "G18.17", "OPEN")
    _git(clone, "add", "-A")
    _git(clone, "commit", "-qm", "rows")
    _git(clone, "push", "-q", "origin", "main")
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", str(tmp_path / "origin.git"), str(other))
    there = other / "docs" / "plan" / "rows"
    _row(there, "G18.21", "DONE: PR 2496 (merge 52e873a2)")
    _row(there, "G18.17", "DROPPED: untrue today")
    _row(there, "G18.46", "PARTLY: the first stage is merged")
    _git(other, "add", "-A")
    _git(other, "commit", "-qm", "three rows moved on")
    _git(other, "push", "-q", "origin", "main")
    _row(rows, "G9.9", "OPEN")                                   # written here, never shipped: main does not have it
    desk = tmp_path / "desk" / "MASTER-PLAN.md"
    desk.parent.mkdir()
    desk.write_text(W8_PLAN, encoding="utf-8")
    monkeypatch.setattr(keeper.Ports, "plan_files", lambda self: (str(desk), ""))
    return keeper.Ports(repo=clone)


def test_rows_are_read_from_main_when_the_plan_table_lives_outside_the_repository(tmp_path, monkeypatch):
    p = _behind_checkout(tmp_path, monkeypatch)
    got = {r["row"]: r["state"] for r in p.plan_rows()}
    assert (got["G18.21"], got["G18.17"], got["G18.46"]) == ("DONE", "DROPPED", "PARTLY"), "main is the truth, not the checkout"
    assert "G9.9" not in got, "a row main does not have is not given out"
    free = [r["row"] for r in slotfill.startable(p.plan_rows())]
    assert "G18.21" not in free and "G18.17" not in free, "a finished or dropped row never goes to a new job"


def test_the_rows_of_main_cost_two_git_calls_however_many_they_are(tmp_path, monkeypatch):
    from fieldkit import proc as fkproc
    p = _behind_checkout(tmp_path, monkeypatch)
    p.fetch_main()
    calls, real = [], fkproc.run

    def run(argv, **kw):
        calls.append(argv[3])
        return real(argv, **kw)
    monkeypatch.setattr(fkproc, "run", run)
    assert len(slotfill._main_file_rows(p.repo, slotfill.ROWS_REL)) == 3 and calls == ["ls-tree", "cat-file"]


def test_in_a_round_the_text_of_a_row_comes_from_the_one_read_of_all_rows(tmp_path, monkeypatch):
    """2026-12-30: every round ran `git show` once for each of nine rows it had just read (G19.132)."""
    from fieldkit import proc as fkproc
    p = _behind_checkout(tmp_path, monkeypatch)
    p.fetch_main()
    f = Path(p.repo) / slotfill.ROWS_REL / "G18.46.md"
    alone = slotfill.git_main_text(p.repo, f)
    monkeypatch.setattr(slotfill, "_ROUND", {})
    assert len(slotfill.main_file_rows(p.repo)) == 3
    monkeypatch.setattr(fkproc, "run", lambda argv, **kw: pytest.fail(f"started {argv}"))
    assert alone and slotfill.git_main_text(p.repo, f) == alone
    assert slotfill.git_main_text(p.repo, f.with_name("G18.99.md")) is None        # main has no such row: known, not asked
    with pytest.raises(pytest.fail.Exception):
        slotfill.git_main_text(p.repo, f.with_name("README.md"))                    # no row: git still answers


def test_rows_come_from_the_checkout_only_when_main_cannot_be_read(tmp_path, monkeypatch):
    solo = tmp_path / "solo"
    solo.mkdir()
    _git(solo, "init", "-q", "-b", "main")
    _row(solo / "docs" / "plan" / "rows", "G9.9", "OPEN")
    monkeypatch.setattr(keeper.Ports, "plan_files", lambda self: ("", ""))
    assert slotfill.main_file_rows(solo) is None                 # no origin/main: said, never an empty plan
    assert "G9.9" in [r["row"] for r in keeper.Ports(repo=solo).plan_rows()]


def test_half_an_answer_from_git_is_no_answer(tmp_path, monkeypatch):
    from fieldkit import proc as fkproc

    def run(argv, **kw):
        if "ls-tree" in argv:
            out = "100644 blob aaa\tdocs/plan/rows/G1.1.md\n100644 blob bbb\tdocs/plan/rows/G1.2.md\n"
            return subprocess.CompletedProcess(argv, 0, out, "")
        text = b"---\nstate: OPEN\n---\nfirst\n"
        return subprocess.CompletedProcess(argv, 0, b"aaa blob %d\n%s\nbbb missing\n" % (len(text), text), b"")
    monkeypatch.setattr(fkproc, "run", run)
    assert slotfill._main_file_rows(tmp_path, slotfill.ROWS_REL) is None, "a plan with a row missing is never used"


def test_the_row_brief_warns_of_the_words_the_guard_refuses_in_a_branch_name():
    """2026-12-23: a finished repair stayed on no branch because its branch name held the word `clean`."""
    assert "none of the words clean, reset, rebase" in slotfill.BRIEF and "git commit --amend" in slotfill.BRIEF


def test_a_pass_reads_the_state_of_every_pull_request_in_one_question():
    """2026-12-23 22:44: 366 of 420 seconds of a pass were one `gh pr view` after another; job places stood empty."""
    lists, alone = [], []

    class Port:
        def pr_states(self): return lists.append(1) or {1: "OPEN", 2: "MERGED", 3: "CLOSED"}
        def pr_merged(self, n): return alone.append(n) or {"state": "OPEN"}
    P = Port()
    slotfill.round_begin()
    try:
        assert [slotfill.pr_state(P, n) for n in (1, 2, 3, 1)] == ["OPEN", "MERGED", "CLOSED", "OPEN"]
        assert slotfill.pr_state(P, 9) == "OPEN" and (lists, alone) == ([1], [9])       # 9 is not in the list: asked alone
    finally:
        slotfill.round_end()
    assert slotfill.pr_state(P, 1) == "OPEN" and (lists, alone) == ([1], [9, 1])        # outside a pass: only the one


def test_g17_107_a_done_with_no_pr_is_asked_of_main_once_even_when_the_row_cannot_be_written(env, tmp_path, monkeypatch):
    asked = []
    real = slotfill.evidence_holds
    monkeypatch.setattr(slotfill, "evidence_holds", lambda p, ev: asked.append(ev) or real(p, ev))
    monkeypatch.setattr(slotfill, "_mark_done", lambda *a, **k: False)
    env.main_says = "yes"
    _note_job(env, tmp_path, "ROWS: F4=done verified: merge commit abcdef1234 on main")
    keeper.tick(env, CFG, NOW + 600)
    keeper.tick(env, CFG, NOW + 900)
    assert len(asked) == 1


def test_a_row_is_held_by_a_running_job_whose_brief_names_it_even_when_the_title_does_not(env, tmp_path):
    env.led = {"T-x": ledger_row("T-x", "started", tmp_path / "row-F4.md", tmp_path, title="repair the pages")}
    keeper.tick(env, CFG, NOW)
    assert [b.name for b, _ in env.started] == ["row-F5.md"]


def test_a_try_stopped_from_outside_says_so_for_a_kind_with_its_own_model():
    row, text = {"what": "Fix the crash"}, "Fix the crash"
    d = _with_kind("python-fix", ["sonnet", "low"])
    m, e, why = slotfill.triage(row, text, 1, True, data=d, outside=1)[:3]
    assert (m, e) == ("sonnet", "low") and "outside cause" in why


GAP = "G11.45-memory-a-note-f7babb"


def _gap_env(env):
    env.status.write_text(STATUS.split("| E10")[0], encoding="utf-8")
    here = [{"row": GAP, "repo": "Fieldkit", "state": "OPEN", "n": 1, "what": "a note a fresh install would not have"}]
    env.plan_rows = lambda: list(here)


def test_a_gap_that_is_gone_gets_no_job(env):
    """2026-12-24: six paid jobs in 100 minutes for a gap whose repair was on main."""
    _gap_env(env)
    env.gaps_gone = lambda ids: [i for i in ids if i == GAP]
    keeper.tick(env, CFG, NOW)
    assert not env.started
    assert keeper.load_state()["slots_next"].startswith("no open row"), "2026-12-30: this one row rang the idle alarm"
    assert slotfill.only_outside({slotfill.WAITS_GAP_GONE: 1})


def test_a_gap_that_is_still_there_or_could_not_be_looked_at_gets_its_job(env):
    _gap_env(env)

    def broken(ids):
        raise OSError("the look failed")
    env.gaps_gone = broken
    keeper.tick(env, CFG, NOW)
    assert len(env.started) == 1


def test_the_look_is_not_run_when_no_gap_row_is_ready(env):
    asked = []
    env.gaps_gone = lambda ids: asked.append(ids) or []
    keeper.tick(env, CFG, NOW)
    assert env.started and not asked


def _answered_once(env, note):
    """F4 had its verify job J1; the job ended with no pull request and this note."""
    env.free = 3
    env.led["J1"] = {"status": "done", "at": "2026-12-24 14:46:21", "brief": "state/briefs/row-F4.md", "note": note}
    return {"F4": {"job": "J1", "tries": 1, "verify": 1.0}}


def _f4(env):
    return [b for b, _ in env.started if b.name == "row-F4.md"]


def test_a_row_whose_job_found_nothing_left_to_do_gets_no_second_paid_job(env):
    """2026-12-24: "already fixed on main" was answered five times, once every five minutes, and paid five times."""
    rows = _answered_once(env, "already fixed on main: rules/memory_trace.yaml line 111; no change needed")
    st = _run(env, rows, 60)
    st = _run(env, st["rows"], 360)
    assert not _f4(env)
    assert not [w for w in env.woken if "row F4 gets no new job" in w], "G19.232: no note to Zero is the release"


def test_g19_232_nothing_left_closes_with_proof_and_gets_one_job_a_day_without(env):
    assert "merge commit HASH on main" in slotfill.VERIFY_TEXT and "ROWS: ID=open:" in slotfill.VERIFY_TEXT
    rows = _answered_once(env, "already fixed on main; no change needed")
    st = _run(env, rows, 60)
    assert not _f4(env), "inside the day the answer holds"
    st["rows"]["F4"]["answered_at"] -= slotfill.AGAIN_AFTER_TRIES_S + 1
    _run(env, st["rows"], 120)
    assert _f4(env), "a day later the row gets one job with the verify sentence"


def test_an_answered_row_whose_text_changed_is_new_work(env):
    rows = _answered_once(env, "already fixed on main; no change needed")
    rows["F4"].update(answered_job="J1", answered_mark="the text as it was then")
    _run(env, rows, 60)
    assert _f4(env)


@pytest.mark.parametrize("note, blocked", [
    ("G19.252 stays PARTLY: verified, not complete", False),
    ("Result: G19.483 is not complete, and I changed nothing", False),
    ("G19.496 stays PARTLY (verify found it not complete; no code written)", False),
    ("G19.253 is still PARTLY on main, not DONE", False),
    ("G19.481 PARTLY: merged code and tests on main (cd7f8f7da)", False),
    ("F4 stays PARTLY: a Linux start is missing. No edit", True),
    ("G19.231 stays PARTLY: open items 7-9 need the installed keeper check and an owner inbox number", True),
    ("G19.165 PARTLY: round three merged on main; missing: public release containing it", True),
    ("push-gate-timeout", True)])
def test_g19_515_a_job_that_only_says_partly_and_names_no_block_did_not_block_its_row(note, blocked):
    """2026-12-28 14:08: eight of 22 "blocked" rows had a verify job that said "stays PARTLY" and stopped, as ordered."""
    t = {"status": "blocked", "brief": "row-F4.md", "note": note}
    assert bool(slotfill.said_blocked(("J", t), "F4")) is blocked
    assert slotfill.only_partly(note) is not blocked


def test_g19_515_nothing_left_on_a_row_with_open_steps_gets_one_more_job_with_the_steps(env):
    """2026-12-28 13:39: 4 of 8 places free; seven rows with OPEN steps waited on a job's "nothing left to do"."""
    body = "---\nstate: PARTLY\n---\nA thing.\n\nSteps\n1. DONE: code.\n2. OPEN: write the test.\n3. OPEN: the next public release carries it.\n"
    assert slotfill.row_of_text("G19.900", body)["open"] == ["2. OPEN: write the test."], "the release step is no work for a job"
    assert slotfill.row_of_text("G19.900", body.replace("2. OPEN", "2. DONE"))["open"] == []
    rows = _answered_once(env, "already fixed on main; no change needed")
    here = env.plan_rows()
    env.plan_rows = lambda: [dict(r, open=["2. OPEN: write the test."]) if r["row"] == "F4" else r for r in here]
    st = _run(env, rows, 60)
    assert len(_f4(env)) == 1 and "- 2. OPEN: write the test." in _f4(env)[0].read_text(encoding="utf-8")
    assert st["rows"]["F4"].get("open_mark"), "the mark outlives the start of the job"
    env.led["J2"] = dict(env.led["J1"], at="2026-12-24 15:10:00")
    st["rows"]["F4"].update(job="J2", verify=1.0)
    _run(env, st["rows"], 120)
    assert len(_f4(env)) == 1, "the same answer again waits: never job after job"


def test_a_job_that_says_the_row_is_still_open_answered_nothing(env):
    _run(env, _answered_once(env, "ROWS: F4=open"), 60)
    assert _f4(env)


@pytest.mark.parametrize("state, starts", [("CLOSED", True), ("MERGED", False)])
def test_nothing_left_said_about_a_request_that_was_closed_unmerged_is_no_answer(env, state, starts):
    """2026-12-24: "nothing left to do" was said about the row's pull request, not about main. Closed without a merge,
    the row is work again; merged, the answer holds. 2026-12-27: the proof row of this rule had no test of its own and
    survived on main once the note to Zero that caught it by chance was gone (proofs run 52155039126)."""
    rows = _answered_once(env, "already fixed in the pull request; no change needed")
    env.led["J0"] = {"status": "done", "at": "2026-12-24 13:10:00", "brief": "state/briefs/row-F4.md",
                     "pr": "https://github.com/o/r/pull/77", "note": "ROWS: F4=done:77"}
    env.merged = {77: {"merged": state == "MERGED", "state": state, "sha": ""}}
    _run(env, rows, 60)
    assert bool(_f4(env)) is starts


def test_a_master_plan_file_that_is_gone_is_said_even_when_rows_were_read(tmp_path):
    rows = [{"row": "F1", "what": "a row read from the files", "state": "OPEN"}]
    gone = tmp_path / "moved" / "plan.md"
    say = slotfill.plan_problem(str(gone), rows)
    assert say.startswith("the master plan file is missing or moved") and str(gone) in say
    here = tmp_path / "plan.md"
    here.write_text("x", encoding="utf-8")
    assert slotfill.plan_problem(str(here), rows) == ""
    assert slotfill.plan_problem(str(here), []).startswith("no plan row could be read")


def test_g19_310_the_reason_no_job_can_start_is_shown_whole():
    why = " ".join(["word"] * 70) + " lastword"
    assert len(why) > 300
    assert slotfill.next_words(False, why, [], 3).endswith("lastword")


def test_g19_241_a_green_run_or_a_commit_on_main_frees_the_row(env):
    env.run_state = lambda n: {"52075470004": "success", "52075470005": "failure"}.get(n, "")
    env.main_says = "yes"
    assert slotfill.released(env, "F4", "waits for run 52075470004") == "run 52075470004 is green"
    assert slotfill.released(env, "F4", "waits for run 52075470005") == "", "a red run keeps the row"
    assert slotfill.released(env, "F4", "fixed in abcdef1") == "commit abcdef1 is on main"
    env.main_says = "no"
    assert slotfill.released(env, "F4", "fixed in abcdef1") == "", "not on main: the row waits"


def test_g19_246_a_repeated_idle_note_runs_the_alarm_ladder_and_a_working_pool_closes_it(env, monkeypatch):
    from fieldkit.github import alarmladder
    seen, closed = [], []
    monkeypatch.setattr(alarmladder, "tick", lambda alarms, now, say, add, d=None, cfg=None, **more: seen.append(dict(alarms)))
    monkeypatch.setattr(alarmladder, "cleared", lambda cause, now, d=None: closed.append(cause))
    env.wake_zero = lambda text: None
    st, ctx = {}, {"now": NOW, "led": env.led}
    slotfill._idle(env, st, ctx)
    assert seen and list(seen[0]) == ["slots-idle"], "the note repeats, so its next step (the ladder) runs with it"
    slotfill._idle_over(st, ctx)
    assert closed == ["slots-idle"] and "slots_idle" not in st, "a pool that works closes the alarm"


def test_g19_265_the_keeper_answers_a_read_the_job_asked_for(tmp_path):
    from fieldkit.lifecycle import needs
    (tmp_path / "needs.txt").write_text("noise\nneed: run 7\nneed: pull request 9\nneed: run 7\n", encoding="utf-8")
    asked = []

    def ask(kind, n):
        asked.append((kind, n))
        return {"state": "MERGED"} if kind == "pull request" else None
    assert needs.answer_folder(tmp_path, ask) == 2 and needs.answer_folder(tmp_path, ask) == 0
    assert asked == [("run", "7"), ("pull request", "9")]
    out = (tmp_path / "needs-answers.txt").read_text(encoding="utf-8")
    assert 'pull request 9 = {"state": "MERGED"}' in out and "run 7 = unreadable" in out


def test_g19_456_a_hold_inside_the_slot_fill_rule_says_its_reason(monkeypatch):
    """Each early return of the rule (queue first, queue start took a place) writes why into slots_next."""
    class P:
        def __init__(self, queue):
            self.q = queue

        def queue(self, f):
            return self.q

    for queue, actions, want in ((["a.md"], [], slotfill.HELD_FOR_QUEUE),
                                 ([], [{"rule": "queue_start", "ok": True}], slotfill.HELD_FOR_QUEUE_START)):
        st = {"queue": {}, "done": {}}
        assert slotfill.rule_slot_fill(P(queue), {}, st, {"actions": actions, "led": {}}) == []
        assert st["slots_next"] == want

def test_g19_231_an_answered_inbox_item_in_the_reason_frees_the_row():
    """G19.231 (8): "blocked: inbox 649" ends when the owner approved or closed item 649."""
    class P:
        answered = {"649"}
        def inbox_answered(self, n): return n in self.answered
        def pr_merged(self, n): return {"state": "OPEN"}
        def on_main(self, commit="", paths=()): return "no"
    assert "inbox item 649" in slotfill.released(P(), "G1.1", "waits for inbox 649")
    assert slotfill.released(P(), "G1.1", "waits for inbox 650") == ""


def test_g19_527_the_idle_line_says_who_a_blocked_row_waits_for():
    class P:
        def plan_rows(self):
            return [{"row": n, "state": "PARTLY", "what": "x"} for n in ("A1", "A2", "A3", "A4", "A5")]
    why = {"A1": "owner-inbox-722", "A2": "waits for a public release carrying PR 3814", "A5": "owner-decision",
           "A3": "waits for run 52155039126 (green proofs run on main)", "A4": "needs-windows-run"}
    st = {"slot_waits": {n: slotfill.WAITS_BLOCKED for n in why}, "rows": {n: {"blocked_why": w} for n, w in why.items()}}
    msg = slotfill.idle_reasons(P(), st, {"led": {}, "now": 0})
    assert msg.startswith("2 blocked, said twice: waits for the owner"), msg
    assert "1 blocked, said twice: waits for the public release" in msg
    assert "1 blocked, said twice: waits for a green proofs run on main" in msg
    assert f"1 {slotfill.WAITS_BLOCKED}" in msg, "a reason that names no door keeps the old words"
    assert slotfill.blocked_on("") == slotfill.blocked_on(None) == slotfill.WAITS_BLOCKED


def test_g19_527_step3_rows_waiting_only_outside_raise_no_idle_alarm():
    class P:
        def plan_rows(self):
            return [{"row": n, "state": "PARTLY", "what": "x"} for n in ("A1", "A2")]
    def counts(why):
        st = {"slot_waits": {n: slotfill.WAITS_BLOCKED for n in why}, "rows": {n: {"blocked_why": w} for n, w in why.items()}}
        return (slotfill.idle_reasons(P(), st, {"led": {}, "now": 0}), st["idle_counts"])[1]
    assert slotfill.only_outside(counts({"A1": "owner-inbox-1", "A2": "waits for a public release"}))
    assert not slotfill.only_outside(counts({"A1": "owner-inbox-1", "A2": "needs-windows-run"}))
    assert not slotfill.only_outside({})


def test_the_idle_alarm_is_quiet_when_every_row_waits_behind_a_door_of_its_own():
    """2026-12-30 08:02 and 09:07: it rang while each row waited for the release, a day, a merge or its running job, and
    called seven finished rows that wait for the release "all tries used"."""
    rows = [{"row": "A1", "state": "PARTLY", "what": "x", "waits": "release"},
            {"row": "A2", "state": "PARTLY", "what": "x"}, {"row": "A3", "state": "PARTLY", "what": "x"},
            {"row": "A4", "state": "PARTLY", "what": "x", "waits": "2099-12-31"}]

    class P:
        def plan_rows(self):
            return rows
    st = {"slot_waits": {"A2": f"{slotfill.WAITS_MERGE} (pull request 4719)", "A3": f"{slotfill.WAITS_RUNNING}: T-1"},
          "rows": {"A1": {"tries": slotfill.MAX_TRIES}, "A4": {"tries": slotfill.MAX_TRIES}}}
    msg = slotfill.idle_reasons(P(), st, {"led": {}, "now": NOW})
    assert "tries" not in msg and "public release" in msg and "2099-12-31" in msg, msg
    assert f"1 {slotfill.WAITS_MERGE}" in msg and "4719" not in msg
    assert slotfill.only_outside(st["idle_counts"])
    st["slot_waits"]["A1"] = slotfill.WAITS_BLOCKED                 # 12:17: an old note hid the release its file names
    assert "blocked" not in slotfill.idle_reasons(P(), st, {"led": {}, "now": NOW}) and slotfill.only_outside(st["idle_counts"])
    rows.append({"row": "A5", "state": "PARTLY", "what": "x"})     # one row nobody can explain: the alarm rings
    slotfill.idle_reasons(P(), st, {"led": {}, "now": NOW})
    assert not slotfill.only_outside(st["idle_counts"])


def test_g19_553_a_published_release_or_a_closed_request_frees_the_row(env):
    env.published_releases = lambda: ["v0.12.4", "v0.12.3"]
    env.merged = {90: {"merged": False, "state": "CLOSED", "sha": ""}}
    assert slotfill.released(env, "F4", "waits for release 0.12.4") == "release 0.12.4 is published"
    assert slotfill.released(env, "F4", "waits for v0.12.5") == "", "not published yet"
    assert slotfill.released(env, "F4", "waits for pull request 90") == "pull request 90 is closed"
    mine = {"blocked_open": False, "blocked_why": "waits for release 0.12.4", "blocked_n": 2, "blocked_at": NOW, "at": NOW}
    assert "published" in slotfill._look_again(env, {"row": "F4"}, mine, NOW), "read even when open was false at the block"


def test_g19_548_a_refused_group_is_asked_again_row_by_row(env):
    """Step 4: any refusal of the job start (lint, model, parked) that the group-wide check did not foresee is asked again per row."""
    rows = "".join(f"| R{i} | Fieldkit | TODO | {i} | Row number {i} of the plan |\n" for i in range(1, 6))
    env.status.write_text(STATUS.split("| E10")[0] + rows, encoding="utf-8")
    env.free = 2
    real, asked = env.start, []

    def start(brief, **kw):
        if Path(brief).name.count("-R") > 1:               # a group brief names several rows
            asked.append(Path(brief).name)
            raise ValueError("brief refused because of R2")
        return real(brief, **kw)
    env.start = start
    cfg = {**CFG, "rules": {**CFG["rules"], "slot_fill": {"enabled": True, "rows_per_job": 3}}}
    keeper.tick(env, cfg, NOW)
    assert asked, "the case is there: a group brief was refused"
    assert [b.name for b, _ in env.started] == ["row-R1.md", "row-R2.md"], "the refused group is split; its rows start alone"


def test_a_finished_plan_raises_no_idle_alarm_and_an_unread_one_still_does():
    """2026-12-30 14:26 and 15:30: 0 rows open, and the keeper told Zero to fill the slots, once an hour."""
    def quiet(states):
        class P:
            def plan_rows(self):
                return [{"row": f"A{i}", "state": s, "what": "x"} for i, s in enumerate(states)]
        return slotfill._quiet(P(), {}, {"led": {}, "now": NOW}, 3600)
    assert quiet(["DONE", "PARKED"])
    assert not quiet(["DONE", "TODO"])
    assert not quiet(["DONE", "OWNER"]), "a row that waits for the owner is not finished"
    assert not quiet([])
