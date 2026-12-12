"""The wheel carries every non-code file the checkout has (E10 test 1, 2026-12-11: a fresh install crashed on a missing
fieldkit/core/cmdtree.json because package-data listed only some globs)."""
import fnmatch
import glob
import importlib.util
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _tracked():
    out = subprocess.check_output(["git", "ls-files", "fieldkit"], cwd=ROOT, text=True)
    return [f for f in out.split("\n") if f and not f.endswith(".py")]


def test_package_data_globs_cover_every_tracked_data_file():
    """No build needed (tests are offline, setuptools may be absent): each tracked non-code file matches a glob."""
    globs = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["setuptools"]["package-data"]["fieldkit"]
    rel = [f[len("fieldkit/"):] for f in _tracked() if (ROOT / f).exists()]
    loose = [f for f in rel if not any(fnmatch.fnmatch(f, g.replace("**/", "*")) or fnmatch.fnmatch(f, g) for g in globs)]
    assert not loose, f"not in package-data: {loose[:10]} ({len(loose)} in all)"
    assert "core/cmdtree.json" not in rel  # generated at first use (G4), never committed


@pytest.mark.skipif(importlib.util.find_spec("setuptools") is None, reason="no setuptools here; the clean-install e2e builds the wheel")
def test_wheel_has_every_tracked_data_file(tmp_path):
    # tests are offline: no isolated build environment (it would fetch setuptools); the one already installed builds it
    r = subprocess.run([sys.executable, "-m", "pip", "wheel", ".", "--no-deps", "--no-build-isolation", "-q", "-w", str(tmp_path)],
                       cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0, ((r.stdout + r.stderr)[-1500:]).encode("ascii", "replace").decode()
    names = set(zipfile.ZipFile(glob.glob(str(tmp_path / "*.whl"))[0]).namelist())
    missing = [f for f in _tracked() if f not in names and (ROOT / f).exists()]
    assert not missing, f"not in the wheel: {missing[:10]} ({len(missing)} in all)"
    assert "fieldkit/desk/tools.yaml" in names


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


def test_a_wheel_finds_the_skills_through_its_install_stamp(tmp_path):
    """A wheel has no skills/ beside its package; the menu's list is made from the folder named in the stamp."""
    from fieldkit.desk import findlist
    src, site, prefix = tmp_path / "src", tmp_path / "site", tmp_path / "venv"
    (src / "skills").mkdir(parents=True)
    site.mkdir()
    prefix.mkdir()
    assert findlist.source_root(site, prefix) == site                       # no stamp: nothing better to use
    (prefix / "fieldkit-wheel.json").write_text('{"source": "%s"}' % src.as_posix(), encoding="utf-8")
    assert findlist.source_root(site, prefix) == src
    (site / "skills").mkdir()
    assert findlist.source_root(site, prefix) == site                       # a checkout is its own source
