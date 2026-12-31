"""The keeper's state holds no mark about a thing that has ended (2026-12-30: 6,611 marks, 1.6 MB, read at every round)."""
import json

import pytest
from test_lifecycle_keeper import NOW, ledger_row
from test_slotfill import CFG, SlotFake

from fieldkit.lifecycle import forget, keeper

HERE, GONE = "a" * 40, "b" * 40
RUNS, OVER = "T-20261230-100000-aaaaaa", "T-20261201-100000-bbbbbb"
LONG_AGO, NOW_ISH = NOW - 9 * forget.DAY, NOW - 60
PRS = [{"headRefOid": HERE}]


def _left(done, led=None, prs=PRS, **kw):
    st = {"done": dict(done), "own": {}}
    forget.ended(st, {RUNS: {}} if led is None else led, prs, NOW, **kw)
    return set(st["done"])


def test_a_mark_goes_with_its_commit_and_never_before():
    marks = {f"counted:fix/a:{HERE}": LONG_AGO, f"counted:fix/b:{GONE}": LONG_AGO, f"ready:7:{GONE}": NOW_ISH}
    assert _left(marks) == {f"counted:fix/a:{HERE}", f"ready:7:{GONE}"}, "an open one stays, a new one stays"
    assert _left(marks, unread=("gh unreadable", False)) == set(marks), "a list that was not read proves nothing"
    assert _left(marks, unread=("", True)) == set(marks), "nor does one that was cut"
    assert _left({f"fix:x:{GONE}": "2020-01-01 10:00:00"}) == set(), "the time is read as text too"


def test_a_mark_goes_with_its_job_and_never_on_an_empty_list():
    marks = {f"restart:{RUNS}": LONG_AGO, f"truth:{OVER}:nopr": NOW_ISH}
    assert _left(marks) == {f"restart:{RUNS}"}
    assert _left(marks, led={}) == set(marks)


def test_an_old_target_goes_and_what_has_no_end_stays():
    marks = {"installed:014320ce68:True": LONG_AGO, "installed:df70f425bd:True": NOW_ISH, "approved:758": LONG_AGO,
             "tidy_status_at": LONG_AGO, "unpriced_said": {}}
    assert _left(marks) == set(marks) - {"installed:014320ce68:True"}


def test_a_job_this_round_started_is_counted_by_the_daily_limit():
    """The job list was read before the start, so the new job is not in it (2026-12-31: three jobs, none counted)."""
    st = {"own": {OVER: {"rule": "wake", "at": NOW_ISH}, "T-20261130-100000-cccccc": {"rule": "wake", "at": LONG_AGO}}}
    forget.ended(st, {RUNS: {}}, PRS, NOW)
    assert set(st["own"]) == {OVER}


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "k"))
    monkeypatch.setenv("FIELDKIT_KEEPER_NO_SCHEDULE", "1")
    fake = SlotFake(tmp_path)
    fake.repo, fake.slot = str(tmp_path), False
    fake.led = {RUNS: ledger_row(RUNS, "done", tmp_path / "b.md", tmp_path)}
    return fake


@pytest.mark.usefixtures("loop_parts_empty")
def test_a_round_writes_a_state_with_no_ended_job(world):
    st = keeper.load_state()
    st["own"] = {f"T-20261201-{i:06d}-bbbbbb": {"at": LONG_AGO} for i in range(3000)}
    st["done"] = {f"restart:{OVER}": "2026-12-01 10:00:00"}
    keeper.save_state(st)
    keeper.tick(world, CFG, NOW)
    after = json.loads(keeper._state_path().read_text(encoding="utf-8"))
    assert after["own"] == {} and f"restart:{OVER}" not in after["done"]
