from fieldkit.lifecycle import keeper


class P:
    def __init__(self):
        self.n = 0

    def prs(self):
        self.n += 1
        return [{"number": self.n}]


def test_between_list_is_read_once_until_the_round_acts():
    p, ctx = P(), {"actions": []}
    a = keeper._between_prs(p, ctx)
    assert keeper._between_prs(p, ctx) == a and p.n == 1
    ctx["actions"].append({"x": 1})
    assert keeper._between_prs(p, ctx) != a and p.n == 2


def test_between_list_is_read_again_when_old(monkeypatch):
    p, ctx = P(), {"actions": []}
    keeper._between_prs(p, ctx)
    t = ctx["between_list"]
    ctx["between_list"] = (t[0], t[1] - keeper.BETWEEN_LIST_S - 1, t[2])
    keeper._between_prs(p, ctx)
    assert p.n == 2
