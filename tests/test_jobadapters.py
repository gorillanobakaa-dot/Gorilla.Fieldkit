"""G11.17: one registry stops the jobs of every agent; peer jobs are stopped by id and PID only."""
import json
import subprocess
import sys
import time

import pytest

from fieldkit.lifecycle import jobadapters as J
from fieldkit.peers import link, link_jobs

# One fixture per adapter: what a stop of a running job of that agent must end in. A registry entry missing here, or
# an entry here missing from the registry, fails test_every_adapter_has_a_fixture.
EXPECTED = {
    "claude": "stopped", "codex": "stopped", "gemini": "stopped", "opencode": "stopped",
    "gorilla-opencode": "stopped", "agy": "stopped", "antigravity": "unsupported", "kiro": "stopped",
    "bob": "stopped", "aggie": "stopped", "generic": "stopped",
}


def table(wt="/w/job"):
    """A job: runner 100 -> worker 101 -> tool 102, a reparented worker 103 in the worktree, a local model server 104
    the job started, and 900, a stranger with the same program name outside the job."""
    return [
        {"pid": 100, "ppid": 1, "pgid": 100, "cwd": "/w", "name": "python", "start": 10.0},
        {"pid": 101, "ppid": 100, "pgid": 100, "cwd": wt, "name": "claude", "start": 11.0},
        {"pid": 102, "ppid": 101, "pgid": 100, "cwd": wt, "name": "node", "start": 12.0},
        {"pid": 103, "ppid": 1, "pgid": 103, "cwd": wt + "/sub", "name": "node", "start": 13.0},
        {"pid": 104, "ppid": 101, "pgid": 100, "cwd": "/", "name": "ollama", "start": 14.0},
        {"pid": 900, "ppid": 1, "pgid": 900, "cwd": "/home", "name": "claude", "start": 9.0},
    ]


class Fake:
    """The process table as the stop changes it: soft ends nothing (a stubborn job), hard ends the PID."""

    def __init__(self, rows):
        self.start = {r["pid"]: r["start"] for r in rows}
        self.soft_sent, self.hard_sent = [], []

    def soft(self, p):
        self.soft_sent.append(p)

    def hard(self, p):
        self.hard_sent.append(p)
        self.start.pop(p, None)

    def start_of(self, p):
        return self.start.get(p)


def run_stop(agent, rows=None, job=None):
    rows = rows or table()
    f = Fake(rows)
    job = job or {"id": "J1", "agent": agent, "pid": 100, "pid_started": 10.0, "worktree": "/w/job"}
    ev = J.stop(job, rows=rows, soft=f.soft, hard=f.hard, start_of=f.start_of, sleep=lambda s: None, grace=0.5)
    return ev, f


def test_every_adapter_has_a_fixture():
    assert set(J.load()["agents"]) == set(EXPECTED)


def test_every_startable_agent_has_an_adapter():
    assert J.check() == []


@pytest.mark.parametrize("agent", sorted(EXPECTED))
def test_each_adapter_stops_only_its_job(agent, monkeypatch):
    monkeypatch.setattr(J.os, "getpid", lambda: 1)
    monkeypatch.setattr(J.os, "getppid", lambda: 1)
    ev, f = run_stop(agent)
    assert ev["state"] == EXPECTED[agent], ev
    if EXPECTED[agent] == "unsupported":
        assert ev["why"] and not f.soft_sent and not f.hard_sent
        return
    assert sorted(f.soft_sent) == [100, 101, 102, 103]           # tree + group + worktree, polite first
    assert sorted(f.hard_sent) == [100, 101, 102, 103]           # still alive after grace: forced, by PID
    assert 900 not in f.soft_sent + f.hard_sent                  # never by name
    assert 104 not in f.soft_sent + f.hard_sent and any("ollama" in k for k in ev["kept"])
    assert ev["kept_worktree"] == "/w/job" and ev["ok"]


def test_missing_adapter_is_a_finding_and_stops_nothing():
    ev, f = run_stop("no-such-agent")
    assert ev["state"] == "no-adapter" and not ev["ok"] and not f.soft_sent
    data = J.load()
    data["agents"].pop("kiro")
    assert any("kiro" in p for p in J.check(data))
    assert J.status("no-such-agent")["state"] == "no-adapter"


def test_not_installed_and_unsupported_states():
    st = J.status("bob", which=lambda exe: None, find_path=lambda n: None)
    assert st["state"] == "not-installed"
    st = J.status("antigravity", which=lambda exe: "/bin/antigravity")
    assert st["state"] == "unsupported" and "IDE" in st["why"]
    assert J.status("claude", which=lambda exe: "/bin/claude")["state"] == "installed"


def test_reused_pid_is_never_killed(monkeypatch):
    monkeypatch.setattr(J.os, "getpid", lambda: 1)
    monkeypatch.setattr(J.os, "getppid", lambda: 1)
    rows = table()
    rows[0]["start"] = 999.0                                     # PID 100 now belongs to another process
    ev, f = run_stop("claude", rows=rows)
    assert 100 not in f.soft_sent + f.hard_sent


def desktop_rows():
    """2026-12-24: tool 102 of the job got the number that the ended parent of wininit once had."""
    return table() + [
        {"pid": 500, "ppid": 102, "pgid": None, "cwd": "", "name": "wininit.exe", "start": 1.0},
        {"pid": 501, "ppid": 500, "pgid": None, "cwd": "", "name": "sihost.exe", "start": 2.0},
        {"pid": 502, "ppid": 501, "pgid": None, "cwd": "", "name": "explorer.exe", "start": 3.0},
        {"pid": 503, "ppid": 502, "pgid": None, "cwd": "", "name": "claude.exe", "start": 4.0}]


def test_a_number_used_again_never_reaches_the_desktop(monkeypatch):
    monkeypatch.setattr(J.os, "getpid", lambda: 1)
    monkeypatch.setattr(J.os, "getppid", lambda: 1)
    ev, f = run_stop("claude", rows=desktop_rows())
    assert ev["state"] == "stopped" and sorted(f.soft_sent) == sorted(f.hard_sent) == [100, 101, 102, 103]


def test_every_walk_down_the_parents_looks_at_the_ages():
    """The age check was written for `fieldkit many` on 2026-12-10 and not carried to the stop; now it is looked for."""
    import ast
    from pathlib import Path
    root, blind = Path(J.__file__).parents[1], []
    linux_only = {"decode_test.py"}                              # /proc: Linux hands a child to another parent
    for f in root.rglob("*.py"):
        text = f.read_text(encoding="utf-8", errors="replace")
        if "kids.setdefault(" not in text or f.name in linux_only:
            continue
        for fn in ast.walk(ast.parse(text)):
            if isinstance(fn, ast.FunctionDef):
                body = ast.get_source_segment(text, fn) or ""
                if "kids.setdefault(" in body and " < " not in body and ">= table" not in body:
                    blind.append(f"{f.name}:{fn.name}")
    assert blind == []


def test_a_list_with_the_desktop_in_it_stops_nothing(monkeypatch):
    monkeypatch.setattr(J.os, "getpid", lambda: 1)
    monkeypatch.setattr(J.os, "getppid", lambda: 1)
    rows = [dict(r, start=None) if r["pid"] >= 500 else r for r in desktop_rows()]     # ages that cannot be read
    ev, f = run_stop("claude", rows=rows)
    assert ev["state"] == "refused" and not ev["ok"] and "explorer.exe" in ev["why"]
    assert f.soft_sent == f.hard_sent == []


def test_the_birth_in_a_task_record_is_believed(monkeypatch):
    monkeypatch.setattr(J.os, "getpid", lambda: 1)
    monkeypatch.setattr(J.os, "getppid", lambda: 1)
    job = {"id": "T1", "agent": "claude", "pid": 100, "born": {"create_time": 5.0, "how": "psutil"}, "worktree": "/w/job"}
    ev, f = run_stop("claude", job=job)
    assert 100 not in f.soft_sent + f.hard_sent                  # number 100 was born at 10: another program now


def test_the_list_is_on_disk_before_the_first_signal(monkeypatch, tmp_path):
    from fieldkit.lifecycle import tasks
    monkeypatch.setattr(tasks, "state_dir", lambda: tmp_path)
    monkeypatch.setattr(J.os, "getpid", lambda: 1)
    monkeypatch.setattr(J.os, "getppid", lambda: 1)
    seen = []

    def soft(p):
        seen.append(json.loads((tmp_path / "stops.jsonl").read_text(encoding="utf-8")))
    f = Fake(table())
    J.stop({"id": "J1", "agent": "codex", "pid": 100, "pid_started": 10.0, "worktree": "/w/job"}, rows=table(), soft=soft,
           hard=f.hard, start_of=f.start_of, sleep=lambda s: None, grace=0)
    assert seen[0]["job"] == "J1" and [s[:2] for s in seen[0]["stops"]] == [
        [100, "python"], [101, "claude"], [102, "node"], [103, "node"]]


def test_polite_stop_that_works_needs_no_kill(monkeypatch):
    monkeypatch.setattr(J.os, "getpid", lambda: 1)
    monkeypatch.setattr(J.os, "getppid", lambda: 1)
    rows = table()
    f = Fake(rows)
    soft = lambda p: (f.soft_sent.append(p), f.start.pop(p, None))   # noqa: E731
    ev = J.stop({"agent": "codex", "pid": 100, "pid_started": 10.0, "worktree": "/w/job"}, rows=rows, soft=soft,
                hard=f.hard, start_of=f.start_of, sleep=lambda s: None, grace=0.5)
    assert ev["state"] == "stopped" and f.hard_sent == []


def test_real_process_tree_is_stopped():
    """A real child process (Windows and Linux): found by its PID and stopped, this test process untouched."""
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    try:
        time.sleep(0.5)
        import psutil
        job = {"agent": "generic", "pid": p.pid, "pid_started": psutil.Process(p.pid).create_time(), "worktree": ""}
        ev = J.stop(job, grace=2)
        assert ev["ok"] and p.pid in ev["pids"], ev
        assert p.wait(timeout=20) is not None
    finally:
        if p.poll() is None:
            p.kill()


# ---- the peer side --------------------------------------------------------------------------------------------------

def make_job(root, jid="20261210-1-claude", from_host="L15"):
    d = root / jid
    d.mkdir(parents=True)
    rec = {"id": jid, "task": "T-1", "agent": "claude", "pid": 4242, "pid_started": 1.0, "worktree": str(d),
           "from_host": from_host, "status": "started"}
    (d / "job.json").write_text(json.dumps(rec), encoding="utf-8")
    return rec


def test_peer_stop_refuses_another_stations_job(tmp_path):
    make_job(tmp_path)
    called = []
    r = link_jobs.stop_verb({"job": "T-1", "from_host": "VAIO"}, root=tmp_path, stop_fn=called.append)
    assert not r["ok"] and "started by L15" in r["error"] and not called


def test_peer_stop_by_owner_order_and_by_own_station(tmp_path):
    make_job(tmp_path)
    ev = {"ok": True, "state": "stopped", "why": "1 signalled", "kept_worktree": "x"}
    r = link_jobs.stop_verb({"job": "T-1", "from_host": "VAIO", "owner_order": True}, root=tmp_path,
                            stop_fn=lambda j: ev)
    assert r["ok"] and r["evidence"] is ev
    assert link_jobs.find("T-1", tmp_path)["status"] == "stopped"
    make_job(tmp_path, jid="20261210-2-codex")
    r = link_jobs.stop_verb({"job": "20261210-2-codex", "from_host": "L15"}, root=tmp_path, stop_fn=lambda j: ev)
    assert r["ok"]


def test_peer_stop_unknown_job_and_list(tmp_path):
    assert not link_jobs.stop_verb({"job": "nope", "from_host": "L15"}, root=tmp_path)["ok"]
    make_job(tmp_path)
    rows = link_jobs.list_verb(root=tmp_path)["jobs"]
    assert rows[0]["id"] == "20261210-1-claude" and rows[0]["alive"] is False


def test_task_stop_is_a_cable_only_verb():
    assert "task-stop" in link.JOB_VERBS and "task-list" not in link.JOB_VERBS


def test_owner_order_needs_the_owner(capsys):
    calls = []
    code = link.stop_remote("J1", "vaio", owner_order=True, call_fn=calls.append, owner_why=lambda: "no terminal")
    assert code == 3 and not calls and "REFUSED" in capsys.readouterr().out
    code = link.stop_remote("J1", "vaio", owner_order=True, owner_why=lambda: "",
                            call_fn=lambda req, **k: {"ok": True, "host": "VAIO",
                                                      "evidence": {"state": "stopped", "job": "J1", "agent": "claude",
                                                                   "why": "ok", "kept_worktree": "/w"}})
    assert code == 0 and "STOPPED J1" in capsys.readouterr().out


def test_send_with_only_a_file_is_refused(tmp_path):
    f = tmp_path / "notes.txt"
    f.write_text("x", encoding="utf-8")
    assert "use fieldkit peers link put" in link.send_refusal([str(f)])
    assert link.send_refusal(["a real note"]) == ""
    assert link.send_refusal([str(f), "and words"]) == ""


def test_put_to_folder_says_what_it_accepts():
    with pytest.raises(ValueError, match="folder NAME, not a path"):
        link.normalize_targets(["./inbox"])
    with pytest.raises(ValueError, match="valid: desktop"):
        link.normalize_targets(["pictures"])
    assert link.normalize_targets(["Documents"]) == ["documents"]


def test_g17_107_a_process_that_ends_just_before_the_kill_is_not_killed(monkeypatch):
    """The check right before the hard stop: a number that left, or went to another process, since the last look."""
    monkeypatch.setattr(J.os, "getpid", lambda: 1)
    monkeypatch.setattr(J.os, "getppid", lambda: 1)
    rows = table()
    f = Fake(rows)
    calls = {"n": 0}

    def start_of(p):
        if p != 101:
            return f.start_of(p)
        calls["n"] += 1
        return 11.0 if calls["n"] <= 3 else None          # alive for the waiting rounds, gone at the last look

    job = {"id": "J1", "agent": "claude", "pid": 100, "pid_started": 10.0, "worktree": "/w/job"}
    J.stop(job, rows=rows, soft=f.soft, hard=f.hard, start_of=start_of, sleep=lambda s: None, grace=0.5)
    assert 101 in f.soft_sent and 101 not in f.hard_sent
