"""Zero friction (fieldkit/lifecycle): the friction audit, headless tasking, the session sweep and the done protocol.
Fixture desktop session stores and transcripts are written here; the link, the launcher and psutil are fakes."""
import json
import time
from pathlib import Path

import pytest

from fieldkit.lifecycle import desktop, friction, protocol, sweep, tasks
import fieldkit.lifecycle as lc

NOW = 1_800_000_000.0


@pytest.fixture(autouse=True)
def iso(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path / "lc"))
    monkeypatch.setenv("FIELDKIT_ROOM_DIR", str(tmp_path / "room"))
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "coord"))
    (tmp_path / "room").mkdir()
    from fieldkit.autopilot import room
    monkeypatch.setattr(room, "ROOM_DIR", tmp_path / "room")
    monkeypatch.setenv("FIELDKIT_CLAUDE_APP_DIRS", str(tmp_path / "app"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.delenv(desktop.HOST_ENV, raising=False)


def rec(sid, title="t", archived=False, mode="bypassPermissions", last=NOW - 3600, prs=(), cli="", parent="",
        resolved=None, remote=False, awaiting=None, exempt=False):
    d = {"sessionId": sid, "title": title, "isArchived": archived, "permissionMode": mode, "lastActivityAt": last * 1000,
         "prs": list(prs), "cliSessionId": cli, "resolvedBackgroundTaskSuggestions": resolved or {},
         "bridgeSessionIds": ["session_x"] if remote else [], "interruptedAwaitingPerson": awaiting}
    if parent:
        d["spawnedFrom"] = {"sessionId": parent}
    if exempt:
        d["autoArchiveExempt"] = True
    return d


def store(tmp_path, *records, archived_idx=()):
    d = tmp_path / "app" / "claude-code-sessions" / "acct" / "org"
    d.mkdir(parents=True, exist_ok=True)
    for r in records:
        (d / f"{r['sessionId']}.json").write_text(json.dumps(r), encoding="utf-8")
    (d / "archived-sessions.idx").write_text(json.dumps({"v": 1, "archived": list(archived_idx)}), encoding="utf-8")
    return d


def iso_ts(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def use(uid, name, inp, t=NOW):
    return {"timestamp": iso_ts(t), "message": {"content": [{"type": "tool_use", "id": uid, "name": name, "input": inp}]}}


def result(uid, text, t=NOW):
    return {"timestamp": iso_ts(t), "message": {"content": [{"type": "tool_result", "tool_use_id": uid,
                                                             "content": [{"type": "text", "text": text}]}]}}


def transcript(tmp_path, cli, rows):
    p = tmp_path / "cfg" / "projects" / "proj" / f"{cli}.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return p


SS = "mcp__ccd_session__start_session"


def card_rows(tmp_path):
    return [
        use("u1", SS, {"initiation": "own_initiative", "title": "Open card"}),
        result("u1", 'Proposed "Open card" (task_id: task_aaaa1111). The user sees a card.'),
        use("u2", SS, {"title": "Dismissed"}),
        result("u2", 'Proposed "Dismissed" (task_id: task_bbbb2222). The user sees a card.'),
        use("u3", "mcp__ccd_session__dismiss_task", {"task_id": "task_bbbb2222"}),
        use("u4", SS, {"title": "Started"}),
        result("u4", 'Proposed "Started" (task_id: task_cccc3333).'),
        use("u5", SS, {"proposal_id": "task_cccc3333"}),
        use("u6", SS, {"title": "Old"}, t=NOW - 8 * 86400),
        result("u6", 'Proposed "Old" (task_id: task_dddd4444).', t=NOW - 8 * 86400),
        use("u7", SS, {"title": "Resolved"}),
        result("u7", 'Proposed "Resolved" (task_id: task_eeee5555).'),
        use("u8", SS, {"initiation": "user_asked"}),
        result("u8", 'Started session "x" (session_id: local_1).'),
    ]


# ---------------------------------------------------------------- the desktop store

def test_sessions_read_records_and_the_archive_index(tmp_path):
    store(tmp_path, rec("local_a", prs=[{"url": "u", "state": "merged", "branch": "b"}], remote=True),
          rec("local_b"), archived_idx=["local_b"])
    s = {x["id"]: x for x in desktop.sessions()}
    assert s["local_a"]["prs"] == [{"url": "u", "state": "MERGED", "branch": "b"}] and s["local_a"]["remote"]
    assert not s["local_a"]["archived"] and s["local_b"]["archived"]
    assert s["local_a"]["last"] == NOW - 3600


def test_scan_finds_only_cards_nobody_started_dismissed_or_let_expire(tmp_path):
    p = transcript(tmp_path, "cli1", card_rows(tmp_path))
    got = desktop.scan(p, now=NOW)
    assert sorted(c["id"] for c in got["cards"]) == ["task_aaaa1111", "task_eeee5555"]
    assert got["waiting"] == ""


def test_scan_sees_an_unanswered_question_only_when_it_is_the_last_call(tmp_path):
    rows = [use("q1", "AskUserQuestion", {}), result("q1", "answered"), use("q2", "AskUserQuestion", {})]
    assert desktop.scan(transcript(tmp_path, "c", rows), now=NOW)["waiting"] == "AskUserQuestion"
    rows.append(result("q2", "yes"))
    assert desktop.scan(transcript(tmp_path, "c", rows), now=NOW)["waiting"] == ""


def test_transcript_found_under_the_claude_config_dir(tmp_path):
    p = transcript(tmp_path, "abc", [])
    assert desktop.transcript("abc") == p and desktop.transcript("") is None


def test_processes_read_only_the_host_session_variable():
    class P:
        def __init__(self, pid, name, env, rss=2**30, kids=()):
            self.pid, self.info, self._env, self._rss, self._kids = pid, {"name": name}, env, rss, list(kids)

        def environ(self):
            return self._env

        def children(self, recursive=False):
            return self._kids

        def oneshot(self):
            import contextlib
            return contextlib.nullcontext()

        def memory_info(self):
            return type("M", (), {"rss": self._rss})()

        def cpu_times(self):
            return type("T", (), {"user": 1.0, "system": 0.5})()

    kid = P(9, "python.exe", {}, rss=2**29)
    procs = [P(1, "claude.exe", {desktop.HOST_ENV: "local_a", "CLAUDE_CODE_OAUTH_TOKEN": "secret"}, kids=[kid]),
             P(2, "claude.exe", {}), P(3, "node.exe", {desktop.HOST_ENV: "local_z"})]
    fake = type("PS", (), {"process_iter": staticmethod(lambda attrs: procs), "Error": Exception})
    out = desktop.processes(0, psutil_mod=fake)
    assert set(out) == {"local_a"} and out["local_a"]["rss"] == 2**30 + 2**29 and out["local_a"]["pids"] == [1, 9]
    assert "secret" not in json.dumps(out) and out["local_a"]["cpu_pct"] is None


# ---------------------------------------------------------------- the friction audit

def test_desktop_rows_cards_waiting_and_mode(tmp_path):
    store(tmp_path, rec("local_a", title="A", cli="cli1", resolved={"task_eeee5555": "started"}),
          rec("local_b", title="B", mode="auto", awaiting={"why": "x"}),
          rec("local_me", title="Me", mode="default"), rec("local_old", archived=True, mode="default"))
    transcript(tmp_path, "cli1", card_rows(tmp_path))
    rows = friction.desktop_rows(desktop.sessions(), me="local_me",
                                 scan=lambda p: desktop.scan(p, now=NOW))
    kinds = sorted((r["kind"], r["key"].split(":")[1]) for r in rows)
    assert kinds == [("card", "task_aaaa1111"), ("clicked", "task_eeee5555"), ("mode", "local_b"), ("waiting", "local_b")]
    card = next(r for r in rows if r["kind"] == "card")
    assert "dismiss_task task_aaaa1111" in card["fix"] and "fieldkit task start" in card["fix"]


def test_every_card_clicked_in_the_last_day_is_a_finding(tmp_path):
    """Owner order 2026-10-26 20:3x: a card the owner had to click shows up at once, even from an archived session."""
    rows = [use("u1", SS, {"title": "Relief"}), result("u1", 'Proposed "Relief" (task_id: task_aaaa1111).'),
            use("u2", SS, {"title": "Older"}, t=NOW - 30 * 3600),
            result("u2", 'Proposed "Older" (task_id: task_bbbb2222).', t=NOW - 30 * 3600),
            use("u3", SS, {"title": "Pending"}), result("u3", 'Proposed "Pending" (task_id: task_cccc3333).')]
    transcript(tmp_path, "cliA", rows)
    store(tmp_path, rec("local_a", title="Zero", cli="cliA", archived=True, last=NOW - 600,
                        resolved={"task_aaaa1111": "started_notified", "task_bbbb2222": "started"}),
          rec("local_gone", archived=True, last=NOW - 3 * 86400, cli="cliA",
              resolved={"task_aaaa1111": "started"}))
    got = friction.desktop_rows(desktop.sessions(), scan=lambda p: desktop.scan(p, now=NOW), now=NOW)
    assert [r["key"] for r in got] == ["clicked:task_aaaa1111"]      # archived: no pending card, no mode line
    assert "started by a click" in got[0]["line"]


def test_remote_control_pending_actions(tmp_path):
    d = tmp_path / "app"
    d.mkdir()
    (d / "remote-control-state.json").write_text(json.dumps(
        {"identities": {"x": {"pendingDelete": ["local_q"], "pendingUnarchive": []}}}), encoding="utf-8")
    rows = friction.remote_rows([d])
    assert [r["key"] for r in rows] == ["remote:pendingDelete:local_q"]


def test_link_rows_only_when_a_peer_exists_and_claude_may_not_start(monkeypatch):
    from fieldkit.peers import link
    monkeypatch.setattr(link, "others", lambda h: h.get("devices", []))
    peer = lambda: {"devices": [{"name": "vaio"}]}             # noqa: E731
    assert friction.link_rows(lambda: ({}, "no approved link.yaml"), peer)[0]["kind"] == "link-start"
    assert friction.link_rows(lambda: ({"allow_start": ["claude"], "cwd": "/x"}, "approved"), peer) == []
    assert friction.link_rows(lambda: ({}, "no"), lambda: {"devices": []}) == []


def test_prereq_rows_proposed_but_not_sealed_on_this_os():
    proposed = [{"id": "a", "os": "windows", "admin": True}, {"id": "b", "os": "windows"},
                {"id": "c", "os": "linux", "admin": True}, {"id": "d"}]
    rows = friction.prereq_rows(proposed, {"b"}, platform="windows")
    assert [r["key"] for r in rows] == ["prereq:a", "prereq:d"]
    assert "UAC" in rows[0]["line"] and "owner yes" in rows[1]["line"]


def test_sealed_prereqs_verifies_once_per_file_version(tmp_path):
    m = tmp_path / "m.yaml"
    m.write_text("x", encoding="utf-8")
    calls = []

    class M:
        @staticmethod
        def mandates():
            return [m]

        @staticmethod
        def verify(p):
            calls.append(p)
            return (True, "")

        @staticmethod
        def load(p):
            return {"machine_prerequisites": [{"id": "a"}]}

    assert friction.sealed_prereqs(M) == {"a"} and friction.sealed_prereqs(M) == {"a"} and len(calls) == 1
    m.write_text("changed", encoding="utf-8")
    assert friction.sealed_prereqs(M) == {"a"} and len(calls) == 2


def test_needs_you_rows_in_the_window_only():
    at = lambda h: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(NOW - h * 3600))   # noqa: E731
    items = [{"n": 1, "from_host": "vaio", "at": at(1), "text": "[FROM LINUX #3] [NEEDS YOU] approve O4"},
             {"n": 2, "from_host": "vaio", "at": at(60), "text": "[NEEDS YOU] old"},
             {"n": 3, "from_host": "vaio", "at": at(1), "text": "plain note"}]
    rows = friction.needs_you_rows(items, now=NOW)
    assert [r["key"] for r in rows] == ["needs-you:vaio:1"] and "approve O4" in rows[0]["line"]


def test_needs_you_counts_only_notes_for_the_owner_and_unread_notes_are_one_row():
    """Plan C7: a [NEEDS YOU] note addressed to a session is not an owner wait; a note nobody read is `unread`."""
    at = lambda m: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(NOW - m * 60))   # noqa: E731
    items = [{"n": 1, "kind": "message", "from_host": "win", "at": at(30), "to": "main", "text": "[NEEDS YOU] go"},
             {"n": 2, "kind": "message", "from_host": "win", "at": at(30), "to": "owner", "text": "[NEEDS YOU] ok"},
             {"n": 3, "kind": "message", "from_host": "win", "at": at(30), "text": "phase 3 is yours"},
             {"n": 4, "kind": "message", "from_host": "win", "at": at(30), "text": "read", "handed": "main"}]
    assert [r["key"] for r in friction.needs_you_rows(items, now=NOW)] == ["needs-you:win:2"]
    rows = friction.unread_rows(items, now=NOW, upto=0)
    assert [r["key"] for r in rows] == ["unread:win:1", "unread:win:3"]
    assert "for main unread after 30 min" in rows[0]["line"] and "task start" in rows[0]["fix"]
    assert friction.unread_rows(items, now=NOW, upto=3) == []


def test_inbox_rows_and_ack_filter(monkeypatch):
    inbox_rows = friction.inbox_rows
    rows = inbox_rows([{"n": 4, "title": "decide"}])
    assert rows[0]["key"] == "inbox:4"
    for name in ("desktop_rows", "remote_rows", "link_rows", "prereq_rows", "needs_you_rows", "unread_rows", "board_rows", "sweep_rows"):
        monkeypatch.setattr(friction, name, lambda *a, **k: [])
    monkeypatch.setattr(friction, "inbox_rows", lambda *a, **k: rows + inbox_rows([{"n": 5, "title": "b"}]))
    monkeypatch.setattr(desktop, "sessions", lambda dirs=None: [])
    assert [r["key"] for r in friction.local_rows()] == ["inbox:4", "inbox:5"]
    friction.ack(["inbox:4"])
    assert [r["key"] for r in friction.local_rows()] == ["inbox:5"]


def test_peer_rows_answer_old_and_down(monkeypatch):
    from fieldkit.peers import link
    devs = [{"name": "a"}, {"name": "b"}, {"name": "c"}]
    monkeypatch.setattr(link, "others", lambda h: devs)
    answers = {"a": {"ok": True, "rows": [{"kind": "inbox", "key": "inbox:1", "line": "l", "fix": "f"}]},
               "b": {"ok": False, "error": "unknown verb 'friction'"}, "c": {"ok": False, "error": "timed out"}}
    out = dict(friction.peer_rows(lambda req, timeout, device: answers[device], lambda: {"devices": devs}))
    assert out["a"][0]["key"] == "inbox:1" and out["b"][0]["key"] == "peer:b:old" and out["c"][0]["key"] == "peer:c:down"
    lines = friction.lines(list(out.items()))
    assert lines[-1] == "VERDICT  3 thing(s) can wait on a person"
    assert friction.lines([("x", [])])[-1] == "VERDICT  zero friction on 1 computer(s)"


def test_link_answers_the_friction_verb(monkeypatch):
    from fieldkit.peers import link
    monkeypatch.setattr(friction, "local_rows", lambda: [{"kind": "inbox"}])
    ok = type("V", (), {"check": lambda self, req: None})()
    assert link.handle({"verb": "friction"}, ok, via="lan") == {"ok": True, "rows": [{"kind": "inbox"}]}


def test_cli_friction_exit_codes(monkeypatch, capsys):
    monkeypatch.setattr(friction, "audit", lambda peers=True: [("here", [])])
    assert lc.main(["friction", "--here"]) == 0
    monkeypatch.setattr(friction, "audit", lambda peers=True: [("here", [{"kind": "k", "key": "k", "line": "l",
                                                                          "fix": "f"}])])
    capsys.readouterr()
    assert lc.main(["friction", "--json"]) == 1
    assert json.loads(capsys.readouterr().out)[0]["rows"][0]["key"] == "k"
    assert lc.main(["friction", "ack", "k"]) == 0 and "k" in friction.acked()


# ---------------------------------------------------------------- the sweep

def sessions_for_sweep():
    merged = [{"url": "https://g/pull/1", "state": "MERGED", "branch": "b"}]
    open_ = [{"url": "https://g/pull/2", "state": "OPEN", "branch": "c"}]
    base = [rec("local_fin", title="fin", prs=merged, remote=True), rec("local_nopr", title="nopr"),
            rec("local_idle", title="idle", prs=open_), rec("local_act", title="act", last=NOW - 60),
            rec("local_par", title="parent"), rec("local_kid", title="kid", parent="local_par", last=NOW - 60),
            rec("local_busy", title="busy"), rec("local_zero", title="zero", cli="abcdef1234"),
            rec("local_ex", title="ex", exempt=True), rec("local_me", title="me"), rec("local_arch", archived=True)]
    return base


def test_sweep_classifies_every_live_session(tmp_path):
    store(tmp_path, *sessions_for_sweep())
    procs = {"local_fin": {"rss": 3 * 2**30, "cpu_pct": 0.0, "pids": [1]}, "local_busy": {"rss": 1, "cpu_pct": 40.0},
             "local_idle": {"rss": 2**30, "cpu_pct": 0.0}}
    rows = sweep.classify(desktop.sessions(), procs, now=NOW, cfg=dict(sweep.DEFAULTS), me="local_me",
                          zero={"abcdef12"})
    st = {r["id"]: r for r in rows}
    assert "local_me" not in st and "local_arch" not in st
    assert st["local_fin"]["state"] == "finished" and "merged https://g/pull/1" in st["local_fin"]["why"]
    assert st["local_fin"]["fix"] == "set_remote_control off, then archive_session local_fin"
    # G14.47: no PR is no proof of an end; the old assertion read quiet time as finished
    assert st["local_nopr"]["state"] == "idle" and "not proof" in st["local_nopr"]["why"] and "archive_session" not in st["local_nopr"]["fix"]
    assert st["local_idle"]["state"] == "idle" and "open PR" in st["local_idle"]["why"]
    assert st["local_act"]["state"] == "active"
    assert st["local_par"]["state"] == "held" and "still live" in st["local_par"]["why"]
    assert st["local_busy"]["state"] == "held" and "40%" in st["local_busy"]["why"]
    assert st["local_zero"]["state"] == "held" and "command post" in st["local_zero"]["why"]
    assert st["local_ex"]["state"] == "held"
    assert rows[0]["id"] == "local_fin"                          # finished first, biggest first
    t = sweep.totals(rows)
    assert t == {"finished": 1, "idle": 2, "rss": 4 * 2**30, "rss_finished": 3 * 2**30}
    assert sweep.summary(rows).startswith("lifecycle: idle agent sessions holding 4.0 GB (1 finished")
    kept = sweep.classify(desktop.sessions(), procs, now=NOW, cfg=dict(sweep.DEFAULTS), me="local_me",
                          keep=("local_fin",), zero=set())
    assert next(r for r in kept if r["id"] == "local_fin")["state"] == "held"


def test_sweep_lists_idle_opus_sessions(tmp_path):
    """Workers that inherited their chief's Opus (2026-11-22) and sit idle are named so Zero archives them."""
    def m(sid, model, last=NOW - 40 * 60, **kw):
        d = rec(sid, last=last, **kw)
        d["model"] = model
        return d
    store(tmp_path, m("local_opus_idle", "claude-opus-5-5"), m("local_opus_new", "claude-opus-5-5", last=NOW - 60),
          m("local_son_idle", "claude-sonnet-5-5"), m("local_nomodel", ""),
          m("local_opus_zero", "claude-opus-5-5", cli="abcdef1234"))
    rows = sweep.classify(desktop.sessions(), {}, now=NOW, cfg=dict(sweep.DEFAULTS), zero={"abcdef12"})
    assert [r["id"] for r in sweep.opus_idle(rows)] == ["local_opus_idle"]
    (line,) = sweep.opus_lines(rows)
    assert line.startswith("OPUS-IDLE local_opus_idl") and "idle 40 min" in line and "archive_session local_opus_idle" in line


def test_sweep_idle_line_is_the_threshold(tmp_path):
    cfg = dict(sweep.DEFAULTS, idle_minutes=30)
    done = [{"url": "https://g/pull/9", "state": "MERGED", "branch": "b"}]
    store(tmp_path, rec("local_29", last=NOW - 29 * 60, prs=done), rec("local_30", last=NOW - 30 * 60, prs=done))
    st = {r["id"]: r["state"] for r in sweep.classify(desktop.sessions(), {}, now=NOW, cfg=cfg, zero=set())}
    assert st == {"local_29": "active", "local_30": "finished"}


def test_command_post_from_net_yaml(tmp_path):
    p = tmp_path / "NET.yaml"
    p.write_text("net: open\nzero: {station: 'claude:f7386dec@HOST', host_session: local_z, session: f7386dec-1}\n"
                 "2ic: {station: 'claude:11112222@HOST'}\n", encoding="utf-8")
    assert sweep.command_post(p) == {"local_z", "f7386dec-1", "f7386dec", "11112222"}
    p.write_text("net: closed\nzero: {host_session: local_z}\n", encoding="utf-8")
    assert sweep.command_post(p) == set() and sweep.command_post(tmp_path / "none.yaml") == set()


def test_hog_row(tmp_path):
    rows = [{"state": "finished", "rss": 2 * 2**30}, {"state": "idle", "rss": 0}]
    f = sweep.hog_findings(dict(sweep.DEFAULTS), rows)
    assert f[0]["check"] == "sessions" and f[0]["severity"] == "warn" and "holding 2.0 GB" in f[0]["line"]
    assert sweep.hog_findings(dict(sweep.DEFAULTS), [{"state": "idle", "rss": 5 * 2**30}])[0]["severity"] == "ok"
    assert sweep.hog_findings(dict(sweep.DEFAULTS), [{"state": "active", "rss": 9}]) == []


def test_cli_sweep_exit_three_when_something_is_to_archive(monkeypatch, capsys):
    monkeypatch.setattr(sweep, "sweep", lambda **k: [{"id": "local_x", "title": "x", "state": "finished", "why": "w",
                                                      "rss": 2**30, "cpu_pct": 0.0, "fix": "archive_session local_x"}])
    assert lc.main(["sweep"]) == 3 and "archive_session local_x" in capsys.readouterr().out
    monkeypatch.setattr(sweep, "sweep", lambda **k: [])
    assert lc.main(["sweep", "--json"]) == 0


# ---------------------------------------------------------------- headless tasking

def brief(tmp_path, text="Do the job.\nMore. Plan G15.4."):
    p = tmp_path / "brief.md"
    if text.strip():                    # G11.39: a job brief opens with a plain title
        text = f"# Alpha bravo {text.strip().splitlines()[0]}\n\n{text}"
    p.write_text(text, encoding="utf-8")
    return p


def test_task_start_here_writes_a_runbook_and_launches_it_headless(tmp_path):
    seen = []
    rec_ = tasks.start(brief(tmp_path), cwd=tmp_path, wall=45, launch=lambda a: seen.append(a) or {"pid": 7, "log": "L"},
                       now=NOW)
    assert rec_["status"] == "started" and rec_["on"] == "here" and rec_["pid"] == 7
    assert seen == [["runbook", "run", rec_["runbook"]]]
    from fieldkit.autopilot import runbook
    steps = runbook.load(rec_["runbook"])["steps"] if hasattr(runbook, "load") else None
    text = Path(rec_["runbook"]).read_text(encoding="utf-8")
    assert "```runbook" in text and "wall_minutes: 45" in text
    if steps:
        b = steps[0]["agent"]
        assert b.startswith("# Alpha bravo Do the job.") and f"fieldkit task report {rec_['id']}" in b and "exit: the run ends" in b
        assert "VISIBLE desktop session" in b and "own_initiative` card" in b
    assert tasks.ledger()[rec_["id"]]["status"] == "started"
    assert f"task:{rec_['id']}" in (tmp_path / "room" / "ROOM.log").read_text(encoding="utf-8")


def test_task_start_here_refused_is_recorded(tmp_path):
    def boom(a):
        raise RuntimeError("no window")
    r = tasks.start(brief(tmp_path), launch=boom, now=NOW)
    assert r["status"] == "not-started" and "no window" in r["answer"]


def test_task_start_on_a_peer_asks_its_link_listener(tmp_path):
    sent = []
    call = lambda req, timeout, device: sent.append((req, device)) or {"ok": True, "started": True,   # noqa: E731
                                                                        "why": "started claude (PID 5)"}
    r = tasks.start(brief(tmp_path), on="vaio", call=call, now=NOW)
    req, dev = sent[0]
    assert dev == "vaio" and req["verb"] == "ask" and req["agent"] == "claude"
    assert f"fieldkit-task {r['id']} done" in req["brief"] and "fieldkit peers link send" in req["brief"]
    assert r["status"] == "started" and "PID 5" in r["answer"]
    r2 = tasks.start(brief(tmp_path, "Other G15.4"), on="vaio", now=NOW + 1,
                     call=lambda req, timeout, device: {"ok": True, "started": False, "why": "not started: x"})
    assert r2["status"] == "not-started"


def test_empty_brief_is_refused(tmp_path):
    with pytest.raises(ValueError):
        tasks.start(brief(tmp_path, "  "), launch=lambda a: {})
    assert lc.main(["task", "start", str(tmp_path / "missing.md")]) == 2


def test_report_writes_ledger_room_and_board(tmp_path):
    (tmp_path / "coord").mkdir()
    (tmp_path / "coord" / "PLAN.md").write_text("# PLAN\n", encoding="utf-8")
    r = tasks.start(brief(tmp_path), launch=lambda a: {"pid": 1}, now=NOW)
    tasks.report(r["id"], "done", branch="feat/x", pr="https://g/pull/9", note="all | green")
    t = tasks.ledger()[r["id"]]
    assert t["status"] == "done" and t["pr"] == "https://g/pull/9" and t["title"] == "[TEST-LNX] Alpha bravo Do the job."
    plan = (tmp_path / "coord" / "PLAN.md").read_text(encoding="utf-8")
    assert f"| Task (fieldkit task) {r['id']} | here | done |" in plan and "all / green" in plan
    with pytest.raises(ValueError):
        tasks.report(r["id"], "started")


def test_ingest_reads_cable_reports_once(tmp_path):
    r = tasks.start(brief(tmp_path), on="vaio", now=NOW,
                    call=lambda req, timeout, device: {"ok": True, "started": True, "why": "ok"})
    items = [{"n": 3, "from_host": "vaio", "at": "x",
              "text": f"[FROM LINUX #4] fieldkit-task {r['id']} done branch=feat/o4 hog: RAM fine"},
             {"n": 4, "from_host": "vaio", "at": "x", "text": "fieldkit-task T-unknown done"}]
    got = tasks.ingest(items)
    assert len(got) == 1 and got[0]["branch"] == "feat/o4" and got[0]["note"] == "hog: RAM fine"
    assert tasks.ingest(items) == []
    assert tasks.ledger()[r["id"]]["status"] == "done"
    assert "done" in tasks.lines(tasks.ledger())[0]


# ---------------------------------------------------------------- the protocol and the rule

def test_done_protocol_has_every_step():
    d = protocol.done_protocol("T-1")
    for must in ("fieldkit ship push", "fieldkit task report T-1", "fieldkit size recycle", "by PID",
                 "archive_session \"self\"", "set_remote_control"):
        assert must in d
    assert "exit: the run ends" in protocol.done_protocol(headless=True)
    # 2026-10-30 17:17: Zero epoch 12 archived itself after its PR merged, with no handover
    z = protocol.done_protocol("T-1", zero=True)
    assert "Zero archives only into a new Zero" in z and "fieldkit zero retire" in z
    assert "auto_archive_on_close false" in z
    assert "Zero: hand the seat over first" in d and "Zero archives only" not in d   # the pointer, not Zero's text
    tail = protocol.brief_tail()
    assert "fieldkit task start" in tail and "VISIBLE desktop session" in tail and "user_asked" in tail


def test_install_rule_add_update_same_and_line_endings(tmp_path):
    p = tmp_path / "CLAUDE.md"
    p.write_bytes(b"# mine\r\nkeep\r\n")
    assert protocol.install_rule(p) == "added" and protocol.rule_present(p)
    raw = p.read_bytes()
    assert raw.startswith(b"# mine\r\nkeep\r\n") and b"\n" not in raw.replace(b"\r\n", b"")
    assert protocol.install_rule(p) == "same"
    p.write_bytes(raw.replace(b"VISIBLE desktop session", b"Old words"))
    assert not protocol.rule_present(p)
    assert protocol.install_rule(p) == "updated" and protocol.rule_present(p)
    assert p.read_bytes().count(protocol.RULE_BEGIN.encode()) == 1
    q = tmp_path / "new" / "AGENTS.md"
    assert protocol.install_rule(q) == "added" and q.read_text(encoding="utf-8").startswith(protocol.RULE_BEGIN)


def test_rule_files_follow_the_agents_own_dirs(tmp_path):
    f = protocol.rule_files(home=tmp_path, env={"CODEX_HOME": str(tmp_path / "cx")})
    assert f["claude"] == tmp_path / ".claude" / "CLAUDE.md" and f["codex"] == tmp_path / "cx" / "AGENTS.md"
    assert f["antigravity"] == tmp_path / ".gemini" / "GEMINI.md"


def test_repo_agents_md_does_not_repeat_the_rule():
    """P37 one song sheet: the lifecycle block lives in the global files only (CORE is the one source); a project
    AGENTS.md that carries it again costs every session ~1.5 KB twice."""
    assert not protocol.rule_present(Path(__file__).resolve().parents[1] / "AGENTS.md")


def test_cli_rule_install_and_protocol(tmp_path, capsys):
    p = tmp_path / "x.md"
    assert lc.main(["rule", "--install", str(p)]) == 0 and protocol.rule_present(p)
    assert lc.main(["protocol", "--task", "T-9"]) == 0 and "fieldkit task report T-9" in capsys.readouterr().out


def test_fieldkit_cli_dispatches(monkeypatch):
    from fieldkit import cli
    seen = []
    monkeypatch.setattr(lc, "main", lambda argv: seen.append(argv) or 0)
    cli.main(["friction", "--here"])
    cli.main(["task", "status"])
    cli.main(["sessions", "sweep"])
    assert seen == [["friction", "--here"], ["task", "status"], ["sweep"]]


def test_a_task_whose_process_ended_with_no_report_is_died_not_started(tmp_path):
    a = tasks.start(brief(tmp_path), cwd=tmp_path, launch=lambda a: {"pid": 7, "log": "L7"}, now=NOW)
    b = tasks.start(brief(tmp_path, "Do the other job. G15.4"), cwd=tmp_path, launch=lambda a: {"pid": 8, "log": "L8"},
                    now=NOW + 1)
    tasks.report(b["id"], "done", note="ok")
    led = tasks.ledger()
    assert tasks.settle(led, alive=lambda pid: False) == [a["id"]]
    assert led[a["id"]]["status"] == "died" and "L7" in led[a["id"]]["answer"] and led[b["id"]]["status"] == "done"
    led = tasks.ledger()
    assert tasks.settle(led, alive=lambda pid: True) == [] and led[a["id"]]["status"] == "started"


def test_settle_leaves_peer_tasks_and_unchecked_pids_alone_and_status_says_why_a_task_died():
    # fieldkit mutate (2026-10-28): each assert kills a mutant the test above let through
    def alive(pid):
        if pid == 10:
            raise OSError("access denied")
        return False
    led = {"p": {"id": "p", "status": "started", "on": "vaio", "pid": 9},
           "e": {"id": "e", "status": "started", "on": "here", "pid": 10}}
    assert tasks.settle(led, alive=alive) == [] and led["p"]["status"] == led["e"]["status"] == "started"
    led = {"d": {"id": "d", "status": "started", "on": "here", "pid": 11, "log": "L11", "title": "x"}}
    assert tasks.settle(led, alive=alive) == ["d"] and "L11" in tasks.lines(led)[0]
    led = {"k": {"id": "k", "status": "started", "on": "here", "pid": 12, "answer": "its own last words"}}
    assert tasks.settle(led, alive=alive) == ["k"] and led["k"]["answer"] == "its own last words"
    assert "its own last words" in tasks.lines(led)[0]                # an answer already recorded is kept


def test_a_job_whose_log_ends_ok_with_a_done_line_is_done_never_died(tmp_path):
    ok = ('  exit 0, 12 s; done: Pushed https://github.com/o/r/pull/12 fine\n{\n "ok": true,\n "done": [\n  "work"\n ]\n}\n'
          'exit 0\n')
    lg = tmp_path / "ok.log"
    lg.write_text(ok, encoding="utf-8")
    bl = tmp_path / "bl.log"
    bl.write_text(ok.replace("Pushed", "NOT done: needs the owner"), encoding="utf-8")
    no = tmp_path / "no.log"
    no.write_text("working\nexit 1\n", encoding="utf-8")
    led = {k: {"id": k, "status": "started", "on": "here", "pid": 1, "log": str(v)}
           for k, v in (("a", lg), ("b", bl), ("c", no))}
    assert tasks.settle(led, alive=lambda pid: False) == ["a", "b", "c"]
    assert led["a"]["status"] == "done" and led["a"]["pr"].endswith("/pull/12") and "Pushed" in led["a"]["note"]
    assert led["b"]["status"] == "blocked" and led["c"]["status"] == "died"


def test_task_status_shows_a_task_whose_process_is_gone_as_died(tmp_path, monkeypatch, capsys):
    a = tasks.start(brief(tmp_path), cwd=tmp_path, launch=lambda a: {"pid": 7, "log": "L7"}, now=NOW)
    from fieldkit.peers import peers
    monkeypatch.setattr(peers, "pid_alive", lambda pid: False)
    assert lc.cmd_task(["status", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert [t["status"] for t in out if t["id"] == a["id"]] == ["died"]


@pytest.fixture(autouse=True)
def _multi_mode_for_task_start(monkeypatch):
    """These tests start several jobs or send one to a peer; the Solo/Multiplayer gate (routing.yaml) is tested in
    tests/test_routing.py, so here the mode is multi."""
    monkeypatch.setenv("FIELDKIT_ROUTING_MODE", "multi")


def test_a_dead_job_whose_pr_merged_is_done_not_died(tmp_path):
    # P120: process gone, no report, no `exit 0` line, but its PR merged -> done from the merged PR
    u1, u2 = "https://github.com/o/r/pull/5", "https://github.com/o/r/pull/6"
    m = tmp_path / "m.log"
    m.write_text(f"opened {u1}\nopened {u2}\ncrash\n", encoding="utf-8")
    o = tmp_path / "o.log"
    o.write_text(f"opened {u1}\ncrash\n", encoding="utf-8")
    led = {"m": {"id": "m", "status": "started", "on": "here", "pid": 1, "log": str(m)},
           "o": {"id": "o", "status": "started", "on": "here", "pid": 2, "log": str(o)}}
    seen = []
    def merged(url):
        seen.append(url)
        return url == u1
    assert tasks.settle(led, alive=lambda pid: False, merged=merged) == ["m", "o"]
    assert led["m"]["status"] == "done" and led["m"]["pr"] == u1 and led["m"]["source"] == "merged-pr"
    assert led["o"]["status"] == "done"
    led = {"n": {"id": "n", "status": "started", "on": "here", "pid": 3, "log": str(o)}}
    assert tasks.settle(led, alive=lambda pid: False, merged=lambda u: False) == ["n"] and led["n"]["status"] == "died"
    assert tasks.merged_pr(str(o), lambda u: False) == ""
