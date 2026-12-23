"""The ready-made search programs that come with Fieldkit (fieldkit/desk/findbin.py)."""
import json
from types import SimpleNamespace

from fieldkit.desk import findbin


def test_the_programs_that_come_with_fieldkit_are_there_and_built_from_these_sources():
    known = findbin.manifest()
    assert known.get("source") == findbin.fingerprint(), (
        "rust/fieldkit-find changed: push the branch, then take its new programs with "
        "`fieldkit emerge run fieldkit-find-packaged` and commit them")
    assert sorted(known["files"]) == sorted(findbin.PROGRAMS)
    for name, digest in known["files"].items():
        assert findbin.sha256(findbin.FOLDER / name) == digest, name


def _copy(tmp_path):
    crate = tmp_path / findbin.CRATE
    (crate / "src").mkdir(parents=True)
    (crate / "Cargo.toml").write_text("[package]\n")
    (crate / "Cargo.lock").write_text("")
    (crate / "src" / "main.rs").write_bytes(b"fn main() {}\n")
    got = tmp_path / "got"
    for name in findbin.PROGRAMS:
        (got / name).parent.mkdir(parents=True)
        (got / name).write_bytes(name.encode())
    folder = tmp_path / "find_bin"
    assert findbin.store(got, folder, tmp_path)["ok"]
    return folder


def test_a_changed_program_or_changed_sources_are_not_used(tmp_path):
    folder, name = _copy(tmp_path), findbin.PROGRAMS[1]
    assert findbin.packaged(folder, tmp_path, name) == (folder / name, "")
    source = tmp_path / findbin.CRATE / "src" / "main.rs"
    source.write_bytes(b"fn main() {}\r\n")                                    # line endings do not count
    assert findbin.packaged(folder, tmp_path, name)[0] == folder / name
    source.write_bytes(b"fn main() { }\n")
    assert findbin.packaged(folder, tmp_path, name)[0] is None
    source.write_bytes(b"fn main() {}\n")
    assert findbin.packaged(folder, tmp_path, name)[0] == folder / name
    words = tmp_path / findbin.CRATE / "words.yaml"
    words.write_text("floor: 0.7\n")                                           # the data the program carries counts
    assert findbin.packaged(folder, tmp_path, name)[0] is None
    words.unlink()
    (folder / name).write_bytes(b"something else")
    path, why = findbin.packaged(folder, tmp_path, name)
    assert path is None and "damaged" in why


def test_one_program_for_each_kind_of_computer(tmp_path):
    assert findbin.here("win32", "AMD64") == "windows-x64/fieldkit-find.exe"
    assert findbin.here("linux", "x86_64") == "linux-x64/fieldkit-find"
    assert findbin.here("darwin", "x86_64") == "macos-x64/fieldkit-find"
    assert findbin.here("darwin", "arm64") == "macos-arm64/fieldkit-find"
    assert findbin.here("linux", "armv7l") == ""
    assert findbin.store(tmp_path, tmp_path / "to", tmp_path)["ok"] is False
    assert findbin.manifest(tmp_path / "absent") == {}


def test_a_run_that_is_still_going_is_waited_for_and_must_then_succeed(tmp_path, monkeypatch):
    asked, states = [], [("in_progress", ""), ("completed", "failure")]

    def run(command, **_):
        asked.append(command[2])
        if command[2] == "watch":
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        status, conclusion = states.pop(0)
        about = {"status": status, "conclusion": conclusion, "workflowName": "find-binaries", "url": "u", "headSha": "a"}
        return SimpleNamespace(returncode=0, stdout=json.dumps(about), stderr="")

    monkeypatch.setattr(findbin.fkproc, "run", run)
    got = findbin.fetch(run="1", src=str(tmp_path))
    assert asked == ["view", "watch", "view"]
    assert got["ok"] is False and "not a successful" in got["detail"]


def test_the_run_built_from_these_sources_is_found_without_its_number(tmp_path, monkeypatch):
    """main red 2026-12-22 (PR 2403): the sources changed, the ready programs did not; the repair wanted a run number."""
    runs = [{"databaseId": 5, "headSha": "other", "status": "completed", "conclusion": "success"},
            {"databaseId": 4, "headSha": "same", "status": "completed", "conclusion": "failure"},
            {"databaseId": 3, "headSha": "same", "status": "completed", "conclusion": "success"}]

    def run(cmd, input="", **_):
        if cmd[0] == "gh":
            return SimpleNamespace(returncode=0, stdout=json.dumps(runs), stderr="")
        said = ["aa tree 99" if line.split(":")[0] in ("HEAD", "same") else f"{line} missing" for line in input.splitlines()]
        return SimpleNamespace(returncode=0, stdout="\n".join(said), stderr="")

    monkeypatch.setattr(findbin.fkproc, "run", run)
    assert findbin.matching_run(tmp_path) == "3"
    runs[:] = runs[:2]
    got = findbin.fetch(src=str(tmp_path))
    assert got["ok"] is False and "push the branch" in got["detail"]


def test_a_wheel_without_the_rust_sources_still_uses_the_program_that_came_with_it(tmp_path):
    """E10 test 1 (2026-12-11): in a wheel there is no rust/ folder; finding the program crashed on reading Cargo.toml."""
    folder, name = _copy(tmp_path), findbin.PROGRAMS[1]
    import shutil
    shutil.rmtree(tmp_path / "rust")
    assert findbin.packaged(folder, tmp_path, name) == (folder / name, "")
    (folder / name).write_bytes(b"something else")                              # the hash still guards it
    assert findbin.packaged(folder, tmp_path, name)[0] is None


def test_a_gh_that_is_not_signed_in_is_not_reported_as_no_run(tmp_path, monkeypatch):
    """G17.29 try 7 (2026-12-23): a job session had no GitHub sign-in; the fetch said "push the branch" for a pushed branch."""
    def run(cmd, input="", **_):
        return SimpleNamespace(returncode=1, stdout="", stderr="You are not logged into any GitHub hosts.\n")

    monkeypatch.setattr(findbin.fkproc, "run", run)
    assert findbin.matching_run(tmp_path).startswith("!You are not logged")
    got = findbin.fetch(src=str(tmp_path))
    assert got["ok"] is False and "gh auth status" in got["detail"] and "push the branch" not in got["detail"]
