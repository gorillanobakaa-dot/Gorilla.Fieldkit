"""An update writes the files a merge changed into the installed copy, not all 2,289 again (2026-12-30, G19.132)."""
import base64
import hashlib
import subprocess
import sys

import pytest

from fieldkit import proc as fkproc
from fieldkit.core import editable, wheelfiles, wheelswap


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t", *args], check=True,
                          capture_output=True, text=True).stdout.strip()


def _hash(data):
    return "sha256=" + base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()


FILES = {"fieldkit/__init__.py": b"", "fieldkit/cli.py": b"V = 1\n", "fieldkit/same.py": b"S = 1\n",
         "fieldkit/gone.py": b"G = 1\n", "fieldkit/tree.json": b"{}"}


class _World:
    def __init__(self, root):
        self.src, self.site = root / "src", root / "Lib" / "site-packages"
        self.info = self.site / "fieldkit-1.dist-info"
        for place in (self.src, self.site):
            for rel, data in FILES.items():
                (place / rel).parent.mkdir(parents=True, exist_ok=True)
                (place / rel).write_bytes(data)
        (self.src / "pyproject.toml").write_text("v = 1\n", encoding="utf-8")
        (self.src / ".gitignore").write_text("tree.json\n__pycache__/\n", encoding="utf-8")
        self.info.mkdir()
        old = [f"{n},{_hash(d)},{len(d)}" for n, d in FILES.items()]
        (self.info / "RECORD").write_text("\n".join([*old, "fieldkit/__pycache__/gone.cpython-312.pyc,,",
                                                     "../../Scripts/fk.exe,,", "fieldkit-1.dist-info/RECORD,,", ""]),
                                          encoding="utf-8")
        _git(self.src, "init", "-q")
        self.commit()
        self.have = {"source": str(self.src), "python": sys.executable, "commit": _git(self.src, "rev-parse", "HEAD"),
                     "loose": ["fieldkit/tree.json"]}

    def commit(self):
        _git(self.src, "add", "-A")
        _git(self.src, "commit", "-qm", "x")

    def write(self, rel, data):
        (self.src / rel).write_bytes(data)

    def update(self, run=fkproc.run, **have):
        return wheelfiles.update(self.src, {**self.have, **have}, site=self.site, run=run)

    def held(self):
        return {p.relative_to(self.site).as_posix(): p.read_bytes() for p in sorted((self.site / "fieldkit").rglob("*"))
                if p.is_file() and p.suffix != ".pyc"}

    def record(self):
        rows = (self.info / "RECORD").read_text(encoding="utf-8").splitlines()
        return {r.split(",")[0]: r.split(",")[1:] for r in rows}


@pytest.fixture
def world(tmp_path):
    return _World(tmp_path)


def test_the_changed_the_new_and_the_removed_file_and_nothing_else(world):
    world.write("fieldkit/cli.py", b"V = 2\n")
    world.write("fieldkit/new.py", b"N = 1\n")
    (world.src / "fieldkit" / "gone.py").unlink()
    world.commit()
    world.write("fieldkit/live.txt", b"not in a commit yet")
    world.write("fieldkit/tree.json", b'{"made": 1}')                  # git ignores it, the copy carries it
    before = (world.site / "fieldkit" / "same.py").stat().st_mtime_ns
    assert world.update() == ""
    want = {k: v for k, v in FILES.items() if k != "fieldkit/gone.py"}
    want.update({"fieldkit/cli.py": b"V = 2\n", "fieldkit/new.py": b"N = 1\n", "fieldkit/tree.json": b'{"made": 1}',
                 "fieldkit/live.txt": b"not in a commit yet"})
    assert world.held() == want
    assert (world.site / "fieldkit" / "same.py").stat().st_mtime_ns == before
    record = world.record()
    assert {n: r for n, r in record.items() if n.startswith("fieldkit/")} == {
        n: [_hash(d), str(len(d))] for n, d in want.items()}, "pip must be able to check and remove the copy later"
    assert "../../Scripts/fk.exe" in record and "fieldkit-1.dist-info/RECORD" in record
    assert [p.name for p in world.site.parent.iterdir()] == ["site-packages"]


def test_a_live_repair_that_was_taken_back_leaves_the_copy(world):
    (world.site / "fieldkit" / "cli.py").write_bytes(b"V = 'repair'\n")
    assert world.update(loose=["fieldkit/cli.py"]) == "" and world.held() == FILES


def test_new_files_that_do_not_start_never_reach_the_copy(world):
    world.write("fieldkit/cli.py", b"import nothing_of_that_name\n")
    assert world.update() == "the new files do not start"
    assert world.held() == FILES


def test_a_copy_that_does_not_start_afterwards_goes_back_whole(world):
    world.write("fieldkit/cli.py", b"V = 2\n")
    world.write("fieldkit/new.py", b"N = 1\n")
    (world.src / "fieldkit" / "gone.py").unlink()
    old, starts = (world.info / "RECORD").read_bytes(), []

    def run(argv, **kw):
        if argv[0] != "git":
            starts.append(argv[-1])
            return subprocess.CompletedProcess(argv, len(starts) - 1, "", "")
        return fkproc.run(argv, **kw)

    assert "the old ones are back" in world.update(run=run)
    assert starts == [str(world.src), str(world.site)]
    assert world.held() == FILES and (world.info / "RECORD").read_bytes() == old


@pytest.mark.parametrize("have, why", [
    ({"loose": None}, "the stamp does not say"), ({"commit": ""}, "the stamp does not say"),
    ({"source": "elsewhere"}, "another folder"), ({"python": "/other/python"}, "another folder"),
    ({"commit": "0" * 40}, "git diff gave no answer")])
def test_what_it_cannot_judge_is_left_to_pip(world, have, why):
    world.write("fieldkit/cli.py", b"V = 2\n")
    assert why in world.update(**have) and world.held() == FILES


def test_a_changed_packaging_file_is_left_to_pip(world):
    world.write("fieldkit/cli.py", b"V = 2\n")
    world.write("pyproject.toml", b"v = 2\n")
    assert world.update() == "a packaging file changed" and world.held() == FILES


def test_no_copy_here_is_said(world, tmp_path):
    assert wheelfiles.update(world.src, world.have, site=tmp_path / "none") == "no wheel is installed yet"


def test_the_stamp_names_what_differs_from_its_commit(world, tmp_path):
    world.write("fieldkit/cli.py", b"V = 2\n")
    world.write("fieldkit/new.py", b"N = 1\n")
    data = editable._write_stamp(world.src, tmp_path / "s.json", fkproc.run)
    assert data["loose"] == ["fieldkit/cli.py", "fieldkit/new.py", "fieldkit/tree.json"]
    assert editable.read_stamp(tmp_path / "s.json")["loose"] == data["loose"]


def test_python_with_and_without_a_window_is_one_python(tmp_path):
    a, b = str(tmp_path / "python.exe"), str(tmp_path / "pythonw.exe")
    assert wheelfiles.same_python(a, b) and not wheelfiles.same_python(a, str(tmp_path / "x" / "python.exe"))
    assert not wheelfiles.same_python(None, a)


@pytest.mark.parametrize("force, why, builds", [(False, "", 0), (False, "held", 1), (True, "", 1)])
def test_the_whole_build_only_when_the_files_alone_will_not_do(monkeypatch, tmp_path, force, why, builds):
    built, stamp = [], tmp_path / "s.json"
    stamp.write_text('{"commit": "abc"}', encoding="utf-8")
    monkeypatch.setattr(wheelfiles, "update", lambda src, have: why if have == {"commit": "abc"} else "another stamp")
    monkeypatch.setattr(wheelswap, "install", lambda src: built.append(src) or "")
    assert editable._put(["pip"], "src", fkproc.run, None, stamp, force).returncode == 0 and len(built) == builds
