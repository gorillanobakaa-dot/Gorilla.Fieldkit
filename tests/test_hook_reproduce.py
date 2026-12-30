"""The commit hook refuses only a failure that reproduces (2026-10-09: a timing test failed once under load and passed
3 of 3 alone). A failure that does not reproduce is logged in state/flaky-tests.log; one that does refuses."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / "hooks" / "pre-commit"
SH = shutil.which("sh")


def _expose(tmp_path, dirname, names):
    """Put the TEST interpreter on PATH under the given names.

    TRAP: a SYMLINK does not work here. A venv interpreter finds its pyvenv.cfg
    beside its own executable path, so a symlink from somewhere else silently
    falls back to the system interpreter, which has no pytest. The hook then
    correctly reports "no interpreter with pytest" and the test looks like a
    hook bug. Use a wrapper that execs the real path instead.
    """
    import sys
    d = tmp_path / dirname
    d.mkdir(exist_ok=True)
    for name in names:
        w = d / name
        w.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n', encoding="utf-8")
        w.chmod(0o755)
    return d


def _bin_with_python(tmp_path):
    return _expose(tmp_path, "bin", ("python", "python3"))


def _repo(tmp_path, test_body):
    r = tmp_path / "repo"
    (r / "hooks").mkdir(parents=True)
    (r / "tests").mkdir()
    shutil.copy(HOOK, r / "hooks" / "pre-commit")
    (r / "tests" / "test_x.py").write_text(test_body, encoding="utf-8")
    # PYTEST_*, FIELDKIT_*: CI sets test-evidence and reuse variables; a sharded (xdist) run hands its worker variables down, and the hook's own inner pytest must not inherit them
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "PYTEST_", "FIELDKIT_"))}
    env["PATH"] = f"{_bin_with_python(tmp_path)}:{env.get('PATH', '')}"
    env.pop("VIRTUAL_ENV", None)
    # the temp repo is not fieldkit, so the privacy scan needs the real package
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    env["FIELDKIT_ADMISSION_HOME"] = str(tmp_path / "admission")   # parallel workers must not queue on one machine-wide slot
    env["FIELDKIT_FULL_SUITE"] = "1"        # the reproduce logic of a suite run is under test, not the selection
    subprocess.run(["git", "init", "-q", str(r)], check=True, env=env)
    return r, env


def _run(r, env):
    p = subprocess.run([SH, "hooks/pre-commit"], cwd=r, capture_output=True, text=True, env=env, timeout=300)
    return p.returncode, p.stdout + p.stderr


FLAKY = '''from pathlib import Path
def test_once():
    m = Path(__file__).with_name("ran-once")
    if not m.exists():
        m.write_text("x")
        assert False, "first run fails"
'''


@pytest.mark.skipif(not SH, reason="no sh")
def test_a_failure_that_does_not_reproduce_is_logged_not_refused(tmp_path):
    r, env = _repo(tmp_path, FLAKY)
    rc, out = _run(r, env)
    assert "tests failed" not in out, out
    log = (r / "state" / "flaky-tests.log").read_text(encoding="utf-8")
    assert "tests/test_x.py::test_once" in log and "WARNING" in out


@pytest.mark.skipif(not SH, reason="no sh")
def test_a_failure_that_reproduces_refuses_the_commit(tmp_path):
    r, env = _repo(tmp_path, "def test_always():\n    assert False\n")
    rc, out = _run(r, env)
    assert rc == 1 and "commit refused" in out and "test_always" in out
    assert not (r / "state" / "flaky-tests.log").exists()


@pytest.mark.skipif(not SH, reason="no sh")
def test_a_collection_error_refuses_the_commit(tmp_path):
    r, env = _repo(tmp_path, "import no_such_module_anywhere\n")
    rc, out = _run(r, env)
    assert rc == 1 and "commit refused" in out


# ---------------------------------------------------------------------------
# 2026-10-13: the hook called a bare `python`, which does not exist on Debian
# (only python3). It therefore printed "tests failed - commit refused" when the
# tests had never run at all. Refusing was right; the stated reason was false,
# and a false reason sends somebody hunting a failure that does not exist.
# ---------------------------------------------------------------------------
@pytest.mark.skipif(not SH, reason="no sh")
def test_the_hook_finds_an_interpreter_even_without_a_bare_python(tmp_path):
    """PATH deliberately has python3 but NO `python`, which is normal Debian."""
    r, env = _repo(tmp_path, "def test_fine():\n    assert True\n")
    # python3 ONLY, no `python` alias: the normal Debian shape.
    bin_ = _expose(tmp_path, "onlypython3", ("python3",))
    env = dict(env, PATH=f"{bin_}:/usr/bin:/bin")
    env.pop("VIRTUAL_ENV", None)
    rc, out = _run(r, env)
    assert "COULD NOT RUN" not in out, out
    assert "tests failed" not in out, out


@pytest.mark.skipif(not SH, reason="no sh")
def test_no_interpreter_with_pytest_says_so_instead_of_blaming_the_tests(tmp_path):
    """The distinction that matters: 'nothing was verified' is not 'tests failed'."""
    r, env = _repo(tmp_path, "def test_fine():\n    assert True\n")
    # git stays reachable (a wrapper), every Python does not. 2026-10-16: with PATH holding only an empty folder, the
    # hook run by Git for Windows' sh (as in a real commit) died at its first line, "git: command not found", before
    # it looked for an interpreter, so the test failed only inside the commit hook.
    empty = tmp_path / "nointerp"
    empty.mkdir()
    g = empty / "git"
    g.write_text(f'#!/bin/sh\nexec "{Path(shutil.which("git")).as_posix()}" "$@"\n', encoding="utf-8", newline="\n")
    g.chmod(0o755)
    env = dict(env, PATH=str(empty))
    env.pop("VIRTUAL_ENV", None)
    rc, out = _run(r, env)
    assert rc == 1
    assert "COULD NOT RUN THE TESTS" in out
    assert "NOT a test failure" in out
    assert "tests failed - commit refused" not in out


@pytest.mark.skipif(not SH, reason="no sh")
def test_the_hook_runs_no_tests_by_default_and_ci_runs_them(tmp_path):
    """Owner order 2026-11-15: a failing test does not refuse the commit here; GitHub CI is where tests run."""
    r, env = _repo(tmp_path, "def test_always():\n    assert False\n")
    env.pop("FIELDKIT_FULL_SUITE")
    rc, out = _run(r, env)
    assert "no tests run here; GitHub CI" in out, out
    assert "tests failed" not in out and not (r / "state" / "flaky-tests.log").exists()


@pytest.mark.skipif(not SH, reason="no sh")
def test_the_hook_names_each_covering_test_once(tmp_path):
    """G18.51: the line that says what CI will run printed its list of test files twice, on every commit with a list
    (measured 2026-12-23: 23 file names, about 700 characters, printed twice). With no list it names none."""
    r, env = _repo(tmp_path, "def test_ok():\n    pass\n")
    env.pop("FIELDKIT_FULL_SUITE")
    rc, out = _run(r, env)
    line = next(ln for ln in out.splitlines() if "no tests run here" in ln)
    assert line.rstrip().endswith("runs whatever the change selects"), line
    subprocess.run(["git", "add", "tests/test_x.py"], cwd=r, check=True, env=env)
    rc, out = _run(r, env)
    line = next(ln for ln in out.splitlines() if "no tests run here" in ln)
    assert line.count("tests/test_x.py") == 1 and "whatever the change selects" not in line, line


@pytest.mark.skipif(not SH, reason="no sh")
def test_a_privacy_refusal_scans_once_and_prints_that_result(tmp_path):
    """Audit 2026-12-17: the hook ran the privacy scan a second time only to print the failure. G19.518: the scan now runs
    inside the one tail program, so that program is the only start and a separate `privacy scan` would make two."""
    r, env = _repo(tmp_path, "def test_ok():\n    pass\n")
    import sys
    log = tmp_path / "scans.log"
    for name in ("python", "python3"):   # the hook tries python first on Windows, python3 elsewhere: both count
        w = tmp_path / "bin" / name
        w.write_text(f'#!/bin/sh\ncase "$*" in *"hookrun tail"*|*"privacy scan"*) echo x >> "{log.as_posix()}";; esac\nexec "{sys.executable}" "$@"\n',
                     encoding="utf-8")
        w.chmod(0o755)
    (r / "leak.txt").write_text("C:" + "/Users/" + "realperson/Documents/x\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=r, check=True, env=env)
    rc, out = _run(r, env)
    assert rc == 1 and "privacy findings" in out, out
    # the scan runs inside the one tail program (hookrun): one start, no second scan program just to print it
    assert log.read_text().count("x") == 1, out
    assert out.count("privacy findings") == 1, out


@pytest.mark.skipif(not SH, reason="no sh")
def test_a_placeholder_author_email_refuses_the_commit(tmp_path):
    """R9 (2026-12-19): a commit by your-email@example.com is credited to a stranger on GitHub; refused before it exists."""
    r, env = _repo(tmp_path, "def test_ok():\n    pass\n")
    subprocess.run(["git", "config", "user.email", "your-email@example.com"], cwd=r, check=True, env=env)
    with open(r / ".git" / "config", "a", encoding="utf-8") as f:       # a GitHub clone
        f.write('[remote "origin"]\n\turl = https://github.com/x/y.git\n')
    rc, out = _run(r, env)
    assert rc == 2 and "stranger" in out and "your-email@example.com" in out, out


@pytest.mark.skipif(not SH, reason="no sh")
def test_g19_519_the_hook_runs_the_head_gates_in_one_program(tmp_path):
    """A placeholder author email is refused with exit 2 by the head group, before any test runs."""
    r, env = _repo(tmp_path, "def test_fine():\n    assert True\n")
    # identity only judges a clone of GitHub; the git helper it uses drops GIT_* variables, so write both settings
    # into the temp repo's own config (never the real one)
    for key, value in (("user.email", "you@example.com"), ("remote.origin.url", "https://github.com/x/y.git")):
        subprocess.run(["git", "config", key, value], cwd=r, check=True, env=env)
    rc, out = _run(r, env)
    assert rc == 2 and "stranger's email" in out, out


def test_g19_519_the_hook_calls_both_gate_groups_around_the_tests():
    text = HOOK.read_text(encoding="utf-8")
    head, tail = text.index("fieldkit.method.hookrun head"), text.index("fieldkit.method.hookrun tail")
    assert head < text.rindex("-m pytest") < tail
