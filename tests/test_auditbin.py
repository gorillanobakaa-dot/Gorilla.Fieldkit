"""The ready-made gorilla-audit programs that come with Fieldkit (fieldkit/desk/auditbin.py, audit_bin/)."""
import hashlib
import json
import re
import shutil
import subprocess
import time
import zipfile
from pathlib import Path

import pytest
import yaml

from fieldkit.desk import audit, auditbin, findbin

ROOT = Path(__file__).resolve().parents[1]
SYSTEMS = [("win32", "AMD64", "windows-x64/gorilla-audit.exe"), ("linux", "x86_64", "linux-x64/gorilla-audit"),
           ("darwin", "x86_64", "macos-x64/gorilla-audit"), ("darwin", "arm64", "macos-arm64/gorilla-audit")]


def _folder(tmp_path):
    crate = tmp_path / auditbin.CRATE
    (crate / "src").mkdir(parents=True)
    (crate / "Cargo.toml").write_text("[package]\n")
    (crate / "Cargo.lock").write_text("")
    (crate / "src" / "main.rs").write_bytes(b"fn main() {}\n")
    got = tmp_path / "got"
    for name in auditbin.PROGRAMS:
        (got / name).parent.mkdir(parents=True)
        (got / name).write_bytes(name.encode())
    folder = tmp_path / "audit_bin"
    assert auditbin.store(got, folder, tmp_path)["ok"]
    return folder


@pytest.mark.parametrize("system,machine,name", SYSTEMS)
def test_the_ready_program_is_found_on_each_of_the_four_systems(tmp_path, monkeypatch, system, machine, name):
    folder = _folder(tmp_path)
    assert auditbin.here(system, machine) == name
    monkeypatch.setattr(auditbin, "here", lambda: name)
    assert auditbin.packaged(folder, tmp_path) == (folder / name, "")


def test_a_program_with_another_hash_is_never_run(tmp_path, monkeypatch, capsys):
    folder = _folder(tmp_path)
    name = auditbin.PROGRAMS[1]
    (folder / name).write_bytes(b"something else")
    path, why = auditbin.packaged(folder, tmp_path, name)
    assert path is None and "damaged" in why
    monkeypatch.setattr(audit, "packaged", lambda: (path, why))
    monkeypatch.setattr(audit, "binaries", lambda: [])
    assert audit.engine(["status"]) == 1
    err = capsys.readouterr().err
    assert "not run" in err and "NEXT: fk installed sync" in err


def test_changed_sources_are_not_used(tmp_path):
    folder, name = _folder(tmp_path), auditbin.PROGRAMS[1]
    (tmp_path / auditbin.CRATE / "src" / "main.rs").write_bytes(b"fn main() { }\n")
    assert auditbin.packaged(folder, tmp_path, name)[0] is None


def test_another_processor_keeps_the_old_message_and_the_python_reader_line(monkeypatch, capsys):
    assert auditbin.here("linux", "armv7l") == ""
    monkeypatch.setattr(audit, "packaged", lambda: (None, "no ready program is made for this kind of computer"))
    monkeypatch.setattr(audit, "binaries", lambda: [])
    assert audit.engine(["status"]) == 1
    err = capsys.readouterr().err
    assert "Python reader still answers" in err and "gorilla-audit is not built here" in err
    assert "NEXT: python -m fieldkit emerge run gorilla-audit" in err and "Traceback" not in err


def test_the_built_program_wins_over_the_packaged_one(tmp_path, monkeypatch):
    ready = tmp_path / "ready"
    ready.write_bytes(b"x")
    monkeypatch.setattr(audit, "packaged", lambda: (ready, ""))
    monkeypatch.setattr(audit.shutil, "which", lambda _: None)
    built = audit.Path(audit.__file__).resolve().parents[2] / "rust" / "gorilla-audit" / "target" / "release" / audit.EXE
    monkeypatch.setattr(audit.Path, "is_file", lambda self: self == built or self == ready)
    assert audit.binaries() == [built, ready]
    assert audit.find_binary() == built


def test_the_workflow_asks_for_no_special_processor():
    text = (ROOT / ".github" / "workflows" / "audit-binaries.yml").read_text(encoding="utf-8")
    assert not re.search(r"target-cpu|\+avx|target-feature=\+(?!crt-static)", text), "old processors must run it"


def test_the_release_zip_carries_the_folder():
    release = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "git archive" in release                          # the zip is every tracked file at HEAD
    attrs = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "audit_bin" not in "".join(l for l in attrs.splitlines() if "export-ignore" in l)
    assert auditbin.FOLDER.name == "audit_bin" and auditbin.FOLDER.parent == Path(findbin.FOLDER).parent


def test_the_audit_workflow_starts_by_itself_on_main_for_its_paths_only():
    text = (ROOT / ".github" / "workflows" / "audit-binaries.yml").read_text(encoding="utf-8")
    assert "branches-ignore" not in text
    assert "rust/gorilla-audit/**" in text and "paths:" in text
    # merges share one group: one build runs and the newest merge waits its turn; a build that has begun is never cut off
    assert "github.ref == 'refs/heads/main' && 'main' || github.run_id" in text
    assert "cancel-in-progress: ${{ github.event_name == 'pull_request' }}" in text


def _checkout(tmp_path):
    def git(*a):
        return subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True,
                              capture_output=True, text=True).stdout
    _folder(tmp_path)
    shutil.rmtree(tmp_path / "audit_bin")
    (tmp_path / ".gitignore").write_text("got/\naudit_bin/\n")
    git("init", "-q")
    git("add", "-A")
    git("commit", "-qm", "one")
    return git


def test_the_release_zip_holds_the_programs_built_from_its_own_sources_and_nothing_is_committed(tmp_path):
    git = _checkout(tmp_path)
    before = git("rev-parse", "HEAD")
    git("archive", "--format=zip", "-o", str(tmp_path / "r.zip"), auditbin.into_tree(tmp_path / "got", tmp_path, "run 7"))
    assert git("rev-parse", "HEAD") == before
    with zipfile.ZipFile(tmp_path / "r.zip") as z:
        z.extractall(tmp_path / "new")
        modes = {i.filename: i.external_attr >> 16 for i in z.infolist()}
    new, name = tmp_path / "new", auditbin.PROGRAMS[1]
    assert modes[f"fieldkit/desk/audit_bin/{name}"] & 0o111, "Linux may run it"
    path, why = auditbin.packaged(new / "fieldkit" / "desk" / "audit_bin", new, name)
    assert path and why == ""


def test_a_release_without_one_of_the_programs_stops(tmp_path):
    _checkout(tmp_path)
    (tmp_path / "got" / auditbin.PROGRAMS[0]).unlink()
    with pytest.raises(SystemExit, match="missing in the download: windows-x64"):
        auditbin.into_tree(tmp_path / "got", tmp_path)


def test_the_release_builds_the_programs_and_packs_the_tree_that_holds_them():
    flows = ROOT / ".github" / "workflows"
    jobs = yaml.safe_load((flows / "release.yml").read_text(encoding="utf-8"))["jobs"]
    assert jobs["audit-programs"]["uses"] == "./.github/workflows/audit-binaries.yml"
    assert jobs["archive"]["needs"] == "audit-programs" and "archive" in jobs["candidate"]["needs"]
    packing = next(s["run"] for s in jobs["archive"]["steps"] if "git archive" in s.get("run", ""))
    assert packing.index("fieldkit.desk.auditbin built") < packing.index('"$tree"')
    called = yaml.safe_load((flows / "audit-binaries.yml").read_text(encoding="utf-8"))
    assert "workflow_call" in (called.get("on") or called[True])


def _release(tmp_path, monkeypatch, version="9.9.9", program=b"the program", listed=None, broken=False):
    """A published release on disk, as FIELDKIT_RELEASES_URL lets a mirror be. -> the folder the program goes to"""
    name = auditbin.PROGRAMS[1]
    monkeypatch.setattr(auditbin, "here", lambda: name)
    top = f"fieldkit-v{version}"
    archive, feed = tmp_path / f"{top}.zip", tmp_path / "feed.json"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr(f"{top}/fieldkit/__init__.py", f'__version__ = "{version}"\n')
        z.writestr(f"{top}/fieldkit/core/doctor.py", "")
        z.writestr(f"{top}/fieldkit/desk/audit_bin/{name}", program)
        z.writestr(f"{top}/fieldkit/desk/audit_bin/manifest.json",
                   json.dumps({"files": {name: hashlib.sha256(listed or program).hexdigest()}}))
    sums = tmp_path / f"SHA256SUMS-v{version}.txt"
    sums.write_text(f"{'0' * 64 if broken else hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n")
    feed.write_text(json.dumps({"tag_name": f"v{version}", "assets": [
        {"name": f.name, "browser_download_url": f.as_uri()} for f in (archive, sums)]}))
    monkeypatch.setenv("FIELDKIT_RELEASES_URL", feed.as_uri())
    return tmp_path / "ready"


def test_a_copy_made_with_git_takes_the_program_of_the_release_once(tmp_path, monkeypatch):
    folder, said = _release(tmp_path, monkeypatch), []
    exe, why = auditbin.bring(folder, say=said.append)
    assert (exe.read_bytes(), why, len(said)) == (b"the program", "", 1)
    assert auditbin.kept(folder) == exe and not list(folder.rglob("*.part"))
    assert auditbin.bring(folder, say=said.append) == (exe, "") and len(said) == 1, "the newest is here: nothing is fetched again"
    exe.write_bytes(b"changed")
    assert auditbin.kept(folder) is None


@pytest.mark.parametrize("wrong,said", [({"broken": True}, "does not match"), ({"listed": b"another"}, "no sound program")])
def test_a_program_that_differs_from_its_published_sum_is_not_kept(tmp_path, monkeypatch, wrong, said):
    folder = _release(tmp_path, monkeypatch, **wrong)
    exe, why = auditbin.bring(folder, say=lambda _: None)
    assert exe is None and said in why and auditbin.kept(folder) is None


def test_a_computer_without_network_is_not_kept_waiting_at_each_command(tmp_path, monkeypatch):
    folder = _release(tmp_path, monkeypatch)
    monkeypatch.setenv("FIELDKIT_RELEASES_URL", (tmp_path / "gone.json").as_uri())
    assert auditbin.bring(folder)[0] is None
    monkeypatch.setenv("FIELDKIT_RELEASES_URL", (tmp_path / "feed.json").as_uri())
    wrote = (folder / "tried.txt").stat().st_mtime
    for seen in (wrote - 0.02, wrote, wrote + 3500):      # Windows dates a new file some ms ahead of the clock
        assert "less than an hour ago" in auditbin.bring(folder, now=lambda s=seen: s)[1]
    assert auditbin.bring(folder, now=lambda: time.time() + 3700, say=lambda _: None)[0], "an hour later it tries again"


def test_an_older_program_that_runs_right_now_stays_whole(tmp_path, monkeypatch):
    folder = _release(tmp_path, monkeypatch, version="1.2.3")
    exe = auditbin.bring(folder, say=lambda _: None)[0]
    _release(tmp_path, monkeypatch, version="1.3.0", program=b"the newer program")
    monkeypatch.setattr(auditbin.heldfile, "replace_quiet", lambda tmp, to: "parked")
    new, why = auditbin.bring(folder, say=lambda _: None)
    assert new is None and "in use" in why
    assert auditbin.kept(folder) == exe and exe.read_bytes() == b"the program", "the old one still answers"


def test_a_program_from_an_older_release_is_replaced(tmp_path, monkeypatch):
    folder = _release(tmp_path, monkeypatch, version="1.2.3")
    exe = auditbin.bring(folder, say=lambda _: None)[0]
    assert auditbin.old(exe, folder, own="1.3.0") and not auditbin.old(exe, folder, own="1.2.3")
    assert not auditbin.old(tmp_path / "built" / "gorilla-audit", folder, own="1.3.0"), "a program built here is the person's own"
    monkeypatch.setattr(auditbin, "old", lambda e: e == exe)
    monkeypatch.setattr(audit, "_bring", lambda: (Path("new"), ""))
    assert audit._newest(exe) == Path("new") and audit._newest(Path("built")) == Path("built")
    monkeypatch.setattr(audit, "_bring", lambda: (None, "no network"))
    assert audit._newest(exe) == exe, "with no network the older program still answers"


def test_the_command_runs_the_program_it_just_fetched(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(audit, "binaries", lambda: [])
    monkeypatch.setattr(audit, "packaged", lambda: (None, "no ready program came with this copy of Fieldkit"))
    monkeypatch.setattr(audit, "_bring", lambda: (tmp_path / "ga", ""))
    ran = []
    monkeypatch.setattr(audit.fkproc, "call", lambda c, **k: ran.append(c) or 0)
    assert audit.engine(["status"]) == 0 and ran == [[str(tmp_path / "ga"), "status"]]
    monkeypatch.setattr(audit, "_bring", lambda: (None, "no network"))
    assert audit.engine(["status"]) == 1
    err = capsys.readouterr().err
    assert "could not be fetched: no network" in err and "NEXT: python -m fieldkit emerge run gorilla-audit" in err
