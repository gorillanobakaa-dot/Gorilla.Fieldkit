"""G17.117: a repair in any project names its lesson before its first push."""
import subprocess

import pytest

from fieldkit.method import repairlesson as rl
from fieldkit.method import shippreflight

RULE = "port.one-file-can-have-two-names"


def git(cwd, *a):
    subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@localhost", *a], check=True,
                   capture_output=True)


@pytest.fixture
def product(tmp_path):
    """A product repository (not Fieldkit) with a repair on fix/x that nobody has pushed."""
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "commit", "-q", "--allow-empty", "-m", "start")
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(tmp_path, "switch", "-q", "-c", "fix/x")
    git(tmp_path, "commit", "-q", "--allow-empty", "-m", "repair the installer")
    return tmp_path


def test_a_repair_with_no_lesson_is_refused(product):
    assert "fix/x" in rl.gate(product)


@pytest.mark.parametrize("line", [RULE, "github/old-copy", "port.new https://github.com/o/Gorilla.Fieldkit/pull/7"])
def test_a_named_lesson_passes(product, line):
    git(product, "commit", "-q", "--allow-empty", "-m", f"more\n\nLesson: {line}")
    assert rl.gate(product) is None


@pytest.mark.parametrize("line", ["port.no-such-rule", "port.new https://example.com/pull/7"])
def test_a_lesson_nobody_can_find_is_refused(product, line):
    git(product, "commit", "-q", "--allow-empty", "-m", f"more\n\nLesson: {line}")
    assert "no don't rule" in rl.gate(product)


def test_a_request_already_sent_is_never_held(product):
    git(product, "update-ref", "refs/remotes/origin/fix/x", "HEAD")
    assert rl.gate(product) is None


def test_work_that_is_no_repair_is_not_asked(product):
    git(product, "branch", "-m", "feat/x")
    assert rl.gate(product) is None


def test_an_added_line_counts_and_a_removed_one_does_not():
    assert rl.finding("fix/x", [], "4\t0\tfieldkit/method/dont.yaml", set()) is None
    assert rl.finding("fix/x", [], "2\t0\tprojects/gorilla-web/cookbook.yaml", set()) is None
    assert rl.finding("fix/x", [], "0\t4\tfieldkit/method/dont.yaml", set())


def test_every_repository_gets_the_gate():
    row = next(g for g in shippreflight.EVERY_REPO if g["id"] == "repair-lesson")
    assert row["call"].__name__ == "repair_lesson_gate" and "Lesson:" in row["fix"]


def test_the_gate_never_stops_a_merge(product):
    """G17.117 point 2: the merge road joins members on a batch branch and asks the push gates there; a repair that is
    already sent, and a joined tree on a branch that is no fix/..., are never held by the lesson gate."""
    assert rl.gate(product)                                         # the push of a bare repair is asked
    git(product, "branch", "-m", "night/batch-20261226-0000")        # the merge train's own branch name
    assert rl.gate(product) is None
    git(product, "branch", "-m", "fix/x")
    git(product, "update-ref", "refs/remotes/origin/fix/x", "HEAD")  # the request is sent: its merge is never held
    assert rl.gate(product) is None
