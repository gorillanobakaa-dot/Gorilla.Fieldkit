"""G19.223: `ship ci-wait N --merged` returns when the pull request reads MERGED or CLOSED."""
from fieldkit.method import train


class _Gh:
    def __init__(self, states):
        self.states, self.reads = list(states), 0

    def pr(self, n):
        self.reads += 1
        return {"state": self.states.pop(0) if len(self.states) > 1 else self.states[0], "headRefName": "b", "headRefOid": "h"}


def _clock():
    t = [0]
    return lambda: t[0], lambda s: t.__setitem__(0, t[0] + s)


def test_waits_while_open_then_merged():
    clock, sleep = _clock()
    gh = _Gh(["OPEN", "OPEN", "MERGED"])
    r = train.wait_merged(gh, 7, 3600, sleep=sleep, clock=clock)
    assert gh.reads == 3 and r["ok"] and r["state"] == "merged"


def test_closed_is_not_ok():
    clock, sleep = _clock()
    r = train.wait_merged(_Gh(["OPEN", "CLOSED"]), 7, 3600, sleep=sleep, clock=clock)
    assert not r["ok"] and r["state"] == "closed"


def test_only_the_waiter_gives_up():
    clock, sleep = _clock()
    r = train.wait_merged(_Gh(["OPEN"]), 7, 100, sleep=sleep, clock=clock)
    assert not r["ok"] and r["state"] == "pending"
