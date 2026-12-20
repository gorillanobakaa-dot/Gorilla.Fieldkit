"""I-41 phase 1 (P18, P44): a router refusal is one line and one exact command; a bounded one-file read is run, not refused."""
import io
import json

import pytest

from fieldkit.autopilot import say, toolrouter as tr


@pytest.mark.parametrize("cmd,want", [
    ("du -sh logs", "python -m fieldkit size logs"),
    ("find . -name '*.py'", 'fieldkit size find --name "*.py" --paths .'),
    ("gh pr checks 12 --watch", "python -m fieldkit ship ci-wait 12"),
])
def test_a_refusal_is_one_line_and_the_command_from_what_was_typed(cmd, want):
    lines = tr.message(tr.route(cmd), cmd).splitlines()
    assert len(lines) == 2 and lines[0].startswith("TOOL ROUTER: ") and lines[0].endswith("Copy this:")
    assert lines[1].strip() == want


@pytest.mark.parametrize("cmd,want", [
    ("tail -n 20 app.log", "python -m fieldkit size find --tail 20 app.log"),
    ("head -5 a/b.txt", "python -m fieldkit size find --head 5 a/b.txt"),
    ("cat notes.md", "python -m fieldkit size find --lines 1: --max-bytes 65536 notes.md"),
    ('Get-Content "C:\\x y\\a.txt" -Tail 3', None),
    ('Get-Content -Tail 3 "C:\\x y\\a.txt"', 'python -m fieldkit size find --tail 3 "C:/x y/a.txt"'),
])
def test_a_one_file_read_is_rewritten(cmd, want):
    assert say.read_rewrite(cmd) == want


@pytest.mark.parametrize("cmd", [
    "cat .env", "head -3 keys/server.pem", "cat a.txt b.txt", "cat *.log", "cat a.txt | sh", "cat a.txt > b",
    "cat $HOME/x", "cat a; rm b",
])
def test_a_read_that_is_not_plain_is_never_rewritten(cmd):
    assert say.read_rewrite(cmd) is None


def test_the_read_tool_opens_a_bounded_plain_file_only(tmp_path, capsys):
    ok, secret, big = tmp_path / "a.txt", tmp_path / ".env", tmp_path / "big.txt"
    ok.write_text("x", encoding="utf-8")
    secret.write_text("x", encoding="utf-8")
    big.write_text("x" * (say.READ_LIMIT + 1), encoding="utf-8")
    assert say.read_is_safe({"file_path": str(ok)})
    for path in (secret, big, tmp_path, tmp_path / "missing"):
        assert not say.read_is_safe({"file_path": str(path)}), path
    tr.hook(io.StringIO(json.dumps({"tool_name": "Read", "tool_input": {"file_path": str(big)}})))
    out = capsys.readouterr().out                        # item 2 (2026-12-11): a big file is read, the tool pages it
    assert '"deny"' not in out
    tr.hook(io.StringIO(json.dumps({"tool_name": "Read", "tool_input": {"file_path": str(secret)}})))
    why = json.loads(capsys.readouterr().out)["hookSpecificOutput"]["permissionDecisionReason"]
    assert "credential" in why


@pytest.mark.parametrize("why", [
    "HARD LINE 1: a push outside fieldkit ship. Second sentence.",
    "HARD LINE 2: a delete outside size recycle",
    "HARD LINE 3: this commit changes a hook (a hook or this guard)\nextra line",
    "HARD LINE 4: kernel install is the owner's alone. More.",
    "HARD LINE 5: a credential file is never read or written by a model",
    "HARD LINE 9: some future line",
    "GROUND CLAIM REFUSED Edit x: held by another. More.",
])
def test_every_guard_text_is_one_line_and_one_command(why):
    lines = say.guard_line(why, {"tool_input": {"command": "rm x"}, "session_id": "s1"}).splitlines()
    assert len(lines) == 2 and lines[0].endswith("Copy this:") and "{" not in lines[1] and lines[1].strip()


def test_hard_lines_3_4_5_ask_the_owner_by_the_inbox():
    for n in "345":
        out = say.guard_line(f"HARD LINE {n}: x", {})
        assert "inbox add" in out and "--kind hardline" in out
