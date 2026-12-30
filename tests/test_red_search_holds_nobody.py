"""G19.568 (step 5 of G19.566): while a red bundle is searched, the green changes that are not its members go into ONE
bundle of their own, tested beside the halves. 2026-12-29 14:01-14:45: 17 to 18 green changes waited."""
import subprocess

import pytest

from fieldkit.method import batch
from tests.test_batch import POL, _collect, finder_with, make_red_world, world  # noqa: F401

pytestmark = pytest.mark.usefixtures("loop_parts_empty")


def _run_with_outsiders(w, monkeypatch, members, outsiders):
    gh = w["gh"]
    make_red_world(w, members, 1)
    for i in range(members + 1, members + 1 + outsiders):
        w["pr"](i, f"feat/m{i}", card=f"m{i}.txt", test=(f"ok{i}", "def test_ok():\n    assert True\n"))
    first = {"done": False}

    def collect(g, p=None, m=None, only=None):
        c = _collect(g)
        c["take"] = [x for x in c["take"] if x["pr"] < 100]     # the real collect leaves out the queue's own batch pull requests
        if not first["done"]:                       # the run's first look: the outsiders are not green yet
            first["done"] = True
            c["take"] = [x for x in c["take"] if x["pr"] <= members]
        return c
    monkeypatch.setattr(batch, "collect", collect)
    seen = []

    def wait(n):
        br = gh.prs_[n]["headRefName"]
        files = subprocess.run(["git", "-C", str(w["bare"]), "diff", "--name-only", f"main...{br}"],
                               capture_output=True, text=True).stdout.split()
        seen.append(files)
        if "tests/test_bad.py" in files:
            return {"ok": False, "state": "red", "log": ["FAILED tests/test_bad.py::test_y - assert False"]}
        return {"ok": True}
    tmap = {i: {"tests/test_bad.py"} for i in range(1, members + outsiders + 1)}
    r = batch.run(w["repo"], gh, pol=POL, push=w["push"], waiter=wait, finder=finder_with(tmap))
    return r, seen


def _open_before_second_ci(w):
    """How many bundles were opened (opened / half-ahead rows) between the first and the second ci row."""
    rows, cis, open_now = batch.read_journal(w["repo"]), 0, []
    for row in rows:
        if row.get("kind") == "ci":
            cis += 1
        elif cis == 1 and row.get("kind") in ("opened", "half-ahead"):
            open_now.append(set(row.get("members") or ()))
    assert cis >= 2, rows                           # the case is there: a second round was tested
    return open_now


def _holds(files, nums):
    return all(any(f"m{i}.txt" in f for f in files) for i in nums)


def test_green_changes_outside_a_red_search_form_one_bundle_beside_the_halves(world, monkeypatch):
    r, seen = _run_with_outsiders(world, monkeypatch, 4, 3)
    assert len(seen) >= 3 and "tests/test_bad.py" in seen[0], seen     # the case is there: a red bundle first
    assert _holds(seen[1], (5, 6, 7)), seen[1]                         # the next bundle holds every outsider
    assert not any("m1.txt" in f or "m2.txt" in f for f in seen[1]), seen[1]   # and none of the searched members
    assert {5, 6, 7} <= set(r["merged"]) and [d["pr"] for d in r["dropped"]] == [1], r
    open_now = _open_before_second_ci(world)           # the outsiders' bundle and both halves are open together
    assert len(open_now) >= 3 and set().union(*open_now) == set(range(1, 8)), open_now


def test_a_search_of_two_members_does_not_hold_the_outsiders(world, monkeypatch):
    r, seen = _run_with_outsiders(world, monkeypatch, 2, 3)
    assert "tests/test_bad.py" in seen[0] and len(seen) >= 3, seen
    assert _holds(seen[1] + seen[2], (3, 4, 5)), seen          # every outsider is in one of the two halves' bundles
    assert {3, 4, 5} <= set(r["merged"]), r
    open_now = _open_before_second_ci(world)           # both bundles are open together
    assert len(open_now) >= 2 and set().union(*open_now) == set(range(1, 6)), open_now


def test_few_members_left_join_the_waiting_changes_not_a_row_of_single_bundles(world, monkeypatch):
    _, seen = _run_with_outsiders(world, monkeypatch, 2, 3)
    assert len(seen) >= 3, seen                                 # the case is there
    for files in seen[1:3]:                                     # no one-member bundle while outsiders wait
        assert any(f"m{i}.txt" in f for f in files for i in (3, 4, 5)), seen


def test_after_a_dropped_culprit_the_outsiders_are_open_with_the_rest(world, monkeypatch):
    r, seen = _run_with_outsiders(world, monkeypatch, 6, 3)
    assert {7, 8, 9} <= set(r["merged"]) and [d["pr"] for d in r["dropped"]] == [1], r
    assert any(x.get("kind") == "half-ahead" for x in batch.read_journal(world["repo"]))
    assert len(_open_before_second_ci(world)) >= 3



def _members(*nums):
    return [{"pr": n} for n in nums]


def test_rest_groups_after_a_dropped_culprit_put_the_outsiders_beside_the_rest(monkeypatch):
    """The dropped-culprit path itself: 4 members are left at level 1 and 3 changes turned green meanwhile."""
    monkeypatch.setattr(batch, "newly_green", lambda *a: _members(7, 8, 9))
    rest = _members(2, 3, 4, 5)
    groups = batch._rest_groups(None, None, POL, 20, None, {}, rest, 1)
    assert [(len(g), lv) for g, lv in groups] == [(3, 1), (4, 1)], groups      # outsiders AND rest, the same level
    assert groups[0][0] == _members(7, 8, 9) and groups[1][0] == rest


def test_open_halves_opens_groups_of_every_level_not_only_the_first_level(monkeypatch):
    """After a second split the queue is [4,5,6] at level 1, then [7,8,9] [1] [2,3] at level 2: all are opened now."""
    opened = []
    monkeypatch.setattr(batch, "open_half", lambda repo, gh, ahead, queue, lv, *a: opened.append((tuple(m["pr"] for m in queue[0][0]), lv)))
    queue = [(_members(4, 5, 6), 1), (_members(7, 8, 9), 2), (_members(1), 2), (_members(2, 3), 2)]
    batch.open_halves(None, None, {}, queue, 1, None, "main", POL, {})
    assert opened == [((4, 5, 6), 1), ((7, 8, 9), 2), ((1,), 2), ((2, 3), 2)], opened


def test_open_half_goes_by_the_groups_own_level_not_by_the_level_just_popped(monkeypatch):
    """A group at level 2 is opened ahead even when the search just popped level 1: its own level decides."""
    monkeypatch.setattr(batch, "_half_built", lambda repo, gh, mk, group, pol: ({"branch": "night/b", "head": "abc", "tests": []}, ""))
    monkeypatch.setattr(batch, "pr_of", lambda gh, b, base, body: (77,))
    monkeypatch.setattr(batch, "body_of", lambda *a, **k: "")
    monkeypatch.setattr(batch, "_base_head", lambda gh, base: "base")
    monkeypatch.setattr(batch, "note_opened", lambda *a: None)
    monkeypatch.setattr(batch, "journal", lambda *a, **k: None)

    class Gh:
        def auto_merge(self, n, head, base):
            pass

    ahead = {}
    n = batch.open_half(None, Gh(), ahead, [(_members(7, 8, 9), 2)], 1, None, "main", POL, {"left": []})
    assert n == 77 and ahead[(7, 8, 9)]["ahead_pr"] == 77, (n, ahead)
