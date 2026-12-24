"""The ready-made gorilla-audit programs that come with Fieldkit (fieldkit/desk/auditbin.py, audit_bin/)."""
import re
from pathlib import Path

import pytest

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
