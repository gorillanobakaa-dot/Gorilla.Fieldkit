"""G19.132 (2026-12-30): a Claude Code hook stored as a command string costs two shell programs on every call. Stored as a
program and its argument list it costs none, and every reader of Fieldkit still finds it by the same text."""
import json
import sys

from fieldkit.autopilot import room
from fieldkit.hookd import hookline, switch

PY = sys.executable


def _data():
    line = f'"{PY}" -S "{switch.CLIENT}" fieldkit.autopilot.toolrouter --hook'
    return {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [
        {"type": "command", "command": line, "timeout": 15},
        {"type": "command", "command": "echo fieldkit | cat", "timeout": 5},              # only a shell can run this
        {"type": "command", "command": '"C:/not/there/python.exe" -m fieldkit.zero.anchor --hook'},
        {"type": "command", "command": f'"{PY}" -m somebody.elses.hook'}]}]}}, line


def test_a_fieldkit_hook_becomes_a_program_with_arguments_and_reads_as_the_same_line():
    data, line = _data()
    assert hookline.shellless(data) == 1
    first, pipe, gone, other = data["hooks"]["PreToolUse"][0]["hooks"]
    assert first["command"] == PY and first["args"] == ["-S", str(switch.CLIENT), "fieldkit.autopilot.toolrouter", "--hook"]
    assert hookline.line(first) == line and first["timeout"] == 15
    assert "args" not in pipe and "args" not in gone and "args" not in other   # a shell line, a missing program, not ours
    assert room._has(data["hooks"]["PreToolUse"], "fieldkit.autopilot.toolrouter")     # found as before
    assert switch.chosen_client(data) == switch.CLIENT


def test_the_undo_gives_back_the_same_settings():
    data, _line = _data()
    before = json.dumps(data)
    hookline.shellless(data)
    assert hookline.shelled(data) == 1 and json.dumps(data) == before


def test_a_line_only_a_shell_can_run_is_never_split():
    for bad in ("a | b", "a && b", "a > f", 'a "unclosed', "a $HOME", ""):
        assert hookline.split(bad) is None, bad
    assert hookline.split('"C:\\p y\\x.exe" -S "C:\\c\\client.py" mod --hook') == ["C:\\p y\\x.exe", "-S", "C:\\c\\client.py", "mod", "--hook"]


def test_the_switch_keeps_the_form_when_it_moves_a_hook(tmp_path):
    data, _line = _data()
    hookline.shellless(data)
    assert switch.convert_data(data, on=False) == 1                     # back to this copy's launcher
    first = data["hooks"]["PreToolUse"][0]["hooks"][0]
    assert first["command"] == PY and first["args"] == [str(switch.LAUNCH), "fieldkit.autopilot.toolrouter", "--hook"]


def test_noshell_is_refused_on_a_claude_code_version_it_was_not_proven_on(tmp_path, capsys):
    data, _line = _data()
    f = tmp_path / "settings.json"
    f.write_text(json.dumps(data), encoding="utf-8")
    assert switch.noshell(f, True, version=(2, 1, 353)) == 3 and json.loads(f.read_text(encoding="utf-8")) == data
    assert "nothing changed" in capsys.readouterr().out
    assert switch.noshell(f, True, version=hookline.PROVEN) == 0
    assert "args" in json.loads(f.read_text(encoding="utf-8"))["hooks"]["PreToolUse"][0]["hooks"][0]
    assert json.loads((tmp_path / "settings.json.before-noshell").read_text(encoding="utf-8")) == data     # the file before is kept
    assert switch.noshell(f, False) == 0 and json.loads(f.read_text(encoding="utf-8")) == data
    assert hookline.version_of("2.1.354 (Claude Code)") == (2, 1, 354) and not hookline.proven(None)
