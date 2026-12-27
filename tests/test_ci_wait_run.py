"""G12.2: `ship ci-wait --run ID` waits on a workflow run; a bare run id is never read as a PR."""
from fieldkit.method import train


class _Gh:
    slug = "o/r"

    def __init__(self, views, newest=375):
        self.views, self.newest, self.reads = list(views), newest, 0

    def _json(self, *args):
        if args[:2] == ("run", "view"):
            self.reads += 1
            return self.views.pop(0) if len(self.views) > 1 else self.views[0]
        if args[:2] == ("pr", "list"):
            return [{"number": self.newest}]
        if args[:2] == ("run", "list"):
            return [{"databaseId": 777}]
        raise AssertionError(args)

    def pr(self, n):
        raise AssertionError("a run id must never be read as a PR")


def _view(status, conclusion="", jobs=()):
    return {"status": status, "conclusion": conclusion, "url": "u", "workflowName": "release-inputs", "headSha": "abc",
            "jobs": list(jobs)}


def _clock():
    t = [0]
    return lambda: t[0], lambda s: t.__setitem__(0, t[0] + s)


def test_waits_until_completed_then_green():
    clock, sleep = _clock()
    gh = _Gh([_view("queued"), _view("in_progress"), _view("completed", "success")])
    r = train.wait_run(gh, 5, 3600, sleep=sleep, clock=clock)
    assert r["ok"] and r["state"] == "green" and gh.reads == 3


def test_failure_names_the_failed_job():
    clock, sleep = _clock()
    gh = _Gh([_view("completed", "failure", [{"name": "build-msi", "conclusion": "failure"},
                                            {"name": "lint", "conclusion": "success"}])])
    r = train.wait_run(gh, 5, 3600, sleep=sleep, clock=clock)
    assert not r["ok"] and r["state"] == "red" and "build-msi" in r["why"] and "lint" not in r["why"]


def test_only_the_waiter_gives_up_and_never_reads_it_as_green():
    clock, sleep = _clock()
    r = train.wait_run(_Gh([_view("queued")]), 5, 100, sleep=sleep, clock=clock)
    assert not r["ok"] and r["state"] == "pending"


def test_cli_run_exit_codes(monkeypatch):
    monkeypatch.setattr(train, "GH", lambda repo: _Gh([_view("completed", "success")]))
    assert train.main(["ci-wait", "--run", "50599817943"]) == 0
    monkeypatch.setattr(train, "GH", lambda repo: _Gh([_view("completed", "failure")]))
    assert train.main(["ci-wait", "--run", "50599817943"]) == 1


def test_latest_resolves_the_newest_run_of_a_workflow(monkeypatch):
    monkeypatch.setattr(train, "GH", lambda repo: _Gh([_view("completed", "success")]))
    assert train.main(["ci-wait", "--run", "latest", "--workflow", "release-inputs.yml"]) == 0


def test_bare_number_above_the_newest_pr_is_refused_with_next(monkeypatch, capsys):
    monkeypatch.setattr(train, "GH", lambda repo: _Gh([_view("completed", "success")], newest=375))
    assert train.main(["ci-wait", "9999999"]) == 2
    assert "NEXT: fieldkit ship ci-wait --run 9999999" in capsys.readouterr().err


def test_a_real_pr_number_is_not_refused(monkeypatch):
    gh = _Gh([_view("completed", "success")], newest=375)
    assert train.newest_pr_number(gh) == 375
    monkeypatch.setattr(train, "GH", lambda repo: gh)
    monkeypatch.setattr(train, "ci_wait", lambda *a, **k: {"ok": True, "state": "merged", "pr": 375, "branch": "b",
                                                           "head": "h" * 10})
    import fieldkit.method.ci_wake as cw
    monkeypatch.setattr(cw, "begin", lambda *a, **k: None)
    monkeypatch.setattr(cw, "end", lambda *a, **k: None)
    assert train.main(["ci-wait", "375"]) == 0


def test_a_held_job_of_the_run_is_said_once_and_the_wait_goes_on(monkeypatch, capsys, tmp_path):
    """G19.230: `--run` looks like the wait on a pull request does, at most every HELD_LOOK_S."""
    from fieldkit.github import ghcore, why
    clock, sleep = _clock()
    looks = []

    def verdicts(*_a):
        looks.append(clock())
        return [{"verdict": "HELD", "job": "prove (1)", "line": "HELD prove (1): 99 min old"}]
    monkeypatch.setattr(ghcore, "reader", lambda: None)
    monkeypatch.setattr(why, "read_jobs", lambda gh, slug, rid: [{"id": rid}])
    monkeypatch.setattr(why, "_verdicts", verdicts)
    gh = _Gh([_view("in_progress")] * 40 + [_view("completed", "success")])
    gh.run, gh.repo = train.fkproc.run, str(tmp_path)
    r = train.wait_run(gh, 5, 3600, sleep=sleep, clock=clock)
    assert r["ok"] and capsys.readouterr().err.count("HELD prove (1)") == 1
    assert len(looks) > 1 and min(b - a for a, b in zip(looks, looks[1:])) >= train.HELD_LOOK_S
