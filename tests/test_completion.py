"""Tab completion (I-42): from the command tree, in bash and PowerShell, installed once and never twice."""
import shutil
import subprocess

import pytest

from fieldkit import aliases as A, completion

NAMES = A.load(local="/nonexistent")[0]
TREE = {"v": {"ship": {"v": {}, "f": {"--auto": 0}, "c": ["push", "status"]}}, "f": {}, "c": []}


def c(*words):
    return completion.candidates(list(words), TREE, NAMES)


def test_candidates_come_from_the_names_and_the_tree():
    assert "push" in c("fk", "pu") and "man" in c("fk", "")
    assert c("fk", "push", "--a") == ["--auto"]
    assert c("fieldkit", "sh") == ["ship"] and c("C:/x/fieldkit.exe", "ship", "pu") == ["push"]
    assert "ship" in c("fk", "man", "sh") and c("fk", "nothing", "x") == []


def test_install_writes_both_scripts_and_each_profile_line_once(tmp_path):
    profile = tmp_path / "ps" / "profile.ps1"
    said = []
    for _ in range(2):
        completion.install(home=tmp_path, python="python", profiles=[(profile, ""), (None, "off")], out=said.append)
    assert (tmp_path / ".bashrc").read_text(encoding="utf-8").count(completion.MARK) == 1
    assert profile.read_text(encoding="utf-8").count(completion.MARK) == 1
    assert "off" in said and (tmp_path / ".fieldkit" / "completion" / "fk.ps1").is_file()


def test_a_utf16_profile_keeps_its_text(tmp_path):
    p = tmp_path / "p.ps1"
    p.write_text("$x = 1", encoding="utf-16")
    assert completion.add_line(p, ". y")
    assert p.read_text(encoding="utf-16").splitlines() == ["$x = 1", ". y"]


@pytest.mark.skipif(not shutil.which("bash") or __import__("os").name == "nt", reason="real bash on Linux")
def test_bash_really_completes(tmp_path):
    completion.install(home=tmp_path, profiles=[], out=lambda _: None)
    script = (tmp_path / ".fieldkit" / "completion" / "fk.bash").as_posix()
    r = subprocess.run(["bash", "--norc", "-c", f'. "{script}"; COMP_WORDS=(fk pus); COMP_CWORD=1; '
                        '_fieldkit_complete; echo "${COMPREPLY[@]}"'], capture_output=True, text=True, timeout=60)
    assert r.stdout.split() == ["push"], r.stderr
