"""G19.132: a MERGED pull request is asked of GitHub once, then kept on the row; later rounds ask nothing."""
from fieldkit.lifecycle import slotfill


class P:
    def __init__(self):
        self.asked = 0

    def pr_merged(self, n):
        self.asked += 1
        return {"merged": True, "state": "MERGED", "sha": "abc12345", "text": "G19.132 fix"}


def test_merged_answer_is_asked_once_across_rounds(monkeypatch):
    monkeypatch.setattr(slotfill, "_states", lambda p: {})
    monkeypatch.setattr("fieldkit.lifecycle.rowproof.judged", lambda p, row, m: m)
    p, rec = P(), {}
    first = slotfill._judged_once(p, "G19.132", rec, "7")
    assert first["merged"] and p.asked == 1 and rec["merged_pr"]["n"] == "7"
    again = slotfill._judged_once(p, "G19.132", rec, "7")
    assert again["sha"] == "abc12345" and p.asked == 1


def test_open_answer_is_asked_again(monkeypatch):
    monkeypatch.setattr(slotfill, "_states", lambda p: {})
    monkeypatch.setattr("fieldkit.lifecycle.rowproof.judged", lambda p, row, m: m)
    p = P()
    p.pr_merged = lambda n: {"merged": False, "state": "OPEN"}
    rec = {}
    slotfill._judged_once(p, "R", rec, "7")
    assert "merged_pr" not in rec
