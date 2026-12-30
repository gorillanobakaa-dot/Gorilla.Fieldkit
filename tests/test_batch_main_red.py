"""The merge train builds no batch on a main that fails a check every batch must pass (G19.530, fieldkit/method/batch.py)."""
from fieldkit.method import batch


class GH:
    def __init__(self, failed=(), required=("test (ubuntu-latest)", "test (windows-latest)")):
        self.failed, self.required, self.asked = set(failed), list(required), []

    def required_checks(self, base="main"):
        return self.required

    def base_head(self, base="main"):
        return "mainhead"

    def failed_checks(self, sha):
        self.asked.append(sha)
        return self.failed


def _rep():
    return {"collected": [1, 2], "left": [{"pr": 9, "why": "conflict"}], "rounds": [], "merged": [], "dropped": []}


TAKE = [{"pr": 1, "branch": "fix/a", "head": "a"}, {"pr": 2, "branch": "feat/b", "head": "b"}]


def test_g19_530_no_batch_is_built_while_main_fails_a_required_check():
    gh = GH(failed={"test (ubuntu-latest)", "proofs"})
    got = batch.main_red_stop(gh, _rep(), TAKE)
    assert got["state"] == "main-red" and got["ok"] is False and gh.asked == ["mainhead"]
    assert "main is red on test (ubuntu-latest)" in got["next"] and "proofs" not in got["next"]
    assert "fieldkit ci mainred" in got["next"] and "fix/main-*" in got["next"]
    assert got["left"][0] == {"pr": 9, "why": "conflict"}
    assert [x["pr"] for x in got["left"][1:]] == [1, 2] and "waits for a green main" in got["left"][1]["why"]


def test_g19_530_a_green_main_or_a_red_that_no_batch_runs_builds_as_before():
    assert batch.main_red_stop(GH(), _rep(), TAKE) is None
    assert batch.main_red_stop(GH(failed={"proofs"}), _rep(), TAKE) is None       # not a check a batch must pass
    assert batch.main_red_stop(object(), _rep(), TAKE) is None                      # a reader without these three


def test_g19_530_a_batch_that_holds_the_repair_of_main_is_built():
    take = TAKE + [{"pr": 3, "branch": "fix/main-the-check-reads-the-right-file", "head": "c"}]
    assert batch.main_red_stop(GH(failed={"test (windows-latest)"}), _rep(), take) is None
    almost = TAKE + [{"pr": 3, "branch": "fix/maintenance", "head": "c"}]
    assert batch.main_red_stop(GH(failed={"test (windows-latest)"}), _rep(), almost)["state"] == "main-red"


def test_g19_530_the_run_asks_main_before_it_builds_or_waits(tmp_path, monkeypatch):
    import inspect
    assert "_first_stop(repo, gh, rep, take, rows, pol, base, sig)" in inspect.getsource(batch.run)
    monkeypatch.setattr(batch, "_early_stop", lambda *a: {"state": "other"})
    red = batch._first_stop(tmp_path, GH(failed={"test (ubuntu-latest)"}), _rep(), TAKE, [], {}, "main", [])
    assert red["state"] == "main-red"
    assert batch._first_stop(tmp_path, GH(), _rep(), TAKE, [], {}, "main", [])["state"] == "other"


def test_g19_530_step4_an_outage_only_red_of_main_is_rerun_and_not_stopped(monkeypatch):
    """Step 4: a main red only on the runner's outage is re-run at once and not read as a red main."""
    calls = []

    class Outage(GH):
        def failed_log(self, sha):
            return ["HTTP Error 403: rate limit exceeded"]

        def rerun_failed(self, sha):
            calls.append(sha)
            return True, [], ""

    monkeypatch.setattr(batch.strikes, "infra", lambda lines: "ci-github-rate-limit: " + lines[0] if lines else "")
    gh = Outage(failed={"test (ubuntu-latest)"})
    assert batch.main_red_stop(gh, _rep(), TAKE) is None
    assert calls == ["mainhead"]


def test_g19_530_step4_a_red_with_a_failed_test_is_still_a_red_main(monkeypatch):
    """A log with a failed test is never an outage: the batch is still stopped and nothing is re-run."""
    calls = []

    class Test(GH):
        def failed_log(self, sha):
            return ["FAILED tests/test_x.py::test_y"]

        def rerun_failed(self, sha):
            calls.append(sha)
            return True, [], ""

    monkeypatch.setattr(batch.strikes, "infra", lambda lines: "")
    got = batch.main_red_stop(Test(failed={"test (ubuntu-latest)"}), _rep(), TAKE)
    assert got["state"] == "main-red" and calls == []
