"""The stranger test (2026-10-20): a fresh clone, venv and HOME; every step a row; the first broken step stops it."""
from pathlib import Path
from types import SimpleNamespace

from fieldkit.method import stranger as st


def test_a_stranger_has_a_fresh_home_and_no_pointer_to_the_owners_fieldkit():
    env = st.stranger_env("/tmp/h", base={"HOME": "/u", "USERPROFILE": "C:/u", "PYTHONPATH": "/fk", "FIELDKIT_ROOT": "/fk",
                                           "PFIND_CHROMA_PYTHON": "/py", "GH_TOKEN": "x", "PATH": "/bin"})
    assert env["HOME"] == env["USERPROFILE"] == str(Path("/tmp/h")) and env["PATH"] == "/bin"
    for leaked in ("PYTHONPATH", "FIELDKIT_ROOT", "PFIND_CHROMA_PYTHON", "GH_TOKEN"):     # an allowlist, not a denylist
        assert leaked not in env
    assert env["LOCALAPPDATA"].startswith(str(Path("/tmp/h"))) and env["XDG_CONFIG_HOME"].startswith(str(Path("/tmp/h")))


def test_failing_tests_are_named():
    out = "x\nFAILED tests/a.py::test_one - boom\nFAILED tests/b.py::test_two\n2 failed, 9 passed\n"
    assert st.failing_tests(out) == ["tests/a.py::test_one", "tests/b.py::test_two"]


def _runner(calls, pytest_rc=0, clone_rc=0):
    def run(cmd, **kw):
        calls.append((cmd, kw.get("env")))
        c = " ".join(map(str, cmd))
        if "clone" in c:
            Path(cmd[-1]).mkdir(parents=True, exist_ok=True)
            return SimpleNamespace(returncode=clone_rc, stdout="", stderr="fatal: no such ref" if clone_rc else "")
        if "-m pytest" in c:
            out = "FAILED tests/t.py::test_x - e\n1 failed, 5 passed in 1s\n" if pytest_rc else "6 passed in 1s\n"
            return SimpleNamespace(returncode=pytest_rc, stdout=out, stderr="")
        return SimpleNamespace(returncode=0, stdout="main\n", stderr="")
    return run


def test_every_step_is_a_row_and_the_suite_runs_with_the_fresh_home(tmp_path):
    calls = []
    r = st.run(tmp_path / "repo", ref="main", keep=True, say=lambda m: None, runner=_runner(calls), work=tmp_path / "w")
    assert r["ok"] and [x["step"] for x in r["rows"]][:3] == ["fresh clone", "fresh virtual environment", 'pip install -e ".[test]"']
    env = next(e for c, e in calls if "-m pytest" in " ".join(map(str, c)))
    assert env["HOME"] == str(tmp_path / "w" / "home") and (tmp_path / "w" / "home" / "Documents").is_dir()


def test_a_failing_suite_fails_the_test_and_names_the_tests(tmp_path):
    r = st.run(tmp_path / "repo", ref="main", keep=True, say=lambda m: None, runner=_runner([], pytest_rc=1),
               work=tmp_path / "w")
    suite = next(x for x in r["rows"] if x["step"].startswith("test suite"))
    assert not r["ok"] and not suite["ok"] and "tests/t.py::test_x" in suite["evidence"]


def test_a_failed_clone_stops_before_anything_else(tmp_path):
    calls = []
    r = st.run(tmp_path / "repo", ref="nope", keep=True, say=lambda m: None, runner=_runner(calls, clone_rc=1),
               work=tmp_path / "w")
    assert not r["ok"] and len(r["rows"]) == 1 and not any("pip" in " ".join(map(str, c)) for c, _ in calls)


def _detached(calls):
    inner = _runner(calls)

    def run(cmd, **kw):
        if "rev-parse" in cmd:
            return SimpleNamespace(returncode=0, stdout="HEAD\n", stderr="")
        return inner(cmd, **kw)
    return run


def test_a_detached_checkout_is_cloned_without_a_branch_name(tmp_path):
    """2026-12-08: the installed checkout is detached; `--branch HEAD` failed with "Remote branch HEAD not found"."""
    calls = []
    r = st.run(tmp_path / "repo", keep=True, say=lambda m: None, runner=_detached(calls), work=tmp_path / "w")
    clone = next(c for c, _ in calls if "clone" in c)
    assert r["ok"] and "--branch" not in clone and "HEAD" not in clone


def test_install_only_runs_no_suite_and_says_so(tmp_path):
    calls, said = [], []
    r = st.run(tmp_path / "repo", ref="main", keep=True, say=said.append, runner=_runner(calls, pytest_rc=1),
               work=tmp_path / "w", suite=False)
    assert r["ok"] and r["suite"] == "not run" and not any("pytest" in c for c, _ in calls)
    assert "NOT RUN" in said[-1]


def test_each_long_step_is_named_before_it_runs(tmp_path, capsys):
    st.run(tmp_path / "repo", ref="main", keep=True, say=lambda m: None, runner=_runner([]), work=tmp_path / "w")
    err = capsys.readouterr().err
    assert err.index("cloning") < err.index("installing") < err.index("test suite")


def _git(answers):
    """A runner that answers `git rev-list --count A..B` and rev-parse from `answers`."""
    def run(cmd, **kw):
        return SimpleNamespace(returncode=0, stdout=answers.get(cmd[-1], "0") + "\n", stderr="")
    return run


def test_an_old_local_branch_is_not_what_a_stranger_gets():
    """2026-12-08: local main was five days old, so the test ran code whose windows had been repaired since."""
    up, down = "refs/heads/main..refs/remotes/origin/main", "refs/remotes/origin/main..refs/heads/main"
    sha = {"refs/remotes/origin/main": "abc123"}
    assert st.behind_origin("r", "main", _git({up: "90", down: "0", **sha})) == (90, "abc123")
    assert st.behind_origin("r", "main", _git({up: "0", down: "0", **sha})) == (0, "")
    assert st.behind_origin("r", "main", _git({up: "90", down: "2", **sha})) == (0, "")       # own work: as asked


def test_a_run_that_opens_windows_is_stopped_and_says_why():
    class Opened:
        halted = True
        events = [{"at": 0, "pid": 9, "chain": [{"pid": 9, "name": "python", "cmd": "python -m fieldkit x", "cwd": ""}]}] * 3

        def __init__(self, pid, halt):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False
    out, why = st.quiet_screen(lambda: "done", guard=Opened)
    assert out == "done" and why.startswith("stopped: it opened 3 windows")


def test_a_run_without_windows_is_left_alone():
    from fieldkit.hog import flash
    assert st.quiet_screen(lambda: 5, guard=lambda pid, halt: flash.Guard(pid, halt, watcher=lambda *a, **k: [])) == (5, "")


def test_the_default_run_starts_no_suite_and_run_suite_asks_for_it(monkeypatch):
    seen = []
    monkeypatch.setattr(st, "run", lambda *a, **k: seen.append(k["suite"]) or {"ok": True})
    st.main(["--json"])
    st.main(["--json", "--run-suite"])
    assert seen == [False, True]
