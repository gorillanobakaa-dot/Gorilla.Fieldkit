# Version: 1.0.0 · updated 26-11-30-21-30
"""shipjob: the job record advances only on what Git and GitHub show (I-39). Real git; GitHub is a stand-in."""
import json
import subprocess

from fieldkit.method import shipjob


def _g(repo, *a):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True,
                          capture_output=True, text=True).stdout.strip()


def _commit(w, name):
    (w / name).write_text(name, newline="\n")
    _g(w, "add", "-A")
    _g(w, "commit", "-qm", name)
    return _g(w, "rev-parse", "HEAD")


def _repo(tmp_path):
    origin = tmp_path / "o" / "r.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    w = tmp_path / "w"
    subprocess.run(["git", "clone", "-q", str(origin), str(w)], check=True, capture_output=True)
    _g(w, "checkout", "-q", "-b", "main")
    _commit(w, "base")
    _g(w, "push", "-q", "origin", "main")
    _g(w, "checkout", "-q", "-b", "feat")
    return w


def _gh(prs, rc=0):
    def run(argv, **k):
        return subprocess.CompletedProcess(argv, rc, json.dumps(prs), "" if rc == 0 else "api down")
    return run


def _pr(head, state="OPEN", merge=None, base="main", fork=False):
    return {"number": 7, "url": "u/7", "state": state, "baseRefName": base, "headRefOid": head,
            "isCrossRepository": fork, "mergeCommit": {"oid": merge} if merge else None}


def test_stages_follow_the_evidence(tmp_path):
    w, root = _repo(tmp_path), tmp_path / "jobs"
    assert shipjob.plan(w, "j", paths=["a"], root=root)["state"] == "planned"
    assert shipjob.status(w, "j", root=root, run=_gh([]))["missing"] == "a commit"
    head = _commit(w, "a")
    assert shipjob.status(w, "j", root=root, run=_gh([]))["state"] == "committed"
    _g(w, "push", "-q", "origin", "feat")
    assert shipjob.status(w, "j", root=root, run=_gh([]))["state"] == "pushed"
    for wrong in (_pr("0" * 40), _pr(head, base="other"), _pr(head, fork=True)):
        assert shipjob.status(w, "j", root=root, run=_gh([wrong]))["state"] == "pushed"
    assert shipjob.status(w, "j", root=root, run=_gh([_pr(head)]))["state"] == "pr-open"
    # MERGED is not enough: the merge commit must be on origin/main
    assert shipjob.status(w, "j", root=root, run=_gh([_pr(head, "MERGED", head)]))["state"] == "pr-open"
    _g(w, "push", "-q", "origin", "feat:main")
    r = shipjob.status(w, "j", root=root, run=_gh([_pr(head, "MERGED", head)]))
    assert r["ok"] and r["state"] == "merged" and r["evidence"]["merge"] == head and not r["missing"]


def test_a_failed_read_keeps_the_last_confirmed_stage(tmp_path):
    w, root = _repo(tmp_path), tmp_path / "jobs"
    shipjob.plan(w, "j", paths=["a"], root=root)
    head = _commit(w, "a")
    _g(w, "push", "-q", "origin", "feat")
    shipjob.status(w, "j", root=root, run=_gh([_pr(head)]))
    r = shipjob.status(w, "j", root=root, run=_gh([], rc=1))
    assert not r["ok"] and r["state"] == "pr-open" and "evidence unavailable" in r["error"]


def test_unexpected_paths_conflict_and_release_finish(tmp_path):
    w, root = _repo(tmp_path), tmp_path / "jobs"
    shipjob.plan(w, "j", paths=["a"], release="v1.0.0", root=root)
    _commit(w, "a")
    _commit(w, "stray")
    r = shipjob.status(w, "j", root=root, run=_gh([]))
    assert not r["ok"] and r["unexpected"] == ["stray"] and r["finish"] == "published"
    _g(w, "checkout", "-q", "-b", "other")
    assert shipjob.plan(w, "j", root=root)["state"] == "conflict"
    assert shipjob.status(w, "none", root=root)["state"] == "no-record"


def test_published_needs_a_public_release_holding_the_merge(tmp_path):
    w, root = _repo(tmp_path), tmp_path / "jobs"
    shipjob.plan(w, "j", paths=["a"], release="v1.0.0", root=root)
    head = _commit(w, "a")
    _g(w, "push", "-q", "origin", "feat:main")
    _g(w, "push", "-q", "origin", "feat")
    merged = _pr(head, "MERGED", head)

    def run(rel, rc=0):
        def f(argv, **k):
            if argv[1] == "release":
                return subprocess.CompletedProcess(argv, rc, json.dumps(rel), "" if rc == 0 else "release not found")
            return subprocess.CompletedProcess(argv, 0, json.dumps([merged]), "")
        return f
    r = shipjob.status(w, "j", root=root, run=run({}, rc=1))
    assert r["state"] == "merged" and "v1.0.0" in r["missing"] and r["ok"]
    _g(w, "tag", "v1.0.0", head)
    _g(w, "push", "-q", "origin", "v1.0.0")
    draft = shipjob.status(w, "j", root=root, run=run({"tagName": "v1.0.0", "isDraft": True}))
    assert draft["state"] == "merged"
    r = shipjob.status(w, "j", root=root, run=run({"tagName": "v1.0.0", "isDraft": False}))
    assert r["ok"] and r["state"] == "published" and not r["missing"]


def test_status_fetches_origin_until_the_record_is_merged(tmp_path, monkeypatch):
    w, root = _repo(tmp_path), tmp_path / "jobs"
    shipjob.plan(w, "j", paths=["a"], root=root)
    head = _commit(w, "a")
    _g(w, "push", "-q", "origin", "feat", "feat:main")
    fetches = []
    real = shipjob.git
    monkeypatch.setattr(shipjob, "git", lambda repo, *a: fetches.append(a) if a[0] == "fetch" else real(repo, *a))
    run = _gh([_pr(head, "MERGED", head)])
    assert shipjob.status(w, "j", root=root, run=run)["state"] == "merged" and len(fetches) == 1
    assert shipjob.status(w, "j", root=root, run=run)["state"] == "merged" and len(fetches) == 1   # no second fetch
