from fieldkit.lifecycle import rowproof, slotfill


def test_left_partly_asks_git_once_per_row_in_a_round(monkeypatch):
    calls = []

    def fake(repo, row, sha, run):
        calls.append(row)
        return True

    monkeypatch.setattr(rowproof, "_left_partly", fake)
    monkeypatch.setattr(slotfill, "_ROUND", {})
    assert rowproof.left_partly("r", "G1", "abc") is True
    assert rowproof.left_partly("r", "G1", "abc") is True
    assert calls == ["G1"]
    slotfill.round_changed([{"ok": True}])
    rowproof.left_partly("r", "G1", "abc")
    assert calls == ["G1", "G1"]


def test_left_partly_false_is_kept_and_none_is_not(monkeypatch):
    seq = iter([False, None, None])
    calls = []
    monkeypatch.setattr(rowproof, "_left_partly", lambda *a: calls.append(1) or next(seq))
    monkeypatch.setattr(slotfill, "_ROUND", {})
    assert rowproof.left_partly("r", "A", "s") is False
    assert rowproof.left_partly("r", "A", "s") is False
    assert rowproof.left_partly("r", "B", "s") is None
    assert rowproof.left_partly("r", "B", "s") is None
    assert len(calls) == 3
