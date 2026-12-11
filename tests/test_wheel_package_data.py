"""The wheel carries every non-code file the checkout has (E10 test 1, 2026-12-11: a fresh install crashed on a missing
fieldkit/core/cmdtree.json because package-data listed only some globs)."""
import glob
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _tracked():
    out = subprocess.check_output(["git", "ls-files", "fieldkit"], cwd=ROOT, text=True)
    return [f for f in out.split("\n") if f and not f.endswith(".py")]


def test_wheel_has_every_tracked_data_file(tmp_path):
    subprocess.run([sys.executable, "-m", "pip", "wheel", ".", "--no-deps", "-q", "-w", str(tmp_path)], cwd=ROOT, check=True)
    names = set(zipfile.ZipFile(glob.glob(str(tmp_path / "*.whl"))[0]).namelist())
    missing = [f for f in _tracked() if f not in names and (ROOT / f).exists()]
    assert not missing, f"not in the wheel: {missing[:10]} ({len(missing)} in all)"
    assert "fieldkit/core/cmdtree.json" in names


def test_damaged_install_prints_one_line_not_a_traceback(monkeypatch, capsys):
    from fieldkit import cli
    gone = ROOT / "fieldkit" / "core" / "cmdtree.json"

    def boom(argv=None):
        raise FileNotFoundError(2, "No such file", str(gone))
    monkeypatch.setattr(cli, "_main", boom)
    monkeypatch.delenv("FIELDKIT_DEBUG", raising=False)
    assert cli.main([]) == 1
    err = capsys.readouterr().err
    assert "damaged" in err and "NEXT:" in err and "Traceback" not in err
