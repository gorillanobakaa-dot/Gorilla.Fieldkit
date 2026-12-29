"""G19.556: a free place starts a used-up row again at once when something changed since its LAST try, and never before.
Every test goes through the slot-fill rule (keeper.tick): a free place, a start, and the head the start recorded."""
import json

import pytest
from test_slotfill import CFG, NOW, STATUS, SlotFake, _f4_jobs, _real_ledger

from fieldkit.lifecycle import keeper, slotfill

pytestmark = pytest.mark.usefixtures("loop_parts_empty")

ONLY_F4 = STATUS.replace("| F5 | Fieldkit | STARTED |", "| F5 | Fieldkit | OWNER |")
UNCHANGED = "tried 4 times; main has not changed since; next look when main moves"


class HeadFake(SlotFake):
    head = "aaaa1111bbbb"

    def main_head(self):
        return self.head


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "k"))
    monkeypatch.setenv("FIELDKIT_KEEPER_NO_SCHEDULE", "1")
    monkeypatch.setattr(keeper, "_pause", lambda: None)
    fake = HeadFake(tmp_path)
    fake.free = 20                                   # places are never the reason below
    fake.status.write_text(ONLY_F4, encoding="utf-8")
    _real_ledger(fake)                               # a started job stands in the ledger, so one pass never starts it twice
    return fake


def _mark(env):
    return slotfill.row_mark(env, next(r for r in env.plan_rows() if r["row"] == "F4"))


def _used_up(env, **kw):
    """Row F4 used its four tries; the last one started from the head and the text of now."""
    keeper.save_state({"rows": {"F4": {"tries": slotfill.MAX_TRIES, "at": NOW - 100, "look_head": env.head,
                                       "try_mark": _mark(env), **kw}}})


def _blocked(env, why):
    _used_up(env, blocked_why=why, blocked_mark=_mark(env), blocked_open=True, blocked_n=2, blocked_at=NOW - 50)


def _row():
    return keeper.load_state()["rows"]["F4"]


def _wait():
    return keeper.load_state()["slot_waits"].get("F4", "")


def _journal():
    log = keeper.state_dir() / "keeper.jsonl"
    lines = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    return [x["what"] for x in lines if x["key"] == "again-after-tries"]


def test_main_moved_starts_the_row_journals_once_and_records_the_head(env):
    _used_up(env)
    env.head = "cccc2222dddd"
    keeper.tick(env, CFG, NOW)
    assert [b.name for b, _ in env.started] == ["row-F4.md"]
    assert _journal() == ["row F4: main moved; main aaaa1111bbbb -> cccc2222dddd; started again"]
    assert _row()["look_head"] == "cccc2222dddd" and _row()["tries"] == slotfill.MAX_TRIES   # ONE more try, not four


def test_main_not_moved_starts_nothing_and_says_why(env):
    _used_up(env)
    keeper.tick(env, CFG, NOW)
    assert env.started == [] and _journal() == [] and _row()["tries"] == slotfill.MAX_TRIES
    assert _wait() == UNCHANGED
    keeper.tick(env, CFG, NOW + 2 * slotfill.AGAIN_AFTER_TRIES_S)
    assert env.started == [] and _wait() == UNCHANGED, "a day alone changes nothing: no try is burnt"


def test_main_moving_during_the_four_tries_gives_no_tries_back_once_it_stands_still(env):
    """The head of the last RESTART is not the head of the last TRY."""
    _used_up(env)
    moves = slotfill.MOVED_A_DAY - 1   # each move of main gives ONE more try; the day's last one is kept for the end
    for n in range(moves):
        env.head = f"head{n}0000000"
        keeper.tick(env, CFG, NOW + 300 * n)
        job = _f4_jobs(env)[-1]
        env.led[job] = {**env.led[job], "status": "failed", "note": "tests red, my bug"}
        assert len(env.started) == n + 1 and _row()["look_head"] == env.head
    keeper.tick(env, CFG, NOW + 3000)
    assert len(env.started) == moves and _wait() == UNCHANGED
    env.head = "moved9999999"
    keeper.tick(env, CFG, NOW + 3300)
    assert len(env.started) == moves + 1
    assert _journal()[-1] == f"row F4: main moved; main head{moves - 1}0000000 -> moved9999999; started again"


def test_an_unreadable_head_never_replaces_the_recorded_one(env):
    keeper.save_state({"rows": {"F4": {"tries": 1, "at": NOW - 100, "look_head": "aaaa1111bbbb"}}})
    env.head = ""
    keeper.tick(env, CFG, NOW)
    assert len(env.started) == 1 and _row()["look_head"] == "aaaa1111bbbb"


def test_a_refused_start_is_not_journaled(env):
    _used_up(env)
    env.head = "cccc2222dddd"

    def refuse(brief, **kw):
        raise ValueError("no")
    env.start = refuse
    keeper.tick(env, CFG, NOW)
    assert _journal() == [] and _row()["look_head"] == "aaaa1111bbbb", "no start: the last try is still the old one"


def test_a_row_dropped_before_its_start_leaves_the_idle_alarm_and_is_journaled_when_it_starts(env, monkeypatch):
    _used_up(env)
    env.head = "cccc2222dddd"
    with monkeypatch.context() as m:
        m.setattr(slotfill, "_gaps_still_there", lambda p, ready, waits: [])
        keeper.tick(env, CFG, NOW)
    assert env.started == [] and _journal() == [] and any("SLOTS IDLE" in w for w in env.woken)
    keeper.tick(env, CFG, NOW + 300)
    assert len(env.started) == 1 and len(_journal()) == 1 and "aaaa1111bbbb -> cccc2222dddd" in _journal()[0]


def test_a_changed_text_starts_the_row_and_the_journal_names_the_cause(env):
    _used_up(env)
    env.status.write_text(ONLY_F4.replace("One home for each", "One new home for each"), encoding="utf-8")
    keeper.tick(env, CFG, NOW)
    assert len(env.started) == 1 and len(_journal()) == 1 and "the row's text changed" in _journal()[0]


@pytest.mark.parametrize("why,door", [("waits for release 0.12.4", "the public release"), ("owner-command", "the owner"),
                                      ("needs 200 records", "a records count")])
def test_a_row_that_waits_for_an_outside_door_is_not_started_and_says_so(env, why, door):
    _blocked(env, why)
    env.head = "cccc2222dddd"
    keeper.tick(env, CFG, NOW)
    assert env.started == [] and _wait() == f"every try used: waits for {door}"


def test_a_published_release_starts_the_row_that_waited_for_it(env):
    _blocked(env, "waits for release 0.12.4")
    env.published_releases = lambda: ["v0.12.4"]
    keeper.tick(env, CFG, NOW)
    assert len(env.started) == 1 and "release 0.12.4 is published" in _journal()[0]


def test_a_text_changed_after_the_block_starts_the_row(env):
    _blocked(env, "owner-command")
    env.status.write_text(ONLY_F4.replace("One home for each", "One new home for each"), encoding="utf-8")
    keeper.tick(env, CFG, NOW)
    assert len(env.started) == 1, "the old reason was said about the old text"


def test_main_moved_gives_one_try_and_the_days_count(env):
    _used_up(env)
    env.head = "cccc2222dddd"
    keeper.tick(env, CFG, NOW)
    assert _row()["tries"] == slotfill.MAX_TRIES and _row()["moved_n"] == 1


def test_main_moved_three_times_today_starts_nothing_more(env):
    import time
    _used_up(env, moved_n=slotfill.MOVED_A_DAY, moved_day=time.strftime("%Y-%m-%d", time.localtime(NOW)))
    env.head = "cccc2222dddd"
    keeper.tick(env, CFG, NOW)
    assert env.started == [] and _wait() == slotfill.MOVED_SPENT


def test_yesterdays_count_does_not_hold_the_row_today(env):
    _used_up(env, moved_n=slotfill.MOVED_A_DAY, moved_day="2000-01-01")
    env.head = "cccc2222dddd"
    keeper.tick(env, CFG, NOW)
    assert [b.name for b, _ in env.started] == ["row-F4.md"] and _row()["moved_n"] == 1
