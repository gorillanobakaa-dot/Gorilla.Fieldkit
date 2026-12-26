"""G19.170: a second round reads its reason first and continues on the first round's branch."""
from fieldkit.lifecycle import tasks


def test_again_text_puts_reason_and_branch_first():
    t = tasks.again_text("BODY", "five mistakes", {"branch": "feat/x", "pr": "3362"})
    first = t.splitlines()[:2]
    assert "five mistakes" in first[0]
    assert "feat/x" in first[1] and "3362" in first[1] and "no second pull request" in first[1]
    assert t.rstrip().endswith("BODY")


def test_again_text_without_old_branch_still_has_reason():
    assert tasks.again_text("B", "why now", None).startswith("SECOND ROUND. Reason it was sent back: why now")


def test_again_origin_takes_newest_with_branch():
    led = {"a": {"hash": "h", "branch": "b1", "at": "2026-12-26 01:00:00"},
           "b": {"hash": "h", "branch": "b2", "at": "2026-12-26 02:00:00"},
           "c": {"hash": "h", "branch": "", "at": "2026-12-26 03:00:00"},
           "d": {"hash": "z", "branch": "b9", "at": "2026-12-26 04:00:00"}}
    assert tasks.again_origin("h", "", led)["branch"] == "b2"
    assert tasks.again_origin("none", "", led) is None


def test_again_branch_checks_out_the_first_branch(monkeypatch):
    from fieldkit.lifecycle import worktrees
    calls = []
    monkeypatch.setattr(worktrees, "_git", lambda wt, *a, **k: (calls.append(a), (0, ""))[1])
    assert tasks.again_branch("wt", "feat/x") == ""
    assert calls[1][:3] == ("checkout", "-B", "feat/x")


def test_again_branch_says_one_line_when_unusable(monkeypatch):
    from fieldkit.lifecycle import worktrees
    monkeypatch.setattr(worktrees, "_git", lambda wt, *a, **k: (1, "no such ref"))
    why = tasks.again_branch("wt", "feat/x")
    assert "\n" not in why and "feat/x" in why and "starts from main" in why


def test_a_second_round_opens_no_second_pull_request(monkeypatch):
    """The order names the first round's pull request and forbids a new one, and the folder stands on the first branch,
    so the push of round two goes to that branch and its open request."""
    from fieldkit.lifecycle import worktrees
    prev = {"branch": "feat/x", "pr": "3362", "hash": "h", "at": "2026-12-26 01:00:00"}
    monkeypatch.setattr(tasks, "ledger", lambda: {"T-1": prev})
    text, found = tasks.again_apply("BODY", "five mistakes", "h", "")
    assert found is prev
    assert "push to pull request 3362" in text and "Open no second pull request" in text
    calls = []
    monkeypatch.setattr(worktrees, "_git", lambda wt, *a, **k: (calls.append(a), (0, ""))[1])
    rec = {}
    tasks.again_start(rec, "wt", found)
    assert ("checkout", "-B", "feat/x", "FETCH_HEAD") in calls and "again_branch_why" not in rec
