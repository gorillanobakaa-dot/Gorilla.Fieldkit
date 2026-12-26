"""Every command's output fits one page, and nothing that must be seen is cut (owner, 2026-12-01)."""
import io
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from fieldkit import pager
from fieldkit.tokens import trim

MORE = re.compile(r"fieldkit trim show (\d+) --page 2")


def over_budget(out: str) -> str:
    """-> "" when the printed page is within the limit, else why not. Lines that must never be cut do not count."""
    lines = out.rstrip("\n").split("\n")
    if MORE.search(out):
        lines = lines[:-2]
    lines = [x for x in lines if x not in pager.must_keep(lines)]
    if len(lines) > pager.LINES + pager.SLACK:
        return f"{len(lines)} lines"
    chars = sum(len(x) + 1 for x in lines)
    return f"{chars} characters" if len(lines) > 1 and chars > pager.CHARS + 400 else ""


def test_a_failed_gate_and_its_fix_line_are_never_on_a_hidden_page():
    """2026-12-22: `fk preflight` printed "FAIL loop-gate" and its "FIX:" line on pages 2 and 3; a refused push took
    three more commands to understand."""
    hidden = ["  ok   gate-%d           1.0 s  fine" % i for i in range(60)]
    hidden[20] = "  FAIL loop-gate         3.1 s  no loop starts a program per item"
    hidden[21] = "         FIX: batch the items into one call (fieldkit many)"
    assert pager.must_keep(hidden) == [hidden[20], hidden[21]]
    assert pager.must_keep(["  FAILSAFE is on", "PREFIX: none", "a FAIL in the middle", "the FIX: later"]) == []


COMMANDS = [("fieldkit", ["--help"]), ("fieldkit", ["inbox", "--help"]), ("fieldkit", ["ship", "--help"]),
            ("fieldkit", ["size", "--help"]), ("fieldkit", ["review", "--help"]), ("fieldkit", ["inbox"]),
            ("fieldkit", ["cards", "list"]), ("fieldkit", ["tools", "list"]), ("fieldkit.aliases", []),
            ("fieldkit.aliases", ["--all"]), ("fieldkit.aliases", ["what", "send", "to", "github"]),
            ("fieldkit.aliases", ["man", "push"]), ("fieldkit.aliases", ["man"])]


@pytest.mark.parametrize("module,args", COMMANDS, ids=[" ".join([m, *a]) for m, a in COMMANDS])
def test_command_output_is_one_page(module, args, tmp_path):
    env = dict(os.environ, FIELDKIT_BUDGET="on", FIELDKIT_TRIM_DIR=str(tmp_path))
    r = subprocess.run([sys.executable, "-m", module, *args], capture_output=True, text=True, encoding="utf-8",
                       env=env, timeout=120, stdin=subprocess.DEVNULL, cwd=str(Path(__file__).resolve().parents[1]))
    assert r.stdout.strip(), r.stderr
    assert not over_budget(r.stdout), r.stdout


def test_the_check_can_fail():
    assert over_budget("x\n" * 100) and over_budget(("y" * 300 + "\n") * 10)


def _run(text, tty=False, key=lambda: "q", saved=None):
    real = io.StringIO()
    out = pager.Budget(real, tty, key=key, save=lambda t: (saved if saved is not None else []).append(t) or "7.log")
    out.write(text)
    out.close_page()
    return real.getvalue()


def test_without_a_terminal_page_one_the_command_for_page_two_and_nothing_lost():
    text = "".join(f"line {i}\n" for i in range(100)) + "NEXT: do this\nCopy this:\n  fk inbox\n"
    saved = []
    out = _run(text, saved=saved)
    assert "line 29\n" in out and "line 30\n" not in out
    assert "NEXT: do this" in out and "  fk inbox" in out and MORE.search(out).group(1) == "7"
    assert saved == [text]


def test_at_a_terminal_q_stops_and_enter_goes_on():
    text = "".join(f"line {i}\n" for i in range(70)) + "NEXT: z\n"
    stopped = _run(text, tty=True)
    assert "line 30\n" not in stopped and "NEXT: z" in stopped
    assert "line 69\n" in _run(text, tty=True, key=lambda: "\r")


def test_a_letter_that_does_nothing_says_so_and_turns_no_page():
    """Owner 2026-12-26: `a` at a page line turned the page without a word."""
    text = "".join(f"line {i}\n" for i in range(70)) + "NEXT: z\n"
    keys = iter(["a", "7", "q"])
    out = _run(text, tty=True, key=lambda: next(keys))
    assert "[a] does nothing here." in out and "[7] does nothing here." in out and "line 30\n" not in out
    assert "line 69\n" in _run(text, tty=True, key=lambda: "a"), "a key held down never hangs the page"


def test_json_and_machine_commands_stay_whole():
    text = '{\n' + '"a": 1,\n' * 100 + '}\n'
    assert _run(text) == text
    assert _run("[inbox]\n" * 100) != "[inbox]\n" * 100
    assert pager.whole_wanted(["inbox", "--json"]) and not pager.wanted(["completion"], io.StringIO(), {})
    assert not pager.wanted(["inbox"], io.StringIO(), {"FIELDKIT_BUDGET": "off"})


def test_page_two_of_a_saved_output(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FIELDKIT_TRIM_DIR", str(tmp_path))
    slot = Path(trim.save_full("".join(f"line {i}\n" for i in range(70)))).stem
    assert trim.main(["show", slot, "--page", "2"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("line 30\n") and f"fieldkit trim show {slot} --page 3" in out
    assert trim.main(["show", "99999"]) == 1
