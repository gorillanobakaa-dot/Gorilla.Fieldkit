"""G11.45: a base that requires no check gets the two checks the PR proved green; never a name that did not report."""
import json
import subprocess

from fieldkit.method import ship
from fieldkit.method import shipbootstrap as sb
from fieldkit.method import shipdoctor as sd
from tests.test_ship_auto import URL, Gh, go

NAMES = ["checks (ubuntu-latest)", "checks (windows-latest)"]


def row(name, status="completed", conclusion="success"):
    return {"name": name, "status": status, "conclusion": conclusion}


def test_green_names_wait_for_running_and_red():
    assert sb.green_names([])[0] == []
    assert "still running" in sb.green_names([row("a"), row("b", "in_progress", None)])[1]
    assert "not green" in sb.green_names([row("a"), row("b", conclusion="failure")])[1]
    assert sb.green_names([row("b"), row("a")]) == (["a", "b"], "")


def test_both_systems_needed(tmp_path):
    assert sb.both_systems(NAMES, tmp_path) == (sorted(NAMES), "")
    names, why = sb.both_systems(NAMES[:1], tmp_path)
    assert names == [] and "windows" in why


class Boot(Gh):
    def __init__(self, checks, **kw):
        super().__init__(**kw)
        self.checks = checks

    def __call__(self, cmd, **kw):
        if cmd[1] == "api" and "check-runs" in cmd[2]:
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"check_runs": self.checks}), "")
        return super().__call__(cmd, **kw)


def test_bootstrap_requires_exactly_the_reported_names():
    seen = {}

    def doctor(slug, change, checks=None):
        seen["checks"] = checks
        return {"state": "fixed", "failed": []}
    r = sb.bootstrap(ship._gh, Boot([row(n) for n in NAMES]), ".", "o/r", "a" * 40, doctor)
    assert r["ok"] and seen["checks"] == sorted(NAMES)


def test_bootstrap_does_nothing_while_a_system_is_not_green():
    called = []
    for checks in ([row(NAMES[0])], [row(NAMES[0]), row(NAMES[1], "queued", None)],
                   [row(NAMES[0]), row(NAMES[1], conclusion="failure")]):
        r = sb.bootstrap(ship._gh, Boot(checks), ".", "o/r", "a" * 40, lambda *a, **k: called.append(1))
        assert not r["ok"] and r["why"]
    assert not called


def test_auto_merges_after_a_bootstrap_and_waits_without_one():
    state = {"on": False}

    class G(Gh):
        def __call__(self, cmd, **kw):
            if cmd[1] == "api" and state["on"]:
                self.rules = [{"type": "required_status_checks",
                               "parameters": {"required_status_checks": [{"context": n} for n in NAMES]}}]
            return super().__call__(cmd, **kw)

    def boot(gh, run, repo, slug, sha):
        state["on"] = True
        return {"ok": True, "names": NAMES, "why": ""}
    gh = G(prs=[{"number": 7, "url": URL}], rules=())
    r, _ = go(gh, bootstrapper=boot)
    assert r["ok"] and gh.did("pr merge") and r["bootstrapped"] == NAMES
    state["on"] = False
    gh = G(prs=[{"number": 7, "url": URL}], rules=())
    r, _ = go(gh, bootstrapper=lambda *a: {"ok": False, "names": [], "why": "still running: x"})
    assert not r["ok"] and r["state"] == "no-required-checks" and "still running" in r["error"]
    assert not gh.did("pr merge")


def test_no_bootstrap_when_some_check_is_already_required():
    one = [{"type": "required_status_checks",
            "parameters": {"required_status_checks": [{"context": "test (ubuntu-latest)"}]}}]

    def never(*a):
        raise AssertionError("bootstrap must not run")
    r, _ = go(Gh(prs=[{"number": 7, "url": URL}], rules=one), bootstrapper=never)
    assert r["state"] == "no-required-checks"


def test_doctor_requires_the_given_checks_not_the_default_names():
    w = sd.wanted("o/r", {"defaults": {"required_checks": "both-os"}}, checks=NAMES)
    assert w["required_checks"] == NAMES


def test_doctor_runs_with_ships_gh_environment_and_it_is_put_back():
    from fieldkit.github import engine
    seen = {}

    def doctor(slug, change, checks=None):
        seen["env"] = engine.ENV
        return {"state": "fixed", "failed": []}
    assert engine.ENV is None
    sb.bootstrap(ship._gh, Boot([row(n) for n in NAMES]), ".", "o/r", "a" * 40, doctor)
    assert seen["env"] and seen["env"].get("FIELDKIT_SHIP_PUSH") == "1" and engine.ENV is None
