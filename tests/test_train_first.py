"""G18.83: in a train repository `ship ci-wait N --merge` leaves a labelled green PR to the merge train."""
import pytest

from fieldkit.method import train

SLUG = "o/r"
POL = {"train": {"label": "train", "repos": [SLUG], "direct_after_min": 45}}
NOW = 1_800_000_000.0                      # 2027-01-15T08:00:00Z


def _ago(minutes):
    import datetime
    return datetime.datetime.fromtimestamp(NOW - minutes * 60, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Gh:
    slug = SLUG

    def __init__(self, labels=("train",), branch="fix/a-change", ends=(10, 12)):
        self.p = {"number": 7, "headRefName": branch, "headRefOid": "a" * 40, "state": "OPEN",
                  "labels": [{"name": x} for x in labels]}
        self.runs = [{"name": f"c{i}", "completed_at": _ago(m) if m is not None else None} for i, m in enumerate(ends)]

    def pr(self, n):
        return self.p

    def check_runs(self, sha):
        assert sha == "a" * 40
        return self.runs


def test_a_labelled_green_pr_is_left_to_the_train():
    t = train.train_takes(Gh(), 7, now=NOW, pol=POL)
    assert t and t["waited_min"] == 10 and t["limit_min"] == 45 and "merge train merges #7" in t["next"]


def test_a_check_still_running_has_not_waited_yet():
    assert train.train_takes(Gh(ends=(90, None)), 7, now=NOW, pol=POL)["waited_min"] == 0
    assert train.train_takes(Gh(ends=()), 7, now=NOW, pol=POL)["waited_min"] == 0


@pytest.mark.parametrize("name,gh,pol", [
    ("waited the limit: the waiter gives up", Gh(ends=(45, 50)), POL),
    ("no label", Gh(labels=("other",)), POL),
    ("main's repair never waits", Gh(branch="fix/main-red-test"), POL),
    ("another repository", Gh(), {"train": {"label": "train", "repos": ["x/y"], "direct_after_min": 45}}),
    ("no key: as before", Gh(), {"train": {"label": "train", "repos": [SLUG]}}),
    ("a switch is not a number", Gh(), {"train": {"label": "train", "repos": [SLUG], "direct_after_min": True}}),
])
def test_merged_here_as_before(name, gh, pol):
    assert train.train_takes(gh, 7, now=NOW, pol=pol) is None, name


def test_the_shipped_policy_has_the_limit_and_the_off_switch_works(monkeypatch):
    from fieldkit.method import batch
    assert isinstance(batch.train_cfg().get("direct_after_min"), int)
    monkeypatch.setenv("FIELDKIT_TRAIN", "off")
    assert train.train_takes(Gh(), 7, now=NOW, pol=POL) is None


def _cli(monkeypatch, takes, argv, state="green"):
    seen = {}
    monkeypatch.setattr(train, "GH", lambda repo: Gh())
    monkeypatch.setattr(train, "newest_pr_number", lambda gh: 0)
    monkeypatch.setattr(train, "train_takes", lambda gh, n: seen.setdefault("asked", True) and takes)
    monkeypatch.setattr(train, "_reuse_line", lambda gh, r: "")
    monkeypatch.setattr(train.ci_wake, "begin", lambda *a, **k: None)
    monkeypatch.setattr(train.ci_wake, "end", lambda *a, **k: None)

    def waited(gh, n, max_wait_s, merge=False):
        seen["merge"] = merge
        return {"pr": n, "branch": "fix/a-change", "head": "a" * 40, "ok": True, "state": "merged" if merge else state,
                "next": "old next"}

    monkeypatch.setattr(train, "ci_wait", waited)
    monkeypatch.setattr(train, "emit", lambda r, as_json, lines: seen.update(r=r))
    assert train.main(["ci-wait", "7", *argv]) == 0
    return seen


def test_ci_wait_merge_does_not_merge_what_the_train_takes(monkeypatch):
    takes = {"waited_min": 3, "limit_min": 45, "next": "the merge train merges #7"}
    seen = _cli(monkeypatch, takes, ["--merge"])
    assert seen["merge"] is False and seen["r"]["train"] == takes and seen["r"]["next"] == "the merge train merges #7"


def test_ci_wait_merge_merges_here_when_the_train_does_not_take_it(monkeypatch):
    seen = _cli(monkeypatch, None, ["--merge"])
    assert seen["merge"] is True and "train" not in seen["r"] and seen["r"]["next"] == "old next"


def test_direct_merges_here_and_never_asks_and_a_plain_wait_never_asks(monkeypatch):
    seen = _cli(monkeypatch, {"next": "x"}, ["--merge", "--direct"])
    assert seen["merge"] is True and "asked" not in seen
    seen = _cli(monkeypatch, {"next": "x"}, [])
    assert seen["merge"] is False and "asked" not in seen and seen["r"]["next"] == "old next"


def test_the_one_at_a_time_train_leaves_what_the_merge_train_takes(monkeypatch):
    """train.json 2026-12-23: 32 merges one at a time after 70 branch updates, batch members among them."""
    started = []
    monkeypatch.setattr(train, "train_takes", lambda gh, n: {"next": f"the merge train merges #{n}"} if n == 7 else None)
    monkeypatch.setattr(train, "save_state", lambda repo, st: None)
    monkeypatch.setattr(train, "_one", lambda repo, gh, row, *a, **k: (started.append(row["pr"]),
                                                                        {"pr": row["pr"], "merged": True})[1])
    rows = [{"pr": n, "branch": f"fix/b{n}", "ready": True, "after": [], "why": ""} for n in (7, 8)]
    r = train._train_run(".", object(), "main", rows, {}, 60, None, None, None, None, None, None)
    assert started == [8] and [x["pr"] for x in r["merged"]] == [8]
    assert r["left"] == [{"pr": 7, "why": "the merge train merges #7"}] and r["state"] == "left"
