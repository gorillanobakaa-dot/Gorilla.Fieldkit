import subprocess
import sys

import pytest

from fieldkit import signin


def only(*names):
    return lambda p: f"/bin/{p}" if p in names else None


def test_list_marks_installed_and_missing():
    rows = signin.agents(only("codex"))
    assert [r["id"] for r in rows if r["found"]] == ["codex"]
    out = signin.render(rows)
    assert "installed" in out and "not installed" in out


def test_language_by_number_and_fallback():
    assert signin.words(2)["installed"] == "instalat"
    assert signin.words(1)["installed"] == "installed"
    with pytest.raises(ValueError):
        signin.words(99)


def test_pick_shows_command_and_runs_only_with_flag(capsys):
    calls = []
    assert signin.main(["2"], only("codex"), run=calls.append) == 0     # 2 = codex
    assert not calls and "codex login" in capsys.readouterr().out
    signin.main(["2", "--run"], only("codex"), run=lambda c: calls.append(c) or 0)
    assert calls == [["codex", "login"]]


def test_missing_agent_is_refused():
    assert signin.main(["1"], only("codex"), run=lambda c: 0) == 2


def test_command_is_wired():
    r = subprocess.run([sys.executable, "-m", "fieldkit", "signin"], capture_output=True, text=True)
    assert r.returncode == 0 and "fk signin" in r.stdout
