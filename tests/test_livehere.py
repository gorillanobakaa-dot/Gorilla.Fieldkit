"""G19.475: a repair that passed its checks runs on this computer at once, ahead of main.

2026-12-27: the repair for 34 frozen plan rows was pushed at 21:19; the keeper on this computer ran the old code until
the owner asked at 21:50 why nobody had put it into the local copy."""
import subprocess

import json

import pytest

from fieldkit.core import livehere as L

WHO = (("user.email", "@".join(("t", "example.invalid"))), ("user.name", "t"), ("core.autocrlf", "false"))
OLD, NEW = "def tries():\n    return 4\n", "def tries():\n    return 1\n"


def git(d, *a):
    r = subprocess.run(["git", "-C", str(d), *a], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def write(d, name, text):
    p = d / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(text.encode())


@pytest.fixture
def two(tmp_path):
    """The installed tree (on main) and a work folder cloned from it on a repair branch."""
    tree, work = tmp_path / "installed", tmp_path / "work"
    tree.mkdir()
    git(tree, "init", "-q", "-b", "main")
    for k, v in WHO:
        git(tree, "config", k, v)
    for name in ("fieldkit/keeper.py", "fieldkit/autopilot/hardlines.py", "fieldkit/method/dont.yaml", "tests/test_x.py"):
        write(tree, name, OLD)
    write(tree, ".gitignore", "state/\n")
    git(tree, "add", "-A")
    git(tree, "commit", "-q", "-m", "main")
    git(tmp_path, "clone", "-q", str(tree), str(work))
    for k, v in WHO:
        git(work, "config", k, v)
    git(work, "checkout", "-q", "-b", "fix/tries")
    return tree, work


def change(work, *names, text=NEW):
    for n in names:
        write(work, n, text)
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "repair")


def test_a_repair_runs_in_the_installed_copy_at_once_and_nothing_is_committed_there(two):
    tree, work = two
    head = git(tree, "rev-parse", "HEAD")
    change(work, "fieldkit/keeper.py")
    said = L.go_live(work, tree, now=1)
    assert said.startswith(L.LIVE) and "fix/tries" in said
    assert (tree / "fieldkit/keeper.py").read_bytes().decode() == NEW
    assert git(tree, "rev-parse", "HEAD") == head, "main is not moved: the change is uncommitted"
    assert L.status(tree) == ["fix/tries: live here, not on main yet (1 file(s))"]
    assert L.go_live(work, tree).startswith(L.LIVE) and len(L.entries(tree)) == 1, "a second push of the same change is no fault"


def test_owner_files_rules_tests_and_merged_lists_wait_for_main(two):
    tree, work = two
    change(work, "fieldkit/autopilot/hardlines.py", "fieldkit/method/dont.yaml", "tests/test_x.py", "rules/CORE.md")
    assert L.go_live(work, tree).startswith(L.NOT)
    assert (tree / "fieldkit/autopilot/hardlines.py").read_bytes().decode() == OLD
    change(work, "fieldkit/keeper.py")
    assert L.go_live(work, tree).startswith(L.LIVE)
    assert (tree / "fieldkit/autopilot/hardlines.py").read_bytes().decode() == OLD, "the owner file stays as main has it"
    assert [p for p in ("fieldkit/autopilot/hardlines.py", "fieldkit/method/dont.yaml", "rules/CORE.md", "tests/t.py")
            if L.takes(p)] == []


def test_a_file_python_cannot_read_is_taken_off_again(two):
    tree, work = two
    change(work, "fieldkit/keeper.py", text="def tries(:\n")
    said = L.go_live(work, tree)
    assert said.startswith(f"{L.NOT}: taken off again") and "keeper.py" in said
    assert (tree / "fieldkit/keeper.py").read_bytes().decode() == OLD
    assert L.status(tree) == ["nothing is live here ahead of main"]


def test_a_copy_that_does_not_start_is_taken_off_again(two):
    tree, work = two
    change(work, "fieldkit/keeper.py")
    assert L.go_live(work, tree, smoke=lambda t: (False, "boom")).startswith(f"{L.NOT}: taken off again")
    assert (tree / "fieldkit/keeper.py").read_bytes().decode() == OLD


def test_a_change_that_does_not_fit_leaves_the_copy_alone_and_says_it_arrives_with_the_merge(two):
    tree, work = two
    change(work, "fieldkit/keeper.py")
    write(tree, "fieldkit/keeper.py", "def tries():\n    return 9\n")          # the installed copy differs on that line
    said = L.go_live(work, tree)
    assert said.startswith(L.NOT) and "arrives with the merge" in said
    assert "return 9" in (tree / "fieldkit/keeper.py").read_bytes().decode()


def test_off_takes_it_out_and_status_forgets_a_change_that_reached_main(two):
    tree, work = two
    change(work, "fieldkit/keeper.py")
    L.go_live(work, tree)
    assert L.off("fix/tries", tree) == "taken off: fix/tries"
    assert (tree / "fieldkit/keeper.py").read_bytes().decode() == OLD and L.entries(tree) == []
    L.go_live(work, tree)
    git(tree, "commit", "-q", "-am", "the merge brought the same lines")
    assert L.status(tree, state=lambda t, n: "MERGED") == ["fix/tries: on main now"] and L.entries(tree) == []


def test_only_a_real_push_of_a_repair_branch_goes_live_and_a_fault_never_fails_the_push(two, monkeypatch):
    tree, work = two
    monkeypatch.setattr(L, "settle", lambda: [])                     # never this computer's own installed copy
    assert L.after_push(work, "fix/tries", False) == "" and L.after_push(work, "feat/new", True) == ""
    monkeypatch.setattr(L, "go_live", lambda *a, **k: 1 / 0)
    assert L.after_push(work, "fix/tries", True).startswith(f". {L.NOT}: ZeroDivisionError")


def test_g19_475_a_live_change_whose_tests_went_red_comes_off_and_a_green_one_stays(two):
    tree, work = two
    change(work, "fieldkit/keeper.py")
    L.go_live(work, tree)
    assert L.settle(tree, look=lambda t, n: "") == [] and len(L.entries(tree)) == 1
    said = L.settle(tree, look=lambda t, n: "red")
    assert len(said) == 1 and said[0].startswith("taken off: fix/tries: its tests are red on GitHub")
    assert (tree / "fieldkit/keeper.py").read_bytes().decode() == OLD and L.entries(tree) == []


@pytest.mark.parametrize("checks, want", [
    ([{"name": "test (ubuntu-latest)", "conclusion": "FAILURE"}], "red"),
    ([{"name": "test (windows-latest)", "conclusion": "SUCCESS"}, {"name": "shard (ubuntu-latest, 2)", "conclusion": "FAILURE"}], ""),
    ([{"name": "test (ubuntu-latest)", "conclusion": None}], ""),
    ([], ""),
])
def test_g19_475_only_a_failed_required_test_reads_red_and_an_unread_github_reads_nothing(tmp_path, checks, want):
    class Out:
        stdout = json.dumps({"state": "OPEN", "statusCheckRollup": checks})

    class Closed:
        stdout = json.dumps({"state": "CLOSED", "headRefOid": "abc", "statusCheckRollup": checks})
    asked = []
    assert L._pr_look(tmp_path, "fix/tries", run=lambda cmd, **k: asked.append(cmd) or Out) == want
    assert asked[0][:4] == ["gh", "pr", "view", "fix/tries"], "the whole list of checks, not the first 100 of `gh pr list`"
    orig = L._in_main
    L._in_main = lambda t, h: False
    try:
        assert L._pr_look(tmp_path, "fix/tries", run=lambda *a, **k: Closed) == "closed", "closed and not merged: proof, it comes off"
        L._in_main = lambda t, h: True
        assert L._pr_look(tmp_path, "fix/tries", run=lambda *a, **k: Closed) == "", "closed by the train, head in main: merged"
    finally:
        L._in_main = orig
    Closed.stdout = json.dumps({"state": "MERGED", "statusCheckRollup": checks})
    assert L._pr_look(tmp_path, "fix/tries", run=lambda *a, **k: Closed) == "", "merged is main's business, not a take-off"
    assert L._pr_look(tmp_path, "fix/tries", run=lambda *a, **k: 1 / 0) == ""


def test_g19_475_live_list_reaches_the_tool_with_its_own_words(monkeypatch):
    from fieldkit.core import installed
    got = []
    monkeypatch.setattr(L, "main", lambda a: got.append(list(a)) or 0)
    assert installed.main(["live", "--list"]) == 0 and installed.main(["live", "--off", "fix/x"]) == 0
    assert got == [["--list"], ["--off", "fix/x"]]


def test_g19_475_a_change_sent_a_second_time_replaces_its_first_version(two):
    tree, work = two
    change(work, "fieldkit/keeper.py")
    L.go_live(work, tree)
    change(work, "fieldkit/keeper.py", text="def tries():\n    return 2\n")
    assert L.go_live(work, tree).startswith(L.LIVE)
    assert "return 2" in (tree / "fieldkit/keeper.py").read_bytes().decode() and len(L.entries(tree)) == 1
    assert L.off("fix/tries", tree) == "taken off: fix/tries" and (tree / "fieldkit/keeper.py").read_bytes().decode() == OLD


def test_g19_475_a_change_comes_off_after_main_moved_its_lines_and_what_was_there_is_kept(two):
    tree, work = two
    change(work, "fieldkit/keeper.py")
    write(work, "fieldkit/new_tool.py", "X = 1\n")
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "a new file too")
    L.go_live(work, tree)
    write(tree, "fieldkit/keeper.py", "def tries():\n    return 1  # main moved this line\n")   # undoing the lines fails now
    assert L.off("fix/tries", tree) == "taken off: fix/tries" and L.entries(tree) == []
    assert (tree / "fieldkit/keeper.py").read_bytes().decode() == OLD and not (tree / "fieldkit/new_tool.py").exists()
    kept = sorted(p.name for p in L.folder(tree).rglob("*") if p.name.startswith("before-") or p.name == "new_tool.py")
    assert len(kept) == 3, kept                                    # the patch of the old lines, the folder, the new file in it


def test_settle_takes_off_only_a_proven_dead_change(two):
    tree, work = two
    change(work, "fieldkit/keeper.py")
    assert L.go_live(work, tree, now=1).startswith(L.LIVE)
    for unproven in ("open", "merged", None, "unknown"):
        assert L.settle(tree, look=lambda t, n, u=unproven: u) == []
        assert (tree / "fieldkit/keeper.py").read_bytes().decode() == NEW
    said = L.settle(tree, look=lambda t, n: "closed")
    assert said and said[0].startswith("taken off: fix/tries")
    assert (tree / "fieldkit/keeper.py").read_bytes().decode() == OLD
    assert L.entries(tree) == []


def test_g19_490_a_sync_keeps_two_unmerged_repairs_and_the_list_calls_neither_merged(two):
    tree, work = two
    change(work, "fieldkit/keeper.py")
    L.go_live(work, tree)
    assert (tree / "fieldkit/keeper.py").read_bytes().decode() == NEW
    git(tree, "checkout", "-q", "--", "fieldkit/keeper.py")          # what the sync's move did to it
    assert (tree / "fieldkit/keeper.py").read_bytes().decode() == OLD
    out = L.status(tree, state=lambda t, n: "OPEN")
    assert "NOT live here and not merged" in out[0] and "on main now" not in out[0] and len(L.entries(tree)) == 1
    assert L.again(tree) == []
    assert (tree / "fieldkit/keeper.py").read_bytes().decode() == NEW
    assert L.status(tree, state=lambda t, n: "OPEN")[0].startswith("fix/tries: live here")

# ---------------------------------------------------------------- G19.493: a live change leaves the keeper reading GitHub

def _answers(*said):
    """A read check that answers in turn, and counts how often it was asked."""
    left, asked = list(said), []

    def reads(tree):
        asked.append(tree)
        return left.pop(0)
    return reads, asked


def test_g19_493_a_change_that_stops_the_keeper_reading_github_is_taken_off_again(two):
    """2026-12-28 04:06-04:21: a job's change asked GitHub for the commits of every open pull request; GitHub refused
    the whole question, every plan row said "GitHub not read" and seven of eight job places stood free."""
    tree, work = two
    change(work, "fieldkit/lifecycle/keeper.py")
    reads, asked = _answers((True, ""), (False, "GraphQL: 1,000,000 possible nodes exceeds the limit"))
    said = L.go_live(work, tree, reads=reads)
    assert said.startswith(f"{L.NOT}: taken off again") and "no longer does" in said and "1,000,000" in said
    assert not (tree / "fieldkit/lifecycle/keeper.py").exists() and len(asked) == 2, "off again, asked before and after"


def test_g19_493_github_silent_before_the_change_proves_nothing_against_it(two):
    tree, work = two
    change(work, "fieldkit/lifecycle/keeper.py")
    reads, asked = _answers((False, "gh: no network"))
    assert L.go_live(work, tree, reads=reads).startswith(L.LIVE) and len(asked) == 1


def test_g19_493_a_change_outside_the_keeper_asks_github_nothing(two):
    tree, work = two
    change(work, "fieldkit/keeper.py")
    reads, asked = _answers()
    assert L.go_live(work, tree, reads=reads).startswith(L.LIVE) and asked == []


class _Busy:
    """The writer lock, held by another process for `n` looks."""

    def __init__(self, n):
        self.n, self.log = n, []

    def take(self):
        self.n -= 1
        self.log.append("take")
        return self.n < 0

    def release(self):
        self.log.append("release")


def test_g19_496_a_second_writer_waits_for_the_first_and_gives_the_lock_back(two):
    """2026-12-28 05:48: two rebuilds at once left the installed copy without its main file."""
    tree, _ = two
    lock, slept, inside = _Busy(2), [], []
    with L.alone(tree, sleep=slept.append, lock=lock):
        inside.append(list(slept))
        with L.alone(tree, sleep=slept.append, lock=_Busy(99)):     # the same process again: no second wait
            inside.append("again")
    assert inside == [[1, 1], "again"] and lock.log == ["take", "take", "take", "release"], (inside, lock.log)
    assert L._MINE == []


def test_g19_496_a_file_the_commit_has_is_back_when_a_writer_leaves(two):
    tree, work = two
    change(work, "fieldkit/keeper.py")
    (tree / "fieldkit" / "autopilot" / "hardlines.py").unlink()      # what the race left behind
    said = L.go_live(work, tree, now=1)
    assert said.startswith(L.LIVE), said
    assert (tree / "fieldkit" / "autopilot" / "hardlines.py").read_text() == OLD
    assert (tree / "fieldkit" / "keeper.py").read_text() == NEW, "the live change itself stays"


def test_g19_496_taking_off_and_settling_hold_the_same_lock(two, monkeypatch):
    tree, work = two
    change(work, "fieldkit/keeper.py")
    L.go_live(work, tree, now=1)
    seen = []
    real = L.alone

    def spy(*a, **k):
        seen.append(len(L._MINE))
        return real(*a, **k)
    monkeypatch.setattr(L, "alone", spy)
    assert L.settle(tree, look=lambda t, n: "red")[0].startswith("taken off: fix/tries")
    assert seen == [0, 1], seen                                      # settle takes it, off finds it held


def test_g19_496_a_sync_puts_repairs_on_again_under_the_writer_lock(two, monkeypatch):
    """`installed sync` rebuilt the live changes with no lock: a job sending a repair at that moment met it."""
    tree, work = two
    change(work, "fieldkit/keeper.py")
    L.go_live(work, tree, now=1)
    held = []
    real = L._rebuilt

    def spy(*a, **k):
        held.append(len(L._MINE))
        return real(*a, **k)
    monkeypatch.setattr(L, "_rebuilt", spy)
    L.again(tree)
    assert held == [1], held                                         # the rebuild ran while this process held the lock
    assert L._MINE == []                                             # and the lock is given back


def test_g19_496_sync_holds_the_writer_lock(two, monkeypatch):
    from fieldkit.core import installed
    seen = []

    class Spy:
        def __init__(self, tree, *a, **k):
            self.tree = tree

        def __enter__(self):
            seen.append(("in", str(self.tree)))

        def __exit__(self, *a):
            seen.append(("out", str(self.tree)))
    monkeypatch.setattr(L, "alone", Spy)
    wrapped = installed._one_writer(lambda tree, *a: seen.append(("body", str(tree))))
    wrapped(two[0])
    assert [k for k, _ in seen] == ["in", "body", "out"]


def test_a_name_a_changed_file_no_longer_defines_is_found(tmp_path):
    pytest.importorskip("pyflakes")
    (tmp_path / "a.py").write_text("def f():\n    return gone_name\n")
    assert L._undefined(tmp_path / "a.py") == "gone_name"
    (tmp_path / "b.py").write_text("def f():\n    return 1\n")
    assert L._undefined(tmp_path / "b.py") == ""


def test_every_row_unread_twice_says_where_to_look():
    from fieldkit.lifecycle import slotfill
    st, w = {}, {"R1": "GitHub not read, no row started: X", "R2": "GitHub not read, no row started: X"}
    assert slotfill.github_unread_said(st, w) == ""
    assert "changes live on this computer" in slotfill.github_unread_said(st, w)
    assert slotfill.github_unread_said(st, w) == ""
    assert slotfill.github_unread_said(st, {"R1": "has a job"}) == "" and st["github_unread"] == 0


def test_g19_490_two_repairs_that_both_add_lines_to_the_end_of_one_file_both_go_on(two):
    tree, work = two
    git(work, "checkout", "-q", "-b", "fix/second")
    change(work, "fieldkit/keeper.py", text=OLD + "# second\n")
    L.go_live(work, tree, now=1)
    git(work, "checkout", "-q", "fix/tries")
    change(work, "fieldkit/keeper.py", text=OLD + "# first\n")
    said = L.go_live(work, tree, now=2)
    text = (tree / "fieldkit/keeper.py").read_bytes().decode()
    assert "# second" in text and "# first" in text, said
    assert len(L.entries(tree)) == 2
    assert L.again(tree) == [] and "# first" in (tree / "fieldkit/keeper.py").read_bytes().decode()


def _run_copy_of(tree, tmp_path, commit=None):
    """A site-packages folder holding the wheel built from `tree`, and the stamp that says so."""
    site = tmp_path / "site-packages"
    write(site, "fieldkit/keeper.py", OLD)
    return site, {"source": str(tree), "commit": commit or git(tree, "rev-parse", "HEAD")}


def test_g19_505_a_live_repair_reaches_the_copy_fk_runs_and_comes_off_there_too(two, tmp_path, monkeypatch):
    tree, work = two
    site, stamp = _run_copy_of(tree, tmp_path)
    real = L.run_copy
    monkeypatch.setattr(L, "run_copy", lambda t, g: real(t, g, stamp=stamp, purelib=site))
    change(work, "fieldkit/keeper.py", "fieldkit/new_tool.py")
    assert L.go_live(work, tree).startswith(L.LIVE)
    assert (site / "fieldkit/keeper.py").read_bytes() == NEW.encode()
    assert (site / "fieldkit/new_tool.py").read_bytes() == NEW.encode()
    assert not list(site.rglob("*.live-tmp"))
    assert L.off("fix/tries", tree) == "taken off: fix/tries"
    assert (site / "fieldkit/keeper.py").read_bytes() == OLD.encode()
    assert not (site / "fieldkit/new_tool.py").exists()


def test_g19_505_a_copy_built_from_another_commit_or_folder_is_left_alone(two, tmp_path, monkeypatch):
    tree, work = two
    site, stamp = _run_copy_of(tree, tmp_path, commit="0" * 40)
    assert L.run_copy(tree, stamp=stamp, purelib=site) is None                  # an older wheel: the update rebuilds it
    good = dict(stamp, commit=git(tree, "rev-parse", "HEAD"))
    assert L.run_copy(tree, stamp=good, purelib=site) == site
    assert L.run_copy(tree, stamp=dict(good, source=str(work)), purelib=site) is None
    assert L.run_copy(tree, stamp={}, purelib=site) is None
    assert L.run_copy(tree, stamp=good, purelib=tmp_path / "no-such") is None
    assert L.to_run_copy(tree, {"fieldkit/keeper.py"}, None) == 0
    monkeypatch.setattr(L, "run_copy", lambda t, g: 1 / 0)
    assert L._follow(tree, set(), L.installed._git) == 0                        # a fault there never fails the writer


def test_g19_496_files_a_writer_left_missing_are_written_back_and_said_once(two, capsys):
    tree, _ = two
    with L.alone(tree):
        (tree / "fieldkit/keeper.py").unlink()
    assert (tree / "fieldkit/keeper.py").exists()
    assert "1 missing file(s) written back" in capsys.readouterr().err
    assert "fieldkit/keeper.py" in (L.folder(tree) / "restored.txt").read_text(encoding="utf-8")


def test_g19_505_the_line_says_what_reached_the_fk_copy(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "run_copy", lambda tree, git=None: None)
    assert "waits for the next update" in L._run_copy_word(tmp_path, f"{L.LIVE}: x", None)
    assert L._run_copy_word(tmp_path, f"{L.NOT}: x", None) == ""
    there = tmp_path / "site"
    (tmp_path / "fieldkit").mkdir()
    (tmp_path / "fieldkit/a.py").write_text("new\n")
    monkeypatch.setattr(L, "run_copy", lambda tree, git=None: there)
    monkeypatch.setattr(L, "_live_files", lambda tree: {"fieldkit/a.py"})
    assert "1 file(s) reached" in L._run_copy_word(tmp_path, f"{L.LIVE}: x", None)
    assert (there / "fieldkit/a.py").read_text() == "new\n"


_OTHER = """
import sys, pathlib
from fieldkit.core import livehere as L
tree, mark = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
(mark / "asked").write_text("1")
with L.alone(tree):
    (mark / "inside").write_text("1")
"""


def test_g19_496_a_second_program_waits_in_the_real_lock_until_the_first_leaves(two, tmp_path):
    """Step 5: two real processes, the real system lock: the second enters only after the first has left."""
    import os
    import sys
    import time
    tree, _ = two
    mark = tmp_path / "mark"
    mark.mkdir()
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, [str(L.__file__).rsplit("fieldkit", 1)[0], os.environ.get("PYTHONPATH")])))
    with L.alone(tree):
        p = subprocess.Popen([sys.executable, "-c", _OTHER, str(tree), str(mark)], env=env)
        try:
            end = time.monotonic() + 60
            while not (mark / "asked").exists() and time.monotonic() < end and p.poll() is None:
                time.sleep(0.05)
            assert (mark / "asked").exists(), "the case: the second program is at the lock"
            time.sleep(1.5)                                  # the second polls once a second: a broken lock lets it in now
            assert not (mark / "inside").exists(), "the second program got in while the first held the lock"
        except BaseException:
            p.kill()
            raise
    assert p.wait(timeout=60) == 0
    assert (mark / "inside").exists()
