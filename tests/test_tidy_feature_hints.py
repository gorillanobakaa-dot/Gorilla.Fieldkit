"""G18.63: tidy's feature hints ask git once for every new name, not once per name."""
from fieldkit.tidy import cli


def test_feature_hints_start_one_git_grep_for_every_name(monkeypatch):
    calls = []

    def call(repo, args, allowed=(0,), **kw):
        calls.append(args)
        if args[1] == "diff":
            return "+def alpha():\n+def beta():\n+fn gamma() {}\n"
        return "alpha\nbeta\nalpha\n"
    monkeypatch.setattr(cli.inventory, "call", call)
    proof = {"release": "v1", "rows": [{"class": "NOT-IN-RELEASE", "tip": "abc"}, {"class": "IN-RELEASE", "tip": "d"}]}
    cli.feature_hints(".", proof)
    assert [a[1] for a in calls] == ["diff", "grep"]
    assert proof["rows"][0]["feature_hints"] == {"alpha": True, "beta": True, "gamma": False}
