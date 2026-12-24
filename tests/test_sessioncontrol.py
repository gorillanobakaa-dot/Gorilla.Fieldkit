"""G15.39: session control (fk session.control, fk session.control): picker keys, adapters, the proven pid tree, remote, export."""
import inspect
import json
import os
from pathlib import Path

import pytest

from fieldkit.sessioncontrol import cli, engine, pick, procs, remote, toolbox_export

SID = "11111111-2222-3333-4444-555555555555"
OTHER = "99999999-2222-3333-4444-555555555555"
ROWS = [
    {"pid": 1, "ppid": 0, "name": "init", "cmd": "init"},
    {"pid": 10, "ppid": 1, "name": "claude.exe", "cmd": f"claude --resume {SID}"},
    {"pid": 11, "ppid": 10, "name": "node.exe", "cmd": "node tool.js"},
    {"pid": 12, "ppid": 11, "name": "python.exe", "cmd": "python child.py"},
    {"pid": 20, "ppid": 1, "name": "claude.exe", "cmd": f"claude --resume {OTHER}"},      # a sibling session
    {"pid": 30, "ppid": 1, "name": "claude.exe", "cmd": "claude"},                           # no proof at all
    {"pid": 40, "ppid": 1, "name": "notepad.exe", "cmd": f"notepad {SID}.txt"},             # id but not this agent
]
PATS = ["^claude(\\.exe)?$"]


def row(sid=SID, agent="claude", visible=False, state="running"):
    return {"agent": agent, "machine": "box", "name": "n", "project": "p", "path": "", "conversation": sid,
            "session": sid, "provider": "x", "state": state, "visible": visible, "age": "1m", "pids": []}


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SESSION_CONTROL_HOME", str(tmp_path / "sc"))
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(tmp_path / "undo"))
    monkeypatch.delenv("SESSION_CONTROL_ZERO", raising=False)
    monkeypatch.setattr("fieldkit.zero.chain.global_zero", lambda: "")


class Fake:
    def __init__(self):
        self.calls = []

    def pause(self, pids):
        self.calls.append(("pause", list(pids)))
        return list(pids)

    resume = pause

    def stop(self, pids):
        self.calls.append(("stop", list(pids)))
        return {"stopped": list(pids), "left": []}


# --- the proven tree --------------------------------------------------------------------------------------------
def test_tree_is_the_proven_process_and_its_children_only():
    assert sorted(procs.tree_of(ROWS, SID, PATS, me=999)) == [10, 11, 12]


def test_a_program_older_than_the_number_it_names_is_no_child():
    """Windows gave tool 12 the number that the ended parent of the desktop once had."""
    rows = [dict(r, born=100 + r["pid"]) for r in ROWS] + [
        {"pid": 90, "ppid": 12, "name": "explorer.exe", "cmd": "explorer.exe", "born": 5},
        {"pid": 13, "ppid": 12, "name": "git.exe", "cmd": "git", "born": 200}]
    assert sorted(procs.tree_of(rows, SID, PATS, me=999)) == [10, 11, 12, 13]


def test_no_proof_no_pids():
    assert procs.tree_of(ROWS, "short", PATS, me=999) == []
    assert procs.tree_of(ROWS, "00000000-0000-0000-0000-000000000000", PATS, me=999) == []


def test_never_this_process_or_its_parents():
    mine = ROWS + [{"pid": 50, "ppid": 10, "name": "claude.exe", "cmd": f"claude --resume {SID}"}]
    assert 50 not in procs.tree_of(mine, SID, PATS, me=50)


def test_mutation_without_the_lineage_check_the_proof_test_fails():
    """Remove the proof from proven_roots: the same assertion as the first test must then fail."""
    original = inspect.getsource(procs.proven_roots)
    src = original.replace('sid in r["cmd"] and ', "")
    assert src != original
    ns = {"os": os}
    exec(src, ns)
    assert {r["pid"] for r in ns["proven_roots"](ROWS, SID, PATS, me=999)} != {10}


def test_stop_and_pause_touch_only_the_proven_tree():
    fake = Fake()
    r = engine.act("stop", row(), ptable=ROWS, do=fake)
    assert r["ok"] and fake.calls == [("stop", [10, 11, 12])]
    fake.calls.clear()
    r = engine.act("pause", row(), ptable=ROWS, do=fake)
    assert r["ok"] and fake.calls == [("pause", [10, 11, 12])] and engine.paused()[SID]["pids"] == [10, 11, 12]
    r = engine.act("resume", row(), ptable=ROWS, do=fake)
    assert r["ok"] and SID not in engine.paused()


def test_nothing_proven_nothing_touched():
    fake = Fake()
    r = engine.act("stop", row(sid="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"), ptable=ROWS, do=fake)
    assert not r["ok"] and fake.calls == [] and "nothing touched" in r["detail"]


def test_zero_seat_is_refused_unless_forced(monkeypatch):
    monkeypatch.setenv("SESSION_CONTROL_ZERO", SID)
    fake = Fake()
    assert engine.act("stop", row(), ptable=ROWS, do=fake)["how"] == "refused" and fake.calls == []
    assert engine.act("stop", row(), ptable=ROWS, do=fake, force_zero=True)["ok"]


def test_pause_warns_in_the_middle_of_a_model_call():
    assert "model call" in engine.act("pause", row(), ptable=ROWS, do=Fake())["warning"]


def test_start_fresh_uses_the_agents_command(tmp_path):
    started = []
    h = tmp_path / "h.md"
    h.write_text("hello", encoding="utf-8")
    out = engine.start_fresh(row(), h, spawn=lambda argv, **kw: started.append(argv) or type("P", (), {"pid": 5})())
    assert out["started"] and started == [["claude", "-p", "hello"]]


def test_restart_reopens_the_same_session_and_clear_starts_fresh():
    """G15.39 slice 2: restart keeps the context (the agent's own resume command with the session id); clear does not.
    An agent with neither a reopen nor a fresh command gets the manual route."""
    assert engine.route("claude", "restart")[0] == "reopen"
    assert engine.route("claude", "clear")[0] == "handover"
    assert engine.route("bob", "restart")[0] == "manual"
    started = []
    out = engine.reopen_session(row(), spawn=lambda argv, **kw: started.append(argv) or type("P", (), {"pid": 7})())
    assert out["started"] and out["reopened"] and started == [["claude", "--resume", SID]]


def test_restart_through_act_stops_then_reopens(monkeypatch):
    calls = []
    monkeypatch.setattr(engine.procs, "tree_of", lambda *a, **k: [4242])
    monkeypatch.setattr(engine, "reopen_session", lambda r: calls.append(r["conversation"]) or {"started": True, "reopened": True})
    fake = type("D", (), {"stop": staticmethod(lambda pids: {"stopped": pids, "left": []})})
    res = engine.act("restart", row(), ptable=[], do=fake, journal=lambda *a: None)
    assert res["ok"] and res["how"] == "reopen" and res.get("reopened") and calls == [SID]
    assert res["handover"]


# --- adapters ---------------------------------------------------------------------------------------------------
def test_every_agent_answers_every_action_with_a_route_or_a_reason():
    defaults, agents = engine.adapters()
    for name in ("claude", "codex", "gemini", "kiro", "agy", "antigravity", "gorilla-opencode", "opencode", "bob",
                 "generic"):
        assert name in agents
        for action in engine.ACTIONS:
            kind, text = engine.route(name, action)
            assert kind in ("process", "handover", "reopen", "manual", "app", "unsupported"), (name, action, kind)
            if kind == "unsupported":
                assert text, f"{name} {action}: unsupported needs a reason"


def test_visible_claude_uses_the_apps_own_route_and_is_honest_about_clear():
    assert engine.route("claude", "clear", visible=True)[0] == "app"
    assert "/clear" in engine.route("claude", "clear", visible=True)[1]
    assert engine.route("claude", "pause", visible=True)[0] == "unsupported"
    assert engine.route("claude", "clear", visible=False)[0] == "handover"


def test_antigravity_ide_is_never_stopped_from_outside():
    assert engine.route("antigravity", "stop")[0] == "unsupported"


def test_plain_reader_lists_claude_and_codex_with_no_fieldkit(tmp_path):
    p = tmp_path / ".claude" / "projects" / "proj"
    p.mkdir(parents=True)
    (p / f"{SID}.jsonl").write_text("{}", encoding="utf-8")
    c = tmp_path / ".codex" / "sessions" / "2026"
    c.mkdir(parents=True)
    (c / f"rollout-x-{OTHER}.jsonl").write_text("{}", encoding="utf-8")
    rows, _ = engine.plain_reader(tmp_path)
    assert {r["sid"] for r in rows} == {SID, OTHER}


def test_match_needs_a_unique_id():
    rows = [row(SID), row(OTHER)]
    assert engine.match(rows, [SID[:8]])[0] == [rows[0]]
    assert engine.match(rows, ["11"])[1] == ["11"]          # too short: never a guess


# --- the picker -------------------------------------------------------------------------------------------------
def keys(p, *ks):
    for k in ks:
        p.key(k)


def test_picker_moves_marks_and_acts():
    p = pick.Picker([row(SID), row(OTHER)])
    keys(p, "down")
    assert p.cur == 1
    keys(p, "up", "space")
    assert len(p.marked) == 1 and p.cur == 1
    keys(p, "a")
    assert len(p.marked) == 2
    keys(p, "a")
    assert not p.marked


def test_picker_asks_one_line_before_acting_on_several():
    p = pick.Picker([row(SID), row(OTHER)])
    keys(p, "a", "enter", "enter")                      # first action is Stop
    assert p.mode == "confirm" and p.result is None
    keys(p, "n")
    assert p.result is None
    keys(p, "enter", "y")
    assert p.result[0] == "stop" and len(p.result[1]) == 2


def test_picker_one_row_needs_no_confirmation_and_left_right_pick_the_action():
    p = pick.Picker([row(SID)])
    keys(p, "enter", "right", "right", "enter")
    assert p.result == ("resume", [p.rows[0]])


def test_picker_page_switch_and_filter_and_leave():
    p = pick.Picker([row(SID, agent="claude"), row(OTHER, agent="codex")])
    keys(p, "right")
    assert p.page == 1
    keys(p, "f", "c", "o", "d", "enter")
    assert [r["agent"] for r in p.rows] == ["codex"]
    keys(p, "esc")
    assert p.result[0] == "quit"


def test_picker_renders_the_pink_bar_and_runs_with_a_fake_key_reader():
    p = pick.Picker([row(SID)])
    assert any(pick.BAR in line for line in p.render(100, 24))
    seen, out = [], []
    feed = iter(["enter", "enter", "esc"])               # actions, Stop (one row, no question), then leave
    pick.run([row(SID)], perform=lambda v, r: seen.append(v) or "done", read=lambda: next(feed), write=out.append,
             size=lambda: (100, 24))
    assert seen == ["stop"]


# --- remote -----------------------------------------------------------------------------------------------------
def test_remote_rows_merge_and_an_unreachable_machine_is_one_row():
    def ask_fn(peer, payload):
        return {"ok": True, "rows": [row(OTHER)]} if peer == "vaio" else {"ok": False, "error": "no route"}
    rows, _ = remote.remote_rows(["vaio", "mac"], ask_fn=ask_fn)
    assert [r["state"] for r in rows] == ["running", "unreachable"] and rows[1]["machine"] == "mac"
    assert "no route" in rows[1]["name"]


def test_ask_tries_the_cable_first_and_ssh_second():
    order = []
    r = remote.ask("p", {"verb": "session-list"}, cable=lambda p, x: order.append("cable") or {"ok": False, "error": "c"},
                   ssh=lambda p, x: order.append("ssh") or {"ok": True, "rows": []})
    assert order == ["cable", "ssh"] and r["ok"]
    order.clear()
    remote.ask("p", {}, cable=lambda p, x: order.append("cable") or {"ok": True}, ssh=lambda p, x: order.append("ssh"))
    assert order == ["cable"]


def test_act_on_a_peer_sends_only_the_named_ids():
    sent = []

    def ask_fn(peer, payload):
        sent.append((peer, payload))
        return {"ok": True, "results": [{"id": SID, "ok": True, "how": "process", "detail": "stopped"}], "unknown": []}
    out = remote.act_remote("vaio", "stop", [SID], ask_fn)
    assert sent == [("vaio", {"verb": "session-act", "action": "stop", "ids": [SID]})] and out[0]["machine"] == "vaio"


def test_listener_never_honours_force_zero_and_refuses_an_unknown_action(monkeypatch):
    monkeypatch.setattr(engine, "read_local", lambda days=7, **k: ([row()], []))
    assert not remote.answer({"verb": "session-act", "action": "format", "ids": [SID]})["ok"]
    seen = {}
    monkeypatch.setattr(engine, "act", lambda a, r, **k: seen.update(k) or {"ok": True})
    remote.answer({"verb": "session-act", "action": "stop", "ids": [SID], "force_zero": True})
    assert "force_zero" not in seen
    assert remote.answer({"verb": "session-list"})["rows"][0]["conversation"] == SID


def test_session_act_is_cable_only():
    from fieldkit.peers import link
    assert "session-act" in link.JOB_VERBS and "session-list" not in link.JOB_VERBS


# --- the command ------------------------------------------------------------------------------------------------
def test_cli_list_json_and_exit_codes(monkeypatch, capsys):
    monkeypatch.setattr(engine, "read_local", lambda days=7, include_ended=False: ([row()], []))
    assert cli.main(["list", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["rows"][0]["conversation"] == SID
    assert cli.main(["stop"]) == 2
    assert cli.main(["bogus"]) == 2
    assert cli.main(["stop", "nothere1"]) == 3
    capsys.readouterr()


def test_cli_stop_runs_the_action(monkeypatch, capsys):
    monkeypatch.setattr(engine, "read_local", lambda days=7, include_ended=False: ([row()], []))
    monkeypatch.setattr(engine, "act", lambda a, r, **k: {"id": r["conversation"], "ok": True, "detail": "stopped 3"})
    assert cli.main(["stop", SID, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["results"][0]["ok"]


def test_cli_on_peer_goes_through_the_transport(monkeypatch, capsys):
    monkeypatch.setattr(engine, "read_local", lambda days=7, include_ended=False: ([], []))

    def ask_fn(peer, payload):
        if payload["verb"] == "session-list":
            return {"ok": True, "rows": [row(OTHER)]}
        return {"ok": True, "results": [{"id": OTHER, "ok": True, "how": "process", "detail": "stopped"}], "unknown": []}
    assert cli.main(["stop", OTHER, "--on", "vaio", "--json"], ask_fn=ask_fn) == 0
    capsys.readouterr()


# --- the Toolbox copy -------------------------------------------------------------------------------------------
def test_export_makes_a_runnable_copy(tmp_path):
    out = toolbox_export.export(tmp_path)
    assert (out / "run.cmd").is_file() and (out / "run.sh").is_file() and (out / "run.command").is_file()
    assert json.loads((out / "sessioncontrol" / "adapters.json").read_text(encoding="utf-8"))["agents"]["claude"]
    text = " ".join(p.read_text(encoding="utf-8", errors="ignore") for p in out.rglob("*") if p.is_file())
    assert "gorilla" + "1" not in text and "C:\\Users" not in text


def test_toolbox_root_comes_from_the_local_file(tmp_path):
    (tmp_path / "fieldkit.local.json").write_text(json.dumps({"toolbox": {"root": str(tmp_path / "TB")}}), encoding="utf-8")
    assert toolbox_export.toolbox_root(start=tmp_path) == tmp_path / "TB"
    assert toolbox_export.toolbox_root("x") == Path("x")


def test_every_adapter_command_has_its_placeholder():
    """A `fresh` command carries the handover ({prompt}); a `reopen` that names a session carries its id ({sid}) or
    the agent proves its sessions by folder (proof: cwd). A new agent entry that forgets either would restart blind."""
    defaults, agents = engine.adapters()
    for name, entry in agents.items():
        if entry.get("fresh"):
            assert any("{prompt}" in a for a in entry["fresh"]), f"{name}: fresh has no {{prompt}}"
        if entry.get("reopen") and (entry.get("proof") or defaults.get("proof")) == "sid":
            assert any("{sid}" in a for a in entry["reopen"]), f"{name}: reopen has no {{sid}}"

def test_visible_clear_leaves_a_handover_for_the_app_route():
    """G15.39: a visible session is not cleared from outside, but the person still gets the handover file."""
    res = engine.act("clear", dict(row(), visible=True), ptable=[])
    assert res["how"] == "app" and res["ok"] and "/clear" in res["detail"]
    assert res["handover"] and res["handover"] in res["detail"]
    assert "handover" not in engine.act("pause", dict(row(), visible=True), ptable=[])


def test_a_visible_clear_without_its_handover_is_not_ok(monkeypatch):
    def full(*_a, **_k):
        raise OSError("the disk is full")
    monkeypatch.setattr(engine, "write_handover", full)
    res = engine.act("clear", dict(row(), visible=True), ptable=[])
    assert not res["ok"] and "handover not written" in res["warning"] and "/clear" in res["detail"]


def test_a_resume_that_woke_nothing_keeps_the_paused_list():
    fake = Fake()
    engine.act("pause", row(), ptable=ROWS, do=fake)
    fake.resume = lambda pids: []
    assert not engine.act("resume", row(), ptable=ROWS, do=fake)["ok"]
    assert engine.paused()[SID]["pids"] == [10, 11, 12]
