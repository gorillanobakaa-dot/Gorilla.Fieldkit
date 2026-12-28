from types import SimpleNamespace

from fieldkit.lifecycle import keeper
from fieldkit.method import strikes


def _parked(tmp_path):
    p = tmp_path / "parked.json"
    d = strikes.load(p)
    d["parked"]["fix/x"] = {"pr": 5, "at": "t", "why": "w", "rounds": [{"head": "old1"}, {"head": "old2"}]}
    strikes.save(d, p)
    return p


def test_g19_320_a_new_green_head_ends_the_park_and_is_logged(tmp_path):
    p = _parked(tmp_path)
    assert strikes.release_green("fix/x", "old2", True, p=p) is False      # a head already judged stays parked
    assert strikes.release_green("fix/x", "new3", False, p=p) is False     # not green: stays parked
    assert "fix/x" in strikes.load(p)["parked"]
    assert strikes.release_green("fix/x", "new3", True, p=p) is True
    d = strikes.load(p)
    assert "fix/x" not in d["parked"] and d["log"][-1]["by"] == "keeper" and "new3"[:3] in d["log"][-1]["note"]


def test_g19_320_the_keeper_rule_reads_the_open_requests(monkeypatch):
    seen = []
    monkeypatch.setattr(strikes, "release_green", lambda br, head, green, p=None: seen.append((br, head, green)) or green)
    pp = SimpleNamespace(parked=lambda b: b == "fix/x")
    ctx = {"prs": [{"headRefName": "fix/x", "headRefOid": "abcdef1234"}, {"headRefName": "other", "headRefOid": "z"}],
           "ci": lambda sha: ("green", "")}
    acts = keeper.rule_park_ends(pp, {}, {}, ctx)
    assert seen == [("fix/x", "abcdef1234", True)] and len(acts) == 1


def test_g19_320_unproven_text_names_the_automatic_judging():
    from fieldkit.method import strikes
    seen = []
    strikes._inbox_unproven("fix/x", "a" * 40, 1, "ev", None, inbox=lambda t, w, c: seen.append(w))
    assert "judged again when the head or main changes" in seen[0]
    assert "the owner decides" not in seen[0]
