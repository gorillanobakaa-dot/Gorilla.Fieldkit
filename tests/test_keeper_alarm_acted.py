"""G19.239: an empty-places alarm that stood an hour with no job started writes one repair row, never a second."""
from fieldkit.lifecycle import keeper


def test_g19_239_alarm_said_for_an_hour_with_no_job_writes_one_repair_row(tmp_path, monkeypatch):
    monkeypatch.setattr("fieldkit.core.settings.state_root", lambda root=None: tmp_path)
    f = tmp_path / "state" / "gaps" / "rows" / "G11.45-slots-unacted.md"
    st = {"slots_empty_since": 1000.0}
    assert not keeper.alarm_unacted(st, {"now": 1000.0 + 3599})
    assert not f.exists()
    assert keeper.alarm_unacted(st, {"now": 1000.0 + 3600})
    assert keeper.write_unacted_row("SLOTS EMPTY: test", 4600.0) is True
    assert f.is_file() and "SLOTS EMPTY: test" in f.read_text(encoding="utf-8")
    assert keeper.write_unacted_row("SLOTS EMPTY: test", 8200.0) is False
    assert len(list(f.parent.glob("*.md"))) == 1
