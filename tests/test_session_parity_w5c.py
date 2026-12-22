"""G17.29 wave 5, roundup and harvest: the Rust readers of gorilla-audit give the same answers as the old Python readers
(fieldkit/lifecycle/roundup.py, fieldkit/harvest), field by field, on synthetic fixtures (no owner data)."""
import importlib.util
import json
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "rust" / "gorilla-audit"


def _exe():
    spec = importlib.util.spec_from_file_location("parity_check", CRATE / "parity_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cands = [mod.binary()]
    try:
        from fieldkit.desk import audit
        cands += list(audit.binaries())
    except Exception:
        pass
    for c in cands:
        if c and subprocess.run([str(c), "help", "roundup"], capture_output=True, text=True).stdout.count("roundup sitreps"):
            return Path(c)
    return None


EXE = _exe()
pytestmark = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit with the wave-5 roundup and harvest verbs is not here (fieldkit emerge run gorilla-audit)")


def rust(*args):
    r = subprocess.run([str(EXE), *map(str, args)], capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout.replace("\r\n", "\n"), r.stderr


NOW = 1_766_500_000.0
ROWS = [
    {"id": "local_abcdef0123456789", "provider": "claude-code", "title": "Port the parser", "archived": False, "cwd": "/srv/demo/app",
     "last": NOW - 7200, "parent": "", "prs": [{"url": "https://github.com/x/y/pull/12", "state": "open"}, {"url": "https://github.com/x/y/pull/13", "state": "merged"}],
     "calls": 41, "last_user": "  please port it  ", "last_report": "Done: A and B.\nLEFT: C and D, then the final check of every file. " * 3, "transcript": "/t/1.jsonl"},
    {"id": "codex:rollout-2026-12-20T10-00-00-abc123", "provider": "codex", "title": "Widgets \u00e9", "archived": False, "cwd": "/srv/demo/w",
     "last": NOW - 60, "parent": "", "prs": [], "calls": 0, "last_user": "", "last_report": "", "transcript": ""},
    {"id": "local_00000000ffffffff", "title": "(untitled)", "archived": False, "cwd": "", "last": 0, "parent": "", "prs": [], "calls": 3,
     "last_user": "x" * 400, "last_report": "r" * 2500, "transcript": ""},
]


def _write(tmp_path, name, obj):
    p = tmp_path / name
    p.write_text(json.dumps(obj), encoding="utf-8")
    return p


def test_sitreps_text_is_the_same(tmp_path):
    from fieldkit.lifecycle import roundup
    f = _write(tmp_path, "rows.json", ROWS)
    hidden = [{"id": "local_hidden1234567890abcdef", "state": "running", "idle_days": 9, "why": ["no window", "no remote control"]}]
    h = _write(tmp_path, "hidden.json", hidden)
    code, out, _ = rust("roundup", "sitreps", "--rows", f, "--hidden", h, "--now", NOW)
    want = roundup.hidden_section(hidden) + roundup.render(ROWS)
    assert code == 0
    body = out.split("NEXT:")[0]
    # the one line with the clock differs only in the stamp: compare everything else
    drop = lambda t: [x for x in t.splitlines() if not x.startswith("# Roundup of")]
    assert drop(body) == drop(want + "\n")
    assert out.splitlines()[-1] == f"NEXT: fieldkit roundup handover   ({len(ROWS)} sessions read, none woken)"


def test_sitreps_json_is_the_same_rows(tmp_path):
    f = _write(tmp_path, "rows.json", ROWS)
    code, out, _ = rust("roundup", "sitreps", "--rows", f, "--json")
    assert code == 0
    assert json.loads(out.split("\nNEXT:")[0]) == ROWS
    assert out.startswith("[\n {\n  \"id\": ")              # indent=1, as json.dumps(rows, indent=1)


def test_a_report_over_the_limit_is_shortened_the_same_way(tmp_path):
    from fieldkit.lifecycle import roundup
    words = " ".join(f"w{i}" for i in range(2600))
    long = [dict(ROWS[0], last_report=t) for t in (words, words + "\nROWS: G1.2=done\nbye", "x" * 90_000, "\u00e9 " * 2001 + "end")]
    code, out, _ = rust("roundup", "briefs", "--rows", _write(tmp_path, "rows.json", long), "--folder", "OUT", "--now", NOW)
    assert code == 0
    got = [b["text"] for b in json.loads(out)["briefs"]]
    assert got == [roundup.brief(r) for r in long]
    assert "w2599" in got[0] and "ROWS: G1.2=done" in got[1], "the end of a long report is kept"


def test_briefs_and_finisher_are_the_same(tmp_path):
    from fieldkit.lifecycle import roundup
    f = _write(tmp_path, "rows.json", ROWS)
    code, out, _ = rust("roundup", "briefs", "--rows", f, "--folder", "OUT", "--now", NOW)
    assert code == 0
    got = json.loads(out)
    names = []
    for i, r in enumerate(ROWS, 1):
        name = f"{i:02d}-{roundup._key(r)}.md"
        assert got["briefs"][i - 1] == {"name": name, "text": roundup.brief(r)}
        names.append(f"- [ ] {name}: {r['title']}")
    assert got["finisher"] == roundup.FINISHER.format(n=len(ROWS), folder="OUT", order="\n".join(names))


def test_retire_lists_the_idle_briefed_sessions(tmp_path):
    from fieldkit.lifecycle import roundup
    folder = tmp_path / "20261220-100000"
    folder.mkdir()
    for i, r in enumerate(ROWS[:2], 1):
        (folder / f"{i:02d}-{roundup._key(r)}.md").write_text("brief", encoding="utf-8")
    (folder / "ROUNDUP.md").write_text("x", encoding="utf-8")
    f = _write(tmp_path, "rows.json", ROWS)
    want, _ = roundup.retire(folder=folder, rows=ROWS, idle_minutes=30, now=NOW)
    code, out, _ = rust("roundup", "retire", "--rows", f, "--folder", folder, "--now", NOW, "--json")
    assert code == 0
    assert json.loads(out.splitlines()[0]) == [r["id"] for r in want] == [ROWS[0]["id"]]
    code, out, _ = rust("roundup", "retire", "--rows", f, "--folder", folder, "--now", NOW, "--idle", 1)
    assert [l for l in out.splitlines() if l.startswith("ready")] == [
        f"ready to archive: {r['id']}  {r['title']}" + ("" if r.get("provider", "claude-code") == "claude-code" else "  (close it in its own tool)")
        for r in roundup.retire(folder=folder, rows=ROWS, idle_minutes=1, now=NOW)[0]]
    state = tmp_path / "nofolder"
    state.mkdir()
    code, out, _ = rust("roundup", "retire", "--rows", f, "--state", state)
    assert code == 1 and "no handover folder" in out


def test_allow_line_is_the_same(tmp_path, monkeypatch):
    from fieldkit.lifecycle import roundup
    monkeypatch.setattr(roundup, "_allow_file", lambda: tmp_path / "allow.json")
    none_py = roundup.allow_line(NOW) or "no fan-out exception is active (owner: fieldkit roundup allow --up-chain --until today)"
    assert rust("roundup", "allow", "--state", tmp_path, "--now", NOW)[1].strip() == none_py
    for a in ({"up_chain": True, "scope": "today", "session": "", "until": NOW + 3600}, {"up_chain": True, "scope": "session", "session": "abc12345", "until": NOW + 7200},
              {"up_chain": True, "scope": "today", "until": NOW - 5}, {"up_chain": False, "until": NOW + 50}):
        (tmp_path / "allow.json").write_text(json.dumps(a), encoding="utf-8")
        want = roundup.allow_line(NOW) or none_py
        assert rust("roundup", "allow", "--state", tmp_path, "--now", NOW)[1].strip() == want


def test_transcript_facts_and_last_report_are_the_same(tmp_path):
    from fieldkit.lifecycle import roundup
    lines = [
        {"type": "user", "message": {"role": "user", "content": "Fix the thing please"}},
        {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "Working on it now, one moment while I look at the files."}, {"type": "tool_use", "name": "Bash", "input": {}}]}},
        {"type": "user", "isMeta": True, "message": {"role": "user", "content": "meta"}},
        {"type": "user", "message": {"role": "user", "content": "<system-reminder>x</system-reminder>"}},
        {"type": "assistant", "isSidechain": True, "message": {"content": [{"type": "text", "text": "a sidechain report that is long enough to count as a report"}]}},
        {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": "Now add the test"}]}},
        {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "tool_use", "name": "Edit", "input": {}}, {"type": "text", "text": "All done: the parser is ported and the test is added and passing."}]}},
    ]
    p = tmp_path / "t.jsonl"
    p.write_text("\n".join(json.dumps(x) for x in lines) + "\nnot json\n\n", encoding="utf-8")
    want = roundup.read_transcript(str(p))
    code, out, _ = rust("roundup", "transcript", p)
    assert code == 0 and json.loads(out) == want
    code, out, _ = rust("roundup", "last-report", p)
    assert json.loads(out) == roundup.last_report_any(p) == "All done: the parser is ported and the test is added and passing."
    codex = tmp_path / "rollout-1.jsonl"
    codex.write_text(json.dumps({"payload": {"type": "agent_message", "message": "The migration of the widgets is finished and verified."}}) + "\n"
                     + json.dumps({"payload": {"role": "assistant", "content": [{"type": "output_text", "text": "short"}]}}) + "\n", encoding="utf-8")
    assert json.loads(rust("roundup", "last-report", codex)[1]) == roundup.last_report_any(codex)
    (tmp_path / "rollout-1.report.md").write_text("  from the sidecar \n", encoding="utf-8")
    assert json.loads(rust("roundup", "last-report", codex)[1]) == roundup.last_report_any(codex) == "from the sidecar"
    assert json.loads(rust("roundup", "last-report", tmp_path / "missing.jsonl")[1]) == roundup.last_report_any(tmp_path / "missing.jsonl") == ""
    assert json.loads(rust("roundup", "transcript", tmp_path / "missing.jsonl")[1]) == roundup.read_transcript(str(tmp_path / "missing.jsonl"))


def test_station_and_send_target_are_the_same(tmp_path):
    from fieldkit.lifecycle import roundup
    stations = {"l15": {"host_session": "local_aaaaaaaa11111111"}, "vaio": {"host_session": "short"}, "mac": {"host_session": "local_bbbbbbbb22222222", "off": True}}
    st = _write(tmp_path, "st.json", stations)
    for target in ("local_aaaaaaaa11111111", "xx-local_aaaaaaaa11111111-yy", "short", "local_bbbbbbbb22222222", "nobody"):
        got = json.loads(rust("roundup", "station", target, "--stations", st, "--ups", "local_aaaaaaaa11111111,tiny")[1])
        assert got == {"station": roundup.station_of(target, stations), "line": roundup._fallback_line(target, stations),
                       "is_up": roundup._is_up(target, {"local_aaaaaaaa11111111", "tiny"})}
    for call in ({"tool_name": "mcp__ccd_session_mgmt__send_message", "tool_input": {"session_id": "local_1"}}, {"tool_name": "SendMessage", "tool_input": {"to": "peer"}},
                 {"tool_name": "Bash", "tool_input": {}}, {"tool_name": "SendMessage"}):
        c = _write(tmp_path, "c.json", call)
        assert json.loads(rust("roundup", "send-target", "--call", c)[1]) == list(roundup.send_target(call))


# ---------- harvest ----------

SECRETS = ("token ghp_" + "a" * 30 + " and --password hunter2 and API_KEY=abc123xyz and Authorization: Bearer abcdefgh12345678 and sk-" + "b" * 20
           + " and AKIA" + "C" * 16 + " end\nbearer 'quoted value' x\n" + "-----BEGIN RSA " + "PRIVATE KEY-----\nMIIabc\n-----END RSA " + "PRIVATE KEY----- tail")


def _events(path, fmt):
    from fieldkit.harvest import read
    return list(read.read(str(path), fmt))


def _rust_events(path, fmt):
    code, out, err = rust("harvest", "read", path, "--format", fmt)
    assert code in (0, 3), err
    return [json.loads(l) for l in out.splitlines() if l.strip()]


def test_read_claude_same_events_and_redaction(tmp_path):
    L = [{"sessionId": "s1", "timestamp": "2026-12-20T10:00:00Z", "cwd": "/srv/demo", "message": {"role": "user", "content": SECRETS}},
         {"sessionId": "s1", "timestamp": 1_766_200_000, "message": {"role": "assistant", "content": [
             {"type": "text", "text": "sure \u00e9"}, {"type": "tool_use", "name": "Bash", "input": {"command": "git status --token abc"}},
             {"type": "tool_use", "name": "Edit", "input": {"file_path": "/a/b.py", "old": "x"}},
             {"type": "tool_use", "name": "Read", "input": {"path": "/c.txt"}}, "junk"]}},
         {"timestamp": "1766200000000", "message": {"role": "user", "content": [{"type": "tool_result", "content": [{"type": "text", "text": "ok one"}, {"type": "text", "text": "ok two"}]}]}},
         {"no": "message"}, {"message": "str"}]
    p = tmp_path / "abc.jsonl"
    p.write_text("\n".join(json.dumps(x) for x in L) + "\nbroken\n", encoding="utf-8")
    want, got = _events(p, "claude-jsonl"), _rust_events(p, "claude-jsonl")
    assert got == want and len(want) == 6     # text, three tools, the result; the junk part is skipped
    assert "hunter2" not in json.dumps(got) and "[REDACTED]" in got[0]["text"]


def test_read_codex_same_events(tmp_path):
    L = [{"type": "session_meta", "payload": {"id": "sess-9"}},
         {"timestamp": "2026-12-20T10:00:00.5+01:00", "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "hello"}]}},
         {"timestamp": "2026-12-20 10:00:01", "payload": {"type": "function_call", "name": "shell", "arguments": json.dumps({"command": ["ls", "-la", 3]})}},
         {"payload": {"type": "function_call", "name": "apply_patch", "arguments": "not json"}},
         {"payload": {"type": "custom_tool_call", "name": "x", "input": {"a": "caf\u00e9"}}},
         {"payload": {"type": "function_call_output", "output": "done"}}, {"payload": {"type": "function_call_output", "output": {"k": "caf\u00e9"}}}]
    p = tmp_path / "rollout-2026.jsonl"
    p.write_text("\n".join(json.dumps(x) for x in L) + "\n", encoding="utf-8")
    assert _rust_events(p, "codex-rollout") == _events(p, "codex-rollout")
    assert len(_events(p, "codex-rollout")) == 6


def test_read_copilot_same_events(tmp_path):
    L = [{"type": "session.start", "data": {"sessionId": "cp-1", "context": {"cwd": "/srv/x"}}, "timestamp": "2026-12-20T10:00:00Z"},
         {"type": "user.message", "data": {"content": "do it"}, "timestamp": "2026-12-20T10:00:01Z"},
         {"type": "assistant.message", "data": {"content": ""}},
         {"type": "tool.execution_start", "data": {"toolName": "bash", "arguments": {"command": "ls"}}},
         {"type": "tool.execution_start", "data": {"toolName": "edit", "arguments": {"path": "/a", "file_path": "/b"}}},
         {"type": "tool.execution_complete", "data": {"result": {"content": "listing"}}}, {"type": "tool.execution_complete", "data": {"result": ["x", "\u00e9"]}},
         {"type": "session.error", "data": {"message": "boom"}}]
    d = tmp_path / "sess-dir"
    d.mkdir()
    p = d / "events.jsonl"
    p.write_text("\n".join(json.dumps(x) for x in L) + "\n", encoding="utf-8")
    assert _rust_events(p, "copilot-events") == _events(p, "copilot-events")
    assert len(_events(p, "copilot-events")) == 6     # the empty assistant message is skipped


def test_read_gemini_same_events(tmp_path):
    chat = {"sessionId": "g-1", "startTime": "2026-12-20T09:00:00Z", "messages": [
        {"type": "user", "content": "hi", "timestamp": "2026-12-20T09:00:01Z"},
        {"type": "gemini", "content": [{"text": "a"}, {"text": "b"}], "toolCalls": [
            {"name": "run_shell_command", "args": {"command": "ls"}, "resultDisplay": "out"},
            {"name": "read_file", "args": {"absolute_path": "/x", "path": "/y"}, "result": {"k": 1}}, {"name": "n"}]}, "junk"]}
    p = tmp_path / "session-1.json"
    p.write_text(json.dumps(chat), encoding="utf-8")
    assert _rust_events(p, "gemini-json") == _events(p, "gemini-json")
    logs = [{"sessionId": "g-2", "type": "user", "message": "typed", "timestamp": "2026-12-20T09:00:01Z"}, {"message": 5}, "x"]
    q = tmp_path / "logs.json"
    q.write_text(json.dumps(logs), encoding="utf-8")
    assert _rust_events(q, "gemini-json") == _events(q, "gemini-json") and len(_events(q, "gemini-json")) == 1
    bad = tmp_path / "bad.json"
    bad.write_text("{nope", encoding="utf-8")
    assert rust("harvest", "read", bad, "--format", "gemini-json")[0] == 3
    assert rust("harvest", "read", bad, "--format", "nope")[0] == 2


def test_long_text_is_cut_like_python(tmp_path):
    L = [{"sessionId": "s", "message": {"role": "user", "content": "x" * 70000 + "END"}},
         {"sessionId": "s", "message": {"role": "user", "content": [{"type": "tool_result", "content": "y" * 9000 + "TAIL"}]}}]
    p = tmp_path / "long.jsonl"
    p.write_text("\n".join(json.dumps(x) for x in L), encoding="utf-8")
    assert _rust_events(p, "claude-jsonl") == _events(p, "claude-jsonl")


INDEX = [
    {"id": "tools/a.py", "source": "tools", "language": "python", "lines": 20, "title": "Parse the widget log", "summary": "reads widget logs", "touches": ["network", "git"],
     "portable": True, "is_test": False, "functions": ["parse_log", "main"], "options": ["--json"]},
    {"id": "tools/test_a.py", "source": "tools", "language": "python", "lines": 5, "title": "", "summary": "", "touches": [], "portable": True, "is_test": True, "functions": [], "options": []},
    {"id": "ps/b.ps1", "source": "ps", "language": "powershell", "lines": 90, "title": "", "summary": "Widgets in the registry", "touches": ["registry", "admin", "services", "processes", "network"],
     "portable": False, "is_test": False, "functions": ["Get-Widget"], "options": ["-Name"]},
    {"id": "sh/c.sh", "source": "tools", "language": "", "lines": 3, "title": "Clean up", "summary": "", "touches": [], "portable": True, "is_test": False, "functions": [], "options": []},
]


@pytest.mark.parametrize("query,limit", [("widget log", 10), ("widgets registry", 1), ("clean", 10), ("zzz nothing", 10), ("a b", 10)])
def test_find_and_markdown_are_the_same(tmp_path, query, limit):
    from fieldkit.harvest import index
    f = _write(tmp_path, "index.json", INDEX)
    code, out, _ = rust("harvest", "find", f, *query.split(), "--limit", limit)
    assert code == 0 and json.loads(out) == index.find(INDEX, query, limit)
    code, out, _ = rust("harvest", "markdown", f)
    assert code == 0 and out == index.to_markdown(INDEX) + "\n"
