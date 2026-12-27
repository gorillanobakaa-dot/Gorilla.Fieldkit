"""ghcore: the one door to GitHub. The tests fail when fk gh reads only one owner's repositories, when a repository
you cannot push to is counted, when the cached API client is bypassed, or when API use is not measured."""
import json
import sys
import time
from pathlib import Path

import pytest

from fieldkit.analytics.ghclient import Paused
from fieldkit.github import ghcore, ghnow

sys.path.insert(0, str(Path(__file__).parent))
import fake_gh  # noqa: E402


@pytest.fixture
def fake(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_GHNOW_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("FIELDKIT_GH", json.dumps([sys.executable, str(Path(fake_gh.__file__))]))
    monkeypatch.setenv("FIELDKIT_LOWPRIO", "0")
    sc = tmp_path / "sc.json"
    monkeypatch.setenv("FAKE_GH_SCENARIO", str(sc))

    def put(d):
        sc.write_text(json.dumps(d), encoding="utf-8")
    return put


def test_every_reachable_repo_owned_org_and_collaborator_but_not_read_only(fake):
    fake({"user": "me", "repos": [
        {"nameWithOwner": "me/Own"},
        {"nameWithOwner": "team/Shared", "kind": "Organization", "perm": "WRITE"},
        {"nameWithOwner": "friend/Help", "perm": "MAINTAIN"},
        {"nameWithOwner": "friend/Look", "perm": "READ"}]})
    login, rows, scope = ghcore.reachable(ghcore.reader())
    assert login == "me"
    assert [r["nameWithOwner"] for r in rows] == ["me/Own", "team/Shared", "friend/Help"]
    assert set(scope.split()) == {"user:friend", "user:me", "org:team"}


def test_owner_and_repo_narrow_the_scope(fake):
    fake({"user": "me", "repos": [{"nameWithOwner": "me/Own"}, {"nameWithOwner": "team/Shared", "kind": "Organization"}]})
    _, rows, scope = ghcore.reachable(ghcore.reader(), owner="team")
    assert [r["nameWithOwner"] for r in rows] == ["team/Shared"] and scope == "org:team"
    _, rows, scope = ghcore.reachable(ghcore.reader(), repos=["x/One", "x/Two"])
    assert scope == "repo:x/One repo:x/Two" and len(rows) == 2


def test_sitrep_reads_an_org_repo_and_drops_a_collaborator_owners_other_repos(fake):
    now = time.time()
    sc = fake_gh.busy_scenario(now)
    sc["repos"].append({"nameWithOwner": "team/Org", "kind": "Organization", "pushedAt": fake_gh.t(now - 60)})
    sc["runs"]["team/Org"] = {"queued": [{"id": 4, "name": "ci", "head_branch": "x"}]}
    sc["jobs"]["4"] = [fake_gh.job("ubuntu-latest", "queued", now, created_ago=120)]
    other = dict(sc["prs"][0], number=99, repository={"nameWithOwner": "acme/NotListed"})
    sc["prs"].append(other)
    fake(sc)
    r = ghnow.snapshot()
    assert r["per_repo"]["team/Org"]["waiting"] == 1                 # an organisation repo is read too
    assert all(i["repo"] != "acme/NotListed" for i in r["prs"]["items"])
    assert r["api"]["transport"] == "gh"


def test_reader_is_the_cached_client_unless_a_fake_is_named(monkeypatch):
    monkeypatch.delenv("FIELDKIT_GH", raising=False)
    assert isinstance(ghcore.reader(), ghcore.ApiReader)
    monkeypatch.setenv("FIELDKIT_GH", "gh-fake")
    assert isinstance(ghcore.reader(), ghcore.GhReader)


class FakeClient:
    """Stands in for ghclient.Client: records calls, counts like it (a 304 is free)."""

    def __init__(self, status=200, body=None, log=None, pause=False, free=False):
        self.calls, self.free, self.seen = 0, 0, []
        self.status, self.body, self.log, self.pause, self.is_free = status, body, log, pause, free

    def _tick(self):
        if self.pause:
            raise Paused("GitHub core limit: 400 left, the reserve is 500", 0)
        if self.is_free:
            self.free += 1
        else:
            self.calls += 1

    def get(self, path, params=None):
        self._tick()
        self.seen.append(("get", path, params))
        return self.status, self.body if self.body is not None else {"ok": 1}, {}

    def graphql(self, query, variables=None):
        self._tick()
        self.seen.append(("graphql", query, variables))
        return self.status, {"data": {"x": 1}}

    def log_lines(self, path):
        self._tick()
        self.seen.append(("log", path, None))
        return None if self.log is None else iter(self.log.splitlines())


def test_api_reader_translates_gh_calls_to_the_client():
    c = FakeClient()
    r = ghcore.ApiReader(c)
    d, _ = r.json("api", "-X", "GET", "repos/a/b/actions/runs", "-f", "created=>=2026-01-01T00:00:00Z", "-f", "per_page=100")
    assert d == {"ok": 1}
    assert c.seen[-1] == ("get", "repos/a/b/actions/runs", {"created": ">=2026-01-01T00:00:00Z", "per_page": "100"})
    d, _ = r.json("api", "graphql", "-f", "query=query{viewer{login}}", "-f", "after=abc")
    assert d == {"data": {"x": 1}} and c.seen[-1] == ("graphql", "query{viewer{login}}", {"after": "abc"})
    assert r.calls == 2


def test_api_reader_refuses_writes_and_names_a_missing_log():
    c = FakeClient()
    r = ghcore.ApiReader(c)
    rc, why = r("api", "-X", "POST", "repos/a/b/actions/runs/1/rerun")
    assert rc == 2 and "only reads" in why and not c.seen
    rc, why = r("api", "repos/a/b/actions/jobs/7/logs")
    assert rc == 1 and "BlobNotFound" in why
    rc, text = ghcore.ApiReader(FakeClient(log="line one\nline two"))("api", "repos/a/b/actions/jobs/7/logs")
    assert rc == 0 and text == "line one\nline two"


def test_api_reader_counts_free_cache_answers_and_stops_plainly_when_paused():
    r = ghcore.ApiReader(FakeClient(free=True))
    r.json("api", "repos/a/b/actions/runs?status=queued")
    assert (r.calls, r.free) == (0, 1)
    rc, why = ghcore.ApiReader(FakeClient(pause=True))("api", "repos/a/b")
    assert rc == 1 and why.startswith("rate limit low")
    rc, why = ghcore.ApiReader(FakeClient(status=401, body={"message": "Bad credentials"}))("api", "user")
    assert rc == 1 and "gh auth login" in why


def test_rate_ledger_measures_calls_per_hour(tmp_path):
    now = 1_000_000
    for at, used, reset in ((now - 7000, 100, now - 3600), (now - 4000, 900, now - 3600),
                            (now - 3000, 50, now + 600), (now - 100, 300, now + 600)):
        ghcore.note_rate({"core_used": used, "reset": reset, "graphql_used": 10, "graphql_reset": reset}, at, tmp_path)
    m = ghcore.calls_per_hour(8000, now, tmp_path)
    assert m["core"] == 600 and m["core_windows"] == 2 and m["samples"] == 4   # (900 + 300) / 2 windows
    assert ghcore.calls_per_hour(10, now - 50_000, tmp_path) is None


def test_snapshot_writes_the_rate_ledger(fake, tmp_path):
    sc = fake_gh.busy_scenario(time.time())
    fake(sc)
    ghnow.snapshot()
    rows = (tmp_path / "cache" / "rate-ledger.jsonl").read_text(encoding="utf-8").splitlines()
    assert rows and "core_used" in json.loads(rows[-1])


class _Jobs:
    """GitHub's job pages of one run with `n` jobs; a page over `most` jobs is given up with HTTP 502."""
    def __init__(self, n, most=100, dead_page=0):
        self.n, self.most, self.dead, self.asked = n, most, dead_page, []

    def json(self, *args):
        q = dict(p.split("=") for p in args[1].split("?")[1].split("&"))
        size, page = int(q["per_page"]), int(q["page"])
        self.asked.append((size, page))
        if size > self.most or page == self.dead:
            return None, "HTTP 502: Server Error" if size > self.most else "HTTP 404: Not Found"
        return {"jobs": [{"id": i} for i in range(self.n)][(page - 1) * size:page * size]}, ""


def test_every_job_of_a_run_is_read_also_when_github_gives_up_on_a_big_page():
    first = _Jobs(250)
    assert len(ghcore.run_jobs(first, "o/r", 1)) == 250 and first.asked == [(100, 1), (100, 2), (100, 3)]
    slow = _Jobs(70, most=30)
    assert [j["id"] for j in ghcore.run_jobs(slow, "o/r", 1)] == list(range(70))
    assert slow.asked == [(100, 1), (30, 1), (30, 2), (30, 3)]
    again = _Jobs(10, most=30)
    assert len(ghcore.run_jobs(again, "o/r", 1, attempt=2)) == 10 and again.asked == [(30, 1)]


def test_a_part_of_a_runs_jobs_is_never_given_as_all_of_them():
    assert ghcore.run_jobs(_Jobs(250, dead_page=2), "o/r", 1) is None
    gone = _Jobs(0, dead_page=1)
    assert ghcore.run_jobs(gone, "o/r", 1) is None and len(gone.asked) == 1


def test_g19_307_a_login_error_writes_one_inbox_line_and_the_next_read_asks_again(tmp_path, monkeypatch):
    import pytest

    from fieldkit.autopilot import inbox
    from fieldkit.github import ghcore

    added = []
    monkeypatch.setattr(inbox, "add", lambda *a, **k: added.append((a, k)) or {"n": 0})
    monkeypatch.setattr(ghcore, "state_dir", lambda: tmp_path)

    class Gh:
        def json(self, *a):
            return None, "HTTP 401: Bad credentials (https://api.github.com/rate_limit)"

    for _ in range(2):
        with pytest.raises(ghcore.Stop):
            ghcore.rate(Gh())          # the reader still stops, and asks again each time
    assert len(added) == 1, "one line for the same cause on the same day"
    assert added[0][0][2] == "fieldkit ship doctor"
