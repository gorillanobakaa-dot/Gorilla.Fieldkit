"""G19.518 step 7: keeper._ask_pr answers many finished pull requests from ONE `gh pr list`."""
from fieldkit.lifecycle import keeper, slotfill


def test_g19_518_ask_pr_fifty_finished_cost_one_list(tmp_path, monkeypatch):
    monkeypatch.setattr(keeper, "state_dir", lambda: tmp_path)
    calls, memo = [], {}

    class G:
        slug = "o/r"

        def _json(self, *a):
            calls.append(a)
            assert a[:2] == ("pr", "list"), a                       # a `pr view` here is the storm
            return [{"number": n, "state": "MERGED", "mergeCommit": {"oid": f"h{n}"}, "title": "t", "body": "", "headRefName": "b"}
                    for n in range(1, 51)]
    k = keeper.Ports.__new__(keeper.Ports)
    k._gh = G()
    monkeypatch.setattr(slotfill, "_once", lambda key, fn: memo[key] if key in memo else memo.setdefault(key, fn()))
    out = [k._ask_pr(n) for n in range(1, 51)]
    assert len(calls) == 1 and all(o["merged"] for o in out) and out[4]["sha"] == "h5"
