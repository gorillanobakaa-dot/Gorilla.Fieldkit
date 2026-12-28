"""G19.508: the keeper's ready_done hands the round's list row to train.ready: no `gh pr view` per pull request."""


def test_ready_uses_the_known_row_and_asks_github_nothing():
    from fieldkit.method import train

    class GH:
        def pr(self, n):
            raise AssertionError("gh pr view must not be asked")

        def comment(self, n, body):
            return True, ""

    row = {"headRefName": "feat/a", "headRefOid": "a" * 40, "state": "OPEN"}
    seen = {}
    orig = train._final
    train._final = lambda n, gh, rep, why: seen.update(rep=rep) or {"ok": True}
    try:
        r = train.ready(None, 7, GH(), remote=True, known=row)
    finally:
        train._final = orig
    assert r["ok"] and seen["rep"]["head"] == "a" * 40


def test_ready_without_a_known_row_still_reads_the_pull_request():
    from fieldkit.method import train
    asked = []

    class GH:
        def pr(self, n):
            asked.append(n)
            return {"headRefName": "b", "headRefOid": "b" * 40, "state": "MERGED"}
    assert train.ready(None, 9, GH(), remote=True)["state"] == "not-open" and asked == [9]
