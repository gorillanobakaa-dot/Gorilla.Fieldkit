"""fieldkit who (I-63) and the exam memory guard (I-61): who started a program names the agent session, through a
model server's API call when a server started it; exam refuses a model the computer has no room for."""
import json
import os
import sys
import time
from pathlib import Path

import pytest

from fieldkit import proc as fkproc
from fieldkit.exam import guard
from fieldkit.who import record, started

HERE = Path(__file__).resolve().parent
LMS_LOG = """[2026-12-11 10:55:33][DEBUG] Received request: GET to /v1/models
[2026-12-11 10:56:25][DEBUG] Received request: POST to /v1/chat/completions with body {
  "model": "qwen4-35b-a3b",
  "messages": [
[2026-12-11 10:56:26][DEBUG] 0.00.454.435 I srv    load_model: loading model 'C:\\models\\Qwen4-35B-A3B-Q4_K_M.gguf'
"""


def _ts(s):
    import datetime as dt
    return dt.datetime.fromisoformat(s).timestamp()


def test_the_api_call_before_a_load_is_found_and_a_listing_is_not_it():
    srv = started.config()["servers"][0]
    call = started.find_request(LMS_LOG.splitlines(), _ts("2026-12-11T10:56:26"), srv)
    assert call["model"] == "qwen4-35b-a3b" and call["path"] == "/v1/chat/completions" and call["time"] == "10:56:25"
    only_listing = LMS_LOG.splitlines()[:1]
    assert started.find_request(only_listing, _ts("2026-12-11T10:56:26"), srv) is None
    assert started.find_request(LMS_LOG.splitlines(), _ts("2026-12-11T12:00:00"), srv) is None   # too long before


CFG = {"agents": [{"agent": "claude-code", "names": ["claude.exe"], "id": ["CLAUDE_CODE_HOST_SESSION_ID"],
                   "title": ["CLAUDE_CODE_SESSION_NAME"]}],
       "servers": [{"name": "LM Studio", "names": ["lm studio.exe"], "port": 1234, "log": "", "request": "", "model": ""}]}
SESSION = {"CLAUDE_CODE_HOST_SESSION_ID": "local_852bf2a7", "CLAUDE_CODE_SESSION_NAME": "Unhobbling 1-6"}
TABLE = [
    {"pid": 1, "ppid": 0, "name": "explorer.exe", "cmd": "", "create": 100, "env": {}},
    {"pid": 10, "ppid": 1, "name": "LM Studio.exe", "cmd": "", "create": 200, "env": {}},
    {"pid": 11, "ppid": 10, "name": "llama-server.exe", "cmd": "", "create": 900, "bytes": 35.9e9, "env": SESSION},
    {"pid": 20, "ppid": 1, "name": "claude.exe", "cmd": "", "create": 300, "env": SESSION},
    {"pid": 21, "ppid": 20, "name": "bash.exe", "cmd": "", "create": 400, "env": SESSION},
    {"pid": 22, "ppid": 21, "name": "python.exe", "cmd": "fieldkit exam", "create": 800, "env": SESSION},
]


def test_a_plain_chain_names_the_session_it_runs_in():
    r = started.explain(started.matches("python", TABLE)[0], TABLE, CFG, logs=lambda s: [], clients_of=lambda p, t: [])
    assert r["session"]["title"] == "Unhobbling 1-6" and "Unhobbling 1-6" in r["line"]


def test_below_a_server_the_client_is_the_cause_not_the_servers_environment():
    r = started.explain(started.matches("llama-server", TABLE)[0], TABLE, CFG, logs=lambda s: [],
                        clients_of=lambda port, t: [t[5]])
    assert r["session"] is None                       # llama-server's own environment is not the answer
    assert r["clients"][0]["session"]["id"] == "local_852bf2a7"
    assert "client now python.exe(22" in r["line"] and "35.9 GB" in r["line"]


def test_a_reused_pid_ends_the_chain():
    t = [{"pid": 5, "ppid": 6, "name": "a", "create": 100}, {"pid": 6, "ppid": 0, "name": "b", "create": 500}]
    assert [x["pid"] for x in started.chain(t[0], t)] == [5]


@pytest.mark.skipif(sys.platform == "darwin", reason="psutil needs root for connections on macOS")
def test_a_live_fake_server_child_names_the_session_that_called_it(tmp_path):
    """End to end on a real process tree: agent (session variables) -> fake server (clean environment) -> child."""
    log, portfile = tmp_path / "server.log", tmp_path / "port"
    env = dict(os.environ, FK_WHO_TEST_ID="sess-42", FK_WHO_TEST_NAME="Test session")
    agent = fkproc.Popen([sys.executable, str(HERE / "who_fake" / "agent.py"), str(log), str(portfile)], env=env)
    try:
        childfile = Path(str(portfile) + ".child")
        for _ in range(300):
            if childfile.is_file() and childfile.read_text().strip():
                break
            time.sleep(0.05)
        child = int(childfile.read_text())
        cfg = {"agents": [{"agent": "test", "id": ["FK_WHO_TEST_ID"], "title": ["FK_WHO_TEST_NAME"]}],
               "servers": [{"name": "Fake", "names": [], "match_cmd": "who_fake.server", "port": int(portfile.read_text()),
                            "log": str(log), "request": started.config()["servers"][0]["request"],
                            "model": started.config()["servers"][0]["model"]}]}
        r = None
        for _ in range(300):    # the agent connects after the child file appears: wait for the client, not a lucky timing
            table = started.live_table()
            hits = started.matches(child, table)
            # 2026-12-23 (main red twice, Windows, "IndexError: list index out of range"): the child's number was in the
            # file before the process table listed it; not listed yet is "wait", like a client that has not connected
            if hits:
                r = started.explain(hits[0], table, cfg)
                if any((c["session"] or {}).get("title") == "Test session" for c in r["clients"]):
                    break
            time.sleep(0.1)
        assert r is not None, f"the fake server's child (process {child}) never appeared in the process table"
        assert r["api_call"]["model"] == "fake-35b", r
        assert any((c["session"] or {}).get("title") == "Test session" for c in r["clients"]), r
        assert "Test session" in r["line"]
    finally:
        fkproc.kill_tree(agent.pid)


def test_the_recorder_keeps_watched_names_and_rotates(tmp_path):
    cfg = started.config()
    assert record.keep({"name": "llama-server.exe"}, cfg) and not record.keep({"name": "notepad.exe"}, cfg)
    assert record.keep({"name": "python.exe", "cmd": "python -m fieldkit exam run --model big"}, cfg)
    assert not record.keep({"name": "bash.exe", "cmd": "bash -c 'fieldkit capture hook'"}, cfg)
    p = tmp_path / "starts.jsonl"
    for i in range(30):
        record.write({"i": i, "pad": "x" * 50}, p, 500)
    assert p.with_suffix(".jsonl.1").is_file() and p.stat().st_size <= 600
    record.write({"recorder": "heartbeat", "cpu_seconds": 3.6, "hours": 2.0, "starts_seen": 9, "kept": 2}, p, 10**6)
    assert record.cost(p)["cpu_seconds_per_hour"] == 1.8


def test_journal_hits_find_a_program_after_it_is_gone(tmp_path):
    p = tmp_path / "starts.jsonl"
    p.write_text(json.dumps({"name": "llama-server.exe", "pid": 7, "parent": "LM Studio.exe"}) + "\n", encoding="utf-8")
    assert started.journal_hits("llama-server", p)[0]["pid"] == 7


# ---------- I-61: exam memory guard ----------

LS = [{"modelKey": "qwen4-35b-a3b", "sizeBytes": 36_981_013_824}, {"modelKey": "small", "sizeBytes": 2_000_000_000}]


def test_exam_refuses_a_load_on_a_busy_computer():
    ok, why = guard.decide("small", 94, 4e9, LS, [])
    assert not ok and "94%" in why


def test_exam_refuses_a_model_larger_than_free_memory():
    ok, why = guard.decide("qwen4-35b-a3b", 40, 28e9, LS, [])
    assert not ok and "37.0 GB" in why


def test_exam_allows_what_fits_and_what_is_already_loaded():
    assert guard.decide("small", 40, 28e9, LS, [])[0]
    assert guard.decide("qwen4-35b-a3b", 94, 1e9, LS, [{"modelKey": "qwen4-35b-a3b"}])[0]


def test_exam_leaves_a_model_loaded_before_and_a_remote_server_alone():
    assert guard.after("x", {"loaded_before": True}).startswith("left loaded")
    assert guard.before("x", "http://10.0.0.5:1234/v1")["ok"]


# ---------- findable by plain words (the brief's exact queries, English and Romanian) ----------

QUERIES = [("en", "who started", "who"), ("ro", "cine a pornit", "who"), ("en", "why crashed", "who crashed"),
           ("ro", "de ce a cazut", "who crashed"), ("en", "who locks file", "who locks"),
           ("ro", "cine blocheaza fisierul", "who locks"), ("en", "memory hog", "hog"),
           ("en", "where did the memory go", "who memory"),
           ("en", "what is using the processor", "who busy"), ("ro", "cine foloseste procesorul", "who busy"), ("en", "who talks on the network", "who talks")]


def test_every_question_is_found_by_its_plain_words():
    from fieldkit.desk import finder
    exe = finder.find_binary()
    assert exe is not None, "the search program is missing: python -m fieldkit emerge run fieldkit-find"
    answers = finder.compact(exe, [(code, q) for code, q, _ in QUERIES])
    missed = []
    for (code, q, want), a in zip(QUERIES, answers):
        top = [(r.get("id") or "").split(":", 1)[-1] for r in (a.get("results") or [])[:3]]
        if not any(t == want or t.startswith(want + " ") for t in top):
            missed.append((code, q, want, top))
    assert not missed, missed


# ---------- who setup: grow the Security log (inbox 436), preview, write, undo ----------

def test_setup_previews_writes_one_elevating_script_and_undoes(tmp_path, monkeypatch):
    from fieldkit.who import setup
    monkeypatch.setattr(setup.sys, "platform", "win32")

    class R:
        stdout = "name: Security\nmaxSize: 20971520\n"
    run = lambda *a, **k: R()
    res, code = setup.run_cmd(base=tmp_path, run=run)
    assert code == 0 and res["status"] == "preview" and res["target"] == setup.TARGET
    assert not list(tmp_path.iterdir()), "a preview writes nothing"
    res, code = setup.run_cmd(write=True, base=tmp_path, run=run)
    text = Path(res["script"]).read_text(encoding="utf-8")
    assert "-Verb RunAs" in text and f"/ms:{setup.TARGET}" in text and "security-log-result.json" in text

    class Big:                                           # the log is 1 GB after the change; undo goes back
        stdout = f"maxSize: {setup.TARGET}"
    res, code = setup.run_cmd(write=True, undo=True, base=tmp_path, run=lambda *a, **k: Big())
    assert "/ms:20971520" in Path(res["script"]).read_text(encoding="utf-8")


def test_setup_does_nothing_when_already_done_and_cannot_undo_without_a_record(tmp_path):
    from fieldkit.who import setup
    assert setup.plan(setup.TARGET, base=tmp_path)["done"]
    assert not setup.plan(setup.TARGET, undo=True, base=tmp_path)["ok"]


# ---------- who busy: who is using the processor and the disk (owner, 2026-12-14) ----------

def _row(pid, ppid, name, env=None, cmd=""):
    return {"pid": pid, "ppid": ppid, "name": name, "cmd": cmd or name, "create": 100 + pid, "env": env or {}}


BUSY_CFG = dict(CFG, owners={"window": ["explorer.exe"], "scheduled": ["cron"]})
OTHER = {"CLAUDE_CODE_HOST_SESSION_ID": "local_b", "CLAUDE_CODE_SESSION_NAME": "Second job"}
BUSY_TABLE = [_row(1, 0, "explorer.exe"), _row(2, 1, "python.exe", SESSION), _row(3, 1, "python.exe", OTHER),
              _row(4, 1, "grep.exe", SESSION), _row(5, 0, "svchost.exe"), _row(6, 5, "backup.exe"),
              _row(7, 1, "notepad.exe"), _row(8, 1, "lm studio.exe"), _row(9, 8, "llama-server.exe")]


def _use(cpu=0.0, read=0.0, write=0.0):
    return {"cpu": cpu, "read": read, "write": write}


def test_cpu_is_a_share_of_all_cores_and_a_program_born_inside_the_sample_counts():
    from fieldkit.who import busy
    before = {(10, 50.0): {"cpu": 5.0, "read": 0, "written": 0}}
    after = {(10, 50.0): {"cpu": 7.0, "read": 4_000_000, "written": None},
             (11, 101.0): {"cpu": 1.0, "read": 0, "written": 0}, (12, 40.0): {"cpu": 900.0, "read": 0, "written": 0}}
    use = busy.rates(before, after, 2.0, 4, started_at=100.0)
    assert use[10] == {"cpu": 25.0, "read": 2.0, "write": 0.0}
    assert use[11]["cpu"] == 12.5
    assert 12 not in use          # old, but unread the first time: its lifetime total is not this sample's work


def test_the_owner_is_the_session_the_task_or_the_window():
    from fieldkit.who import busy
    kind = lambda pid: busy.owner_of(BUSY_TABLE[pid - 1], BUSY_TABLE, BUSY_CFG, schedulers={5})["kind"]
    assert [kind(2), kind(6), kind(7), kind(5)] == ["session", "task", "window", "system"]


def test_a_session_without_a_title_variable_is_named_by_its_record(monkeypatch):
    monkeypatch.setattr(started, "session_titles", lambda: {"local_x": "Fix the build"})
    row = _row(2, 0, "python.exe", {"CLAUDE_CODE_HOST_SESSION_ID": "local_x"})
    assert started.session_of(row, BUSY_CFG)["title"] == "Fix the build"


def test_one_line_names_the_sessions_the_disk_reader_and_an_idle_model_server():
    from fieldkit.who import busy
    use = {2: _use(30), 3: _use(16), 4: _use(2, read=251), 8: _use(0.1), 9: _use(0.2)}
    top = busy.groups(use, BUSY_TABLE, BUSY_CFG, top=1)
    assert [g["name"] for g in top] == ["python.exe", "grep.exe"]      # a disk hog outside the CPU top still shows
    assert top[0]["count"] == 2 and top[0]["cpu"] == 46
    models = busy.servers(use, BUSY_TABLE, BUSY_CFG)
    line = busy.one_line(91, top, models)
    assert line == ('CPU 91%: 2 python jobs of 2 agent sessions 46%, grep reading 251 MB/s for session '
                    '"Unhobbling 1-6" (claude-code); LM Studio only open, not busy')
    use[9] = _use(40)
    assert busy.servers(use, BUSY_TABLE, BUSY_CFG)[0]["busy"]          # its llama-server child is its work


def test_a_name_pattern_keeps_only_matching_programs():
    from fieldkit.who import busy
    use = {2: _use(30), 4: _use(2)}
    assert [g["name"] for g in busy.groups(use, BUSY_TABLE, BUSY_CFG, pattern="gre*")] == ["grep.exe"]
    assert [g["name"] for g in busy.groups(use, BUSY_TABLE, BUSY_CFG, pattern="python")] == ["python.exe"]


def test_several_names_are_answered_from_one_table():
    r = started.answer_many(["grep", "python.exe", "find"], BUSY_CFG, BUSY_TABLE)["targets"]
    assert [(x["target"], x["running"]) for x in r] == [("grep", 1), ("python.exe", 2), ("find", 0)]
    assert r[0]["live"][0]["cmd"] == "grep.exe" and "Unhobbling" in r[0]["live"][0]["line"]


def test_who_busy_answers_on_this_computer(capsys):
    from fieldkit import who
    assert who.main(["busy", "--seconds", "0.5"]) == 0
    assert capsys.readouterr().out.startswith("CPU ")



def test_g17_107_a_model_servers_child_is_that_servers_work():
    from fieldkit.who import busy
    cfg = dict(BUSY_CFG, servers=[CFG["servers"][0], {"name": "llama.cpp", "names": ["llama-server.exe"]}])
    found = busy.servers({8: _use(0.1), 9: _use(40)}, BUSY_TABLE, cfg)
    assert [(s["server"], s["busy"]) for s in found] == [("LM Studio", True)]
