"""P140: `capture status` holds the live store (journal + index) against budget.yaml hot_bytes and counts torn rows."""
from fieldkit.capture import cli, store as st


def test_store_size_flags_a_live_store_past_its_budget_and_counts_torn_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(st, "budget", lambda: {"hot_bytes": 100, "segment_bytes": 50})
    (tmp_path / "journal.jsonl").write_bytes(b"x" * 60)
    (tmp_path / "index.json").write_bytes(b"y" * 30)
    (tmp_path / "segments").mkdir()
    (tmp_path / "segments" / "seg-1.jsonl.gz").write_bytes(b"z" * 7)
    (tmp_path / "spool.bad").write_bytes(b"torn1\ntorn2\n")
    s = cli.store_size(tmp_path)
    assert (s["hot_bytes"], s["over"], s["sealed_bytes"], s["torn_rows"]) == (90, False, 7, 2)
    (tmp_path / "index.json").write_bytes(b"y" * 41)
    assert cli.store_size(tmp_path)["over"] is True


def test_an_empty_store_is_within_budget(tmp_path):
    s = cli.store_size(tmp_path)
    assert s["hot_bytes"] == 0 and s["over"] is False and s["torn_rows"] == 0
