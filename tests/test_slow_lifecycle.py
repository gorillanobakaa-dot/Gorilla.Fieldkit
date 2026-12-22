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
