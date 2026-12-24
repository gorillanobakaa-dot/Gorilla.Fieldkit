"""I-41 phase 1 (P18, P44): a router refusal is one line and one exact command; a bounded one-file read is run, not refused."""
import io
import json
import os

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
    secret, big = tmp_path / ".env", tmp_path / "big.txt"
    secret.write_text("x", encoding="utf-8")
    big.write_text("x" * (256 * 1024 + 1), encoding="utf-8")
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


def test_an_account_file_is_closed_by_its_place_even_without_a_credential_word():
    assert say._secret("home/me/.claude.json") and say._secret("home/me/.codex/history.md")


def test_a_near_name_is_not_looked_for_in_a_parent_folder_outside_the_project(tmp_path):
    base = tmp_path / "a"
    base.mkdir()
    (tmp_path / "notes.md").write_text("x", encoding="utf-8")
    assert say.close_paths(str(base / "notes.md")) == []                 # `a` is in no project: its parent is not ours
    (base / ".git").mkdir()
    assert [os.path.basename(p) for p in say.close_paths(str(base / "notes.md"))] == ["notes.md"]
