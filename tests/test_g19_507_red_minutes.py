from fieldkit.method import batch


def test_green_member_minutes_from_red_to_merge():
    rows = [
        {"kind": "opened", "pr": 10, "members": [1, 2], "at": "2026-12-28 10:00:00"},
        {"kind": "ci", "pr": 10, "state": "red", "at": "2026-12-28 10:31:00"},
        {"kind": "opened", "pr": 11, "members": [1], "at": "2026-12-28 10:40:00"},
        {"kind": "merged", "pr": 11, "members": [1], "at": "2026-12-28 11:17:00"},
    ]
    assert rows[1]["state"] == "red"            # the case is there
    assert batch.red_to_merge_minutes(rows) == [(1, 46.0)]


def test_no_red_no_minutes():
    rows = [{"kind": "opened", "pr": 10, "members": [1], "at": "2026-12-28 10:00:00"},
            {"kind": "merged", "pr": 10, "members": [1], "at": "2026-12-28 10:20:00"}]
    assert batch.red_to_merge_minutes(rows) == []


def test_minutes_verb_prints_the_median(tmp_path, monkeypatch, capsys):
    rows = [
        {"kind": "opened", "pr": 10, "members": [1], "at": "2026-12-28 10:00:00"},
        {"kind": "ci", "pr": 10, "state": "red", "at": "2026-12-28 10:30:00"},
        {"kind": "merged", "pr": 11, "members": [1], "at": "2026-12-28 11:00:00"},
    ]
    monkeypatch.setattr(batch, "read_journal", lambda repo, last=0, kinds=(): rows)
    assert batch.main(["minutes", "--repo", str(tmp_path)]) == 0
    assert "median 30.0 min" in capsys.readouterr().out
