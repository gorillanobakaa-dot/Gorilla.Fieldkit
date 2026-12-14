"""G15.6: `fieldkit ship gaps` reads every owned repo's release gap from the API (fake reader, no network)."""
from fieldkit.github import ghcore
from fieldkit.method import shipgaps


class Fake:
    def __init__(self, answers):
        self.answers = answers

    def json(self, *args):
        a = args[1]
        if a == "graphql":
            nodes = [{"nameWithOwner": n, "owner": {"login": n.split("/")[0], "__typename": "User"},
                      "viewerPermission": "ADMIN", "pushedAt": None} for n in ("me/a", "me/b", "me/c", "other/x")]
            return {"data": {"viewer": {"login": "me", "repositories": {"nodes": nodes, "pageInfo": {}}}}}, ""
        v = self.answers.get(a)
        return (v, "") if v is not None else (None, "HTTP 404: Not Found")


ANS = {"repos/me/a/releases/latest": {"tag_name": "v1"}, "repos/me/a/compare/v1...HEAD": {"ahead_by": 0},
       "repos/me/b/releases/latest": {"tag_name": "v2"}, "repos/me/b/compare/v2...HEAD": {"ahead_by": 7}}


def test_gaps_table_and_owned_only():
    d = shipgaps.gaps(Fake(ANS))
    t = {r["repo"]: r["behind"] for r in d["table"]}
    assert t == {"me/a": 0, "me/b": 7, "me/c": "all"}
    assert d["ok"] is False
    text = "\n".join(shipgaps.lines(d))
    assert "me/b: 7 commits since v2" in text and "me/c: never released" in text and "OK  me/a" in text


def test_all_current_is_ok():
    ans = dict(ANS, **{"repos/me/b/compare/v2...HEAD": {"ahead_by": 0}, "repos/me/c/releases/latest": {"tag_name": "v3"},
                       "repos/me/c/compare/v3...HEAD": {"ahead_by": 0}})
    assert shipgaps.gaps(Fake(ans))["ok"] is True


def test_unknown_is_never_ok(monkeypatch):
    ans = dict(ANS, **{"repos/me/b/compare/v2...HEAD": {}})
    d = shipgaps.gaps(Fake(ans))
    assert d["ok"] is False and any(r["behind"] is None for r in d["table"])


def test_signed_out_says_so(monkeypatch):
    def stop(*a, **k):
        raise ghcore.Stop("GitHub is not logged in. Run: gh auth login")
    monkeypatch.setattr(ghcore, "reachable", stop)
    d = shipgaps.gaps(Fake({}))
    assert d["ok"] is False and "gh auth login" in d["error"]
