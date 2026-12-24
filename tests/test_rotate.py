"""Session rotation (fieldkit/tokens/rotate.py): fixture transcripts written here, every number worked out by hand.

Prices (prices.json, anthropic): Opus 5.5 input $4, cache read $0.20, output $20 per million; Haiku 5.5 input $0.10.
A call with 400k cache read + 1k output on Opus 5.5 = 400_000 x 0.20 / 1e6 + 1_000 x 20 / 1e6 = $0.08 + $0.02 = $0.10.
"""
import io
import json
import os
import re
import time
from pathlib import Path

import pytest

from fieldkit.autopilot import budget, checkpoint, hardlines, inbox, job, room
from fieldkit.tokens import rotate, session_cost as sc

CFG = dict(rotate.DEFAULTS)


@pytest.fixture(autouse=True)
def iso(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "rot"))
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "coord"))
    monkeypatch.delenv("FIELDKIT_JOB_DIR", raising=False)
    monkeypatch.setenv("DISABLE_AUTO_COMPACT", "1")   # the context rule; compaction: test_rotate_compaction.py
    monkeypatch.delenv("FIELDKIT_ROTATE", raising=False)
    monkeypatch.setattr(rotate, "config", lambda: dict(CFG))


def line(kind="assistant", mid=None, read=0, inp=0, out=0, model="claude-opus-5-5", stop="end_turn", ts=None,
         **extra):
    d = {"type": kind, "timestamp": ts or "2026-10-26T10:00:00Z", "cwd": "C:/work/repo", "gitBranch": "feat/x",
         "entrypoint": "claude-desktop", **extra}
    if kind == "assistant":
        d["message"] = {"id": mid, "model": model, "stop_reason": stop, "content": [],
                        "usage": {"input_tokens": inp, "cache_creation_input_tokens": 0,
                                  "cache_read_input_tokens": read, "output_tokens": out}}
    return d


def write(path, rows, mode="w"):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, mode, encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    return path


def monster(tmp_path, read=400_000, n=1, stop="end_turn", ts=None, name="sess-big"):
    rows = [line("user", message={"content": "<system-reminder>noise</system-reminder>\nBuild the rotation tool. "
                                             "See https://github.com/o/r/pull/7"})]
    rows += [line(mid=f"m{i}", read=read, out=1_000, stop=stop, ts=ts) for i in range(n)]
    return write(tmp_path / "projects" / "proj" / f"{name}.jsonl", rows)


# ---------------------------------------------------------------- the verdict

@pytest.mark.parametrize("ctx,usd,level", [
    (119_999, 39.99, "OK"), (120_000, 0, "WARN"), (0, 40.0, "WARN"), (149_999, 74.99, "WARN"),
    (150_000, 0, "ROTATE"), (0, 75.0, "ROTATE"), (150_000, 40.0, "ROTATE")])
def test_verdict_lines(ctx, usd, level):
    got, why = rotate.verdict(ctx, usd, CFG)
    assert got == level
    assert (why == []) == (level == "OK")


def test_verdict_names_both_rules():
    _, why = rotate.verdict(400_000, 80.0, CFG)
    assert why == ["context per call 400k >= ROTATE 150k", "session dollars $80.00 >= ROTATE $75.00"]


# ---------------------------------------------------------------- measuring

def test_measure_prices_calls_and_reads_the_facts(tmp_path):
    p = monster(tmp_path, n=3)
    r = rotate.judged(rotate.measure(sc.ClaudeCode(tmp_path / "projects"), p), CFG)
    assert r["calls"] == 3 and r["usd"] == pytest.approx(0.30)
    assert r["context_last"] == 400_000 and r["level"] == "ROTATE"
    assert (r["cwd"], r["branch"], r["entrypoint"], r["stop_reason"]) == ("C:/work/repo", "feat/x", "claude-desktop",
                                                                          "end_turn")
    assert r["prs"] == ["https://github.com/o/r/pull/7"]
    assert r["task"].startswith("Build the rotation tool") and "noise" not in r["task"]


def test_subagent_calls_add_dollars_but_not_the_sessions_context(tmp_path):
    p = monster(tmp_path, read=100_000)
    write(p.with_suffix("") / "subagents" / "a.jsonl",
          [line(mid="s1", inp=1_000_000, model="claude-haiku-5-5", isSidechain=True)])
    r = rotate.measure(sc.ClaudeCode(tmp_path / "projects"), p)
    assert r["context_last"] == 100_000                           # the main transcript's last call
    assert r["usd"] == pytest.approx(0.02 + 0.02 + 0.50)          # Haiku 1M prompt: over 100k, $0.50 per M


def test_measure_is_incremental_and_starts_over_on_a_rewrite(tmp_path):
    p = monster(tmp_path, read=100_000)
    a = sc.ClaudeCode(tmp_path / "projects")
    assert rotate.measure(a, p)["calls"] == 1
    write(p, [line(mid="m0", read=100_000, out=1_000), line(mid="m9", read=360_000)], mode="a")  # m0 again: same reply
    r = rotate.measure(a, p)
    assert r["calls"] == 2 and r["context_last"] == 360_000
    meter = json.loads((tmp_path / "rot" / "meters" / "sess-big.json").read_text(encoding="utf-8"))
    assert meter["calls"] == 2 and meter["size"] == p.stat().st_size
    write(p, [line(mid="n1", read=1_000)])                         # rewritten, shorter: measured from the start
    r = rotate.measure(a, p)
    assert r["calls"] == 1 and r["context_last"] == 1_000


def test_title_from_the_desktop_custom_title_line(tmp_path):
    p = monster(tmp_path)
    write(p, [{"type": "custom-title", "customTitle": "Old"}, {"type": "custom-title", "customTitle": "Job 1"}],
          mode="a")
    assert rotate.measure(sc.ClaudeCode(tmp_path / "projects"), p)["title"] == "Job 1"


def test_a_session_that_cannot_be_measured_is_unknown_not_ok(tmp_path, monkeypatch):
    monster(tmp_path, read=10_000, name="small")
    monkeypatch.setattr(rotate, "measure", lambda a, p: (_ for _ in ()).throw(ValueError("torn line")))
    rows = rotate.check(hours=1, adapters=[sc.ClaudeCode(tmp_path / "projects")], cfg=CFG)
    assert [(r["session"], r["level"]) for r in rows] == [("small", "UNKNOWN")]
    assert rotate.EXIT["UNKNOWN"] == 1 and "torn line" in rows[0]["error"]


def test_check_lists_recent_sessions_worst_first_and_logs(tmp_path):
    monster(tmp_path, read=10_000, name="small")
    monster(tmp_path, read=400_000, name="big")
    rows = rotate.check(hours=1, adapters=[sc.ClaudeCode(tmp_path / "projects")], cfg=CFG)
    assert [(r["session"], r["level"]) for r in rows] == [("big", "ROTATE"), ("small", "OK")]
    log = (tmp_path / "rot" / "verdicts.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(log) == 2 and json.loads(log[0])["by"] == "check"
    old = monster(tmp_path, name="old")
    os.utime(old, (time.time() - 7200, time.time() - 7200))
    assert "old" not in [r["session"] for r in rotate.check(hours=1, adapters=[sc.ClaudeCode(tmp_path / "projects")])]


# ---------------------------------------------------------------- the hook

def call(p, event):
    return {"transcript_path": str(p), "session_id": p.stem, "hook_event_name": event}


def test_hook_rotate_at_every_prompt_and_once_mid_turn(tmp_path):
    p = monster(tmp_path)
    first = rotate.hook_line(call(p, "PostToolUse"), "PostToolUse")
    assert first.startswith("SESSION ROTATION") and "already written" in first      # the 90% budget wrote it
    assert "BUDGET" in first and "rotate handover --transcript" not in first     # never a second handover
    assert "archive_session" in first                              # a desktop session is told to archive itself
    assert rotate.hook_line(call(p, "PostToolUse"), "PostToolUse") == ""          # said once mid-turn
    assert rotate.hook_line(call(p, "UserPromptSubmit"), "UserPromptSubmit").startswith("SESSION ROTATION")
    assert rotate.hook_line(call(p, "UserPromptSubmit"), "UserPromptSubmit").startswith("SESSION ROTATION")
    log = (tmp_path / "rot" / "verdicts.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(log) == 1                                           # logged when the level changed, not every time


def test_hook_rotates_on_dollars_alone_with_a_small_context(tmp_path):
    """E9: the automatic start at the dollar limit. 4 calls of 1M output on Opus 5.5 = 4 x $20 = $80 >= $75, context 1k."""
    rows = [line("user", message={"content": "Build the rotation tool."})]
    rows += [line(mid=f"d{i}", read=1_000, out=1_000_000) for i in range(4)]
    p = write(tmp_path / "projects" / "proj" / "sess-dollars.jsonl", rows)
    got = rotate.hook_line(call(p, "UserPromptSubmit"), "UserPromptSubmit")
    assert got.startswith("SESSION ROTATION") and "session dollars" in got and "ROTATE" in got
    assert "context per call" not in got                           # the dollars alone made the verdict
    assert "$80.00" in got


def test_hook_warn_once_and_quiet_when_ok(tmp_path):
    p = monster(tmp_path, read=130_000)
    assert rotate.hook_line(call(p, "UserPromptSubmit"), "UserPromptSubmit").startswith("session rotation: WARN")
    assert rotate.hook_line(call(p, "UserPromptSubmit"), "UserPromptSubmit") == ""
    q = monster(tmp_path, read=10_000, name="fine")
    assert rotate.hook_line(call(q, "UserPromptSubmit"), "UserPromptSubmit") == ""


def test_hook_post_tool_use_is_throttled(tmp_path):
    p = monster(tmp_path, read=10_000)
    t = time.time()
    assert rotate.hook_line(call(p, "PostToolUse"), "PostToolUse", now=t) == ""
    write(p, [line(mid="x", read=400_000)], mode="a")
    assert rotate.hook_line(call(p, "PostToolUse"), "PostToolUse", now=t + 10) == ""      # inside hook_every_s
    assert rotate.hook_line(call(p, "PostToolUse"), "PostToolUse", now=t + 61).startswith("SESSION ROTATION")


def test_hook_silent_in_a_job_when_off_and_without_a_transcript(tmp_path, monkeypatch):
    p = monster(tmp_path)
    assert rotate.hook_line({}, "UserPromptSubmit") == ""
    monkeypatch.setenv("FIELDKIT_ROTATE", "off")
    assert rotate.hook_line(call(p, "UserPromptSubmit"), "UserPromptSubmit") == ""
    monkeypatch.delenv("FIELDKIT_ROTATE")
    monkeypatch.setenv("FIELDKIT_JOB_DIR", str(tmp_path))
    assert rotate.hook_line(call(p, "UserPromptSubmit"), "UserPromptSubmit") == ""


def test_room_hook_carries_the_line(tmp_path):
    p = monster(tmp_path)
    assert "SESSION ROTATION" in room._rotate(call(p, "UserPromptSubmit"), "UserPromptSubmit", "ROOM: x")
    assert room._rotate({}, "UserPromptSubmit", "ROOM: x") == "ROOM: x"


def test_standalone_hook_prints_additional_context(tmp_path, capsys):
    p = monster(tmp_path)
    rotate.hook(io.StringIO(json.dumps(call(p, "UserPromptSubmit"))))
    out = json.loads(capsys.readouterr().out)
    assert out["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit"
    assert out["hookSpecificOutput"]["additionalContext"].startswith("SESSION ROTATION")


CARD = re.compile(r"initiation \"(own_initiative|offer)\"|(?<!NEVER )propose a (new )?(session|card)|start a card", re.I)


@pytest.mark.parametrize("entry", ["claude-desktop", "cli"])
@pytest.mark.parametrize("owner", [True, False])
def test_no_rotation_path_falls_back_to_a_card(tmp_path, entry, owner):
    """2026-10-26 20:2x: a command post rotated on an event turn, the app refused start_session and the model put an
    own_initiative card in front of the owner. No rotation text may lead to a card, on any path."""
    row = {"why": ["x"], "context_last": 400_000, "entrypoint": entry, "cwd": "C:/w", "path": "t.jsonl"}
    text = rotate.next_step(row, owner=owner)
    assert not CARD.search(text)
    if entry == "claude-desktop":
        assert "rotate successor" in text and "--origin session" in text   # refused: Zero first, never Haiku
        if not owner:
            assert "may refuse it" in text
        assert "initiation \"user_asked\"" in text and "NEVER propose a card" in text
        assert "set_remote_control off" in text


def test_hook_knows_an_event_turn_from_the_owners_words(tmp_path):
    p = monster(tmp_path)
    ev = dict(call(p, "UserPromptSubmit"), prompt="<cross-session-message from=\"local_x\">rotate now")
    assert "may refuse it" in rotate.hook_line(ev, "UserPromptSubmit")
    own = dict(call(p, "UserPromptSubmit"), prompt="carry on")
    assert "initiation \"user_asked\"" in rotate.hook_line(own, "UserPromptSubmit")
    # mid-turn, the line crossed during a turn keeps the kind of the prompt that started the turn
    for prompt, want in (("carry on", "user_asked"), ("<task-notification> done", "may refuse it")):
        q = monster(tmp_path, read=130_000, name=f"mid-{len(prompt)}")
        t = time.time()
        rotate.hook_line(dict(call(q, "UserPromptSubmit"), prompt=prompt), "UserPromptSubmit", now=t)
        write(q, [line(mid="y", read=400_000)], mode="a")
        assert want in rotate.hook_line(call(q, "PostToolUse"), "PostToolUse", now=t + 120)
    for tag in ("<task-notification>", "[SYSTEM NOTIFICATION - NOT USER INPUT]", "<side-sessions-event>",
                "<ci-monitor-event>"):
        assert not rotate.owner_turn({"prompt": tag + " x"})
    assert rotate.owner_turn({"prompt": "please rotate"}) and not rotate.owner_turn({})


def test_cli_session_is_told_to_open_a_window_not_archive(tmp_path):
    p = write(tmp_path / "projects" / "proj" / "cli.jsonl", [line(mid="a", read=400_000, entrypoint="cli")])
    text = rotate.hook_line(call(p, "UserPromptSubmit"), "UserPromptSubmit")
    assert "fresh `claude` in C:/work/repo" in text and "archive_session" not in text
    assert "rotate successor" in text and "terminal window" in text


def test_a_terminal_session_is_locked_only_after_its_successor_is_confirmed(tmp_path, monkeypatch):
    from fieldkit.tokens import budget as token_budget, rotate_window
    p = write(tmp_path / "projects" / "proj" / "term-0001.jsonl", [line(mid="a", read=400_000, entrypoint="cli")])
    desk = monster(tmp_path, name="desk-0001")
    work = dict(tool_name="Bash", tool_input={"command": "make"})
    for f in (p, desk):
        rotate.hook_line(call(f, "UserPromptSubmit"), "UserPromptSubmit")
    assert rotate.stop_refusal({**work, "transcript_path": str(desk)}).startswith("SESSION ROTATION STOP")   # unchanged
    assert rotate.stop_refusal({**work, "transcript_path": str(p)}) is None
    monkeypatch.setattr(sc, "adapters_for", lambda source: [sc.ClaudeCode(tmp_path / "projects")])
    for k in ("ANTIGRAVITY_CONVERSATION_ID", "CODEX_THREAD_ID", "CODEX_SESSION_ID"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "term-0001")
    monkeypatch.setenv("CLAUDECODE", "1")
    brief = tmp_path / "brief.md"
    brief.write_text("the brief", encoding="utf-8")
    seen = {}

    class Proc:
        def poll(self):
            return 0

    def start(writes):
        def popen(argv, **kw):
            seen.update(argv=argv, env=kw["env"])
            if writes:
                sid = argv[argv.index("--session-id") + 1]
                write(tmp_path / "projects" / "proj" / f"{sid}.jsonl", [line("user")])
            return Proc()
        return lambda row, b, title: rotate_window.start_claude(
            row, b, title, popen=popen, projects=tmp_path / "projects", timeout=0,
            launch=lambda argv, title, cwd=None: (["term", title, *argv], {"cwd": cwd}))
    r = token_budget.start_successor(str(brief), "job", "user", window=start(False))
    assert r["step"] == "window-failed" and "no record" in r["line"]
    assert rotate.stop_refusal({**work, "transcript_path": str(p)}) is None                    # the old one goes on
    r = token_budget.start_successor(str(brief), "job", "user", window=start(True))
    assert r["step"] == "window" and "window claude: job" in r["line"]
    assert seen["argv"][:2] == ["term", "claude: job"] and str(brief.resolve()) in seen["argv"][-1]
    assert not {"CLAUDECODE", "CLAUDE_CODE_SESSION_ID"} & set(seen["env"])
    assert "window claude: job" in rotate.stop_refusal({**work, "transcript_path": str(p)})


def test_a_claude_window_opens_on_every_system_or_says_so(tmp_path, monkeypatch):
    from fieldkit.antigravity import session_start
    from fieldkit.tokens import rotate_window
    for k in ("SSH_CONNECTION", "SSH_TTY", "TMUX"):
        monkeypatch.delenv(k, raising=False)
    argv = ["claude", "--session-id", "x", "go on"]
    win, _ = session_start.launch_visible_argv(argv, "claude: job", platform_name="win32", which=lambda n: "C:/ps/" + n)
    assert "'claude: job'" in win[-1] and "agy:" not in win[-1]
    lin, _ = session_start.launch_visible_argv(argv, "claude: job", platform_name="linux",
                                               which=lambda n: "/usr/bin/" + n if n == "gnome-terminal" else None)
    assert lin == ["/usr/bin/gnome-terminal", "--title", "claude: job", "--", *argv]
    mac, _ = session_start.launch_visible_argv(argv, "claude: job", platform_name="darwin", which=lambda n: None)
    assert 'custom title of w to "claude: job"' in mac[-1]
    with pytest.raises(RuntimeError, match="no terminal program"):
        rotate_window.start_claude({"session": "s"}, tmp_path / "b.md", "job", popen=lambda *a, **k: pytest.fail("started"),
                                   launch=lambda argv, title, cwd=None: (argv, {}))


# ---------------------------------------------------------------- handover

def test_handover_writes_note_and_plan_section(tmp_path, monkeypatch):
    from fieldkit import plan as harness_plan        # the successor is told where the harness plan stands
    monkeypatch.setattr(harness_plan, "line", lambda *a, **k: "PLAN: phase 3. X: open R2")
    p = monster(tmp_path)
    (tmp_path / "coord").mkdir()
    plan = tmp_path / "coord" / "PLAN.md"
    plan.write_text("# PLAN\n", encoding="utf-8")
    r = rotate.handover(p, "Rotation | job", "write tests", done="module", not_verified="CI", now=1_800_000_000)
    assert r["plan_written"]
    text = plan.read_text(encoding="utf-8")
    assert text.startswith("# PLAN\n") and "session rotated: [TEST-LNX] Rotation / job (sess-big)" in text
    assert "| ROTATE: context per call 400k >= ROTATE 400k (the rule for every agent) | module | write tests | CI |" in text
    note = Path(r["note"]).read_text(encoding="utf-8")
    assert Path(r["note"]).name.endswith("-sess-big.md")
    assert "## Next\n\nwrite tests" in note and "feat/x" in note and "https://github.com/o/r/pull/7" in note
    assert "Do NOT start over" in r["brief"] and r["note"] in r["brief"] and "Build the rotation tool" in r["brief"]
    # the relief starts side jobs headless and archives itself when done (fieldkit/lifecycle)
    assert "fieldkit task start" in r["brief"] and "archive_session \"self\"" in r["brief"]
    assert "PLAN: phase 3. X: open R2" in r["brief"] and "PLAN: phase 3. X: open R2" not in note
    assert Path(r["launch_brief"]).read_text(encoding="utf-8") == r["brief"] and r["launch_brief"] in note   # kept once
    h = (tmp_path / "rot" / "handovers.jsonl").read_text(encoding="utf-8")
    assert json.loads(h)["plan_written"] is True


def test_handover_never_creates_a_missing_plan(tmp_path):
    p = monster(tmp_path)
    r = rotate.handover(p, "t", "n", done="d")
    assert not r["plan_written"] and not (tmp_path / "coord" / "PLAN.md").exists() and Path(r["note"]).is_file()
    assert rotate.main(["handover", "--transcript", str(p), "--title", "t", "--next", "n", "--done", "d"]) == 1


def test_durable_handoff_preserves_current_complete_scope_and_ci(tmp_path):
    import hashlib

    transcript = monster(tmp_path)
    plan = tmp_path / "approved.md"
    approved = b"# Approved Fieldkit plan\n\nWork only in Fieldkit.\n\nKeep the complete checklist.\n"
    plan.write_bytes(approved)
    result = rotate.handover(transcript, "job", "watch CI", "changes pushed", job_id="work-123",
                             plan_file=plan, ci_runs=[654], now=1_800_000_000)
    plan.write_text("later changes", encoding="utf-8")
    assert Path(result["scope_plan"]).read_bytes() == approved
    assert result["plan_sha256"] == hashlib.sha256(approved).hexdigest()
    assert "Outstanding CI run IDs: 654" in result["brief"]
    assert "original task" not in result["brief"] and result["scope_plan"] in result["brief"]
    assert json.loads((tmp_path / "rot" / "handovers.jsonl").read_text(encoding="utf-8"))["job_id"] == "work-123"


def test_scoped_takeover_claims_one_successor_and_keeps_pending_ci(tmp_path, capsys):
    from concurrent.futures import ThreadPoolExecutor

    transcript = monster(tmp_path)
    plan = tmp_path / "approved.md"
    plan.write_text("# Approved plan\n\nOnly Fieldkit.\n", encoding="utf-8")
    first = rotate.handover(transcript, "scope", "follow CI", "changes pushed", job_id="scoped",
                            plan_file=plan, ci_runs=[123])
    second = rotate.handover(transcript, "scope", "follow CI", "changes pushed", job_id="scoped",
                             plan_file=plan, ci_runs=[456])
    assert first["note"] != second["note"] and "rotate takeover" in second["brief"]
    assert rotate.takeover("scoped")["successor"] is None
    with pytest.raises(ValueError, match="superseded"):
        rotate.takeover("scoped", first["note"], "old-start")

    def claim(session):
        try:
            return rotate.takeover("scoped", second["note"], session)["successor"]
        except ValueError as exc:
            assert "already accepted" in str(exc)
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        claimed = [s for s in pool.map(claim, ["candidate-a", "candidate-b"]) if s]
    assert len(claimed) == 1 and claim(claimed[0]) == claimed[0]
    assert rotate.main(["takeover", "--job-id", "scoped", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["successor"] == claimed[0] and report["ci_runs"] == [456]
    assert report["branch"] == "feat/x" and report["plan_sha256"] == second["plan_sha256"]
    with pytest.raises(ValueError, match="held by session"):
        rotate.handover(transcript, "scope", "follow CI", "changes pushed", job_id="scoped", plan_file=plan)
    Path(second["scope_plan"]).write_text("tampered", encoding="utf-8")
    with pytest.raises(ValueError, match="recorded digest"):
        rotate.takeover("scoped", second["note"], claimed[0])
    plan.write_text("# Next approved plan\n\nOnly Fieldkit.\n", encoding="utf-8")
    successor_transcript = monster(tmp_path, name=claimed[0])
    rotate.handover(successor_transcript, "scope", "follow CI", "changes pushed", job_id="scoped", plan_file=plan)
    assert rotate.takeover("scoped")["successor"] is None


def test_scoped_launch_is_dispatched_once(tmp_path):
    from fieldkit.tokens import budget as token_budget

    plan = tmp_path / "approved.md"
    plan.write_text("# Fieldkit only\n", encoding="utf-8")
    result = rotate.handover(monster(tmp_path), "scope", "follow CI", "changes pushed",
                             job_id="launch-once", plan_file=plan, ci_runs=[546])
    sent = []

    def send(message):
        sent.append(message)
        return "zero"

    first = token_budget.start_successor(result["launch_brief"], "scope", "session", send=send)
    second = token_budget.start_successor(result["launch_brief"], "scope", "session", send=send)
    assert first["step"] == "zero" and second["step"] == "already-requested"
    assert len(sent) == 1
    assert rotate.takeover("launch-once", result["note"], "successor")["ci_runs"] == [546]


def test_the_self_path_leaves_the_launch_to_start_session(tmp_path):
    """Antigravity 4bc0670a, 2026-12-17: `rotate successor` reserved the launch and then told the session to run
    `antigravity start-session --brief`, whose own reservation failed: ALREADY LAUNCHED, no sidebar tab, locked."""
    from fieldkit.tokens import budget as token_budget

    plan = tmp_path / "approved.md"
    plan.write_text("# Fieldkit only\n", encoding="utf-8")
    result = rotate.handover(monster(tmp_path), "scope", "follow CI", "changes pushed",
                             job_id="self-path", plan_file=plan)
    told = token_budget.start_successor(result["launch_brief"], "scope", "user")
    assert told["step"] == "self"
    assert rotate.reserve_launch("self-path", result["note"]) is True     # the real launcher can still reserve
    assert rotate.reserve_launch("self-path", result["note"]) is False    # and only once


# ---------------------------------------------------------------- finished side sessions

def test_finished_needs_end_turn_idle_and_no_open_pr(tmp_path):
    old = "2026-10-26T08:00:00Z"
    now = rotate._ago_h(old, 0) * -3600 + 3 * 3600                # three hours after the last line
    ad = [sc.ClaudeCode(tmp_path / "projects")]
    write(tmp_path / "projects" / "proj" / "done.jsonl", [line(mid="a", read=10, ts=old)])
    write(tmp_path / "projects" / "proj" / "busy.jsonl", [line(mid="b", read=10, ts=old, stop="tool_use")])
    write(tmp_path / "projects" / "proj" / "fresh.jsonl",
          [line(mid="c", read=10, ts="2026-10-26T10:59:00Z")])
    monster(tmp_path, ts=old, name="pr")
    for f in (tmp_path / "projects" / "proj").glob("*.jsonl"):
        os.utime(f, (now - 60, now - 60))
    done, held = rotate.finished(hours=24, cfg=CFG, now=now, adapters=ad)
    assert [r["session"] for r in done] == ["done"]
    why = {r["session"]: " ".join(r["held_by"]) for r in held}
    assert "did not end its turn" in why["busy"] and "active" in why["fresh"] and "not checked" in why["pr"]
    done, held = rotate.finished(hours=24, use_gh=True, cfg=CFG, now=now, adapters=ad, gh=lambda u: "MERGED")
    assert sorted(r["session"] for r in done) == ["done", "pr"]
    done, held = rotate.finished(hours=24, use_gh=True, cfg=CFG, now=now, adapters=ad, gh=lambda u: "OPEN",
                                 exclude=("done",))
    assert done == [] and "open PR" in " ".join(next(r for r in held if r["session"] == "pr")["held_by"])


def test_pr_state_from_gh():
    class R:
        returncode, stdout = 0, "MERGED\n"
    assert rotate.pr_state("u", run=lambda *a, **k: R()) == "MERGED"
    R.returncode = 1
    assert rotate.pr_state("u", run=lambda *a, **k: R()) is None


# ---------------------------------------------------------------- autopilot: the job's session rotates

@pytest.fixture()
def ap(tmp_path, monkeypatch):
    st = tmp_path / "ap"
    st.mkdir()
    monkeypatch.setattr(hardlines, "STATE", st)
    monkeypatch.setattr(hardlines, "STOP_FILE", st / "STOP")
    monkeypatch.setattr(inbox, "INBOX", st / "inbox")
    return st


def test_budget_hook_denies_all_but_the_checkpoint_over_the_rotate_line(tmp_path, ap):
    jd = tmp_path / "job"
    budget.start(jd, budget.merge(None))
    p = monster(tmp_path)
    why = budget.hook_pre(jd, "Bash", {"command": "make"}, transcript=str(p))
    assert why.startswith("SESSION ROTATION") and "HANDOFF.md" in why
    assert budget.hook_pre(jd, "Write", {"file_path": str(jd / "HANDOFF.md")}, transcript=str(p)) is None
    assert budget.hook_pre(jd, "Bash", {"command": "git commit -m wip"}, transcript=str(p)) is None
    m = json.loads((jd / "meter.json").read_text(encoding="utf-8"))
    assert m["exhausted"] == "rotate"
    assert budget.classify({"rc": 0, "result": {"is_error": False, "result": "ok"}}, m)[0] == "rotate"


def test_budget_hook_lets_a_small_session_work(tmp_path, ap):
    jd = tmp_path / "job"
    budget.start(jd, budget.merge(None))
    p = monster(tmp_path, read=10_000)
    assert budget.hook_pre(jd, "Bash", {"command": "make"}, transcript=str(p)) is None


def fake_claude(jd, ends):
    seen = []

    def claude(prompt, cwd=None, max_turns=None, timeout=None, env_extra=None, resume=None, model=None):
        seen.append({"prompt": prompt, "resume": resume})
        end = ends[len(seen) - 1]
        if end == "rotate":
            m = json.loads((jd / "meter.json").read_text(encoding="utf-8"))
            m.update(exhausted="rotate", rotate_why="context per call 400k >= ROTATE 150k")
            (jd / "meter.json").write_text(json.dumps(m), encoding="utf-8")
        return {"rc": 0, "seconds": 1, "result": {"is_error": False, "result": "ended", "session_id": "S1",
                                                  "num_turns": 3, "subtype": "success"}}
    return claude, seen


def test_job_restarts_a_rotated_session_from_the_checkpoint_never_resumes_it(tmp_path, ap):
    jd = tmp_path / "job"
    claude, seen = fake_claude(jd, ["rotate", "success"])
    out = job._run_job(jd, "BRIEF", tmp_path, claude=claude, say=lambda m: None, max_rotations=5)
    assert out["status"] == "done"
    assert seen[1]["resume"] is None and "Do NOT start over" in seen[1]["prompt"]
    cp = checkpoint.load(jd)
    assert [a["end"] for a in cp["attempts"]] == ["rotate", "success"] and cp["rotations"] == 1
    assert "rotate_next" not in cp


def test_job_past_max_rotations_goes_to_the_inbox(tmp_path, ap):
    jd = tmp_path / "job"
    claude, seen = fake_claude(jd, ["rotate", "rotate", "rotate"])
    added = []
    out = job._run_job(jd, "BRIEF", tmp_path, claude=claude, say=lambda m: None, max_rotations=1,
                       inbox_add=lambda *a, **k: added.append(a))
    assert out["rc"] == budget.EXIT_PAUSED and out["why"] == "rotate x2" and len(seen) == 2
    assert "rotated 2 times" in added[0][0]


# ---------------------------------------------------------------- CLI

def test_cli_check_exit_codes_and_log(tmp_path, capsys, monkeypatch):
    p = monster(tmp_path)
    monkeypatch.setattr(sc, "adapters_for", lambda s: [sc.ClaudeCode(tmp_path / "projects")])
    assert rotate.main(["check", "--hours", "1"]) == 2
    assert "1 ROTATE" in capsys.readouterr().out
    assert rotate.main(["check", "--session", "nope"]) == 3
    q = monster(tmp_path, read=130_000, name="w")
    assert rotate.main(["check", "--session", str(q), "--json"]) == 1
    assert json.loads(capsys.readouterr().out)[0]["level"] == "WARN"
    assert rotate.main(["log", "1"]) == 0 and '"WARN"' in capsys.readouterr().out
    assert rotate.main(["doctor"]) in (0, 1)


def test_fieldkit_cli_dispatches(tmp_path, capsys, monkeypatch):
    from fieldkit import cli
    monkeypatch.setattr(sc, "adapters_for", lambda s: [sc.ClaudeCode(tmp_path / "projects")])
    monster(tmp_path)
    assert cli.main(["rotate", "check", "--hours", "1"]) == 2
    assert cli.main(["session-cost", "--doctor"]) == 0
    assert cli.main(["token-audit", "--doctor"]) in (0, 1)


# ---------------------------------------------------------------- the old local cards do not break the registry

def test_a_moved_local_kit_card_is_superseded_not_a_duplicate(tmp_path, monkeypatch):
    from fieldkit.desk import registry
    local = tmp_path / "tools.yaml"
    local.write_text("tools:\n"
                     "- {id: trim, title: old, path: '${FIELDKIT}/local/kits/TokenAudit/trim.py'}\n"
                     "- {id: my-own, title: mine, path: '${FIELDKIT}/local/kits/Mine/mine.py'}\n", encoding="utf-8")
    monkeypatch.setattr(registry, "LOCAL_REGISTRY", local)
    monkeypatch.setattr(registry, "SUPERSEDED", set())
    tools = registry.load()
    paths = [str(t["path"]).replace("\\", "/") for t in tools if t["id"] == "trim"]
    assert len(paths) == 1 and paths[0].endswith("fieldkit/tokens/trim.py")
    assert registry.SUPERSEDED == {"trim"} and any(t["id"] == "my-own" for t in tools)
    local.write_text("tools:\n- {id: rotate, title: clash, path: '${FIELDKIT}/elsewhere/rotate.py'}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        registry.load()                                            # anything else is still a duplicate


def test_room_hook_prints_the_rotation_line_at_a_prompt(tmp_path, monkeypatch, capsys):
    p = monster(tmp_path)
    monkeypatch.setattr(room, "unseen", lambda sid: [])
    monkeypatch.setattr(room, "context", lambda lines: "")
    monkeypatch.setattr(room, "_hog", lambda c, e, ctx: ctx)
    room.hook(io.StringIO(json.dumps(call(p, "UserPromptSubmit"))))
    out = json.loads(capsys.readouterr().out)
    assert "SESSION ROTATION" in out["hookSpecificOutput"]["additionalContext"]


def test_mid_turn_rotate_is_said_once_even_after_the_throttle(tmp_path):
    p = monster(tmp_path)
    t = time.time()
    assert rotate.hook_line(call(p, "PostToolUse"), "PostToolUse", now=t).startswith("SESSION ROTATION")
    assert rotate.hook_line(call(p, "PostToolUse"), "PostToolUse", now=t + 120) == ""


def test_facts_ignore_sidechain_lines_in_the_main_transcript(tmp_path):
    p = monster(tmp_path)
    write(p, [{**line(mid="sc", read=10), "isSidechain": True, "cwd": "C:/elsewhere", "gitBranch": "other"}],
          mode="a")
    r = rotate.measure(sc.ClaudeCode(tmp_path / "projects"), p)
    assert (r["cwd"], r["branch"]) == ("C:/work/repo", "feat/x")


# ---------------------------------------------------------------- R1: past ROTATE the session may only hand over

def _said(tmp_path, level, stem="s1"):
    d = tmp_path / "rot" / "said"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{stem}.json").write_text(json.dumps({"level": level, "t": 0}), encoding="utf-8")
    return str(tmp_path / f"{stem}.jsonl")


def pre(tp, tool, **ti):
    return {"transcript_path": tp, "tool_name": tool, "tool_input": ti, "hook_event_name": "PreToolUse"}


def test_stop_refuses_new_work_past_rotate(tmp_path):
    tp = _said(tmp_path, "ROTATE")
    assert rotate.stop_refusal(pre(tp, "Bash", command="python -m pytest tests")).startswith("SESSION ROTATION STOP")
    assert rotate.stop_refusal(pre(tp, "Edit", file_path="C:/r/fieldkit/core/x.py"))
    assert rotate.stop_refusal(pre(tp, "Write", file_path="C:/r/new.py"))


def test_stop_lets_the_handover_through(tmp_path):
    tp = _said(tmp_path, "ROTATE")
    for cmd in ("python -m fieldkit rotate handover --title x", "python -m fieldkit guard -- git commit -m x",
                "python -m fieldkit ship push", "git status", "gh pr create --title x"):
        assert rotate.stop_refusal(pre(tp, "Bash", command=cmd)) is None, cmd
    assert rotate.stop_refusal(pre(tp, "Write", file_path="C:/r/state/coordination/PLAN.md")) is None
    assert rotate.stop_refusal(pre(tp, "Edit", file_path="C:/r/HANDOFF.md")) is None
    assert rotate.stop_refusal(pre(tp, "Read", file_path="C:/r/HANDOFF.md")) is None


def test_stop_only_at_rotate_and_never_inside_a_job(tmp_path, monkeypatch):
    for level in ("OK", "WARN"):
        assert rotate.stop_refusal(pre(_said(tmp_path, level), "Bash", command="make")) is None
    none = pre(str(tmp_path / "none.jsonl"), "Bash", command="make")
    assert "unknown state" in rotate.stop_refusal(none)                                              # no mark: fails closed
    assert rotate.stop_refusal(pre(str(tmp_path / "none.jsonl"), "Bash", command="python -m fieldkit rotate check")) is None
    tp = _said(tmp_path, "ROTATE")
    monkeypatch.setenv("FIELDKIT_JOB_DIR", str(tmp_path))
    assert rotate.stop_refusal(pre(tp, "Bash", command="make")) is None


def test_toolrouter_hook_denies_past_rotate(tmp_path, capsys):
    from fieldkit.autopilot import toolrouter
    tp = _said(tmp_path, "ROTATE")
    toolrouter.hook(io.StringIO(json.dumps(pre(tp, "Bash", command="echo new work"))))
    out = json.loads(capsys.readouterr().out)
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "ROTATION STOP" in out["hookSpecificOutput"]["permissionDecisionReason"]


def test_check_skips_a_session_the_desktop_app_archived(tmp_path, monkeypatch):
    # C3/I6 (2026-10-28): the guard's preflight named the archived Zero 8dc32564 as ROTATE on every job, for hours
    monster(tmp_path, read=400_000, name="archived-zero")
    monster(tmp_path, read=10_000, name="live")
    ad = [sc.ClaudeCode(tmp_path / "projects")]
    rows = rotate.check(hours=1, adapters=ad, cfg=CFG, archived={"archived-zero"})
    assert [r["session"] for r in rows] == ["live"]
    monkeypatch.setattr(rotate, "archived_ids", lambda: {"archived-zero"})
    monkeypatch.setattr(sc, "adapters_for", lambda source: ad)
    assert [r["session"] for r in rotate.check(hours=1)] == ["live"]
    assert rotate.check(session="archived-zero", adapters=ad, cfg=CFG)[0]["level"] == "ROTATE"   # asked by name, still judged


def test_archived_ids_reads_the_desktop_records(tmp_path, monkeypatch):
    store = tmp_path / "app" / "claude-code-sessions" / "acct" / "org"
    store.mkdir(parents=True)
    (store / "local_a.json").write_text(json.dumps({"sessionId": "local_a", "cliSessionId": "cli-a",
                                                    "isArchived": True}), encoding="utf-8")
    (store / "local_b.json").write_text(json.dumps({"sessionId": "local_b", "cliSessionId": "cli-b"}),
                                        encoding="utf-8")
    monkeypatch.setenv("FIELDKIT_CLAUDE_APP_DIRS", str(tmp_path / "app"))
    assert rotate.archived_ids() == {"cli-a"}


# ---------------------------------------------------------------- owner 2026-11-09: the permanent Zero never rotates

def _zero_list(tmp_path, monkeypatch, stems):
    f = tmp_path / "pz.json"
    f.write_text(json.dumps({"transcripts": stems}), encoding="utf-8")
    monkeypatch.setenv("FIELDKIT_PERMANENT_ZERO", str(f))


def test_permanent_zero_is_exempt_only_by_listed_stem(tmp_path, monkeypatch):
    _zero_list(tmp_path, monkeypatch, ["zero1"])
    tp0 = _said(tmp_path, "ROTATE", stem="zero1")
    tp1 = _said(tmp_path, "ROTATE", stem="other")
    assert rotate.stop_refusal(pre(tp0, "Bash", command="python -m pytest tests")) is None
    assert rotate.stop_refusal(pre(tp1, "Bash", command="python -m pytest tests")).startswith("SESSION ROTATION STOP")


def test_permanent_zero_gets_no_rotate_line_others_do(tmp_path, monkeypatch):
    _zero_list(tmp_path, monkeypatch, ["zero"])
    monkeypatch.setattr(rotate, "config", lambda: {**CFG, "hook_every_s": 0})
    for name, want in (("zero", False), ("other", True)):
        tp = monster(tmp_path, name=name)
        out = rotate.hook_line({"transcript_path": str(tp)}, "UserPromptSubmit")
        assert ("ROTATE" in out) is want, (name, out)


def test_permanent_zero_stop_hook_never_blocks(tmp_path, monkeypatch, capsys):
    import io
    _zero_list(tmp_path, monkeypatch, ["zero"])
    called = []
    for name in ("zero", "other"):
        tp = monster(tmp_path, name=name)
        rotate.stop_hook(io.StringIO(json.dumps({"transcript_path": str(tp)})),
                         state_fn=lambda u: called.append(name) or "OPEN", alive=lambda p: False)
    assert "zero" not in called


def test_shipped_permanent_zero_list_names_session_zero(monkeypatch):
    monkeypatch.delenv("FIELDKIT_PERMANENT_ZERO", raising=False)
    from fieldkit.tokens import rotate_stop
    assert rotate_stop.permanent_zero("407131e1-ce0d-40e5-bc4e-e373a9749717")
    assert not rotate_stop.permanent_zero("407131e1")


def test_the_session_that_is_zero_never_rotates_whoever_it_is(tmp_path, monkeypatch):
    # owner 2026-11-10: "Zero never rotates" - Zero moved to a new session, the fixed-id list did not follow it
    _zero_list(tmp_path, monkeypatch, ["someone-else"])
    coord = tmp_path / "coord"
    coord.mkdir()
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(coord))
    (coord / "NET.yaml").write_text("epoch: 43\nnet: open\nzero:\n  station: claude:64069804@h\n  machine: h\n"
                                    "  session: 64069804-71a9-4473-923f-4353c6a0b88f\n  name: command post\n", encoding="utf-8")
    zero, other = (_said(tmp_path, "ROTATE", stem=s) for s in ("64069804-71a9-4473-923f-4353c6a0b88f", "other"))
    assert rotate.stop_refusal(pre(zero, "Bash", command="python -m pytest tests")) is None
    assert rotate.stop_refusal(pre(other, "Bash", command="python -m pytest tests")).startswith("SESSION ROTATION STOP")


# ---------------------------------------------------------------- P24: no rotation without a report to Zero

def _open_net(tmp_path, monkeypatch):
    from fieldkit.zero import channels as ch, net as znet
    monkeypatch.setattr(znet, "machine", lambda: "HOSTA")
    monkeypatch.setattr(znet, "_key", lambda: None)
    monkeypatch.setattr(znet, "ingest_cable", lambda *a, **k: 0)
    (tmp_path / "coord").mkdir(exist_ok=True)

    class Quiet:
        name, mode = "fake", "push"

        def push(self, e, n):
            return []
    monkeypatch.setattr(ch, "default", lambda: [Quiet()])
    znet.open_net("claude:zzzzzzzz@HOSTA", now=1_800_000_000, env={}, channels=[Quiet()])
    return znet


def test_p24_handover_refuses_an_empty_done_or_next(tmp_path):
    p = monster(tmp_path)
    with pytest.raises(ValueError, match="Done and Next"):
        rotate.handover(p, "t", "n")
    with pytest.raises(ValueError, match="Done and Next"):
        rotate.handover(p, "t", "", done="d")
    assert not list((tmp_path / "coord").glob("rotate-*.md"))            # nothing written
    assert rotate.main(["handover", "--transcript", str(p), "--title", "t", "--next", "n"]) == 2


def test_p24_handover_sends_the_four_part_sitrep_to_zero(tmp_path, monkeypatch):
    znet = _open_net(tmp_path, monkeypatch)
    p = monster(tmp_path)
    r = rotate.handover(p, "job", "open the PR", done="wrote the module", not_verified="CI", now=1_800_000_100)
    assert r["report"]["sent"] and "reported to Zero" in r["report"]["why"]
    me = znet.hook_station("sess-big")
    sit = znet.load_stations()["stations"][me]["sitrep"]
    assert sit["done"] == "wrote the module" and sit["left"] == "open the PR" and "Build the rotation tool" in sit["started"]
    assert sit["now"].startswith("rotating") and not znet.sitrep_missing(sit)
    e = [x for _, x in znet.entries() if x["kind"] == "checkin" and x["from"] == me][-1]
    assert e["to"] == "claude:zzzzzzzz@HOSTA" and e["data"]["sitrep"]["done"] == "wrote the module"


def test_p24_handover_with_no_net_open_proceeds_and_says_so(tmp_path):
    p = monster(tmp_path)
    r = rotate.handover(p, "job", "next", done="done")
    assert not r["report"]["sent"] and "no net open" in r["report"]["why"] and Path(r["note"]).is_file()


def test_stop_measures_a_session_that_has_no_mark_yet(tmp_path, monkeypatch):
    """F12 (owner, 2026-12-06): a new session is measured, not blocked; a long one is still stopped; a long transcript
    nobody can read is still unknown."""
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "rot"))
    monkeypatch.delenv("FIELDKIT_ROTATE", raising=False)
    monkeypatch.delenv("FIELDKIT_JOB_DIR", raising=False)
    new = write(tmp_path / "projects" / "proj" / "new.jsonl", [line("user", message={"content": "hello"})])
    assert rotate.stop_refusal(pre(str(new), "Bash", command="make")) is None
    assert json.loads((tmp_path / "rot" / "said" / "new.json").read_text(encoding="utf-8"))["level"] == "OK"
    big = monster(tmp_path, read=1_900_000)
    assert "over the ROTATE line" in rotate.stop_refusal(pre(str(big), "Bash", command="make"))
    odd = tmp_path / "odd.jsonl"
    odd.write_text('{"other": "format"}\n' * 20_000, encoding="utf-8")
    assert "unknown state" in rotate.stop_refusal(pre(str(odd), "Bash", command="make"))


def test_a_damaged_mark_is_repaired_by_the_command_the_refusal_names(tmp_path, monkeypatch):
    p = monster(tmp_path, read=10_000, name="hurt-0001")
    mark = tmp_path / "rot" / "said" / "hurt-0001.json"
    ad = [sc.ClaudeCode(tmp_path / "projects")]
    monkeypatch.setattr(sc, "adapters_for", lambda source: ad)
    for damage in ("", '{"level": "O', "[]", '{"t": 1}'):
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.write_text(damage, encoding="utf-8")
        text = rotate.stop_refusal(pre(str(p), "Bash", command="make"))
        assert "fieldkit rotate check --session hurt-0001`" in text
        assert rotate.main(["check", "--session", "hurt-0001"]) == 0
        assert rotate.stop_refusal(pre(str(p), "Bash", command="make")) is None, damage
    kept = {"level": "WARN", "t": 5, "owner": True}
    rotate.rotate_stop.write_mark(mark, kept)
    rotate.main(["check", "--session", "hurt-0001"])
    assert json.loads(mark.read_text(encoding="utf-8")) == kept            # a good mark is the prompt hook's
    assert [f.name for f in mark.parent.iterdir()] == [mark.name]          # no temporary file is left


def test_stop_fails_closed_without_a_mark_and_blocks_every_tool_at_rotate(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "rot"))
    monkeypatch.delenv("FIELDKIT_ROTATE", raising=False)
    monkeypatch.delenv("FIELDKIT_JOB_DIR", raising=False)
    tp = str(tmp_path / "nomark.jsonl")                    # no mark file for this session: the state is unknown
    assert "unknown state" in rotate.stop_refusal(pre(tp, "Write", file_path="C:/r/new.py"))
    assert rotate.stop_refusal(pre(tp, "Read", file_path="C:/r/x.py"))
    assert rotate.stop_refusal(pre(tp, "Bash", command="python -m fieldkit rotate handover --title x")) is None
    bad = tmp_path / "rot" / "said"
    bad.mkdir(parents=True)
    (bad / "nomark.json").write_text("{not json", encoding="utf-8")
    assert rotate.stop_refusal(pre(tp, "Agent", prompt="x"))
    tp2 = _said(tmp_path, "ROTATE", "s2")
    for tool, ti in (("Read", {"file_path": "C:/r/x.py"}), ("Grep", {"pattern": "x"}), ("Agent", {"prompt": "x"})):
        assert rotate.stop_refusal(pre(tp2, tool, **ti)), tool
    assert rotate.stop_refusal(pre(tp2, "Bash", command="python -m fieldkit rotate handover --title x")) is None


def test_the_rotate_off_opt_out_is_logged(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "rot"))
    monkeypatch.setenv("FIELDKIT_ROTATE", "off")
    assert rotate.stop_refusal(pre("x.jsonl", "Read", file_path="a")) is None
    assert "FIELDKIT_ROTATE=off" in (tmp_path / "rot" / "optout.log").read_text(encoding="utf-8")


def test_handover_carries_the_session_mode(tmp_path, monkeypatch):
    from fieldkit.lifecycle import sessionmode
    from fieldkit import plan as harness_plan
    monkeypatch.setenv("FIELDKIT_MODE_DIR", str(tmp_path / "mode"))
    monkeypatch.setattr(harness_plan, "line", lambda *a, **k: "PLAN: x")
    p = monster(tmp_path)
    sessionmode.write("sess-big", "2")
    r = rotate.handover(p, "Rotation | job", "next", done="d", not_verified="n", now=1_800_000_000)
    assert r["session_mode"]["mode"] == "2" and r["session_mode"]["cap"] == 6
    assert "SESSION MODE" in r["brief"] and "--session-mode 2" in r["brief"]


def test_finished_accepts_a_source(tmp_path, monkeypatch):
    asked = []
    monkeypatch.setattr(sc, "adapters_for", lambda source: asked.append(source) or [sc.ClaudeCode(tmp_path)])
    assert rotate.finished(hours=24, cfg=CFG, source="antigravity") == ([], [])
    assert asked == ["antigravity"]


def test_stop_hook_names_its_error_on_stderr_and_still_exits_0(capsys, monkeypatch):
    """A swallowed error was invisible (main red 87f0819f: empty stdout, empty stderr); now stderr names it."""
    import io
    from fieldkit.tokens import rotate
    monkeypatch.setattr(rotate, "_in_background", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    assert rotate.stop_hook(io.StringIO('{"transcript_path": "x/s.jsonl"}')) == 0
    seen = capsys.readouterr()
    assert "boom" in seen.err and not seen.out.strip()


def test_a_cli_session_is_told_to_start_its_own_cli_never_the_desktop_calls():
    row = {"source": "claude-code", "entrypoint": "sdk-cli", "cwd": "X", "level": "ROTATE"}
    text = rotate.start_text(row)
    assert "fresh `claude` in X" in text and "archive_session" not in text and "start_session" not in text


def test_the_permanent_zero_gets_no_budget_line(tmp_path, monkeypatch):
    from fieldkit.tokens import budget as budget_lines
    _zero_list(tmp_path, monkeypatch, ["zero"])
    read = []
    monkeypatch.setattr(budget_lines, "lines", lambda row, tp, *_: read.append(Path(tp).stem) or "")
    for name in ("zero", "other"):
        rotate.hook_line({"transcript_path": str(monster(tmp_path, name=name))}, "UserPromptSubmit")
    assert read == ["other"]


def test_the_step_is_told_whose_turn_it_is(tmp_path, monkeypatch):
    from fieldkit.tokens import budget as budget_lines
    seen = []
    monkeypatch.setattr(rotate, "next_step", lambda row, tp, owner=None: seen.append(owner) or "ROTATE")
    monkeypatch.setattr(budget_lines, "handed_over", lambda sid: False)
    p = monster(tmp_path)
    for prompt in ("please go on", "<task-notification> done"):
        rotate.hook_line({"transcript_path": str(p), "prompt": prompt}, "UserPromptSubmit")
    assert seen == [True, False]
    mark = rotate.state_dir() / "said" / (p.stem + ".json")
    rotate.rotate_stop.write_mark(mark, {"level": "OK", "t": 0, "owner": True})
    rotate.hook_line({"transcript_path": str(p)}, "PostToolUse")          # mid-turn: the kind its prompt had
    assert seen == [True, False, True]


def test_a_caller_named_twice_is_nobody():
    one = {"CLAUDE_CODE_SESSION_ID": "a"}
    assert rotate.caller(one) == ("claude-code", "a") and rotate.caller({}) is None
    assert rotate.caller({**one, "CODEX_THREAD_ID": "b"}) is None


def test_only_two_low_calls_in_a_row_are_a_compaction():
    m = {"compactions": 0, "compact_at": 0, "context_last": 200_000}
    rotate._note_drop(m, 60_000)
    assert m["compactions"] == 0
    rotate._note_drop(m, 61_000)
    assert (m["compactions"], m["compact_at"]) == (1, 200_000)


def test_an_old_session_of_any_agent_is_not_looked_at(tmp_path):
    import types
    new, old = tmp_path / "new.db", tmp_path / "old.db"
    for f in (new, old):
        f.write_text("x", encoding="utf-8")
    now = time.time()
    os.utime(old, (now - 7200, now - 7200))
    a = types.SimpleNamespace(name="codex", sessions=lambda: [new, old])
    assert [p.name for _, p in rotate.sessions(1, [a], now)] == ["new.db"]


def test_a_handover_nobody_took_over_retires_nobody(tmp_path):
    import sqlite3
    from contextlib import closing
    d = rotate.state_dir()
    d.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(d / "takeovers.sqlite3")) as db:
        db.execute("CREATE TABLE takeover (note TEXT)")
        db.execute("INSERT INTO takeover VALUES ('n1')")
        db.commit()
    rows = [{"note": "n1", "session": "taken"}, {"note": "n2", "session": "waiting"}]
    (d / "handovers.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    assert rotate._taken_over_ids() == {"taken"}
