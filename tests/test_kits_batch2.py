"""G11.36 batch 2: the script-folder kits (agent-sandbox, firefox-scripts, windows-diagnostics, fan-installer, gpnh-bench)."""
import subprocess
import sys
from pathlib import Path

import pytest

from fieldkit.kits import cli, scriptdir

ROOT = Path(__file__).resolve().parent.parent
NAMES = ["agent-sandbox", "firefox-scripts", "windows-diagnostics", "fan-installer", "gpnh-bench"]


def folder(name):
    return ROOT / "fieldkit" / "kits" / name.replace("-", "_")


def run(*args):
    return subprocess.run([sys.executable, "-m", "fieldkit", "kit", *args], capture_output=True, text=True,
                          cwd=ROOT, timeout=120)


@pytest.mark.parametrize("name", NAMES)
def test_each_kit_is_listed_and_lists_its_scripts(name):
    assert name in cli.KITS
    found = scriptdir.scripts(folder(name))
    assert found, name
    r = run(name)
    if name == "agent-sandbox" and sys.platform != "win32":      # a Windows Sandbox builder: honest on Linux
        assert r.returncode == 0 and "not-this-platform" in r.stdout
        return
    assert r.returncode == 0 and found[0] in r.stdout


def test_the_70_published_scripts_are_all_there():
    assert sum(len(scriptdir.scripts(folder(n))) for n in NAMES) == 70


def test_an_unknown_script_is_refused():
    assert run("gpnh-bench", "no-such-script").returncode == 2


def test_command_picks_the_runner_by_kind():
    assert scriptdir.command("a.py")[0] == sys.executable
    assert scriptdir.command("a.sh")[0] == "bash"
    assert scriptdir.command("a.txt") is None


def test_a_script_that_cannot_run_here_reports_not_this_platform(monkeypatch, capsys):
    monkeypatch.setattr(scriptdir, "command", lambda p: None)
    assert scriptdir.main(str(folder("gpnh-bench")), ["hotspot-monitor"]) == 0
    assert "not-this-platform" in capsys.readouterr().out


def test_no_personal_path_in_the_new_kits():
    from fieldkit.core import privacy
    for n in NAMES:
        assert not any(privacy.scan_path(folder(n)).values()), n


def test_scriptdir_menu_runs_picked_number_and_rejects_bad(tmp_path, monkeypatch):
    from fieldkit.kits import scriptdir
    (tmp_path / "a.py").write_text("print('a')")
    (tmp_path / "b.py").write_text("print('b')")
    names = scriptdir.scripts(str(tmp_path))
    ran = []
    monkeypatch.setattr(scriptdir, "main", lambda f, a, d="": ran.append(a) or 0)
    assert scriptdir.menu(str(tmp_path), names, read=lambda _p: "2") == 0
    assert ran == [["b.py"]]
    ran.clear()
    scriptdir.menu(str(tmp_path), names, read=lambda _p: "9")
    scriptdir.menu(str(tmp_path), names, read=lambda _p: "x")
    assert ran == []
