"""G12.4: CI reuse carried forward, kept when a run is cancelled, counted, and alarmed when it stays 0."""
import importlib.util
import json
import re
import sys
from pathlib import Path

from fieldkit.method import cireuse

ROOT = Path(__file__).resolve().parents[1]
CTX = {"image": {"RUNNER_OS": "Linux"}, "python": "3.12", "tree": "t1"}


def _proof():
    spec = importlib.util.spec_from_file_location("ci_file_proof_g124", ROOT / ".github" / "ci_file_proof.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _tests():
    sys.path.insert(0, str(ROOT / ".github"))
    try:
        spec = importlib.util.spec_from_file_location("ci_tests_g124", ROOT / ".github" / "ci_tests.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(ROOT / ".github"))
    return module


def test_a_receipt_carries_the_reused_files_with_their_run(tmp_path):
    proof = _proof()
    out = tmp_path / "proof.json"
    assert proof.write_carry(out, CTX, {"tests/test_a.py": 77})
    data = json.loads(out.read_text())
    assert data["reused"] == {"tests/test_a.py": "77"} and data["schema"] == 3
    assert not proof.write_carry(tmp_path / "none.json", CTX, {})            # nothing to hand on: no file


def test_a_carried_file_is_reused_by_the_next_push_and_keeps_its_first_run():
    proof = _proof()
    receipt = {"schema": 3, "context": {**CTX, "tree": "t2"}, "passed": [], "nodes": [],
               "reused": {"tests/test_a.py": "77"}, "_head": "h2", "_run": 99}
    sources = {}
    got = proof.reusable_files(["tests/test_a.py", "tests/test_b.py"], CTX, [receipt], {"h2": set()}, {}, sources)
    assert got == {"tests/test_a.py"} and sources == {"tests/test_a.py": "77"}
    assert proof.reusable_files(["tests/test_a.py"], CTX, [receipt], {"h2": {"tests/test_a.py"}}) == set()   # changed since


def test_a_cancelled_run_is_trusted_for_its_passes_only_on_a_pull_request():
    proof = _proof()
    run = {"head_sha": "h", "head_repository": {"full_name": "o/r"}, "status": "completed", "conclusion": "cancelled",
           "event": "pull_request", "path": ".github/workflows/tests.yml@refs/pull/1/merge"}
    assert proof.trusted_run(run, "o/r", "h", red_ok=True)
    assert not proof.trusted_run(run, "o/r", "h", red_ok=False)


def test_salvage_builds_a_receipt_from_what_passed_before_the_cancel(tmp_path, monkeypatch):
    proof = _proof()
    monkeypatch.setattr(proof, "context", lambda: CTX)
    nodes, carried = tmp_path / "nodes.json", tmp_path / "reused.json"
    nodes.write_text(json.dumps({"passed": ["tests/test_a.py::t1"], "failed": []}))
    carried.write_text(json.dumps({"tests/test_old.py": "5"}))
    out = tmp_path / "proof.json"
    assert "1 reused files, 1 passed tests" in proof.salvage(out, nodes, carried)
    data = json.loads(out.read_text())
    assert data["nodes"] == ["tests/test_a.py::t1"] and data["reused"] == {"tests/test_old.py": "5"}
    assert proof.salvage(out, nodes, carried) == "receipt exists"                       # a real receipt is never overwritten


def test_the_workflow_keeps_results_when_cancelled():
    text = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
    assert text.count("ci_file_proof.py salvage") == 2
    assert text.count(".ci-proof/reuse.json") == 2
    assert "!cancelled() && (github.event_name != 'pull_request' ||" not in text


def test_the_summary_writes_the_reuse_record(tmp_path):
    ci = _tests()
    ci.summary(4, 1, 0, str(tmp_path / "proof.json"), durations_of={"tests/test_a.py": "7"})
    data = json.loads((tmp_path / "reuse.json").read_text())
    assert data["reused"] == 4 and data["ran"] == 1 and data["files_reused"] == 1 and data["saved_s"] >= 0
    assert {"heads", "files_run", "reason"} <= set(data)


def test_the_line_says_ran_reused_and_minutes_saved():
    s = cireuse.summarize([{"ran": 3, "reused": 40, "files_reused": 6, "files_run": 1, "saved_s": 600},
                           {"ran": 2, "reused": 10, "files_reused": 2, "files_run": 1, "saved_s": 120}, "junk"])
    text = cireuse.line(s)
    assert "ran 5 tests" in text and "reused 50 tests" in text and "12 min" in text
    assert "NOT measured" in cireuse.line(cireuse.summarize([]))


def test_zero_reuse_says_why():
    s = cireuse.summarize([{"files_reused": 0, "reason": "other runner image or packages: 1"}])
    assert "other runner image" in cireuse.line(s)


def test_a_reason_the_shards_repeat_is_said_once_with_its_sum():
    """2026-12-30: one run kept 87,000 characters of the same sentence in the keeper's state."""
    same = "every passed file changed since that head (%d of %d covered by the change map): %d"
    many = "; ".join(same % (i, i, 2) for i in range(50)) + "; " + "; ".join(f"other image {i}: 9" for i in range(50))
    s = cireuse.summarize([{"reason": many}, {"reason": many}, {"reason": "no receipt"}])
    assert "every passed file changed since that head: 200" in s["reason"] and len(s["reason"]) < 300
    assert cireuse.summarize([{"reason": "no receipt"}])["reason"] == "no receipt"


def _zero(reason):
    return {"shards": 2, "files_reused": 0, "reason": reason}


def test_alarm_needs_three_in_a_row_and_never_for_changed_sources():
    bad = _zero("other runner image or packages: 2")
    assert cireuse.stays_zero([bad, bad, bad]) == bad["reason"]
    assert cireuse.stays_zero([bad, bad]) == ""                              # two are not three
    assert cireuse.stays_zero([bad, {"shards": 1, "files_reused": 3}, bad]) == ""     # reuse worked in between
    assert cireuse.stays_zero([bad, _zero("sources changed"), bad]) == ""
    moved = _zero("every passed file changed since that head (3 of 3 covered by the change map): 6")
    assert cireuse.stays_zero([moved, moved, moved]) == ""                   # main moved under them: nothing to repair
    assert cireuse.stays_zero([bad, {}, bad]) == ""                          # an unmeasured run ends the streak


def test_repush_runs_are_the_second_and_later_runs_of_a_branch():
    runs = [{"id": 1, "head_branch": "a", "created_at": "1"}, {"id": 2, "head_branch": "b", "created_at": "2"},
            {"id": 3, "head_branch": "a", "created_at": "3"}]
    assert [r["id"] for r in cireuse.repush_runs(runs)] == [3]


def _ports(monkeypatch, reason, files=0):
    runs = [{"id": i, "head_branch": "a", "created_at": str(i), "status": "completed",
             "head_repository": {"full_name": "o/r"}} for i in range(1, 6)]
    monkeypatch.setattr(cireuse, "runs_of", lambda *a, **k: runs)
    monkeypatch.setattr(cireuse, "read_run", lambda *a, **k: [{"files_reused": files, "reason": reason, "saved_s": 0}])
    monkeypatch.setattr(cireuse, "record_saved", lambda *a, **k: True)


def test_the_keeper_rule_tells_zero_once_per_reason(monkeypatch):
    _ports(monkeypatch, "other runner image or packages: 1")
    sent, st = [], {}
    cfg = {"enabled": True, "every_min": 0, "repo": "o/r"}
    for now in (1000, 2000):
        acts = cireuse.rule_ci_reuse(None, cfg, st, {"now": now}, send=sent.append)
    assert len(sent) == 1 and "ci-reuse-stays-zero" in sent[0] and acts == []          # second pass: deduplicated


def test_the_keeper_rule_is_quiet_when_reuse_works(monkeypatch):
    _ports(monkeypatch, "", files=4)
    sent = []
    cireuse.rule_ci_reuse(None, {"every_min": 0, "repo": "o/r"}, {}, {"now": 1}, send=sent.append)
    assert sent == []


def test_minutes_saved_are_counted_per_day_and_once_per_run(tmp_path):
    assert cireuse.record_saved("9", 600, now=86400 * 3, home=tmp_path)
    assert not cireuse.record_saved("9", 600, now=86400 * 3, home=tmp_path)          # the same run twice
    cireuse.record_saved("10", 120, now=86400 * 3 + 5, home=tmp_path)
    assert cireuse.saved_minutes(now=86400 * 3 + 9, home=tmp_path) == 12
    assert cireuse.saved_minutes(now=86400 * 4 + 9, home=tmp_path) == 0


def test_the_signature_matches_the_shard_line():
    import yaml
    sigs = yaml.safe_load((ROOT / "fieldkit/build/signatures/ci-gates.yaml").read_text(encoding="utf-8"))["signatures"]
    sig = next(s for s in sigs if s["id"] == "ci-reuse-stays-zero")
    assert re.search(sig["pattern"], "ci-tests: nothing reused from 2 earlier result file(s) of heads abc - "
                                     "other runner image or packages: 2")
    assert not re.search(sig["pattern"], "ci-tests: nothing reused from 2 earlier result file(s) of heads abc - sources changed")
    # G18.44: the first run of every pull request prints this line; it is no fault and no cause of a red
    assert not re.search(sig["pattern"], "ci-tests: nothing reused from 0 earlier result file(s) of heads abc - "
                                         "no earlier run of this pull request left results")


def test_a_rerun_runs_only_what_did_not_pass():
    """G18.131: batch 2959 ran 1,596 tests again, three times, for one failed test each time."""
    proof = _proof()
    files = ["tests/test_a.py", "tests/test_b.py", "tests/test_c.py"]
    first = {"context": CTX, "nodes": ["tests/test_a.py::t1", "tests/test_b.py::t1"], "reused": {"tests/test_c.py": "5"}}
    assert proof.rerun_plan(files, CTX, [first]) == (files[:2], {"tests/test_a.py::t1", "tests/test_b.py::t1"})
    moved = {**first, "context": {**CTX, "tree": "t2"}}
    assert proof.rerun_plan(files, CTX, [moved]) == (files, set())           # other files on disk: everything runs


def test_only_a_rerun_has_earlier_attempts(monkeypatch):
    proof = _proof()
    monkeypatch.setenv("GITHUB_RUN_ID", "7")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "3")
    assert (proof.earlier_attempts()[0], list(proof.earlier_attempts()[1])) == ("7", [1, 2])
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    assert list(proof.earlier_attempts()[1]) == []


def test_a_file_a_red_run_stopped_in_is_not_recorded_as_passed(tmp_path):
    proof = _proof()
    report, out = tmp_path / "r.xml", tmp_path / "proof.json"
    report.write_text('<testsuite><testcase file="tests/test_a.py" name="t1"/><testcase file="tests/test_b.py" name="t1"/>'
                      '</testsuite>', encoding="utf-8")
    proof.write_receipt(out, report, ["tests/test_a.py", "tests/test_b.py"], CTX, {}, unrun=["tests/test_b.py::t2"])
    assert json.loads(out.read_text(encoding="utf-8"))["passed"] == ["tests/test_a.py"]


def test_the_push_before_is_found_after_the_branch_took_main_in(tmp_path, monkeypatch):
    """2026-12-24: `git log -5` of a branch that joined main named five commits of main, so the earlier run was not read."""
    from fieldkit import proc

    def git(*a):
        return proc.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t", *a],
                        capture_output=True, text=True, check=True).stdout.strip()

    clock = iter(range(1, 99))

    def commit(text):
        # each commit one minute after the one before: `git log` orders by this time, and commits made in the same second
        # came out in an order of chance (2026-12-27: the proof row of --first-parent survived on main, run 52143692037)
        monkeypatch.setenv("GIT_COMMITTER_DATE", f"2026-12-24T08:{next(clock):02d}:00+00:00")
        git("commit", "-q", "--allow-empty", "-m", text)
        return git("rev-parse", "HEAD")
    git("init", "-q", "-b", "main")
    commit("start")
    git("switch", "-q", "-c", "work")
    before = commit("the push before")
    git("switch", "-q", "main")
    for n in range(6):
        commit(f"main {n}")
    git("switch", "-q", "work")
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-12-24T09:00:00+00:00")
    git("merge", "-q", "--no-ff", "-m", "take main in", "main")
    git("switch", "-q", "main")
    git("merge", "-q", "--no-ff", "-m", "what GitHub tests", "work")
    assert before in _proof().pushed_heads(tmp_path)
    plain = git("log", "-5", "--format=%H", "HEAD^2").split()
    assert before not in plain, "the case is the real one: without --first-parent five newer commits of main come first"
