"""A red main takes a merge back only on proof (2026-12-26): at 23:21 main went red because GitHub refused one
end-to-end check's request for the newest release (rate limit). The one merge in the red range had changed four plan
row files; the keeper opened a revert of it at once, before the failed job was run again.

    fieldkit mutate --plan tests/mainred_revert_guards_mutations.yaml -- python -m pytest -q -x tests/test_mainred_revert_guards.py
"""
from fieldkit.method import mainred

RATE = "AssertionError: the fetch failed: could not read the newest release: HTTP Error 403: rate limit exceeded"
CODE = {"pr": 9, "sha": "s", "full": "S", "plan_only": False}
PLAN = {"pr": 3, "sha": "c", "full": "C", "plan_only": True}


class _P:
    def __init__(self, log=None, state=None):
        self.calls, self.log, self.state = [], log, state

    def open_revert(self, sha, pr, line):
        self.calls.append((sha, pr))
        return True, "opened"

    def rerun_failed(self, sha):
        self.calls.append(("rerun", sha))
        return True, [77], "re-run"

    def main_state(self):
        return self.state


class _WithLog(_P):
    def failed_log(self, sha):
        return self.log


def _red(merges, **more):
    return dict({"state": "red", "pending": False, "first_red": "a" * 40, "newest_red": "a" * 40, "last_green": "c" * 40,
                 "url": "https://x/actions/runs/77", "newest_url": "https://x/actions/runs/77", "newest_attempt": 1,
                 "merges": merges}, **more)


def test_a_plan_only_merge_never_goes_back_even_when_the_halving_names_it():
    r = _red([PLAN], bisect=mainred.bisect([PLAN], {}))
    assert r["bisect"] == {"culprit": 3, "sha": "C"}            # one merge in the range: the halving names it
    assert mainred.revert_target(r) is None
    p = _P()
    assert mainred.rule_main_revert(p, r, {"now": 1}, {}) == [] and p.calls == []
    assert mainred.revert_target(_red([CODE], bisect={"culprit": 9})) == CODE


def test_a_runner_outage_takes_nothing_back():
    r = _red([CODE])
    down = _WithLog([RATE])
    assert "rate limit" in mainred.outage(down, r)
    assert mainred.rule_main_revert(down, r, {"now": 1}, {}) == [] and down.calls == []
    own = _WithLog(["FAILED tests/test_x.py::test_y - AssertionError", RATE])    # a failed test is never an outage
    assert mainred.outage(own, r) == ""
    assert mainred.rule_main_revert(own, r, {"now": 1}, {}) and own.calls == [("S", 9)]


def test_no_log_is_no_proof_of_an_outage():
    class Broken(_P):
        def failed_log(self, sha):
            raise OSError("GitHub did not answer")
    assert mainred.outage(Broken(), _red([CODE])) == ""
    assert mainred.outage(_P(), _red([CODE])) == ""             # a reader with no log at all


def test_the_one_rerun_comes_before_a_revert():
    r = _red([CODE])
    p, st, cfg = _P(state=r), {}, {"cancel_rest": False}
    mainred.rule_main_red(p, cfg, st, {"now": 5, "wake": []})
    assert p.calls == [("rerun", "a" * 40)]                     # first: the failed jobs run again, nothing goes back
    p.state = dict(r, newest_attempt=2)                         # red again on the same commit: the one merge goes back
    mainred.rule_main_red(p, cfg, st, {"now": 6, "wake": []})
    assert p.calls == [("rerun", "a" * 40), ("S", 9)]
