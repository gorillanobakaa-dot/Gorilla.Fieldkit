"""W3: a free job slot with open plan rows is filled by the keeper with no model; the plan flips by itself on merge."""
import pytest
from test_lifecycle_keeper import NOW, Fake, ledger_row

from fieldkit.lifecycle import keeper, slotfill

CFG = {"every_min": 5, "hours": 24, "rules": {
    "queue_start": {"enabled": True, "file": "q"}, "slot_fill": {"enabled": True}, "plan_flip": {"enabled": True}}}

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

    def plan_files(self): return str(self.master), str(self.status)
    def plan_rows(self): return slotfill.open_rows(self.status.read_text(encoding="utf-8"))
    def plan_row_text(self, row): return "| F4 | One home | TODO |"

    def write_brief(self, name, text):
        p = self.master.parent / name
        p.write_text(text, encoding="utf-8")
        return p

    def pr_merged(self, n): return self.merged.get(n, {"merged": False, "sha": ""})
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
    env.merged = {77: {"merged": True, "sha": "abcdef1234567"}}
    keeper.tick(env, CFG, NOW + 300)
    plan = env.master.read_text(encoding="utf-8")
    assert "| F4 | One home | DONE: PR 77 (merge abcdef12), NOT verified until released |" in plan
    assert "| F5 | Run each | STARTED |" in plan, "other rows are untouched"
    st = env.status.read_text(encoding="utf-8")
    assert "| F4 |" not in st
    assert "original plan (stages A-F): 2 left" in st and "added (stage G): 1 left" in st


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
    assert "1. b.md" in out and "a.md" not in out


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
    assert [b.name for b, _ in env.started][:2] == ["row-F5.md", "row-F4.md"]


def test_an_empty_pool_with_open_rows_wakes_zero_again_every_hour_and_retries_a_failed_note(env):
    """P112: one missed note must not leave the pool empty for hours."""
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
