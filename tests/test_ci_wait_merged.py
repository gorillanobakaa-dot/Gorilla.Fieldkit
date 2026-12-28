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


DROPPED = ('gh pr view 7: Post "https://api.github.com/graphql": read tcp: wsarecv: An existing connection was '
           'forcibly closed by the remote host.')


class _GhDrops(_Gh):
    """GitHub cannot be reached on the looks named in `bad`; `words` is what gh said."""
    def __init__(self, states, bad, words=DROPPED):
        super().__init__(states)
        self.bad, self.words = set(bad), words

    def pr(self, n):
        if self.reads + 1 in self.bad:
            self.reads += 1
            raise RuntimeError(self.words)
        return super().pr(n)


def test_g19_517_a_dropped_connection_does_not_end_the_wait(capsys):
    # 28 Dec 2026 14:16: the wait on a train PR ended with exit 3 on one reset; nobody was woken at the merge
    clock, sleep = _clock()
    gh = _GhDrops(["OPEN", "MERGED"], bad={2, 3})
    r = train.wait_merged(gh, 7, 3600, sleep=sleep, clock=clock)
    assert gh.reads == 4 and r["ok"] and r["state"] == "merged"
    assert "could not be reached" in capsys.readouterr().err          # said, never silent


def test_g19_517_only_the_waiter_gives_up_while_github_is_away_and_other_errors_still_end_it():
    clock, sleep = _clock()
    r = train.wait_merged(_GhDrops(["OPEN"], bad=range(1, 99)), 7, 100, sleep=sleep, clock=clock)
    assert not r["ok"] and r["state"] == "pending" and "unreadable" in r["why"]
    try:
        train.wait_merged(_GhDrops(["OPEN"], bad={1}, words="gh pr view 7: no pull request found (HTTP 404)"), 7, 100,
                          sleep=sleep, clock=clock)
    except RuntimeError as e:
        assert "404" in str(e)
    else:
        raise AssertionError("an error that is not the network must end the wait")


def test_g19_517_the_words_of_a_host_that_does_not_answer_are_the_network_too():
    # 28 Dec 2026 14:57: two waits ended on these words one minute after the first repair went live
    words = ("gh pr view 7: :443: connectex: A connection attempt failed because the connected party did not properly "
             "respond after a period of time")
    clock, sleep = _clock()
    gh = _GhDrops(["OPEN", "MERGED"], bad={1, 2}, words=words)
    assert train.wait_merged(gh, 7, 3600, sleep=sleep, clock=clock)["state"] == "merged"
