"""2026-12-30: the empty-places alarm wrote itself down as an open row, counted it as work, and kept itself alive over a
finished plan: six paid jobs. Its own row is never the work it asks for, and the row ends with the alarm."""
from fieldkit.lifecycle import keeper, slotfill

NOW = 1_800_000_000.0
STUCK = "slot_fill cannot start a row: all 2 open row(s) wait (closed, refused, tries used or running)"


class Pool:
    def __init__(self, rows):
        self.rows = rows

    def free_slots(self, led):
        return 2

    def plan_rows(self):
        return [{"row": r, "state": "OPEN", "what": "x"} for r in self.rows]


def _look(rows, waits):
    ctx = {"led": {}, "now": NOW, "wake": [], "ci": lambda sha: ("green", ""), "prs": []}
    st = {"slots_empty_since": NOW - 7200, "slots_next": STUCK, "slot_waits": waits}
    keeper.slots_alarm(Pool(rows), {}, st, ctx)
    keeper.act_on_unacted_alarm(st, ctx)
    return keeper.slots_alarm_text()


def _homes(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "keeper"))
    (tmp_path / "keeper").mkdir()
    monkeypatch.setattr("fieldkit.core.settings.state_root", lambda root=None: tmp_path)
    return tmp_path / "state" / "gaps" / "rows" / f"{slotfill.ALARM_ROW}.md"


def test_the_alarm_does_not_live_on_its_own_row(tmp_path, monkeypatch):
    row = _homes(tmp_path, monkeypatch)
    gone = {"G11.45-memory-x": slotfill.WAITS_GAP_GONE}
    assert "1 open row(s)" in _look(["G1.1", slotfill.ALARM_ROW], {}), "a real row that cannot start is an alarm"
    assert row.is_file(), "it stood two hours: one repair row"
    assert _look(["G11.45-memory-x", slotfill.ALARM_ROW], gone) == "", "only its own row is left: no alarm"
    assert not row.exists(), "the row ends with the alarm, so no job is paid for it"


def test_the_idle_words_leave_the_alarm_row_out(tmp_path, monkeypatch):
    _homes(tmp_path, monkeypatch)
    st = {"slot_waits": {"G11.45-memory-x": slotfill.WAITS_GAP_GONE}}
    slotfill.idle_reasons(Pool(["G11.45-memory-x", slotfill.ALARM_ROW]), st, {"led": {}, "now": NOW})
    assert st["idle_counts"] == {slotfill.WAITS_GAP_GONE: 1} and slotfill.only_outside(st["idle_counts"])
