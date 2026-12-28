"""Tests for Antigravity 300k deterministic auto-rotation, loopback ConversationService spawn,
visible agy CLI fallback, 3-rotation SHA-256 plan preservation, hooks v2.0.0, and MCP tool."""
from __future__ import annotations

import hashlib
import http.server
import json
import threading
import time
from pathlib import Path

import pytest

from fieldkit import mcp
from fieldkit.antigravity import hooks as agy_hooks
from fieldkit.antigravity import session_start
from fieldkit.lifecycle import session_choice, sessionmode
from fieldkit.tokens import rotate, session_cost as sc


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_MODE_DIR", str(tmp_path / "mode"))
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "rotate"))
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "coord"))
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path / "lc"))
    monkeypatch.setenv("FIELDKIT_AGY_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("FIELDKIT_ROTATE", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_CONVERSATION_ID", raising=False)
    monkeypatch.delenv("FIELDKIT_WORK_ID", raising=False)
    monkeypatch.delenv("FIELDKIT_WORK_PLAN", raising=False)


@pytest.fixture(autouse=True)
def _cannot_compact(monkeypatch):
    """These tests are about the lock and the successor: the path for an application that cannot compact."""
    agents = rotate._surface_data()["agents"]
    monkeypatch.setitem(rotate._surface_data(), "rotate_at", 0)   # the one shared 400k line has its own tests (test_rotate_parity)
    monkeypatch.setitem(agents, "antigravity", {**{k: v for k, v in agents["antigravity"].items() if k != "rotate_at"},
                                            "compacts": False})   # the 150k hard line has its own test
    monkeypatch.setitem(rotate.SOURCE_DEFAULTS, "antigravity",
                        {"ctx_warn": 350_000, "ctx_rotate": 400_000, "window": 1_000_000})


@pytest.fixture(autouse=True)
def _no_long_wait(monkeypatch):
    from fieldkit.tokens import rotate_window
    monkeypatch.setattr(rotate_window, "CONFIRM_S", 0)


def _agy_records(home, argv, conv="agy-new-0001"):
    """What a started `agy` does first: its conversation's first record holds the prompt."""
    logs = home / ".gemini" / "antigravity-cli" / "brain" / conv / ".system_generated" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "transcript.jsonl").write_text(
        json.dumps({"type": "USER_INPUT", "content": argv[argv.index("-i") + 1]}) + "\n", encoding="utf-8")


class _MockLS:
    """Ephemeral loopback HTTP server mocking Antigravity ConversationService."""

    def __init__(self, new_id="conv-new-001", project_id="proj-abc", old_tags=()):
        self.calls = []
        self.new_id = new_id
        self.project_id = project_id
        self.old_tags = list(old_tags)
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n).decode("utf-8", "replace")
                body = json.loads(raw) if raw else {}
                outer.calls.append({
                    "path": self.path,
                    "csrf": self.headers.get("x-antigravity-csrf-token"),
                    "body": body,
                })
                if self.path.endswith("/CreateConversation"):
                    resp = {"conversation": {"id": outer.new_id}}
                elif self.path.endswith("/UpdateConversation"):
                    resp = {"ok": True}
                elif self.path.endswith("/GetConversation"):
                    cid = body.get("conversationId")
                    if cid == outer.new_id:
                        resp = {"conversation": {"id": cid, "state": {"runState": "RUN_STATE_RUNNING"}}}
                    else:
                        resp = {"conversation": {"id": cid, "metadata": {"projectId": outer.project_id}, "tags": outer.old_tags}}
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                out = json.dumps(resp).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, fmt, *args):
                return

        self.server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def address(self):
        return f"127.0.0.1:{self.port}"

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def _make_transcript(home: Path, conv_id: str, *, tokens: int, model: str = "gemini-4-neon-medium",
                     task: str = "/goal Implement feature X", cwd: str = "") -> Path:
    tp = home / ".gemini" / "antigravity" / "brain" / conv_id / ".system_generated" / "logs" / "transcript.jsonl"
    tp.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        json.dumps({"type": "USER_INPUT", "text": f"<USER_REQUEST>{task}</USER_REQUEST>\nCommand Working Directory: {cwd}"}),
        json.dumps({"type": "PLANNER_RESPONSE", "model": model, "input_tokens": 5_000, "cache_read_tokens": max(0, tokens - 5_000)}),
    ]
    tp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return tp


def test_ide_loopback_create_pin_verify_idempotency_and_non_loopback_refusal(tmp_path):
    ls = _MockLS(new_id="conv-succ-999", project_id="proj-42")
    plan = tmp_path / "PLAN-ORIG.md"
    plan.write_text("# Original Plan\n1. Build rotation\n2. Ship release\n", encoding="utf-8")
    home = tmp_path / "home"
    old_id = "conv-old-111"
    tp = _make_transcript(home, old_id, tokens=305_000, model="gemini-4-neon-medium", cwd=str(tmp_path))

    try:
        env = {
            "ANTIGRAVITY_LS_ADDRESS": ls.address,
            "ANTIGRAVITY_CSRF_TOKEN": "secret-csrf-token",
            "ANTIGRAVITY_CONVERSATION_ID": old_id,
        }
        res = session_start.start_session(
            "Rotate 300k job",
            session_id=old_id,
            transcript_path=str(tp),
            done="Implemented steps 1-4",
            next_="Finish step 5 and ship",
            not_verified="CI",
            job_id="rotate300k",
            plan_file=str(plan),
            model="gemini-4-neon-medium",
            env=env,
        )
        assert res["ok"] is True
        assert res["surface"] == "ide"
        assert res["successor"] == "conv-succ-999"
        assert res["model"] == "gemini-4-neon-medium"

        # Verify CreateConversation + UpdateConversation(pinned=True) + GetConversation
        create_call = next(c for c in ls.calls if c["path"].endswith("/CreateConversation"))
        assert create_call["body"]["projectId"] == "proj-42"
        assert create_call["body"]["model"] == "pro"
        assert create_call["body"]["prompt"][0]["text"].startswith("/goal\n\n")
        assert create_call["csrf"] == "secret-csrf-token"

        upd_calls = [c for c in ls.calls if c["path"].endswith("/UpdateConversation")]
        upd_new = next(c for c in upd_calls if c["body"]["conversationId"] == "conv-succ-999")
        assert upd_new["body"]["annotations"]["pinned"] is True
        upd_old = next(c for c in upd_calls if c["body"]["conversationId"] == old_id)
        assert upd_old["body"]["annotations"]["pinned"] is False
        assert upd_old["body"]["annotations"]["title"].startswith("[SUPERSEDED -> ")
        assert "archived" not in upd_old["body"]["annotations"]
        assert "superseded" in upd_old["body"]["annotations"]["tags"]

        # Verify Economy mode pre-written + agent choice + rotated mark
        mrec = sessionmode.current("conv-succ-999")
        assert mrec["mode"] == "1" and mrec["cap"] == 0 and mrec["speed"] == "economy"
        arec = session_choice.current("conv-succ-999")
        assert arec and arec["model"] == "gemini-4-neon-medium"
        rot = session_start.is_rotated(old_id)
        assert rot and rot["successor"] == "conv-succ-999"

        # Idempotent second launch using same brief/note is refused without calling CreateConversation again
        before_count = len(ls.calls)
        brief_file = rotate.state_dir() / "briefs" / Path(res["note"]).name
        res2 = session_start.start_session("Rotate 300k job", brief_path=str(brief_file), env=env)
        assert res2["already_launched"] is True
        assert len(ls.calls) == before_count

        # Non-loopback LS address is strictly refused with ValueError
        for bad in ("192.168.1.5:1234", "0.0.0.0:1234", "10.77.0.2:1234"):
            with pytest.raises(ValueError):
                session_start.validate_ls_address(bad)
    finally:
        ls.close()


def test_cli_fallback_exact_agy_argv(tmp_path):
    launched = {}

    class FakeProc:
        pid = 2_000_000_001
        returncode = None

        def poll(self):
            return None

    def fake_popen(argv, **kw):
        launched["argv"] = list(argv)
        _agy_records(tmp_path / "home", argv)
        return FakeProc()

    res = session_start.start_session(
        "CLI Fallback Job",
        session_id="conv-cli-1",
        done="Step 1 complete",
        next_="Step 2 next",
        model="gemini-4-neon-medium",
        surface="cli",
        project_id=str(tmp_path),
        env={},
        popen=fake_popen,
        grace=0.0,
    )
    assert res["ok"] is True
    assert res["surface"] == "cli" and res["successor"] == "agy-new-0001"       # the real conversation, not a process number
    argv = launched["argv"]
    assert "--mode" in argv and argv[argv.index("--mode") + 1] == "auto"
    assert "--dangerously-skip-permissions" in argv
    assert "--model" in argv and argv[argv.index("--model") + 1] == "gemini-4-neon-medium"
    assert "--effort" in argv and argv[argv.index("--effort") + 1] == "medium"
    assert "-i" in argv and argv[argv.index("-i") + 1].startswith("/goal\n\n")


def test_three_rotation_chain_preserves_original_plan_sha256(tmp_path):
    plan = tmp_path / "ORIGINAL-PLAN.md"
    plan_text = "# Master Plan\n- Requirement A\n- Requirement B\n"
    plan.write_text(plan_text, encoding="utf-8")
    want_sha = hashlib.sha256(plan.read_bytes()).hexdigest()
    home = tmp_path / "home"

    # Session 1 -> Session 2 (explicit plan_file)
    tp1 = _make_transcript(home, "sess-1", tokens=301_000, cwd=str(tmp_path))
    ho1 = rotate.handover(str(tp1), "Master Job", "Do B", done="Did A", job_id="master-1", plan_file=str(plan))
    assert ho1["plan_sha256"] == want_sha
    rotate.takeover("master-1", note=ho1["note"], successor="sess-2")

    # Session 2 -> Session 3 (NO --job-id and NO --plan-file passed! Must auto-inherit!)
    tp2 = _make_transcript(home, "sess-2", tokens=302_000, cwd=str(tmp_path))
    ho2 = rotate.handover(str(tp2), "Master Job", "Do C", done="Did B")
    assert ho2["job_id"] == "master-1"
    assert ho2["plan_sha256"] == want_sha
    assert Path(ho2["scope_plan"]).read_text(encoding="utf-8") == plan_text
    assert "Did A" in ho2["brief"]

    # Session 3 -> Session 4 (still inherits!)
    rotate.takeover("master-1", note=ho2["note"], successor="sess-3")
    tp3 = _make_transcript(home, "sess-3", tokens=305_000, cwd=str(tmp_path))
    ho3 = rotate.handover(str(tp3), "Master Job", "Release", done="Did C")
    assert ho3["job_id"] == "master-1"
    assert ho3["plan_sha256"] == want_sha
    assert "Did B" in ho3["brief"]


def test_hooks_v2_249k_255k_305k_deny_terminate_and_stop(tmp_path):
    home = tmp_path / "home"
    conv = "conv-hook-test"
    sfile = tmp_path / "ctx-state.json"

    # 349k -> OK (allow, no PreInvocation inject)
    tp = _make_transcript(home, conv, tokens=349_000)
    payload_read = {"conversationId": conv, "transcriptPath": str(tp), "toolCall": {"name": "read_file", "args": {"Path": "src/a.py"}}}
    assert agy_hooks.pre_invocation(payload_read, state_file=sfile, home=home) == {}
    assert agy_hooks.midturn_context_gate(payload_read, state_file=sfile, home=home) is None

    # 355k -> WARN once in PreInvocation/PostInvocation, tools still allowed
    _make_transcript(home, conv, tokens=355_000)
    w1 = agy_hooks.pre_invocation(payload_read, state_file=sfile, home=home)
    assert w1 and "ROTATE WARN" in w1["injectSteps"][0]["systemMessage"]["systemMessage"]
    assert agy_hooks.pre_invocation(payload_read, state_file=sfile, home=home) == {}  # once only
    assert agy_hooks.midturn_context_gate(payload_read, state_file=sfile, home=home) is None

    # 405k -> PreToolUse DENY (never force_ask!) on read_file & edit_file; ALLOW on git commit & antigravity_start_session
    _make_transcript(home, conv, tokens=405_000)
    dec_read = agy_hooks.midturn_context_gate(payload_read, state_file=sfile, home=home)
    assert dec_read and dec_read[0] == "deny"

    payload_edit = {"conversationId": conv, "transcriptPath": str(tp), "toolCall": {"name": "edit_file", "args": {"Path": "src/a.py"}}}
    dec_edit = agy_hooks.midturn_context_gate(payload_edit, state_file=sfile, home=home)
    assert dec_edit and dec_edit[0] == "deny"

    payload_git = {"conversationId": conv, "transcriptPath": str(tp), "toolCall": {"name": "run_command", "args": {"CommandLine": "git commit -m save"}}}
    assert agy_hooks.midturn_context_gate(payload_git, state_file=sfile, home=home) is None

    payload_start = {"conversationId": conv, "transcriptPath": str(tp), "toolCall": {"name": "antigravity_start_session", "args": {"title": "x"}}}
    assert agy_hooks.midturn_context_gate(payload_start, state_file=sfile, home=home) is None

    # Stop hook at 305k without successor returns continue
    st = agy_hooks.stop_hook({"conversationId": conv, "transcriptPath": str(tp), "continuationActive": False}, home=home)
    assert st.get("decision") == "continue"

    # Once rotated marker is written, PreInvocation and PostInvocation return terminate + errorMessage.userMessage, and Stop returns {}
    session_start._mark_rotated(
        conv,
        {
            "old_session": conv,
            "old_title": "[L15-WIN] #21 16:41 Old Sidebar Chat",
            "superseded_title": "[SUPERSEDED -> #22 17:08] [L15-WIN] #21 16:41 Old Sidebar Chat",
            "successor": "conv-next-2",
            "title": "[L15-WIN] #22 17:08 Successor Job",
            "at": "2026-12-02 17:08:25",
        },
    )
    post_res = agy_hooks.post_invocation({"conversationId": conv, "transcriptPath": str(tp)}, state_file=sfile, home=home)
    assert post_res["terminationBehavior"] == "terminate"
    step = post_res["injectSteps"][0]
    assert "errorMessage" in step and "systemMessage" not in step
    post_msg = step["errorMessage"]["userMessage"]
    assert "superseded" in post_msg.lower() and "#22 17:08 Successor Job" in post_msg and "conv-nex" in post_msg
    assert "Close tab" in post_msg and "[SUPERSEDED -> #22 17:08] [L15-WIN] #21 16:41 Old Sidebar Chat" in post_msg and "conv-hoo" in post_msg
    pre_res = agy_hooks.pre_invocation({"conversationId": conv, "transcriptPath": str(tp)}, state_file=sfile, home=home)
    assert pre_res == {"terminationBehavior": "terminate"}         # the retry of `/goal`: stopped, no second message
    again = agy_hooks._superseded(conv, session_start.is_rotated(conv), sfile, now=time.time() + 3600)
    assert again == post_res                                       # a person who comes back later is told again
    assert agy_hooks.stop_hook({"conversationId": conv, "transcriptPath": str(tp), "continuationActive": False}, home=home) == {}


def test_mcp_tool_and_sessionmode_research_rule(tmp_path):
    assert any(t["name"] == "antigravity_start_session" for t in mcp.TOOLS)
    assert "antigravity_start_session" in mcp.OWN_ANSWERS
    assert mcp.labels("antigravity_start_session", {}) == {"untrusted": False, "egress": False}

    # Economy mode (1) denies all subagents; mode 2 enforces flash_lite/flash for research
    sessionmode.write("s-ts", "2")
    bad = sessionmode.spawn_refusal({"session_id": "s-ts", "tool_name": "invoke_subagent",
                                     "tool_input": {"TypeName": "research", "Model": "inherit"}})
    assert bad and "flash_lite" in bad
    good = sessionmode.spawn_refusal({"session_id": "s-ts", "tool_name": "invoke_subagent",
                                      "tool_input": {"TypeName": "research", "Model": "flash_lite"}})
    assert good is None


def test_short_prefix_rotation_marker_and_stop_hook_loop_breaker(tmp_path):
    home = tmp_path / "home"
    full_id = "ac9ef97a-f3d0-4f80-9497-f24f3d5cc4d9"
    short_id = "ac9ef97a"
    sfile = tmp_path / "ctx-state.json"
    tp = _make_transcript(home, full_id, tokens=405_000, cwd=str(tmp_path))

    # Stop hook at >=300k nudges at most once, then breaks loop if still unrotated
    payload = {"conversationId": full_id, "transcriptPath": str(tp), "continuationActive": False}
    first_stop = agy_hooks.stop_hook(payload, home=home, state_file=sfile)
    assert first_stop.get("decision") == "continue"
    second_stop = agy_hooks.stop_hook(payload, home=home, state_file=sfile)
    assert second_stop == {}

    # A legacy short-prefix marker (rotated/ac9ef97a.json) matches the full UUID across all hooks
    session_start._mark_rotated(
        short_id,
        {"old_session": short_id, "successor": "f17a1dd4-2acd-448f-a192-84395277aad5", "title": "[L15-WIN] #20 03:27 Next"},
    )
    rot = session_start.is_rotated(full_id)
    assert rot and rot["successor"] == "f17a1dd4-2acd-448f-a192-84395277aad5"
    pre = agy_hooks.pre_invocation(payload, state_file=sfile, home=home)
    assert pre.get("terminationBehavior") == "terminate"
    assert agy_hooks.stop_hook(payload, home=home, state_file=sfile) == {}

    # Passing a short-prefix session_id to start_session upgrades old_session to the full UUID from transcript/row
    ls = _MockLS(new_id="conv-succ-full", project_id="proj-42")
    try:
        full_2 = "bb112233-4455-6677-8899-aabbccddeeff"
        tp2 = _make_transcript(home, full_2, tokens=305_000, cwd=str(tmp_path))
        res = session_start.start_session(
            "Upgrade short id",
            session_id="bb112233",
            transcript_path=str(tp2),
            done="Did A",
            next_="Do B",
            env={"ANTIGRAVITY_LS_ADDRESS": ls.address, "ANTIGRAVITY_CSRF_TOKEN": "tok"},
        )
        assert res["old_session"] == full_2
        assert res["old_title"] == "Implement feature X"       # the session's own task, read from its transcript
        assert res["superseded_title"].startswith("[SUPERSEDED -> ")
        assert "Close tab:" in res["close_tab_hint"] and res["superseded_title"] in res["close_tab_hint"]
        assert (rotate.state_dir() / "rotated" / f"{full_2}.json").is_file()
        assert any(
            c["path"].endswith("/UpdateConversation") and c["body"]["conversationId"] == full_2
            for c in ls.calls
        )
    finally:
        ls.close()


def test_rotate_check_newest_skips_rotated_and_uses_wal_and_transcript_mtime(tmp_path, monkeypatch):
    import os
    import sqlite3
    import time

    home = tmp_path / "home"
    conv_dir = home / ".gemini" / "antigravity" / "conversations"
    conv_dir.mkdir(parents=True)

    def _mk_db(sid: str, tokens: int, mtime: float) -> Path:
        db = conv_dir / f"{sid}.db"
        con = sqlite3.connect(db)
        con.execute("CREATE TABLE steps (id INTEGER PRIMARY KEY, payload TEXT)")
        con.execute(
            "INSERT INTO steps (payload) VALUES (?)",
            (json.dumps({"type": "PLANNER_RESPONSE", "input_tokens": tokens, "output_tokens": 500, "model": "gemini-4-neon-medium"}),),
        )
        con.commit()
        con.close()
        os.utime(db, (mtime, mtime))
        return db

    now = time.time()
    old_id = "0ccfb322-1111-2222-3333-444444444444"
    active_id = "f17a1dd4-5555-6666-7777-888888888888"
    other_id = "aa99bb88-1111-2222-3333-444444444444"

    # Old rotated session has a newer .db mtime than active_id's .db, but active_id has a fresher -wal / transcript.jsonl
    _mk_db(old_id, 305_000, now - 5)
    db_other = _mk_db(other_id, 40_000, now - 20)
    db_active = _mk_db(active_id, 55_000, now - 100)
    # Mark old_id as rotated via short 8-char prefix marker
    session_start._mark_rotated(old_id[:8], {"old_session": old_id[:8], "successor": active_id})
    # Write a fresh transcript.jsonl for active_id so its activity mtime beats other_id's .db
    tx_active = _make_transcript(home, active_id, tokens=55_000, cwd=str(tmp_path))
    os.utime(tx_active, (now - 1, now - 1))

    ad = [sc.Antigravity(conv_dir)]
    # archived_ids() must include the rotated prefix and check() must exclude old_id
    assert old_id[:8] in rotate.archived_ids()
    rows = rotate.check(hours=1, adapters=ad, newest=True)
    assert len(rows) == 1
    assert rows[0]["session"] == active_id

    # Also verify -wal mtime beats a newer .db mtime even without transcript.jsonl
    wal_other = Path(f"{db_other}-wal")
    wal_other.write_bytes(b"wal")
    os.utime(wal_other, (now, now))
    rows_wal = rotate.check(hours=1, adapters=ad, newest=True)
    assert len(rows_wal) == 1
    assert rows_wal[0]["session"] == other_id

    # A handover alone retires nobody (the 90% budget line writes one for a session that still works) ...
    note = str(tmp_path / "note.md")
    (rotate.state_dir() / "handovers.jsonl").write_text(
        json.dumps({"session": other_id, "job_id": "j1", "note": note}) + "\n", encoding="utf-8"
    )
    assert rotate.check(hours=1, adapters=ad, newest=True)[0]["session"] == other_id
    # ... the successor's acknowledgement does
    con = sqlite3.connect(rotate.state_dir() / "takeovers.sqlite3")
    con.execute("CREATE TABLE takeover (note TEXT PRIMARY KEY, session TEXT NOT NULL, at REAL)")
    con.execute("INSERT INTO takeover VALUES (?, ?, ?)", (note, active_id, now))
    con.commit()
    con.close()
    assert [r["session"] for r in rotate.check(hours=1, adapters=ad, newest=True)] == [active_id]

    # A session that knows its own id is never told about another one
    monkeypatch.setenv("ANTIGRAVITY_CONVERSATION_ID", other_id)
    assert [r["session"] for r in rotate.check(hours=1, adapters=ad, newest=True)] == [other_id]


def test_handover_names_folder_branch_and_commit_from_the_edited_files(tmp_path):
    import subprocess

    def repo(name, branch):
        d = tmp_path / name
        d.mkdir()
        (d / "a.py").write_text("x = 1\n", encoding="utf-8")
        for args in (["init", "-q", "-b", branch], ["add", "a.py"],
                     ["-c", "user.name=t", "-c", "user.email=t", "commit", "-q", "-m", "x"]):
            subprocess.run(["git", "-C", str(d), *args], check=True, capture_output=True)
        head = subprocess.run(["git", "-C", str(d), "rev-parse", "HEAD"], check=True, capture_output=True, text=True)
        return d, head.stdout.strip()

    work, head = repo("work", "feat/one")
    other, other_head = repo("other", "feat/two")
    tp = _make_transcript(tmp_path / "home", "edit-0001-aaaa", tokens=90_000)
    with tp.open("a", encoding="utf-8") as fh:                   # the shape of a real transcript: no folder, only paths
        for tool, target in (("edit_file", work / "a.py"), ("read_file", other / "a.py")):
            fh.write(json.dumps({"type": "PLANNER_RESPONSE", "tool_calls": [{"name": tool, "args": {"Path": json.dumps(str(target))}}]}) + "\n")

    adapter, _p = sc.resolve(str(tp), sc.adapters_for("all"))
    assert adapter.facts(tp, {})["task"] == "/goal Implement feature X"
    assert adapter.name == "antigravity"                          # Claude Code claims every .jsonl: it is asked last
    ho = rotate.handover(str(tp), "Job", "Go on", done="Did A")
    assert f"Working folder: {work} (branch feat/one, commit {head})" in ho["brief"]
    assert ho["commit"] == head and f"- commit: {head}" in Path(ho["note"]).read_text(encoding="utf-8")

    named = rotate.handover(str(tp), "Job", "Go on", done="Did A", cwd=str(other))
    assert f"(branch feat/two, commit {other_head})" in named["brief"]
    with pytest.raises(ValueError):
        rotate.handover(str(tp), "Job", "Go on", done="Did A", cwd=str(tmp_path / "missing"))


def test_a_rotated_session_is_told_where_its_successor_really_is():
    cli = agy_hooks._rotated_terminate_response({"surface": "cli", "successor": "agy-cli-7", "title": "T", "where": "window agy: T"})
    text = cli["injectSteps"][0]["errorMessage"]["userMessage"]
    assert "in the terminal window agy: T" in text and "sidebar" not in text
    ide = agy_hooks._rotated_terminate_response({"surface": "ide", "successor": "conv-7", "title": "T", "where": "IDE conversation T"})
    assert "in the left sidebar" in ide["injectSteps"][0]["errorMessage"]["userMessage"]


@pytest.mark.parametrize("product, surface", [("antigravity-cli", "cli"), ("antigravity", "ide")])
def test_a_terminal_session_gets_a_terminal_successor(tmp_path, product, surface):
    old = "term-0001-aaaa-bbbb"
    (tmp_path / "home" / ".gemini" / product / "brain" / old).mkdir(parents=True)

    class FakeProc:
        pid, returncode = 4321, None

        def poll(self):
            return None

    def popen(argv, **kw):
        _agy_records(tmp_path / "home", argv)
        return FakeProc()

    ls = _MockLS(new_id="conv-ide-1")
    try:
        res = session_start.start_session(
            "Job", session_id=old, done="Did A", next_="Do B", project_id=str(tmp_path), popen=popen,
            grace=0.0, env={"ANTIGRAVITY_LS_ADDRESS": ls.address, "ANTIGRAVITY_CSRF_TOKEN": "tok"})
    finally:
        ls.close()
    assert res["surface"] == surface


def test_an_agy_session_goes_on_when_its_successor_does_not_start(tmp_path):
    class FakeProc:
        pid, returncode = 4321, None

        def poll(self):
            return None

    home, old = tmp_path / "home", "term-0002-aaaa-bbbb"
    with pytest.raises(RuntimeError, match="not locked"):
        session_start.start_session("Job", session_id=old, done="Did A", next_="Do B", surface="cli", env={}, grace=0.0,
                                    project_id=str(tmp_path), popen=lambda argv, **kw: FakeProc())
    assert session_start.is_rotated(old) is None
    ide = _make_transcript(home, old, tokens=405_000)
    cli = tmp_path / "antigravity-cli" / "transcript.jsonl"
    cli.parent.mkdir()
    cli.write_bytes(ide.read_bytes())
    read = {"name": "read_file", "args": {"Path": "src/a.py"}}
    for tp, denied in ((ide, True), (cli, False)):
        got = agy_hooks.midturn_context_gate({"conversationId": old, "transcriptPath": str(tp), "toolCall": read},
                                             state_file=tmp_path / "st.json", home=home)
        assert bool(got) is denied
    session_start._mark_rotated(old, {"old_session": old, "successor": "agy-new-0002", "surface": "cli"})
    got = agy_hooks.midturn_context_gate({"conversationId": old, "transcriptPath": str(cli), "toolCall": read},
                                         state_file=tmp_path / "st.json", home=home)
    assert got and got[0] == "deny"


def test_prompt_and_hooks_read_the_rotate_line_from_one_place(monkeypatch):
    assert agy_hooks._thresholds({}) == (350_000, 400_000)          # the line the fixture sets
    assert "At 400k tokens" in session_start._build_goal_prompt("Do B1")
    monkeypatch.setitem(rotate.SOURCE_DEFAULTS, "antigravity", {"ctx_warn": 500_000, "ctx_rotate": 600_000, "window": 1_000_000})
    assert agy_hooks._thresholds({}) == (500_000, 600_000)
    assert "At 600k tokens" in session_start._build_goal_prompt("Do B1")


@pytest.mark.parametrize("contexts, count, at", [
    ((200_000, 60_000, 70_000), 1, 200_000),                      # compacted
    ((200_000, 9_000, 205_000), 0, 0),                            # one small side call
    ((200_000, 150_000, 151_000), 0, 0),                          # a small fall
    ((30_000, 9_000, 9_500), 0, 0),                               # too small to mean anything
])
def test_antigravity_compaction_is_recognized(tmp_path, contexts, count, at):
    tp = _make_transcript(tmp_path / "home", "comp-0001-aaaa", tokens=contexts[0])
    with tp.open("a", encoding="utf-8") as fh:
        for n in contexts[1:]:
            fh.write(json.dumps({"type": "PLANNER_RESPONSE", "model": "gemini-4-neon-medium", "input_tokens": n}) + "\n")
    row = rotate.measure(sc.Antigravity(), tp)
    assert (row["compactions"], row["compact_at"]) == (count, at)


def test_antigravity_pull_requests_and_evidence_are_this_sessions(tmp_path, monkeypatch):
    repo = "https://github.com/owner-x/repo-y/pull/"
    tp = _make_transcript(tmp_path / "home", "prs-00001-aaaa", tokens=90_000, task=f"Done before: {repo}1")
    with tp.open("a", encoding="utf-8") as fh:
        for kind, text in (("GENERIC", f"an old log: {repo}2"), ("PLANNER_RESPONSE", f"I opened {repo}3"),
                           ("PLANNER_RESPONSE", "a sample https://github.com/o/r/pull/10"),
                           ("GENERIC", f"pushed abcdef123456 (new branch) to origin/feat (1 commit(s)); {repo}4 auto-merge on")):
            fh.write(json.dumps({"type": kind, "content": text}) + "\n")
    row = rotate.measure(sc.Antigravity(), tp)
    assert row["prs"] == [repo + "3", repo + "4"] and row["pushed_prs"] == [repo + "4"]

    import sqlite3
    db = tp.parents[4] / "conversations" / "prs-00001-aaaa.db"
    db.parent.mkdir()
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE gen_metadata (idx INTEGER, data BLOB)")
    con.execute("CREATE TABLE steps (idx INTEGER, metadata BLOB)")
    con.commit()
    con.close()
    seen = []
    monkeypatch.setattr(rotate, "_honesty", lambda path, *_a: seen.append(Path(path)) or [])
    rotate.handover(str(db), "Job", "Go on", done="Did A")
    assert seen == [tp]                                           # the readable transcript, not the bytes of the database


def test_handover_caps_cumulative_done_dedups_note_and_antigravity_lifecycle(tmp_path, monkeypatch):
    from fieldkit.lifecycle import protocol
    home = tmp_path / "home"
    gemini = tmp_path / "GEMINI.md"
    gemini.write_text(protocol.RULE_BEGIN + "\n", encoding="utf-8")
    monkeypatch.setitem(rotate.RULE_FILES, "antigravity", gemini)
    plan = tmp_path / "plan.md"
    plan.write_text("# Master Plan\n\n## B1\nDo B1\n\n## B2\nDo B2\n", encoding="utf-8")

    # Seed 5 verbose prior handovers for the same job_id
    journal = rotate.state_dir() / "handovers.jsonl"
    prior_lines = []
    for i in range(1, 6):
        prior_lines.append(json.dumps({
            "session": f"sess000{i}-aaaa-bbbb-cccc-dddddddddddd",
            "job_id": "cap-job",
            "done": f"Stage {i} completed: " + ("x" * 600),
            "note": str(tmp_path / f"old-{i}.md"),
            "scope_plan": str(plan),
        }))
    journal.write_text("\n".join(prior_lines) + "\n", encoding="utf-8")

    cum = rotate._cumulative_done("cap-job")
    assert len(cum) == 4  # 1 archive pointer + last 3
    assert "2 earlier handover(s)" in cum[0]
    for item in cum[1:]:
        assert len(item) <= 300
        assert item.endswith("...")
    assert "[sess0003]" in cum[1] and "[sess0005]" in cum[3]

    # Run handover on an Antigravity session transcript (as the current holder of cap-job)
    sid = "sess0005-aaaa-bbbb-cccc-dddddddddddd"
    tp = _make_transcript(home, sid, tokens=120_000, cwd=str(tmp_path))
    ho = rotate.handover(
        str(tp), "Work B2", "Finish B2", done="Finished B1", not_verified="-", job_id="cap-job", plan_file=plan,
    )
    brief = ho["brief"]
    note_text = Path(ho["note"]).read_text(encoding="utf-8")

    # Step 2.1: note does not duplicate the brief; brief does not command "Read {note} first."
    assert "## Brief for the fresh session" not in note_text
    assert f"- launch_brief: {ho['launch_brief']}" in note_text
    assert Path(ho["launch_brief"]).read_text(encoding="utf-8") == brief
    assert "Read " + ho["note"] + " first." not in brief
    assert "Full handover metadata is archived at" in brief

    # Step 2.2: Antigravity omits verbose protocol.brief_tail() in favour of 1-line pointer
    assert "fieldkit task start" not in brief
    assert "LIFECYCLE: follow the standing fieldkit-lifecycle-rule" in brief
    assert len(brief) < 4096

    # Step 2.3: Targeted active-scope pointer instead of forced full plan re-read
    assert "Before taking action read the complete approved plan at" not in brief
    assert f"Approved plan (governance reference): {ho['scope_plan']}" in brief
    assert "read only the section(s) relevant to Next above" in brief

    # Without the standing rule the brief must carry the lifecycle rules itself
    gemini.write_text("# no rule here\n", encoding="utf-8")
    again = rotate.handover(str(tp), "Work B2", "Finish B2", done="Finished B1", job_id="cap-job", plan_file=plan)
    assert protocol.brief_tail().strip() in again["brief"]


def test_a_capped_brief_gives_up_the_plan_line_before_it_passes_the_cap(tmp_path, monkeypatch):
    """G19.188: one plan row with a 46-character name made the brief 4131 of 4096 characters on Windows, in a batch."""
    from fieldkit import plan as harness_plan
    from fieldkit.lifecycle import protocol
    gemini = tmp_path / "GEMINI.md"
    gemini.write_text(protocol.RULE_BEGIN + "\n", encoding="utf-8")
    monkeypatch.setitem(rotate.RULE_FILES, "antigravity", gemini)
    plan = tmp_path / "plan.md"
    plan.write_text("# Master Plan\n\n## B1\nDo B1\n", encoding="utf-8")
    tp = _make_transcript(tmp_path / "home", "sess0001-aaaa-bbbb-cccc-dddddddddddd", tokens=120_000, cwd=str(tmp_path))
    short, long = "MASTER PLAN: 1 left. Next: B1: do it. Type: fk master", "MASTER PLAN: " + "y" * 4000

    def brief(line):
        monkeypatch.setattr(harness_plan, "line", lambda **k: line)
        return rotate.handover(str(tp), "Work B1", "Finish B1", done="Began B1", job_id="cap-line", plan_file=plan)["brief"]

    assert short in brief(short)
    capped = brief(long)
    assert long not in capped and len(capped) < rotate.BRIEF_MAX
    monkeypatch.setattr(harness_plan, "line", lambda **k: short)
    used = rotate.BRIEF_MAX - len(short) - 2
    assert rotate._plan_line("antigravity", used - 1) == f"\n{short}\n" and rotate._plan_line("antigravity", used) == ""
    assert rotate._plan_line("claude-code", used) == f"\n{short}\n"          # an agent with no cap keeps the line
