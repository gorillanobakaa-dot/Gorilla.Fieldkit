"""`fk gh cache` (owner 2026-12-12, GitHub harness overhaul part 2): the Actions cache against GitHub's 10 GB limit,
and prune removes only what no workflow of the checkout makes any more, each removal logged."""
import json

import pytest

from fieldkit.github import ghcache
from fieldkit.github.ghcore import Stop

GB = 1024 ** 3


class FakeReader:
    def __init__(self, entries):
        self.entries = entries

    def json(self, *args):
        page = int(args[-1].rsplit("page=", 1)[1])
        rows = self.entries[(page - 1) * 100: page * 100]
        return {"total_count": len(self.entries), "actions_caches": rows}, ""


class FakeActor:
    def __init__(self, fail=()):
        self.calls, self.fail = [], set(fail)

    def _gh(self, *args):
        self.calls.append(args)
        cid = int(args[-1].rsplit("/", 1)[1])
        return (1, "", "HTTP 403: no") if cid in self.fail else (0, "", "")


def _c(cid, key, ref="refs/heads/main", size=GB):
    return {"id": cid, "key": key, "ref": ref, "size_in_bytes": size, "last_accessed_at": "2026-12-12T06:00:00Z"}


def _repo(tmp_path, workflow):
    wf = tmp_path / ".github" / "workflows"
    wf.mkdir(parents=True)
    (wf / "tests.yml").write_text(workflow, encoding="utf-8")
    return tmp_path


NEW = "jobs:\n  t:\n    steps:\n      - uses: actions/cache@v4\n        with:\n          key: pip-${{ runner.os }}-x\n"


def test_family_drops_hashes_so_one_dependency_set_is_one_row():
    a = ghcache.family("setup-python-Linux-x64-24.04-python-3.12.7-pip-0123456789abcdef0123456789abcdef")
    b = ghcache.family("setup-python-Linux-x64-24.04-python-3.12.7-pip-fedcba9876543210fedcba9876543210")
    assert a == b and "H" in a
    assert ghcache.family("pip-Linux-x") != a


def test_summary_says_over_the_limit_and_how_much_sits_in_pull_requests():
    entries = ghcache.read(FakeReader([_c(i, f"pip-Linux-{i:016x}", ref=f"refs/pull/{i}/merge") for i in range(1, 11)]
                                      + [_c(99, "pip-Linux-main", size=GB // 2)]), "acme/tool")
    s = ghcache.summary(entries)
    assert s["entries"] == 11 and s["over"] and s["pr_scope_bytes"] == 10 * GB
    assert s["bytes"] == 10 * GB + GB // 2
    assert not ghcache.summary(entries[:9])["over"]


def test_read_follows_every_page():
    entries = [_c(i, f"k-{i}", size=1) for i in range(1, 251)]
    assert len(ghcache.read(FakeReader(entries), "acme/tool")) == 250


def test_read_stops_with_a_reason_when_github_does_not_answer():
    class Down:
        def json(self, *a):
            return None, "HTTP 502"
    with pytest.raises(Stop) as e:
        ghcache.read(Down(), "acme/tool")
    assert "HTTP 502" in e.value.text


def test_only_keys_no_workflow_makes_are_orphans(tmp_path):
    root = _repo(tmp_path, NEW)
    prefixes, setup_pip = ghcache.produced(root)
    assert "pip-" in prefixes and not setup_pip
    old = {"key": "setup-python-Linux-x64-pip-abc"}
    assert ghcache.orphan(old, prefixes, setup_pip)
    assert not ghcache.orphan({"key": "pip-Linux-0123"}, prefixes, setup_pip)
    assert ghcache.orphan({"key": "gone-family-1"}, prefixes, setup_pip)
    # setup-python pip still in use: its entries stay
    assert not ghcache.orphan(old, prefixes, True)


def test_a_key_that_starts_with_an_expression_proves_nothing_orphan(tmp_path):
    root = _repo(tmp_path, NEW + "          key: ${{ matrix.k }}\n")
    prefixes, setup_pip = ghcache.produced(root)
    assert "" in prefixes
    assert not ghcache.orphan({"key": "gone-family-1"}, prefixes, setup_pip)
    assert ghcache.orphan({"key": "setup-python-Linux-pip-abc"}, prefixes, setup_pip)


def test_prune_dry_run_removes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(ghcache.ghact, "default_repo", lambda: "acme/tool")
    root = _repo(tmp_path, NEW)
    act = FakeActor()
    entries = [_c(1, "setup-python-Linux-pip-aaa"), _c(2, "pip-Linux-x")]
    res = ghcache.prune("acme/tool", gh=FakeReader(entries), act=act, dry=True, root=str(root))
    assert res["result"] == "dry-run" and [w["key"] for w in res["would"]] == ["setup-python-Linux-pip-aaa"]
    assert act.calls == []


def test_prune_removes_orphans_through_the_actor_and_logs_each(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_GHNOW_DIR", str(tmp_path / "ghnow"))
    monkeypatch.setattr(ghcache.ghact, "default_repo", lambda: "acme/tool")
    root = _repo(tmp_path, NEW)
    act = FakeActor(fail={3})
    entries = [_c(1, "setup-python-Linux-pip-aaa"), _c(2, "pip-Linux-x"), _c(3, "setup-python-Windows-pip-bbb")]
    res = ghcache.prune("acme/tool", gh=FakeReader(entries), act=act, root=str(root))
    assert [c[-1] for c in act.calls] == ["repos/acme/tool/actions/caches/1", "repos/acme/tool/actions/caches/3"]
    assert all(c[:3] == ("api", "-X", "DELETE") for c in act.calls)
    assert res["result"] == "failed" and len(res["removed"]) == 1 and len(res["failed"]) == 1
    rows = [json.loads(x) for x in (tmp_path / "ghnow" / "actions.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [(r["action"], r["target"], r["result"]) for r in rows] == [
        ("cache-prune", "setup-python-Linux-pip-aaa", "done"), ("cache-prune", "setup-python-Windows-pip-bbb", "failed")]
    assert "403" in rows[1]["error"]


def test_prune_is_refused_for_a_repository_that_is_not_this_checkout(monkeypatch):
    monkeypatch.setattr(ghcache.ghact, "default_repo", lambda: "acme/tool")
    act = FakeActor()
    with pytest.raises(Stop) as e:
        ghcache.prune("acme/other", gh=FakeReader([_c(1, "setup-python-x")]), act=act)
    assert e.value.code == 2 and "not this checkout" in e.value.text and act.calls == []


def test_line_for_the_sitrep_never_fails():
    class Down:
        def json(self, *a):
            return None, "no"
    assert ghcache.line(Down(), "acme/tool") is None
    big = FakeReader([_c(i, f"k{i}") for i in range(11)])
    assert "OVER" in ghcache.line(big, "acme/tool") and "tool" in ghcache.line(big, "acme/tool")
