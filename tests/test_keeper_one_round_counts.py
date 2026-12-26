"""G19.132: one keeper round on a fake `gh` asks each list once. The round is the reads every part of it makes through
`Ports`: the open requests, the unfinished runs, the state of each head, the newest requests, the rows that have an
open request, the main state. A second identical question is a failure, unless something on GitHub changed between."""
from fieldkit.lifecycle import keeper, slotfill


class _Gh:
    slug = "o/r"

    def __init__(self):
        self.asked = []

    def _json(self, *a):
        self.asked.append(a)
        if a[:2] == ("run", "list"):
            return []
        checks = [{"name": f"test ({x}-latest)", "status": "COMPLETED", "conclusion": "SUCCESS"} for x in ("ubuntu", "windows")]
        if a[:2] == ("pr", "list"):
            return [{"number": i, "state": "OPEN", "url": f"https://github.com/o/r/pull/{i}", "headRefName": f"b{i}",
                     "headRefOid": f"h{i}", "statusCheckRollup": checks, "files": [{"path": f"docs/plan/rows/R{i}.md"}]}
                    for i in range(12)]
        return {}

    def ci_state(self, sha):
        self.asked.append(("alone", sha))
        return "green", "asked alone"


def _round(p):
    """What the parts of a round ask, several parts asking the same thing."""
    slotfill.round_begin()
    try:
        _asks(p)
    finally:
        slotfill.round_end()


def _asks(p):
    p.prs()
    for _ in range(3):                       # the batch, the repair rule, the job-truth rule each ask
        p.unfinished_runs()
        p.runs_in_progress()
        p.newest_prs()
        p.pr_states()
    for i in range(12):
        p.ci_state(f"h{i}")
    rows = [{"row": "R3"}, {"row": "R99"}]
    for _ in range(3):
        assert slotfill.not_in_a_request(p, rows, {}) == [{"row": "R99"}], "R3 is in an open request"


def _ports(monkeypatch):
    p, g = keeper.Ports(), _Gh()
    monkeypatch.setattr(p, "gh", lambda: g)
    return p, g


def test_a_round_never_asks_the_same_list_twice(monkeypatch):
    p, g = _ports(monkeypatch)
    _round(p)
    twice = {a for a in g.asked if g.asked.count(a) > 1}
    assert not twice, f"asked again in one round with nothing changed: {sorted(map(str, twice))}"
    assert 3 <= len(g.asked) <= 12, g.asked
    assert len([a for a in g.asked if a[:2] == ("pr", "list") and "open" in a]) == 1, "the open list is read once"


def test_the_next_round_asks_again(monkeypatch):
    p, g = _ports(monkeypatch)
    _round(p)
    first = len(g.asked)
    _round(p)
    assert len(g.asked) == 2 * first, "a new round is a new question: no answer outlives the round"
