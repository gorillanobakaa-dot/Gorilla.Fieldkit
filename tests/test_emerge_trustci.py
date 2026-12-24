"""Tests once: a `tests: ci` stage is skipped on green CI, fails on red CI, waits without CI, runs only with --local-tests."""
import pytest

from fieldkit.emerge import trustci
from fieldkit.emerge import runner as E
from test_emerge import PY, emerge, env, recipe, statuses  # noqa: F401 - env is a fixture

GIT_OK = {"rev-parse": "a" * 40, "status": ""}


def git_of(**kw):
    table = dict(GIT_OK, **kw)
    return lambda *a: table.get(a[0])


@pytest.fixture(autouse=True)
def slug(monkeypatch):
    monkeypatch.setattr(trustci.sync, "_slug", lambda repo: "o/r")


def decide(state, **kw):
    sleeps = []
    t = [0]
    out = trustci.decide("repo", kw.pop("git", git_of()), state=state, sleep=lambda s: (sleeps.append(s), t.__setitem__(0, t[0] + s)),
                         clock=lambda: t[0], wait_s=90, every_s=30, **kw)
    return out, sleeps


def test_green_ci_skips_the_stage():
    (v, line), _ = decide(lambda s, h: ("green", "3 green", "https://x/run/1"))
    assert v == "skip" and line.startswith("TRUSTED-CI https://x/run/1")


def test_red_ci_fails_with_the_link():
    (v, line), _ = decide(lambda s, h: ("red", "CI red", "https://x/run/2"))
    assert v == "fail" and "https://x/run/2" in line


def test_no_ci_waits_then_fails_and_never_runs_here():
    (v, line), sleeps = decide(lambda s, h: ("waiting", "no CI run yet", ""))
    assert v == "fail" and sleeps == [30, 30, 30] and "not run here" in line


def test_waiting_then_green_skips():
    seq = iter([("waiting", "running", ""), ("green", "ok", "u")])
    (v, _), sleeps = decide(lambda s, h: next(seq))
    assert v == "skip" and sleeps == [30]


def test_local_tests_flag_runs_here_without_asking_ci():
    (v, line), _ = decide(lambda s, h: pytest.fail("CI must not be asked"), local_tests=True)
    assert v == "run-local" and "--local-tests" in line


def test_dirty_tree_is_not_tested_and_says_so():
    (v, line), _ = decide(lambda s, h: pytest.fail("no CI result for a dirty tree"), git=git_of(status=" M a"))
    assert v == "skip" and line.startswith("NOT tested: dirty tree")


def test_a_commit_that_is_only_here_is_not_waited_for():
    """2026-12-22: after the autopilot fixed a build error and committed, the stage waited 60 minutes for a CI run that
    cannot exist for an unpushed commit. Now it says NOT tested at once and never asks CI."""
    (v, line), sleeps = decide(lambda s, h: pytest.fail("CI must not be asked for an unpushed commit"), git=git_of(branch=""))
    assert v == "skip" and line.startswith("NOT tested: " + "a" * 10 + " is not on any remote branch") and sleeps == []


def test_a_pushed_commit_is_still_waited_for():
    (v, line), sleeps = decide(lambda s, h: ("waiting", "no CI run yet", ""), git=git_of(branch="  origin/main"))
    assert v == "fail" and sleeps == [30, 30, 30]
    (v, line), _ = decide(lambda s, h: ("green", "ok", "https://x/run/9"), git=git_of(branch="  origin/feat/x"))
    assert v == "skip" and line.startswith("TRUSTED-CI")


def test_a_long_queue_is_waited_for_to_its_end():
    """Audit 2026-12-24: after one hour behind other runs the stage failed, with nothing broken."""
    seq = iter([("running", "CI still running", "")] * 20 + [("green", "ok", "u")])
    (v, line), sleeps = decide(lambda s, h: next(seq), git=git_of(branch="  origin/main"))
    assert v == "skip" and line.startswith("TRUSTED-CI") and len(sleeps) == 20


def test_ci_state_reads_check_runs():
    r = lambda ok, st="completed": [{"name": "t", "status": st, "conclusion": ok, "url": "u"}]
    pub = lambda rows: (lambda s, h: rows)
    no = lambda *a, **k: (_ for _ in ()).throw(OSError("no gh"))
    assert trustci.ci_state("o/r", "a" * 40, run=no, public=pub(r("success")))[0] == "green"
    assert trustci.ci_state("o/r", "a" * 40, run=no, public=pub(r("failure")))[0] == "red"
    assert trustci.ci_state("o/r", "a" * 40, run=no, public=pub(r(None, "in_progress")))[0] == "running"
    assert trustci.ci_state("o/r", "a" * 40, run=no, public=pub([]))[0] == "waiting"
    boom = lambda s, h: (_ for _ in ()).throw(OSError("offline"))
    assert trustci.ci_state("o/r", "a" * 40, run=no, public=boom)[0] == "nocheck"


def spec_tests(work, marker):
    return {"name": "demo", "vars": {"w": str(work)}, "sources": [{"id": "w", "git": "{w}", "track": "tree"}],
            "stages": [{"id": "test", "tests": "ci", "uses": [], "needs": [],
                        "run": {"cmd": [PY, "-c", f"open(r'{marker}','w').write('ran')"]}}]}


@pytest.mark.parametrize("verdict,line,ok,status,ran", [
    ("skip", "TRUSTED-CI u", True, "trusted-ci", False),
    ("skip", "NOT tested: dirty tree", True, "untested", False),
    ("fail", "red u", False, "failed", False),
    ("run-local", "--local-tests", True, "pass", True),
])
def test_runner_obeys_the_verdict(env, verdict, line, ok, status, ran):  # noqa: F811
    tmp, work = env
    marker = tmp / "ran.txt"
    rep = emerge(recipe(tmp, spec_tests(work, marker)), ci_decide=lambda root, git, local_tests=False: (verdict, line)).run()
    assert rep["ok"] is ok and statuses(rep)["test"] == status and marker.exists() is ran


def test_runner_passes_local_tests_flag(env):  # noqa: F811
    tmp, work = env
    seen = {}
    emerge(recipe(tmp, spec_tests(work, tmp / "m")),
           ci_decide=lambda root, git, local_tests=False: seen.setdefault("f", local_tests) and ("run-local", "x"),
           local_tests=True).run()
    assert seen["f"] is True


def test_recipes_mark_tests_ci():
    from fieldkit.emerge.recipe import Recipe
    r = Recipe.load("gorilla-opencode", strict=False)
    assert {s["id"] for s in r.stages if s.get("tests") == "ci"} == {"vet", "test"}
    assert Recipe.load("fieldkit", strict=False).by_id["test"]["tests"] == "ci"


def test_every_test_stage_says_ci_or_local_with_a_reason():
    from fieldkit.emerge.recipe import Recipe, available
    bad = []
    for name in available():
        for s in Recipe.load(name, strict=False).stages:
            if s["id"] in ("test", "vet"):
                mode = s.get("tests")
                if mode not in trustci.MODES or (mode == "local" and not s.get("tests_why")):
                    bad.append(f"{name}/{s['id']}")
    assert bad == [], f"mark `tests: ci`, or `tests: local` with tests_why: {bad}"


def test_inside_ci_the_stage_runs_and_never_waits_for_its_own_run():
    out = trustci.gate("repo", git_of(), env={"GITHUB_ACTIONS": "true"}, state=lambda s, h: pytest.fail("CI must not be asked"))
    assert out[0] == "run-local"


def test_outside_ci_the_gate_asks_ci():
    out = trustci.gate("repo", git_of(), env={}, state=lambda s, h: ("green", "3 green", "https://x/run/1"))
    assert out[0] == "skip"


def test_ci_ignore_skips_only_the_named_job():
    runs = [{"name": "go", "status": "completed", "conclusion": "success", "url": "u"},
            {"name": "local-build", "status": "completed", "conclusion": "failure", "url": "v"}]
    pub = lambda s, h: runs  # noqa: E731
    gh = lambda *a, **k: type("R", (), {"returncode": 1, "stdout": "", "stderr": "x"})()  # noqa: E731
    assert trustci.ci_state("o/r", "a" * 40, run=gh, public=pub)[0] == "red"
    assert trustci.ci_state("o/r", "a" * 40, run=gh, public=pub, ignore=("local-build",))[0] == "green"
    runs[0]["conclusion"] = "failure"
    assert trustci.ci_state("o/r", "a" * 40, run=gh, public=pub, ignore=("local-build",))[0] == "red"


def test_ci_only_judges_just_the_programs_own_jobs():
    runs = [{"name": "test (ubuntu-latest)", "status": "completed", "conclusion": "failure", "url": "a"},
            {"name": "e2e-l15 / e2e-gorilla-audit-linux", "status": "completed", "conclusion": "success", "url": "b"}]
    pub = lambda s, h: runs  # noqa: E731
    gh = lambda *a, **k: type("R", (), {"returncode": 1, "stdout": "", "stderr": "x"})()  # noqa: E731
    assert trustci.ci_state("o/r", "a" * 40, run=gh, public=pub)[0] == "red"
    assert trustci.ci_state("o/r", "a" * 40, run=gh, public=pub, only=("e2e-gorilla-audit",))[0] == "green"
    runs[1]["conclusion"] = "failure"
    assert trustci.ci_state("o/r", "a" * 40, run=gh, public=pub, only=("e2e-gorilla-audit",))[0] == "red"
    assert trustci.ci_state("o/r", "a" * 40, run=gh, public=pub, only=("nothing-like-it",))[0] == "waiting"


def test_the_audit_recipe_trusts_only_its_own_jobs():
    import yaml
    from pathlib import Path
    r = yaml.safe_load((Path(__file__).resolve().parent.parent / "fieldkit/emerge/recipes/gorilla-audit.yaml")
                       .read_text(encoding="utf-8"))
    assert next(s for s in r["stages"] if s["id"] == "test")["ci_only"] == ["e2e-gorilla-audit"]


def test_waiting_for_ci_rests_and_an_answer_at_once_does_not(monkeypatch):
    """2026-12-22: a guarded build that only waited for CI kept the one heavy slot for an hour; five jobs stood still."""
    from contextlib import contextmanager
    seen = []

    @contextmanager
    def resting(why):
        seen.append(why)
        yield True
        seen.append("over")
    monkeypatch.setattr(trustci.admission, "resting", resting)
    decide(lambda s, h: ("green", "ok", "u"))
    assert seen == []
    seq = iter([("waiting", "", ""), ("waiting", "", ""), ("green", "ok", "u")])
    decide(lambda s, h: next(seq))
    assert len(seen) == 2 and seen[0].startswith("GitHub CI on") and seen[1] == "over"
