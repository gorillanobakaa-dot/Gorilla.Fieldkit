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
        r = train.ready_known(7, GH(), row)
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


def test_a_merged_pull_request_is_asked_once_across_rounds(tmp_path, monkeypatch):
    from fieldkit.lifecycle import keeper
    monkeypatch.setattr(keeper, "state_dir", lambda: tmp_path)
    asked = []

    class G:
        slug = "o/r"

        def _json(self, *a):
            if a[:2] == ("pr", "list"):          # G19.518 step 7: the round's one list of finished requests; this one holds none
                return []
            asked.append(a)
            return {"state": "MERGED", "mergeCommit": {"oid": "c" * 40}, "title": "t", "body": "", "headRefName": "x", "commits": []}
    ports = keeper.Ports.__new__(keeper.Ports)
    ports.gh = lambda: G()
    first = ports._ask_pr(5)
    second = ports._ask_pr(5)
    assert first["merged"] and first["sha"] == "c" * 40 and second == first and len(asked) == 1
