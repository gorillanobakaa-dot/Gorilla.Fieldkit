"""fieldkit teach asks the one session program and passes its answer on; what the program writes is compared with the
kept answers of the old reader in tests/test_session_parity_w5.py."""
import json
from types import SimpleNamespace

import pytest

from fieldkit import cli, teach
from fieldkit.desk import audit


@pytest.fixture
def program(monkeypatch):
    """A stand-in for the program: it notes what it was asked and gives the answer set in `says`."""
    asked = SimpleNamespace(argv=None, code=0, out='{"ok": true, "commands": 2, "failed": 1}\nNEXT: edit\n', err="")

    def run(argv, **_):
        asked.argv = argv
        return SimpleNamespace(returncode=asked.code, stdout=asked.out, stderr=asked.err)
    monkeypatch.setattr(audit, "ready", lambda: "ga")
    asked.run = run
    return asked


def test_every_option_reaches_the_program(program):
    d = teach.write("abc", "l.md", since="2026-10-14", tools=("Bash",), max_chars=20, title="T", run=program.run)
    assert d["ok"] and d["commands"] == 2
    assert program.argv == ["ga", "teach", "abc", "--out", "l.md", "--tools", "Bash", "--max-chars", "20",
                            "--since", "2026-10-14", "--title", "T", "--format", "json"]
    teach.propose("l.md", "d", name="n", run=program.run)
    assert program.argv == ["ga", "teach", "propose", "l.md", "--out", "d", "--name", "n", "--format", "json"]


def test_a_refusal_keeps_the_words_of_the_program(program):
    program.code, program.out = 1, "no transcript found for 'x' under ~/.claude/projects\n"
    assert teach.write("x", "l.md", run=program.run) == {"ok": False, "why": program.out.strip()}
    program.out, program.err = "", "--max-chars needs a number\n"
    assert teach.write("x", "l.md", run=program.run)["why"] == "--max-chars needs a number"


def test_without_the_program_it_is_refused_not_invented(monkeypatch):
    monkeypatch.setattr(audit, "ready", lambda: None)
    d = teach.write("x", "l.md", run=lambda *a, **k: pytest.fail("nothing to start"))
    assert not d["ok"] and "not on this computer" in d["why"]


@pytest.mark.parametrize("argv", [["teach", "x", "--out", "l.md"], ["teach", "propose", "l.md", "--out", "d"]])
def test_a_refused_command_ends_with_3_and_says_why(monkeypatch, capsys, argv):
    monkeypatch.setattr(teach, "_ask", lambda args, run=None: {"ok": False, "why": "no commands in it"})
    assert cli.main(argv) == 3
    assert "REFUSED: no commands in it" in capsys.readouterr().out
