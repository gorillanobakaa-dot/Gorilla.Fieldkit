"""G17.58 (G14.47): lifecycle steps that started programs, re-read whole files or asked the network again and again.
Each test counts the work (programs, reads, calls) and fails on the old code."""
import json
import os
import time

from fieldkit.lifecycle import aiprocs, desktop, donegate, idle, nextorder, permanence, slotfill, subslots
from fieldkit.method import mainred


def test_aiprocs_asks_the_parent_only_of_an_agent_process(monkeypatch):
    asked = []

    class P:
        def __init__(self, pid, name):
            self.info = {"pid": pid, "name": name, "cmdline": [name], "create_time": 1.0, "memory_info": None}

        def parent(self):
            asked.append(self.info["pid"])
            return None

        def terminal(self):
            asked.append(-self.info["pid"])
            return None

    import types
    fake = types.SimpleNamespace(process_iter=lambda attrs: [P(1, "notepad.exe"), P(2, "svchost.exe"), P(3, "claude.exe")])
    monkeypatch.setitem(__import__("sys").modules, "psutil", fake)
    rows = aiprocs._live()
    assert [r["pid"] for r in rows] == [3]
    assert set(asked) <= {3, -3}                      # 2 processes of 3 cost no parent call


def test_old_rows_runs_no_git_for_a_row_that_does_not_name_the_file(tmp_path):
    rows = tmp_path / "rows"
    rows.mkdir()
    for i in range(5):
        (rows / f"G9.{i}.md").write_text("---\nstate: TODO\n---\nnothing about it\n", encoding="utf-8")
    (rows / "G9.9.md").write_text("---\nstate: TODO\n---\nMake watchguard start itself\n", encoding="utf-8")
    seen = []

    def born(p):
        seen.append(p.name)
        return 0
    donegate.old_rows(["fieldkit/lifecycle/watchguard.py"], rows_dir=str(rows), now=10 * 86400, first_seen=born)
    assert seen == ["G9.9.md"]


def test_idle_gaps_scan_the_acting_times_once(monkeypatch):
    class Acts(list):
        iterations = 0

        def __iter__(self):
            Acts.iterations += 1
            return super().__iter__()
    acts = Acts([100.0 + i * 600 for i in range(50)])
    spans = [(i * 40000.0, i * 40000.0 + 30000.0) for i in range(30)]
    got = idle.gaps(spans, acts, 0, 2_000_000.0, 1800)
    assert Acts.iterations <= 2                       # was one full scan per open span (30)
    want = []
    for a, b in spans:
        marks = [a] + [x for x in sorted(acts) if a < x < b] + [b]
        want += [{"start": lo, "end": hi, "minutes": int((hi - lo) / 60)} for lo, hi in zip(marks, marks[1:]) if hi - lo >= 1800]
    assert got == want


def test_the_stop_hook_scan_never_asks_github(tmp_path):
    import subprocess
    git = lambda *a: subprocess.run(["git", "-C", str(tmp_path), *a], check=True, capture_output=True)  # noqa: E731
    git("init", "-q", "-b", "main")
    git("config", "user.email", "a@b.c")
    git("config", "user.name", "t")
    (tmp_path / "f").write_text("1", encoding="utf-8")
    git("add", "-A")
    git("commit", "-qm", "one")
    asked = []
    permanence.scan_worktree(tmp_path, gh=lambda r, b: asked.append(b) or [], blocking_only=True)
    assert asked == []


def test_the_blocking_scan_is_what_stop_pool_and_archive_use(monkeypatch):
    seen = []
    monkeypatch.setattr(permanence, "scan", lambda **kw: seen.append(kw) or [])
    permanence.stop_reasons("t")
    permanence.archive_refusal({"tool_name": "mcp__x__archive_session", "transcript_path": "t", "tool_input": {}})
    assert seen and all(kw.get("blocking_only") is True for kw in seen)


def test_unread_from_zero_reads_the_log_once(monkeypatch):
    from fieldkit.zero import net
    calls = []
    log = [(1, {"kind": "msg", "from": "z", "to": "me", "id": "a"}), (2, {"kind": "ack", "from": "me@h", "ref": "a"}),
           (3, {"kind": "msg", "from": "z", "to": "me", "id": "b"})]
    monkeypatch.setattr(net, "log_size", lambda: 10)
    monkeypatch.setattr(net, "entries", lambda start, *a, **k: calls.append(start) or list(log))
    got = nextorder.Ports().unread_from_zero("me@h", "z")
    assert [e["id"] for e in got] == ["b"] and len(calls) == 1
    log.clear()
    assert nextorder.Ports().unread_from_zero("me@h", "z") == []


def test_ledger_says_matches_the_two_scan_answer_and_splits_each_brief_once():
    slotfill._row_ids_cached.cache_clear()
    led = {f"t{i}": {"brief": f"/x/row-G1.{i % 5}.md", "status": "started" if i == 3 else "done", "at": "2026-12-20 10:00:00"}
           for i in range(200)}
    led["p"] = {"brief": "/x/other.md", "plan": "G1.9", "status": "started", "at": "2026-12-20 10:00:00"}
    live, tries, _ = slotfill.ledger_says(led, "G1.3")
    assert live and tries == 40
    assert slotfill.ledger_says(led, "G1.9")[0] is True and slotfill.ledger_says(led, "G1.9")[1] == 0
    before = slotfill._row_ids_cached.cache_info().misses
    for r in ("G1.0", "G1.1", "G1.2", "G1.3", "G1.4"):
        slotfill.ledger_says(led, r)
    assert slotfill._row_ids_cached.cache_info().misses == before     # a brief text is split once, not once per row


def test_a_commit_file_list_is_asked_of_github_once(tmp_path, monkeypatch):
    monkeypatch.setattr(mainred, "_files_cache_path", lambda: tmp_path / "c.json")
    calls = []

    class GH:
        slug = "o/r"

        def _json(self, *a):
            calls.append(a)
            return {"files": [{"filename": "docs/a.md"}]}
    gh = GH()
    assert mainred._commit_files(gh, "abc") == ["docs/a.md"]
    assert mainred._commit_files(gh, "abc") == ["docs/a.md"]
    assert len(calls) == 1


def test_a_missing_transcript_is_not_searched_again_until_a_folder_changes(tmp_path):
    (tmp_path / "projects" / "p1").mkdir(parents=True)
    env = {"CLAUDE_CONFIG_DIR": str(tmp_path), "HOME": str(tmp_path / "nohome")}
    desktop._INDEX.clear()
    desktop._MISS.clear()
    globs = []
    real = desktop.Path.glob

    def counting(self, pat):
        globs.append(pat)
        return real(self, pat)
    desktop.Path.glob = counting
    try:
        assert desktop.transcript("sid", env) is None
        n = len(globs)
        assert n >= 1
        assert desktop.transcript("sid", env) is None
        assert len(globs) == n                         # same folders: no second listing
        f = tmp_path / "projects" / "p1" / "sid.jsonl"
        f.write_text("{}\n", encoding="utf-8")
        os.utime(f.parent, (time.time() + 5, time.time() + 5))
        assert desktop.transcript("sid", env) == f     # a new transcript is still found
    finally:
        desktop.Path.glob = real


def test_child_transcripts_are_priced_once(tmp_path, monkeypatch):
    tp = tmp_path / "proj" / "s1.jsonl"
    tp.parent.mkdir()
    tp.write_text("{}\n", encoding="utf-8")
    d = tp.with_suffix("") / "subagents"
    d.mkdir(parents=True)
    (d / "agent-1.jsonl").write_text(json.dumps(
        {"type": "assistant", "timestamp": "2026-12-06T20:22:17Z", "message": {
            "id": "m1", "model": "claude-haiku-5-5", "stop_reason": "end_turn", "content": [],
            "usage": {"input_tokens": 10, "output_tokens": 50}}}) + "\n", encoding="utf-8")
    first = subslots.spent(tp)
    assert first > 0
    from fieldkit.tokens import session_cost as sc
    reads = []
    real = sc.ClaudeCode.read
    monkeypatch.setattr(sc.ClaudeCode, "read", lambda self, *a, **k: reads.append(a) or real(self, *a, **k))
    assert subslots.spent(tp) == first
    assert reads == []                                 # nothing changed: no transcript was read again


def test_peers_are_asked_at_once_not_one_after_another():
    from fieldkit.lifecycle import friction
    import threading
    gate = threading.Barrier(3, timeout=5)           # all three calls must be in flight together, or the barrier times out

    def call(msg, timeout=0, device=""):
        gate.wait()
        return {"ok": True, "rows": [device]}
    from fieldkit.peers import link
    orig = (link.household, link.others)
    link.household = lambda: {"x": 1}
    link.others = lambda h: [{"name": "a"}, {"name": "b"}, {"name": "c"}]
    try:
        got = friction.peer_rows(call=call)
    finally:
        link.household, link.others = orig
    assert got == [("a", ["a"]), ("b", ["b"]), ("c", ["c"])]


def test_model_folders_are_walked_once_for_all_keys(tmp_path):
    from fieldkit.lifecycle import lmbench
    (tmp_path / "m").mkdir()
    (tmp_path / "m" / "a.gguf").write_text("x", encoding="utf-8")
    files = lmbench.gguf_files([tmp_path])
    walks = []
    real = type(tmp_path).rglob
    type(tmp_path).rglob = lambda self, pat: walks.append(pat) or real(self, pat)
    try:
        for _ in range(5):
            lmbench.file_of("nope", "[]", dirs=[tmp_path], files=files)
    finally:
        type(tmp_path).rglob = real
    assert walks == []


def test_a_merged_pull_request_is_asked_of_github_once(tmp_path, monkeypatch):
    from fieldkit.lifecycle import antigravity_harness as ag
    from fieldkit import proc as fkproc
    monkeypatch.setattr(ag, "_merged_path", lambda: tmp_path / "m.json")
    calls = []

    class R:
        returncode, stdout = 0, "MERGED\n"
    monkeypatch.setattr(fkproc, "run", lambda *a, **k: calls.append(a) or R())
    assert ag._gh_pr_state("https://github.com/o/r/pull/1") == "MERGED"
    assert ag._gh_pr_state("https://github.com/o/r/pull/1") == "MERGED"
    assert len(calls) == 1


def test_a_merged_job_pull_request_view_is_kept(tmp_path, monkeypatch):
    from fieldkit.lifecycle import jobtruth
    monkeypatch.setattr(jobtruth, "_merged_path", lambda: tmp_path / "m.json")
    asked = []
    monkeypatch.setattr(jobtruth, "_gh", lambda argv: asked.append(argv) or
                        {"url": argv[2], "state": "MERGED", "number": 1, "headRefOid": "h"})
    t = {"id": "T", "pr": "https://github.com/o/r/pull/1"}
    assert jobtruth.lookup(t)[0]["state"] == "MERGED"
    assert jobtruth.lookup(t)[0]["state"] == "MERGED"
    assert len(asked) == 1


def test_a_report_reads_the_room_and_asks_git_once(tmp_path, monkeypatch):
    from fieldkit.lifecycle import brevity
    log = tmp_path / "room.log"
    log.write_text("2026-12-22 10:00\tx\tc1\tcommit\tobj\n2026-12-22 10:01\tx\tc2\tpush\tobj2\n", encoding="utf-8")
    git, reads = [], []
    monkeypatch.setattr(brevity, "git_facts", lambda cwd: git.append(cwd) or {})
    real = brevity._room_lines
    monkeypatch.setattr(brevity, "_room_lines", lambda l=None: reads.append(l) or real(l))
    rows = [{"id": f"s{i}", "cli": f"c{i % 2 + 1}", "cwd": "/w", "provider": "claude-code", "title": "t", "last": 0}
            for i in range(4)]
    monkeypatch.setattr(brevity, "state_of", lambda r, now: "idle")
    monkeypatch.setattr(brevity, "pr_of", lambda r, b: ("", ""))
    out = brevity.sitrep(rows=rows, now=1.0, board={}, log=str(log))
    assert git == ["/w"] and len(reads) == 1
    assert [r["room"] for r in out][:2] == ["10:00 commit obj", "10:01 push obj2"]


# ---- round 2 (G17.58) --------------------------------------------------------------------------------------------------
import types as _types

from fieldkit.desk import sweep as _sweep
from fieldkit.lifecycle import friction, keeper, roundup, tune

_T0 = 1_800_000_000.0


def _iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


class _Gh:
    slug = "o/r"

    def __init__(self, runs):
        self.runs, self.calls, self.asked, self.jobs = runs, 0, [], []

    def _json(self, *a):
        self.calls += 1
        self.asked.append(a)
        return {"jobs": self.jobs} if a[0] == "api" else self.runs


def _ports(runs):
    p = keeper.Ports.__new__(keeper.Ports)
    p._gh = _Gh(runs)
    p.gh = lambda: p._gh
    return p


def _rule_ctx(now):
    return {"now": now, "stamp": "s", "wake": [], "ci": lambda h: ("pending", ""), "led": {}, "actions": []}


def _waiting_pr():
    return {"number": 7, "headRefName": "b", "headRefOid": "h1"}


def test_b021_06_the_rule_skips_the_call_and_asks_again_when_the_run_is_old_enough():
    asked = []

    class P:
        def stuck_runs(self, pr, after_min=None):
            asked.append(1)
            self.stuck_recheck = {(7, "h1"): _T0 + 1800}
            return []

    st = {"done": {}}
    cfg = {"stuck_after_min": 30, "rules": {}}
    for now in (_T0, _T0 + 300, _T0 + 1799):
        keeper._stuck_look(P(), cfg, st, _rule_ctx(now), _waiting_pr())
    assert len(asked) == 1
    keeper._stuck_look(P(), cfg, st, _rule_ctx(_T0 + 1801), _waiting_pr())   # the source (time) moved: asked again
    assert len(asked) == 2


def _run(rid, status, age):
    return {"databaseId": rid, "status": status, "createdAt": _iso(_T0 - age), "headSha": "h1"}

def test_b021_06_a_stuck_run_that_opens_on_a_head_whose_runs_all_ended_is_said(monkeypatch):
    monkeypatch.setattr(keeper.time, "time", lambda: _T0)
    p, st, cfg = _ports([_run(1, "completed", 95000)]), {"done": {}}, {"stuck_after_min": 30}
    assert keeper._stuck_look(p, cfg, st, _rule_ctx(_T0), _waiting_pr()) == []
    p = _ports([_run(1, "completed", 95000), _run(2, "in_progress", 90000)])      # the next pass, same commit: a re-run or a later workflow
    assert keeper._stuck_look(p, cfg, st, _rule_ctx(_T0), _waiting_pr()) == [2]

def test_b021_06_a_settled_answer_saved_by_the_old_code_is_ignored(monkeypatch):
    monkeypatch.setattr(keeper.time, "time", lambda: _T0)
    st = {"done": {}, "stuck_look": {"stuck:7:h1": {"settled": True}}}
    p = _ports([_run(2, "in_progress", 90000)])
    assert keeper._stuck_look(p, {"stuck_after_min": 30}, st, _rule_ctx(_T0), _waiting_pr()) == [2]

def test_b021_06_a_wait_is_kept_per_commit(monkeypatch):
    monkeypatch.setattr(keeper.time, "time", lambda: _T0)
    st, cfg, passes = {"done": {}}, {"stuck_after_min": 30}, []
    for k in range(5):                                   # five passes, each with its own ports (as `_tick` makes them)
        passes.append(_ports([_run(1, "in_progress", 60)]))
        keeper._stuck_look(passes[-1], cfg, st, _rule_ctx(_T0 + k * 300), _waiting_pr())
    assert sum(p._gh.calls for p in passes) == 1         # was 5: it cannot be stuck before its start + 30 min
    p = _ports([_run(1, "in_progress", 60)])
    keeper._stuck_look(p, cfg, st, _rule_ctx(_T0 + 1200), dict(_waiting_pr(), headRefOid="h2"))   # new commit: its own look
    assert p._gh.calls == 1


def test_g18_70_one_question_answers_every_pr_of_a_pass(monkeypatch):
    monkeypatch.setattr(keeper.time, "time", lambda: _T0)
    runs = [dict(_run(k, "in_progress", 7200), headSha=f"h{k}") for k in range(1, 41)]
    p, st, cfg = _ports(runs), {"done": {}}, {"stuck_after_min": 30}
    said = [keeper._stuck_look(p, cfg, st, _rule_ctx(_T0), {"number": k, "headRefName": f"b{k}", "headRefOid": f"h{k}"})
            for k in range(1, 41)]
    assert said == [[k] for k in range(1, 41)]           # each PR still hears of its own stuck run, and only its own
    assert p._gh.calls == 1                              # was 40: one question to GitHub per waiting PR, every pass
    assert "--branch" not in p._gh.asked[0] and "in_progress" in p._gh.asked[0]


def test_g18_70_a_new_list_of_prs_asks_for_the_runs_again(monkeypatch):
    monkeypatch.setattr(keeper.time, "time", lambda: _T0)
    p = _ports([_run(2, "in_progress", 7200)])
    assert p.stuck_runs(_waiting_pr(), after_min=30) == [2] and p.stuck_runs(_waiting_pr(), after_min=30) == [2]
    assert p._gh.calls == 1
    p.prs()                                              # a long-lived object that starts another pass
    p.stuck_runs(_waiting_pr(), after_min=30)
    assert p._gh.calls == 3                              # the PR list, then the runs once more


def test_g18_70_a_young_run_is_not_asked_for_its_jobs(monkeypatch):
    monkeypatch.setattr(keeper.time, "time", lambda: _T0)
    p = _ports([_run(1, "in_progress", 3600), _run(2, "completed", 400 * 60)])
    p._gh.jobs = [{"name": "test (windows-latest)", "status": "in_progress", "started_at": _iso(_T0 - 400 * 60)}]
    found = p.ghost_runs(_waiting_pr(), 360)
    assert found == [(2, [("test (windows-latest)", 400)])]   # the old run's ghost job is still found, whatever the run says
    assert [a[1] for a in p._gh.asked if a[0] == "api"] == ["repos/o/r/actions/runs/2/jobs"]   # run 1 (one hour old) was not asked

def test_b021_06_a_queued_run_is_asked_every_tick_and_a_stuck_run_is_still_said(monkeypatch):
    monkeypatch.setattr(keeper.time, "time", lambda: _T0)      # the clock is the test's own
    st, passes = {"done": {}}, []
    for k in range(3):
        passes.append(_ports([{"databaseId": 1, "status": "queued", "createdAt": _iso(_T0 - 9000), "headSha": "h1"}]))
        keeper._stuck_look(passes[-1], {"stuck_after_min": 30}, st, _rule_ctx(_T0 + k * 300), _waiting_pr())
    assert [p._gh.calls for p in passes] == [1, 1, 1]    # it may start any minute: looked at in every pass, never skipped
    q = _ports([{"databaseId": 2, "status": "in_progress", "createdAt": _iso(_T0 - 7200), "headSha": "h1"}])
    assert keeper._stuck_look(q, {"stuck_after_min": 30}, {"done": {}}, _rule_ctx(_T0), _waiting_pr()) == [2]


def test_b021_22_ledger_reads_the_cable_inbox_only_when_it_changed(tmp_path, monkeypatch):
    from fieldkit.lifecycle import tasks
    from fieldkit.peers import link
    monkeypatch.setattr(link, "home", lambda: tmp_path)
    (tmp_path / "inbox").mkdir()
    (tmp_path / "inbox" / "1-a.json").write_text("{}", encoding="utf-8")
    led = tmp_path / "tasks.jsonl"
    led.write_text("", encoding="utf-8")
    monkeypatch.setattr(tasks, "ledger_path", lambda month=None: led)
    taken = []
    monkeypatch.setattr(tasks, "ingest", lambda items=None: taken.append(1) or [])
    monkeypatch.setattr(tasks, "collect_jobs", lambda t: [])
    monkeypatch.setattr(tasks, "ledger", lambda: {})
    monkeypatch.setattr(tasks, "settle", lambda l: [])
    p = keeper.Ports.__new__(keeper.Ports)
    p.checks_start = lambda l: None
    for _ in range(5):                                   # five refills in a row
        p.ledger()
    assert len(taken) == 1                               # was 5: each parsed every cable note
    (tmp_path / "inbox" / "2-b.json").write_text("{}", encoding="utf-8")   # the source changed
    p.ledger()
    assert len(taken) == 2


def test_b021_22_a_note_that_lands_during_the_read_is_read_at_the_next_look(tmp_path, monkeypatch):
    from fieldkit.lifecycle import tasks
    from fieldkit.peers import link
    monkeypatch.setattr(link, "home", lambda: tmp_path)
    box = tmp_path / "inbox"
    box.mkdir()
    (box / "1-a.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(tasks, "ledger_path", lambda month=None: tmp_path / "tasks.jsonl")
    reads = []

    def ingest(items=None):
        reads.append(sorted(f.name for f in box.iterdir()))
        if len(reads) == 1:
            (box / "2-b.json").write_text("{}", encoding="utf-8")      # after the inbox was listed
        return []
    monkeypatch.setattr(tasks, "ingest", ingest)
    monkeypatch.setattr(tasks, "collect_jobs", lambda t: [])
    monkeypatch.setattr(tasks, "ledger", lambda: {})
    monkeypatch.setattr(tasks, "settle", lambda l: [])
    p = keeper.Ports.__new__(keeper.Ports)
    p.checks_start = lambda l: None
    for _ in range(3):
        p.ledger()
    assert reads == [["1-a.json"], ["1-a.json", "2-b.json"]]           # the late note is read, then nothing more

def test_b021_08_friction_sweep_walks_no_file_inside_an_item(tmp_path, monkeypatch):
    root = tmp_path / "Scripts"
    for i in range(3):
        (root / f"tool{i}").mkdir(parents=True)
        (root / f"tool{i}" / "a.py").write_text("x", encoding="utf-8")
    walked = []
    monkeypatch.setattr(_sweep, "_newest_mtime", lambda path, limit=2000: walked.append(path) or 0.0)
    rows = _sweep.scan([root], tools=[], results={}, ignore=set(), ages=False)
    assert len(rows) == 3 and walked == []                # the audit needs the status only
    _sweep.scan([root], tools=[], results={}, ignore=set())
    assert len(walked) == 3                               # the age is still there for `fieldkit sweep`


def test_b021_08_friction_passes_ages_false(monkeypatch):
    seen = {}
    monkeypatch.setattr(_sweep, "scan", lambda *a, **k: seen.update(k) or [])
    friction.sweep_rows()
    assert seen.get("ages") is False


def test_b022_10_master_text_is_built_once_until_a_row_file_changes(tmp_path, monkeypatch):
    from fieldkit import masterplan
    monkeypatch.setenv("FIELDKIT_NEXTORDER_HOME", str(tmp_path / "home"))
    (tmp_path / "docs" / "plan" / "rows").mkdir(parents=True)
    (tmp_path / "docs" / "plan" / "rows" / "G1.1.md").write_text("---\nstate: OPEN\nplan: x\n---\nfirst\n", encoding="utf-8")
    built = []
    real = masterplan.entries
    monkeypatch.setattr(masterplan, "entries", lambda root=None: built.append(1) or real(root))
    monkeypatch.setattr(masterplan.planrows, "private_dir", lambda root=None: tmp_path / "none")
    a = nextorder.master_text(tmp_path)
    for _ in range(4):
        assert nextorder.master_text(tmp_path) == a
    assert len(built) == 1                                # was 5 whole parses
    f = tmp_path / "docs" / "plan" / "rows" / "G1.1.md"
    f.write_text("---\nstate: DONE (PR 1)\nplan: x\n---\nfirst edited\n", encoding="utf-8")
    b = nextorder.master_text(tmp_path)
    assert len(built) == 2 and b != a and "DONE" in b


def _write_lines(path, n, start=0, final_newline=True):
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        for i in range(start, start + n):
            fh.write(json.dumps({"type": "assistant", "message": {"content": [
                {"type": "text", "text": f"report number {i} " + "x" * 40}, {"type": "tool_use"}]}}) + "\n")


def test_b023_28_roundup_reads_only_the_new_lines(tmp_path):
    t, keep = tmp_path / "s.jsonl", tmp_path / "keep.json"
    _write_lines(t, 200)
    first = roundup.read_transcript(str(t), cache=keep)
    assert first["lines"] == 200 and first["calls"] == 200
    parsed = []
    real = roundup._fold_line
    roundup._fold_line = lambda f, raw: parsed.append(1) or real(f, raw)
    try:
        again = roundup.read_transcript(str(t), cache=keep)
        assert again == first and parsed == []             # was 200 parses
        _write_lines(t, 3, start=200)
        grown = roundup.read_transcript(str(t), cache=keep)
    finally:
        roundup._fold_line = real
    assert len(parsed) == 3 and grown["lines"] == 203 and "report number 202" in grown["last_report"]
    assert grown == roundup.read_transcript(str(t))        # the same answer as a whole read


def test_b023_28_a_rewritten_or_shorter_transcript_is_read_whole_again(tmp_path):
    t, keep = tmp_path / "s.jsonl", tmp_path / "keep.json"
    _write_lines(t, 50)
    roundup.read_transcript(str(t), cache=keep)
    t.write_text("", encoding="utf-8")
    _write_lines(t, 5, start=900)                          # shorter, other start
    got = roundup.read_transcript(str(t), cache=keep)
    assert got["lines"] == 5 and "report number 904" in got["last_report"]


def test_b023_28_an_unfinished_last_line_is_shown_but_read_again_when_whole(tmp_path):
    t, keep = tmp_path / "s.jsonl", tmp_path / "keep.json"
    _write_lines(t, 2)
    line = json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "z" * 50}]}})
    with open(t, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(line[:30])
    assert roundup.read_transcript(str(t), cache=keep)["lines"] == 3
    with open(t, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(line[30:] + "\n")
    done = roundup.read_transcript(str(t), cache=keep)
    assert done["lines"] == 3 and done["last_report"] == "z" * 50


def test_b023_11_the_scorecard_reader_is_the_cached_client_not_a_gh_program(monkeypatch):
    from fieldkit.github import ghcore
    from fieldkit.lifecycle import scorecard
    monkeypatch.delenv("FIELDKIT_GH", raising=False)
    assert isinstance(scorecard.github_reader(), ghcore.ApiReader)    # GhCli is only the answer to a missing import


def test_b024_09_resolve_model_walks_the_folder_once_until_it_changes(tmp_path):
    d, keep = tmp_path / "models", tmp_path / "keep.json"
    (d / "pub" / "qwen").mkdir(parents=True)
    (d / "pub" / "qwen" / "q.gguf").write_text("x", encoding="utf-8")
    walks = []
    real = tune._gguf_walk
    tune._gguf_walk = lambda x: walks.append(1) or real(x)
    try:
        for _ in range(5):
            f, key = tune.resolve_model("qwen", [d], keep=keep)
        assert len(walks) == 1 and key == "pub/qwen/q"       # was 5 walks
        (d / "pub" / "qwen" / "q2.gguf").write_text("x", encoding="utf-8")   # a file added: the folder time moves
        os.utime(d / "pub" / "qwen", (_T0, _T0))
        try:
            tune.resolve_model("qwen", [d], keep=keep)
            raise AssertionError("two files now match")
        except ValueError:
            pass
        assert len(walks) == 2
        (d / "pub" / "qwen" / "q2.gguf").unlink()
        os.utime(d / "pub" / "qwen", (_T0 + 9, _T0 + 9))
        assert tune.resolve_model("qwen", [d], keep=keep)[1] == "pub/qwen/q"
        assert len(walks) == 3
    finally:
        tune._gguf_walk = real


def test_g17_107_the_stop_hook_scan_never_asks_github_on_a_pushed_feature_branch(tmp_path):
    """A branch that is pushed and not in main is the one place the scan asks GitHub: the Stop hook must not."""
    import subprocess
    git = lambda *a: subprocess.run(["git", "-C", str(tmp_path), *a], check=True, capture_output=True)  # noqa: E731
    git("init", "-q", "-b", "main")
    git("config", "user.email", "a@b.c")
    git("config", "user.name", "t")
    (tmp_path / "f").write_text("1", encoding="utf-8")
    git("add", "-A")
    git("commit", "-qm", "one")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    git("checkout", "-q", "-b", "feat")
    (tmp_path / "f").write_text("2", encoding="utf-8")
    git("commit", "-qam", "two")
    git("update-ref", "refs/remotes/origin/feat", "HEAD")
    asked = []
    permanence.scan_worktree(tmp_path, gh=lambda r, b: asked.append(b) or [], blocking_only=True)
    assert asked == []
    permanence.scan_worktree(tmp_path, gh=lambda r, b: asked.append(b) or [])
    assert asked == ["feat"]                               # the same worktree does ask when the caller wants the PRs


def test_the_gaps_are_the_same_whatever_order_the_acts_come_in():
    from fieldkit.lifecycle import idle
    right = idle.gaps([(0, 10_000)], [1000, 5000], 0, 10_000)
    assert len(right) == 2 and idle.gaps([(0, 10_000)], [5000, 1000], 0, 10_000) == right
