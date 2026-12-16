"""G15.46 part B: roadblock-register fixes. CI only."""
import sys

from fieldkit.method import shippreflight


def test_a_gate_module_only_the_branch_has_runs_from_the_branch(tmp_path):
    """Item 4: the preflight reads the gate list from the branch, so it must also run a gate module the installed code lacks."""
    pkg = tmp_path / "fieldkit" / "method"
    pkg.mkdir(parents=True)
    (pkg / "zz_new_gate_g15_46.py").write_text("def gate(root):\n    return 'found by the branch gate'\n", encoding="utf-8")
    g = {"id": "zz", "fn": "fieldkit.method.zz_new_gate_g15_46:gate", "fix": "x"}
    try:
        ok, said, _ = shippreflight._run_fn(g, tmp_path)
        assert ok is False and said == "found by the branch gate"
    finally:
        sys.modules.pop("fieldkit.method.zz_new_gate_g15_46", None)


def test_an_installed_gate_module_is_never_shadowed_by_the_branch(tmp_path):
    pkg = tmp_path / "fieldkit" / "method"
    pkg.mkdir(parents=True)
    (pkg / "mainfix.py").write_text("def gate(root):\n    return 'SHADOWED'\n", encoding="utf-8")
    ok, said, _ = shippreflight._run_fn({"id": "m", "fn": "fieldkit.method.mainfix:gate", "fix": "x"}, tmp_path)
    assert "SHADOWED" not in said


def test_mainred_lists_every_pr_of_a_batch_and_ranks_plan_only_last():
    """Item 5 (2026-12-16 01:00: blamed #1752, plan files only; the cause was #1747)."""
    from fieldkit.method import mainred
    msg = "Merge PR #1752 (plan) into the batch\n\n- #1747 shared ship journal\n- #1754 fix"
    assert mainred.prs_of(msg) == [1752, 1747, 1754]
    assert mainred.plan_only(["state/coordination/PLAN.md", "docs/X.md"]) is True
    assert mainred.plan_only(["state/a.md", "fieldkit/x.py"]) is False
    ranked = mainred.rank([{"pr": 1752, "plan_only": True}, {"pr": 1747}])
    assert [m["pr"] for m in ranked] == [1747, 1752]
    line = mainred.describe({"state": "red", "first_red": "a" * 40, "last_green": "b" * 40, "url": "u", "pending": False,
                             "merges": [{"pr": 1752, "sha": "x", "plan_only": True}, {"pr": 1747, "sha": "y"}]})
    assert line[2].index("#1747") < line[2].index("#1752")


def test_a_finished_job_with_a_done_checkpoint_and_no_report_is_not_died(tmp_path):
    """Item 10: shape of T-20261216-113824-3559e5 (checkpoint done/success, PR 1820 in the result, no report file)."""
    import json
    from fieldkit.lifecycle import tasks
    jid = "T-20261216-113824-3559e5"
    w = tmp_path / jid / "work"
    w.mkdir(parents=True)
    (w / "CHECKPOINT.json").write_text(json.dumps({"status": "done", "attempts": [{"end": "success", "detail": "x"}],
        "result": "PR 1820 is pushed https://github.com/o/r/pull/1820 and queued"}), encoding="utf-8")
    led = {jid: {"id": jid, "status": "started", "on": "here", "pid": 99999999}}
    out = tasks.settle(led, alive=lambda pid: False, checkpoint=lambda t: tasks.checkpoint_done(t, root=tmp_path))
    assert out == [jid] and led[jid]["status"] == "done" and led[jid]["pr"].endswith("/pull/1820")
    (w / "CHECKPOINT.json").write_text(json.dumps({"status": "running", "attempts": []}), encoding="utf-8")
    led = {jid: {"id": jid, "status": "started", "on": "here", "pid": 99999999}}
    tasks.settle(led, alive=lambda pid: False, checkpoint=lambda t: tasks.checkpoint_done(t, root=tmp_path))
    assert led[jid]["status"] == "died"


def test_the_keeper_declares_a_green_pr_whose_job_ended_done():
    """Item 6: 19 green PRs stranded because their jobs ended before `ship ready`."""
    from fieldkit.lifecycle import keeper

    class P:
        def __init__(self):
            self.n = []

        def mark_ready(self, n):
            self.n.append(n)
            return {"ok": True}
    prs = [{"number": 1, "headRefName": "feat/a", "headRefOid": "aa", "isDraft": False, "labels": []},
           {"number": 2, "headRefName": "feat/b", "headRefOid": "bb", "isDraft": False, "labels": []},      # job died
           {"number": 3, "headRefName": "feat/a2", "headRefOid": "cc", "isDraft": False, "labels": []},     # red
           {"number": 4, "headRefName": "feat/a3", "headRefOid": "dd", "isDraft": True, "labels": []},      # draft
           {"number": 5, "headRefName": "feat/a4", "headRefOid": "ee", "isDraft": False,
            "labels": [{"name": "fk-queue"}]}]                                                              # declared
    led = {"j1": {"status": "done", "branch": b} for b in ("feat/a", "feat/a2", "feat/a3", "feat/a4")}
    led["j2"] = {"status": "died", "branch": "feat/b"}
    p, st = P(), {"done": {}}
    ctx = {"led": led, "prs": prs, "stamp": "t", "ci": lambda sha: ("red" if sha == "cc" else "green", "")}
    acts = keeper.rule_ready_done(p, {}, st, ctx)
    assert p.n == [1] and len(acts) == 1 and acts[0]["ok"]
    assert keeper.rule_ready_done(p, {}, st, ctx) == [] and p.n == [1]        # once per head


def test_merges_of_one_repo_wait_for_each_other_and_a_moved_base_is_retried(tmp_path):
    """Item 8: ten parallel `ci-wait --merge` -> eight "Base branch was modified"."""
    import threading
    import time
    from fieldkit.method import train
    order = []
    first_in = threading.Event()

    def a():
        with train.merge_lock("o/r", root=tmp_path):
            first_in.set()
            order.append("a-in")
            time.sleep(0.6)
            order.append("a-out")

    def b():
        first_in.wait(5)
        with train.merge_lock("o/r", root=tmp_path):
            order.append("b-in")
    ta, tb = threading.Thread(target=a), threading.Thread(target=b)
    ta.start(); tb.start(); ta.join(10); tb.join(10)
    assert order == ["a-in", "a-out", "b-in"]
    with train.merge_lock("o/other", root=tmp_path):          # another repository never waits
        pass

    class GH:
        slug = "o/r"
        calls = 0

        def merge(self, n, head):
            GH.calls += 1
            return (False, "Base branch was modified. Review and try the merge again.") if GH.calls == 1 else (True, "")
    import pytest
    mp = pytest.MonkeyPatch()
    mp.setattr(train, "wait_required", lambda *a, **k: ("ok", ""))
    mp.setattr(train, "merge_lock", lambda slug, sleep=None: _L(slug))
    try:
        ok, _ = train.merge_when_registered(GH(), 1, "h", "main", 1, sleep=lambda s: None)
    finally:
        mp.undo()
    assert ok is True and GH.calls == 2


def _L(slug):
    from fieldkit.method import train
    import tempfile
    return train.merge_lock(slug, root=tempfile.gettempdir())
