"""G19.232: the keeper's plan changes reach main (a DONE row is shipped in docs/plan/done), a row main still calls
PARTLY is never shipped as DONE, and a refused shipment never puts an old record over a newer job.
A made-up git repository in a temporary folder; no network, no real push."""
import os
import shutil
import subprocess
import types
from pathlib import Path

import pytest

from fieldkit import planrows
from fieldkit.lifecycle import flipship, keeper, rowproof

from tests.test_flipship import P as ShipPorts
from tests.test_flipship import shipment, work
from tests.test_plan_flip_ships import STAMP, flip_ports

ROW = "docs/plan/rows/X1.md"


def row_text(state):
    return planrows.render({"state": state, "plan": "do it", "text": "Done when: it works."})


# --- the shipment -------------------------------------------------------------------------------------------------
def runner(seen):
    """A stand-in for git and `fieldkit ship push`: the worktree it makes holds two open rows."""
    def run(*a, cwd=None):
        if a[:3] == ("git", "worktree", "add"):
            (Path(a[5]) / "docs" / "plan" / "rows").mkdir(parents=True)
            for name in ("X1.md", "X2.md"):
                (Path(a[5]) / "docs" / "plan" / "rows" / name).write_text(row_text("OPEN"), encoding="utf-8")
        if a[:2] == ("git", "add"):
            seen.extend(sorted(p.relative_to(cwd).as_posix() for p in Path(cwd).rglob("*.md")))
        if a[:3] == ("git", "worktree", "remove"):
            shutil.rmtree(a[4], ignore_errors=True)
        return types.SimpleNamespace(returncode=0, stdout=" M x" if a[:2] == ("git", "status") else "", stderr="")
    return run


def test_a_done_row_is_shipped_in_the_done_folder(tmp_path):
    """2026-12-26 14:41 to 2026-12-27: the push gate refused every plan change of the keeper, 51 times: a DONE row was
    still in docs/plan/rows. A row that stays open stays where it is."""
    seen = []
    files = {ROW: row_text("DONE: PR 7"), "docs/plan/rows/X2.md": row_text("PARTLY: PR 8 is a part")}
    assert keeper.flip_pr(runner(seen), files, ["X1", "X2"], STAMP, root=tmp_path)[0]
    assert seen == ["docs/plan/done/X1.md", "docs/plan/rows/X2.md"]


# --- main's own word about the row ---------------------------------------------------------------------------------
def history(folder, states):
    """A tiny repository with one commit per state (None: that commit leaves the row's file alone); origin/main is the
    last one. -> the commit ids."""
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t"}

    def git(*a):
        return subprocess.run(["git", "-C", str(folder), *a], check=True, capture_output=True, text=True, env=env).stdout.strip()

    git("init", "-q")
    ids = []
    for i, state in enumerate(states):
        (folder / "code.txt").write_text(str(i), encoding="utf-8")
        if state is not None:
            (folder / ROW).parent.mkdir(parents=True, exist_ok=True)
            (folder / ROW).write_text(row_text(state), encoding="utf-8")
        git("add", "-A")
        git("-c", "commit.gpgsign=false", "commit", "-qm", f"commit {i}")
        ids.append(git("rev-parse", "HEAD"))
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    return ids


@pytest.mark.parametrize("states, answer", [
    (["OPEN", "PARTLY: the rest is missing"], True),                 # the pull request itself wrote the row down as PARTLY
    ([None, "PARTLY: a first part"], True),                          # the row was born PARTLY in the pull request
    (["OPEN", None, "PARTLY: checked, half is missing"], True),      # a commit after the merge wrote PARTLY
    (["PARTLY: half", None], False),                                 # PARTLY before, not written since: the request finishes it
    (["OPEN", "OPEN (2026-12-27: new words)"], False),               # main calls the row open, not partly
])
def test_main_calls_the_row_partly_as_new_as_the_pull_request(tmp_path, states, answer):
    """The second commit is the merged pull request. 2026-12-27: G19.230 was decided "DONE, PR 3533" while that pull
    request had itself written "verified PARTLY against main" into the row."""
    ids = history(tmp_path, states)
    assert rowproof.left_partly(tmp_path, "X1", ids[1]) is answer


def test_a_merge_this_checkout_does_not_have_is_not_judged(tmp_path):
    history(tmp_path, ["OPEN", "PARTLY: the rest is missing"])
    assert rowproof.left_partly(tmp_path, "X1", "0" * 40) is None


def test_the_keepers_own_port_asks_main(tmp_path):
    ids = history(tmp_path, ["OPEN", "PARTLY: the rest is missing"])
    assert keeper.Ports(str(tmp_path)).row_left_partly("X1", ids[1]) is True


# --- the decision ---------------------------------------------------------------------------------------------------
def test_a_row_main_still_calls_partly_is_not_shipped_as_done(tmp_path):
    slotfill, p, st, ctx, shipped = flip_ports(tmp_path, "ROWS: X1=done")
    p.row_left_partly = lambda row, sha: True
    acts = slotfill.rule_plan_flip(p, {}, st, ctx)
    assert "DONE" not in "".join(shipped[0].values()) and "PR 7:" in shipped[0]["docs/plan/rows/X1.md"]
    assert not st["rows"]["X1"].get("closed") and "stays open" in acts[0]["what"]


def test_a_row_main_does_not_call_partly_is_ticked_as_before(tmp_path):
    slotfill, p, st, ctx, shipped = flip_ports(tmp_path, "ROWS: X1=done")
    p.row_left_partly = lambda row, sha: False
    slotfill.rule_plan_flip(p, {}, st, ctx)
    assert "DONE: PR 7" in shipped[0]["docs/plan/MASTER.md"] and st["rows"]["X1"]["closed"]


def test_a_merge_not_here_yet_writes_nothing_and_is_asked_again(tmp_path):
    slotfill, p, st, ctx, shipped = flip_ports(tmp_path, "ROWS: X1=done")
    p.row_left_partly = lambda row, sha: None
    slotfill.rule_plan_flip(p, {}, st, ctx)
    assert shipped == [] and st["rows"]["X1"] == {"job": "J1"}


def test_ports_that_cannot_ask_main_change_nothing():
    m = {"merged": True, "sha": "abcdef1234", "text": "X1: the fix"}
    assert rowproof.judged(object(), "X1", m) is m


# --- a refused shipment ---------------------------------------------------------------------------------------------
def refused(tmp_path, meanwhile):
    """One shipment is started, the row's record becomes `meanwhile`, the shipment is refused. -> the record after."""
    p, st = ShipPorts(tmp_path), {"rows": {"X1": {"job": "J1"}}}
    flipship.rule(p, {}, st, {}, work)
    st["rows"]["X1"] = meanwhile
    flipship._write(shipment(p).with_suffix(".done"), {"ok": False, "why": "REFUSED: a gate"})
    flipship.settle(p.repo, st, alive=lambda pid: False)
    return st["rows"]["X1"]


def test_a_refused_shipment_never_puts_an_old_record_over_a_newer_job(tmp_path):
    """2026-12-27: G19.202 still named its job of 01:07 after later jobs had run for it."""
    assert refused(tmp_path, {"job": "J2", "tries": 2}) == {"job": "J2", "tries": 2}


def test_a_refused_shipment_puts_back_a_row_whose_job_was_cleared(tmp_path):
    assert refused(tmp_path, {"job": ""}) == {"job": "J1"}
