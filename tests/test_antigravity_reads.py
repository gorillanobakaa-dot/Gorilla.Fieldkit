"""A5: an Antigravity session does not fill up with whole files, and its successor does not read them all again."""
from __future__ import annotations

import inspect
import json
from pathlib import Path

import pytest

from fieldkit import mcp
from fieldkit.antigravity import hooks, reads, session_start
from fieldkit.tokens import rotate, session_cost as sc


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    for name, folder in (("FIELDKIT_MODE_DIR", "mode"), ("FIELDKIT_ROTATE_DIR", "rotate"), ("FIELDKIT_COORDINATION_DIR", "coord"),
                         ("FIELDKIT_LIFECYCLE_DIR", "lc"), ("FIELDKIT_AGY_HOME", "home")):
        monkeypatch.setenv(name, str(tmp_path / folder))
    for name in ("FIELDKIT_ROTATE", "ANTIGRAVITY_CONVERSATION_ID", "FIELDKIT_WORK_ID", "FIELDKIT_WORK_PLAN"):
        monkeypatch.delenv(name, raising=False)


def _big(tmp_path, name="big.py"):
    f = tmp_path / name
    f.write_text("".join(f"def part_{i}():\n" + "    value = 'some text that fills the line'\n" * 9 for i in range(100)),
                 encoding="utf-8")
    return f


def _read(path, first=None, last=None, tool="read_file", key="Path"):
    args = {key: str(path)}
    if first:
        args.update(StartLine=first, EndLine=last)
    return {"conversationId": "c1", "toolCall": {"name": tool, "args": args}}


def test_a_large_read_is_answered_with_the_outline_and_a_narrow_one_passes(tmp_path):
    f = _big(tmp_path)
    for call in (_read(f), _read(f, 1, 800), _read(f, tool="view_file", key="AbsolutePath")):
        why = reads.refusal(call)
        assert why and "StartLine" in why and "1: def part_0():" in why and "991:" not in why[:200]
        assert len(why) < reads.LIMIT                          # the answer is smaller than what it replaces
    assert reads.refusal(_read(f, 401, 500)) is None           # every part of the file can be read
    assert reads.refusal(_read(f, 990, 1000)) is None
    assert reads.refusal({"toolCall": {"name": "edit_file", "args": {"Path": str(f)}}}) is None


def test_walking_through_a_file_in_pieces_is_refused_once(tmp_path):
    f = _big(tmp_path)
    other = _big(tmp_path, "other.py")
    answers = [reads.refusal(_read(f, i, i + 149)) for i in (1, 151, 301, 301, 451, 601)]
    assert [bool(a) for a in answers] == [False, False, True, False, False, False]
    assert "IN PIECES" in answers[2] and "--grep" in answers[2]
    assert reads.refusal(_read(other, 1, 150)) is None                        # another file has its own count
    assert reads.refusal({**_read(f, 1, 150), "conversationId": "c2"}) is None   # and so has another session


def test_small_missing_binary_and_long_line_files_pass(tmp_path):
    small = tmp_path / "small.py"
    small.write_text("x = 1\n", encoding="utf-8")
    binary = tmp_path / "a.png"
    binary.write_bytes(b"\x89PNG\0" + b"line\n" * 9000)
    minified = tmp_path / "min.js"
    minified.write_text("a" * 50_000 + "\n", encoding="utf-8")
    for f in (small, binary, minified, tmp_path / "none.py"):
        assert reads.refusal(_read(f)) is None
    assert reads.refusal({}) is None


def test_the_outline_lists_headings_and_stays_bounded():
    md = ["# Plan", "text", "## Part 3", "# not code"]
    assert reads.outline(md, "p.md") == ["1: # Plan", "3: ## Part 3", "4: # not code"]
    assert reads.outline(["pub async fn run() {", "    let x = 1;", "impl Foo for Bar {"], "a.rs") == [
        "1: pub async fn run() {", "3: impl Foo for Bar {"]
    rows = reads.outline([f"def f{i}():" for i in range(1000)], "a.py")
    assert len(rows) == reads.OUTLINE_ROWS and rows[-1].startswith("98")      # spread over the file, not only its top


def test_the_installed_guard_applies_the_limit(tmp_path):
    scope = {"__name__": "guard_under_test", "__file__": str(tmp_path / "guard.py")}
    text = hooks.GUARD_TEMPLATE.replace("__CONFIGURED_ROOT__", "None")
    exec(compile(text, "guard.py", "exec"), scope)            # noqa: S102 - the text Fieldkit installs
    scope["FIELDKIT"] = str(Path(__file__).resolve().parents[1])
    f = _big(tmp_path)
    decision, why = scope["toolroute"](_read(f))
    assert decision == "deny" and "READ TOO LARGE" in why
    assert scope["toolroute"](_read(f, 1, 50)) is None


def _transcript(home, conv, calls=()):
    tp = home / ".gemini" / "antigravity" / "brain" / conv / ".system_generated" / "logs" / "transcript.jsonl"
    tp.parent.mkdir(parents=True, exist_ok=True)
    rows = [{"type": "USER_INPUT", "text": "<USER_REQUEST>/goal Do it</USER_REQUEST>"},
            {"type": "PLANNER_RESPONSE", "model": "gemini-4-neon-medium", "input_tokens": 5_000, "cache_read_tokens": 1_000,
             "tool_calls": [{"name": "read_file", "args": {k: json.dumps(v) for k, v in c.items()}} for c in calls]}]
    tp.write_text("\n".join(map(json.dumps, rows)) + "\n", encoding="utf-8")
    return tp


def test_the_successor_gets_what_every_session_of_the_job_learned(tmp_path, monkeypatch):
    monkeypatch.setattr(sc, "ANTIGRAVITY_CONVERSATIONS", tmp_path / "home" / "none")
    plan = tmp_path / "plan.md"
    plan.write_text("# Plan\n", encoding="utf-8")
    one = _transcript(tmp_path / "home", "sess0001-aaaa", [{"Path": "C:/w/lib.rs", "StartLine": 10, "EndLine": 90}])
    first = rotate.handover(str(one), "Job", "Do B", done="Did A", job_id="read-job", plan_file=plan,
                            learned="lib.rs:10-90 fetch() retries twice")
    assert "lib.rs:10-90 fetch() retries twice" in first["brief"]
    assert "C:/w/lib.rs (10-90)" in first["brief"] and "FIRST ITEM OF Next ONLY" in first["brief"]
    assert "lib.rs:10-90 fetch() retries twice" in Path(first["note"]).read_text(encoding="utf-8")
    section = reads.brief_section(None, "dom.js:5 new", rotate._earlier_learned("read-job"))
    assert "[sess0001] lib.rs:10-90 fetch() retries twice" in section and "dom.js:5 new" in section
    assert rotate._earlier_learned("another-job") == []


def test_the_section_is_bounded():
    text = reads.brief_section(None, "x" * 50_000, [("s%d" % i, "y" * 9_000) for i in range(9)])
    assert len(text) < reads.LEARNED_CHARS + reads.EARLIER_ROWS * (reads.EARLIER_CHARS + 20) + 600


def test_the_mcp_tool_passes_on_what_was_learned(monkeypatch):
    tool = next(t for t in mcp.TOOLS if t["name"] == "antigravity_start_session")
    assert "learned" in tool["inputSchema"]["properties"]
    assert "learned" in inspect.signature(session_start.start_session).parameters


@pytest.fixture
def cannot_compact(monkeypatch):
    """This test is about the lock and the successor: the path for an application that cannot compact."""
    agents = rotate._surface_data()["agents"]
    monkeypatch.setitem(agents, "antigravity", {**agents["antigravity"], "compacts": False})
    monkeypatch.setitem(rotate.SOURCE_DEFAULTS, "antigravity",
                        {"ctx_warn": 350_000, "ctx_rotate": 400_000, "window": 1_000_000})


def test_the_rotate_order_asks_for_what_was_learned(tmp_path, cannot_compact):
    tp = _transcript(tmp_path / "home", "sess0002-bbbb")
    with open(tp, "a", encoding="utf-8") as f:
        f.write(json.dumps({"type": "PLANNER_RESPONSE", "input_tokens": 10_000, "cache_read_tokens": 5_000_000}) + "\n")
    w = hooks.context_status({"conversationId": "sess0002-bbbb", "transcriptPath": str(tp)}, home=tmp_path / "home")
    assert w["level"] == "ROTATE" and "`learned`" in w["system"] and "`learned`" in w["reason"]


def test_claude_read_guard(tmp_path, monkeypatch):
    """G13.4: Claude Code's Read of a large file gets the outline; a narrow range passes."""
    from fieldkit.antigravity import reads
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "rot"))
    f = tmp_path / "big.py"
    f.write_text("".join(f"def f{i}():\n    return {i}\n" for i in range(2000)), encoding="utf-8")
    full = {"tool_name": "Read", "session_id": "s1", "tool_input": {"file_path": str(f)}}
    why = reads.claude_refusal(full)
    assert why and "READ TOO LARGE" in why and "offset and limit" in why
    full["tool_input"].update(offset=1, limit=30)
    assert reads.claude_refusal(full) is None
    assert reads.claude_refusal({"tool_name": "Bash", "tool_input": {}}) is None
