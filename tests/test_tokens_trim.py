"""fieldkit trim: short output passes, long output is cut with its errors kept, the exit code is the command's."""
import os
import sys

import pytest

from fieldkit.tokens import trim


@pytest.fixture(autouse=True)
def logs(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_TRIM_DIR", str(tmp_path / "logs"))
    return tmp_path / "logs"


def test_short_output_is_untouched(logs):
    assert trim.trim("a\nb\n") == "a\nb\n"
    assert not logs.exists()


def test_long_output_keeps_errors_and_saves_the_whole(logs):
    lines = [f"line {i}" for i in range(2000)]
    lines[1000] = "FATAL disk full"
    raw = "\n".join(lines)
    out = trim.trim(raw)
    assert "FATAL disk full" in out and "elided" in out and "line 1999" in out
    assert len(out) < len(raw) / 5
    # it says exactly what it cut, and the one command that shows everything (unhobbling item 4)
    assert ("[trim: elided 1900 of 2000 lines from the middle (1899 output, 0 blank, 1 error); "
            "all of it: fieldkit trim show 000]") in out
    assert (logs / "000.log").read_text(encoding="utf-8") == raw


def test_hook_replaces_only_a_long_bash_result():
    long = "\n".join(f"line {i}" for i in range(2000))
    event = {"tool_name": "Bash", "tool_input": {"command": "git log"},
             "tool_response": {"stdout": long, "stderr": "", "interrupted": False, "isImage": False}}
    new = trim.hook(event)["hookSpecificOutput"]["updatedToolOutput"]
    assert "elided" in new["stdout"] and len(new["stdout"]) < len(long) and new["interrupted"] is False
    assert trim.hook({**event, "tool_input": {"command": "# trim:raw\ngit log"}}) is None
    assert trim.hook({**event, "tool_name": "Read"}) is None
    assert trim.hook({**event, "tool_response": {"stdout": "short", "stderr": ""}}) is None


def test_progress_and_repeats_fold():
    out = trim.clean("\x1b[32m10%\r100%\x1b[0m\nsame\nsame\nsame\nsame\n\n\n\nend\n")
    assert out == "100%\nsame  [x4]\n\nend\n"


def test_log_slots_are_reused_not_grown(logs):
    for i in range(5):
        trim.save_full(f"run {i}", keep=3)
    assert len(list(logs.glob("*.log"))) == 3


def test_oldest_slot_found_by_counter_not_by_file_times(logs):
    first = [trim.save_full(f"run {i}", keep=3) for i in range(3)]
    os.utime(first[0], (9e9, 9e9))  # slot 0 looks newest by time: the counter must still pick it
    assert trim.save_full("again", keep=3) == first[0]


def test_exit_code_and_both_streams_come_through(capsys):
    code = trim.main(["--", sys.executable, "-c",
                      "import sys; print('out'); print('err', file=sys.stderr); sys.exit(7)"])
    shown = capsys.readouterr().out
    assert code == 7 and "out" in shown and "err" in shown


def test_unknown_command_is_127(capsys):
    assert trim.main(["--", "no-such-program-fieldkit"]) == 127


def test_needs_a_file_or_a_command():
    with pytest.raises(SystemExit) as e:
        trim.main([])
    assert e.value.code == 2
