"""G19.323 / G19.324: a failed GitHub read is said, never read as "nothing there" or "no admin rights"."""
import shutil

from fieldkit.github import engine, ghcache
from fieldkit.github.engine import GhError


def test_g19_323_a_failed_read_is_not_no_admin(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda n: "/x/" + n)
    monkeypatch.setattr(engine, "_exec", lambda *a, **k: (0, "", ""))
    monkeypatch.setattr(engine, "resolve_repo", lambda r=None: "o/r")

    def boom(*a, **k):
        raise GhError("network down")
    monkeypatch.setattr(engine, "api", boom)
    admin = [s for s in engine.doctor() if s["id"] == "admin"][0]
    assert not admin["ok"] and "network down" in admin["text"]


def test_g19_323_a_cut_cache_list_says_so(capsys):
    class Full:
        def json(self, *args):
            return {"actions_caches": [{"id": 1, "key": "k", "size_in_bytes": 1}] * 100}, ""
    out = ghcache.read(Full(), "o/r")
    assert len(out) == 2000                            # the case is there: 20 full pages
    assert "partial" in capsys.readouterr().err


def test_g19_324_unread_commits_are_counted_and_said(monkeypatch, capsys):
    st = {"repo": "o/r", "pr_sampled": 0}

    def reader(method, path):
        if "check-runs" in path:
            if "/aaa/" in path:
                raise GhError("boom")
            return {"check_runs": [{"name": "other"}]}
        if "/status" in path:
            return {"statuses": []}
        return [{"sha": "aaa"}, {"sha": "bbb"}]
    out = engine.unreported_required(st, ["lint"], reader=reader)
    assert "1 more could not be read" in out["lint"] and "1 of 2" in out["lint"]

    def dead(method, path):
        raise GhError("no route")
    assert engine.unreported_required(st, ["lint"], reader=dead) == {}
    assert "could not be read" in capsys.readouterr().err
