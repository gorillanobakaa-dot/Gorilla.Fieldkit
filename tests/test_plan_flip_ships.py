"""G17.113: the keeper's "Plan: ROWS DONE" pull request. A folder of its own per run, gone when the run ends, and a
refusal said in the refuser's words. From 2026-12-15 to 2026-12-23 a folder the first run left refused 44 later runs."""
import shutil
import types
from pathlib import Path

from fieldkit.lifecycle import keeper

STAMP = "20261223-143000"
FILES = {"docs/ROW.md": "state: DONE: PR 7\n"}


def runner(calls, fail=(), said="", seen=None):
    """A stand-in for git and `fieldkit ship push`: it makes and removes the worktree folder as git would."""
    def run(*a, cwd=None):
        calls.append(a)
        if a[:3] == ("git", "worktree", "add") and "add" not in fail:
            (Path(a[5]) / "docs").mkdir(parents=True)
            (Path(a[5]) / "docs" / "ROW.md").write_text("state: OPEN\n", encoding="utf-8")
        if a[:2] == ("git", "add") and seen is not None:
            seen.append((Path(cwd) / "docs" / "ROW.md").read_text(encoding="utf-8"))
        if a[:3] == ("git", "worktree", "remove"):
            shutil.rmtree(a[4], ignore_errors=True)
        bad = any(w in a for w in fail)
        out = " M docs/ROW.md" if a[:2] == ("git", "status") else (said if bad else "")
        return types.SimpleNamespace(returncode=1 if bad else 0, stdout=out, stderr="")
    return run


def test_a_folder_an_earlier_run_left_refuses_nothing(tmp_path):
    (tmp_path / "plan-flip").mkdir()                     # what the run of 2026-12-15 left behind
    calls = []
    ok, line = keeper.flip_pr(runner(calls), FILES, ["G1", "G2"], STAMP, root=tmp_path)
    assert ok and line == "PR opened: Plan: G1, G2 noted, still open"
    assert ("git", "worktree", "add", "-b", "plan/flip-" + STAMP, str(tmp_path / ("plan-flip-" + STAMP) / "wt"), "origin/main") in calls


def test_the_plan_text_is_written_in_the_scratch_worktree_before_the_commit(tmp_path):
    seen = []
    assert keeper.flip_pr(runner([], seen=seen), FILES, ["G1"], STAMP, root=tmp_path)[0]
    assert seen == ["state: DONE: PR 7\n"]


def test_the_folder_is_gone_after_a_pushed_pull_request(tmp_path):
    calls = []
    assert keeper.flip_pr(runner(calls), FILES, ["G1"], STAMP, root=tmp_path)[0]
    wt = str(tmp_path / ("plan-flip-" + STAMP) / "wt")
    assert ("git", "worktree", "remove", "--force", wt) in calls       # git forgets the worktree too
    assert not (tmp_path / ("plan-flip-" + STAMP)).exists()
    assert keeper.flip_pr(runner([]), FILES, ["G1"], STAMP, root=tmp_path)[0]   # the same name is free again


def test_the_folder_is_gone_after_a_refused_push_and_the_reason_is_said(tmp_path):
    calls = []
    ok, line = keeper.flip_pr(runner(calls, fail=("push",), said="REFUSED: main is red"), FILES, ["G1"], STAMP, root=tmp_path)
    assert not ok and line == "ship push: REFUSED: main is red"
    assert not (tmp_path / ("plan-flip-" + STAMP)).exists()


def test_a_refusal_git_prints_on_its_output_is_said(tmp_path):
    ok, line = keeper.flip_pr(runner([], fail=("add",), said="fatal: a branch named 'plan/flip' already exists"),
                              FILES, ["G1"], STAMP, root=tmp_path)
    assert not ok and line.startswith("worktree: ") and "already exists" in line
    assert not (tmp_path / ("plan-flip-" + STAMP)).exists()


def test_a_scratch_root_that_cannot_be_used_is_said_with_its_reason(tmp_path):
    held = tmp_path / "root"
    held.write_text("a file where the scratch root should be", encoding="utf-8")
    calls = []
    ok, line = keeper.flip_pr(runner(calls), FILES, ["G1"], STAMP, root=held)
    assert not ok and line.startswith("no scratch folder: ") and len(line) > len("no scratch folder: ")
    assert calls == []                                   # nothing was started without a folder


# --- the decision that is shipped ----------------------------------------------------------------------------------
def flip_ports(tmp_path, note, answers=((True, "pr"),)):
    from fieldkit.lifecycle import slotfill
    (tmp_path / "docs" / "plan" / "rows").mkdir(parents=True)
    master = tmp_path / "docs" / "plan" / "MASTER.md"
    master.write_text("| X1 | do it | OPEN |\n", encoding="utf-8")
    row = tmp_path / "docs" / "plan" / "rows" / "X1.md"
    row.write_text("| X1 | do it | OPEN |\n", encoding="utf-8")
    shipped, left = [], list(answers)

    class P:
        repo = str(tmp_path)

        def plan_files(self):
            return str(master), ""

        def row_file(self, r):
            return str(row)

        def pr_merged(self, n):
            return {"merged": True, "sha": "abcdef1234", "text": "X1: the fix"}

        def ship_flips(self, files, rows):
            shipped.append(dict(files))
            return left.pop(0) if len(left) > 1 else left[0]

    st = {"rows": {"X1": {"job": "J1"}}}
    ctx = {"led": {"J1": {"status": "done", "pr": "https://github.com/o/r/pull/7", "note": note}}, "now": 1}
    return slotfill, P(), st, ctx, shipped


def test_a_row_its_own_job_called_done_is_ticked(tmp_path):
    slotfill, p, st, ctx, shipped = flip_ports(tmp_path, "ROWS: X1=done")
    slotfill.rule_plan_flip(p, {}, st, ctx)
    assert "DONE: PR 7" in shipped[0]["docs/plan/MASTER.md"] and st["rows"]["X1"]["closed"]


def test_a_row_closed_by_its_merged_request_is_closed_once(tmp_path):
    """2026-12-28 to 30: row G19.290 had been closed as "no request"; its request merged, the label stayed, and the keeper
    closed the row again in every round, 180 times, each with a false alarm that the row is in no plan."""
    slotfill, p, st, ctx, _ = flip_ports(tmp_path, "ROWS: X1=done")
    st["rows"]["X1"].update(closed=1, kind="nopr")
    assert [a["key"] for a in slotfill.rule_plan_flip(p, {}, st, ctx)] == ["row:X1", "ship:X1"]
    assert not slotfill.rule_plan_flip(p, {}, st, dict(ctx, now=2)), "the next round has nothing to say"


def test_a_row_its_own_job_called_partly_is_not_ticked_done(tmp_path):
    """2026-12-23: "row P76: DONE, PR 2649" while the job that made PR 2649 reported P76=partly:2649."""
    slotfill, p, st, ctx, shipped = flip_ports(tmp_path, "ROWS: X0=done X1=partly:7")
    acts = slotfill.rule_plan_flip(p, {}, st, ctx)
    assert "DONE" not in "".join(shipped[0].values()) and "PR 7:" in shipped[0]["docs/plan/rows/X1.md"]
    assert not st["rows"]["X1"].get("closed") and "stays open" in acts[0]["what"]


def test_a_row_its_own_job_called_blocked_is_not_ticked_done(tmp_path):
    slotfill, p, st, ctx, shipped = flip_ports(tmp_path, "ROWS: X1=blocked:owner-step")
    slotfill.rule_plan_flip(p, {}, st, ctx)
    assert "DONE" not in "".join(shipped[0].values()) and not st["rows"]["X1"].get("closed")


def test_a_refused_shipment_is_decided_and_shipped_again_next_pass(tmp_path):
    slotfill, p, st, ctx, shipped = flip_ports(tmp_path, "ROWS: X1=done", answers=((False, "ship push: main is red"), (True, "pr")))
    acts = slotfill.rule_plan_flip(p, {}, st, ctx)
    assert acts[-1]["ok"] is False and "main is red" in acts[-1]["what"]
    assert st["rows"]["X1"] == {"job": "J1"}             # not closed here while main still calls it open
    acts = slotfill.rule_plan_flip(p, {}, st, ctx)
    assert len(shipped) == 2 and "DONE: PR 7" in shipped[1]["docs/plan/MASTER.md"] and st["rows"]["X1"]["closed"]


def test_the_title_says_done_only_for_a_row_that_reads_done():
    files = {"docs/plan/done/G1.md": "state: DONE: PR 7\n", "docs/plan/rows/G2.md": "state: PARTLY (x)\n"}
    assert keeper.flip_title(files, ["G1", "G2"]) == "Plan: G1 DONE by their merged PRs; G2 noted, still open"


class Shelf:
    """A stand-in for the folders made ahead: it lends one and, when it has room, takes it back."""
    def __init__(self, has=True, room=True):
        self.has, self.room, self.said = has, room, []

    def take(self, wt):
        self.said.append("take")
        if self.has:
            (Path(wt) / "docs").mkdir(parents=True)
            (Path(wt) / "docs" / "ROW.md").write_text("state: OPEN\n", encoding="utf-8")
        return self.has

    def back(self, wt):
        self.said.append("back")
        if self.room:
            shutil.rmtree(wt)
        return self.room


def test_a_plan_change_borrows_a_ready_folder_and_gives_it_back(tmp_path):
    calls, shelf = [], Shelf()
    assert keeper.flip_pr(runner(calls), FILES, ["G1"], STAMP, root=tmp_path, shelf=shelf)[0]
    assert ("git", "switch", "--quiet", "-c", "plan/flip-" + STAMP) in calls and shelf.said == ["take", "back"]
    assert not [c for c in calls if c[:2] == ("git", "worktree")]            # 6,619 files neither written nor deleted


def test_with_no_ready_folder_or_no_room_the_folder_is_made_and_removed_as_before(tmp_path):
    calls = []
    assert keeper.flip_pr(runner(calls), FILES, ["G1"], STAMP, root=tmp_path, shelf=Shelf(has=False, room=False))[0]
    assert [c[2] for c in calls if c[:2] == ("git", "worktree")] == ["add", "remove"]
    assert not (tmp_path / ("plan-flip-" + STAMP)).exists()


def test_a_row_of_a_closed_plan_never_gets_a_job_from_an_old_table(tmp_path, monkeypatch):
    """2026-12-30 14:18: 18 jobs in 7 minutes on rows closed weeks ago; an old plan stood first in the Zero anchor."""
    from fieldkit.lifecycle import keeper, slotfill
    rows, shut = tmp_path / "docs/plan/rows", tmp_path / "docs/plan/closed/2026-12/rows"
    rows.mkdir(parents=True)
    shut.mkdir(parents=True)
    (shut / "G6.2.md").write_text("---\nstate: DONE\n---\nold\n", encoding="utf-8")
    (shut / "G6.3.md").write_text("---\nstate: carried\n---\nold\n", encoding="utf-8")
    (rows / "G6.3.md").write_text("---\nstate: OPEN\n---\nlives on\n", encoding="utf-8")
    table = tmp_path / "old-plan.md"
    table.write_text("| Row | What | Status |\n|---|---|---|\n| G6.2 | a | TODO |\n| G6.3 | b | TODO |\n| G6.4 | c | TODO |\n",
                     encoding="utf-8")
    monkeypatch.setattr(slotfill, "git_main_text", lambda *a: None)
    monkeypatch.setattr(slotfill, "main_file_rows", lambda *a: None)
    env = keeper.Ports.__new__(keeper.Ports)
    env.repo = tmp_path
    env.plan_files, env.fetch_main = lambda: (str(table), ""), lambda: None
    got = {r["row"] for r in env.plan_rows()}
    assert "G6.2" not in got and {"G6.3", "G6.4"} <= got
