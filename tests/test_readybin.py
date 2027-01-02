"""Every program and tool collection a new computer gets with Fieldkit (fieldkit/desk/readybin.py, ready_programs.json)."""
import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
import yaml

from fieldkit import gather
from fieldkit.desk import findbin, readybin

ROOT = Path(__file__).resolve().parents[1]
ON = "windows-x64"


def _built(tmp_path):
    for file in readybin.expected():
        (tmp_path / "built" / file).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "built" / file).write_bytes(file.encode())
    return tmp_path / "built"


def test_every_program_and_every_collection_stands_on_the_list():
    """A new program or collection with no line here never reached a new computer, and nobody was told."""
    told = readybin.listed()
    lines = {p["crate"] for p in told["programs"] if "crate" in p} | set(told["elsewhere"])
    assert {f"rust/{p.parent.name}" for p in (ROOT / "rust").glob("*/Cargo.toml")} == lines
    public = {s["name"] for s in gather.load_manifest(private=False)}
    assert {s["name"] for s in readybin.collections()} | set(told["collections_left_out"]) == public
    assert all(p["why"] for p in told["programs"]) and all(told["elsewhere"].values())


def test_the_list_never_names_a_private_collection(tmp_path, monkeypatch):
    mine = tmp_path / "imports.yaml"
    mine.write_text("sources:\n- {name: my-own, local: /x}\n", encoding="utf-8")
    monkeypatch.setattr(gather, "LOCAL_MANIFEST", mine)
    assert "my-own" in {s["name"] for s in gather.load_manifest()}
    assert "my-own" not in {s["name"] for s in readybin.collections()}


def test_a_program_is_used_only_when_its_sum_is_the_listed_one(tmp_path, monkeypatch):
    monkeypatch.setattr(readybin, "FOLDER", tmp_path / "packed")
    monkeypatch.setattr(readybin, "brought", lambda: tmp_path / "brought")
    monkeypatch.setattr(readybin, "system", lambda: ON)
    assert readybin.program("gorilla-trash") is None
    (tmp_path / "packed").mkdir()
    readybin._store(_built(tmp_path), tmp_path / "packed", "run 7")
    exe = readybin.program("gorilla-trash")
    assert exe == tmp_path / "packed" / ON / "gorilla-trash.exe"
    exe.write_bytes(b"changed")
    assert readybin.program("gorilla-trash") is None


def _repo(tmp_path):
    def git(*a):
        return subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True,
                              capture_output=True, text=True).stdout.strip()
    for other in ("find_bin/windows-x64/fieldkit-find.exe", "audit_bin/windows-x64/gorilla-audit.exe"):
        (tmp_path / "fieldkit" / "desk" / other).parent.mkdir(parents=True)
        (tmp_path / "fieldkit" / "desk" / other).write_bytes(b"x")
    (tmp_path / ".gitignore").write_text("built/\ntoolbox/\nready_bin/\n*.zip\n")
    git("init", "-q")
    git("add", "-A")
    return git


def _gathered(tmp_path, but=""):
    for s in readybin.collections():
        if s["name"] != but:
            (tmp_path / "toolbox" / s["name"]).mkdir(parents=True)
            (tmp_path / "toolbox" / s["name"] / "PROVENANCE.json").write_text("{}")


def test_the_release_zip_holds_everything_and_linux_may_run_it(tmp_path):
    git = _repo(tmp_path)
    readybin.pack(_built(tmp_path), tmp_path, "run 7", gathered=lambda: _gathered(tmp_path))
    git("archive", "--format=zip", "--prefix=Fieldkit-9/", "-o", str(tmp_path / "r.zip"), git("write-tree"))
    assert readybin.missing(tmp_path / "r.zip") == []
    with zipfile.ZipFile(tmp_path / "r.zip") as z:
        assert z.getinfo(f"Fieldkit-9/{readybin.WHERE}/linux-x64/gorilla-trash").external_attr >> 16 & 0o111


def test_a_zip_that_lacks_one_thing_is_named_and_refused(tmp_path, capsys):
    git = _repo(tmp_path)
    readybin.pack(_built(tmp_path), tmp_path, gathered=lambda: _gathered(tmp_path, but="pfind"))
    (tmp_path / readybin.WHERE / ON / "gorilla-trash.exe").write_bytes(b"another")
    git("add", "-f", readybin.WHERE)
    git("archive", "--format=zip", "--prefix=Fieldkit-9/", "-o", str(tmp_path / "r.zip"), git("write-tree"))
    assert readybin.missing(tmp_path / "r.zip") == [f"program {ON}/gorilla-trash.exe", "collection pfind"]
    assert readybin.main(["check", str(tmp_path / "r.zip")]) == 3 and "MISSING collection pfind" in capsys.readouterr().out


def test_a_build_without_one_program_stops_the_release(tmp_path):
    built = _built(tmp_path)
    (built / ON / "gorilla-size.exe").unlink()
    with pytest.raises(SystemExit, match="gorilla-size.exe"):
        readybin.pack(built, tmp_path, gathered=lambda: None)


def test_a_line_nobody_has_looked_at_stops_the_release(tmp_path, monkeypatch):
    folder = tmp_path / "pfind"
    folder.mkdir()
    (folder / "a.py").write_text("ok\n  a name  \n", encoding="utf-8")
    found = {str(folder / "a.py"): [{"kind": "email", "line": 2}], str(folder / "PROVENANCE.json"): [{"line": 1}]}
    new = readybin.unseen(folder, found)
    assert list(new) == ["pfind/a.py:2"]
    monkeypatch.setattr(readybin, "listed", lambda: {"lines_looked_at": {"sums": list(new.values())}})
    assert readybin.unseen(folder, found) == {}
    (folder / "a.py").write_text("ok\nanother name\n", encoding="utf-8")
    assert list(readybin.unseen(folder, found)) == ["pfind/a.py:2"], "the same place with another text is new again"


def _release(tmp_path, monkeypatch, wrong=b""):
    """A published release on disk, as FIELDKIT_RELEASES_URL lets a mirror be."""
    files = {f: f.encode() for f in readybin.expected(ON)}
    top, archive, feed = "fieldkit-v9.9.9", tmp_path / "fieldkit-v9.9.9.zip", tmp_path / "feed.json"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr(f"{top}/fieldkit/__init__.py", '__version__ = "9.9.9"\n')
        z.writestr(f"{top}/fieldkit/core/doctor.py", "")
        for f, data in files.items():
            z.writestr(f"{top}/{readybin.WHERE}/{f}", wrong or data)
        z.writestr(f"{top}/{readybin.WHERE}/manifest.json",
                   json.dumps({"files": {f: hashlib.sha256(d).hexdigest() for f, d in files.items()}}))
        for s in readybin.collections():
            z.writestr(f"{top}/toolbox/{s['name']}/PROVENANCE.json", "{}")
    sums = tmp_path / "SHA256SUMS-v9.9.9.txt"
    sums.write_text(f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n")
    feed.write_text(json.dumps({"tag_name": "v9.9.9", "assets": [
        {"name": f.name, "browser_download_url": f.as_uri()} for f in (archive, sums)]}))
    monkeypatch.setenv("FIELDKIT_RELEASES_URL", feed.as_uri())
    monkeypatch.setattr(readybin, "FOLDER", tmp_path / "packed")
    monkeypatch.setattr(readybin, "brought", lambda: tmp_path / "brought")
    monkeypatch.setattr(readybin, "system", lambda: ON)


def test_a_copy_made_with_git_gets_all_of_it_in_one_go(tmp_path, monkeypatch):
    _release(tmp_path, monkeypatch)
    said, root = [], tmp_path / "copy"
    added = readybin.bring(root, say=said.append)
    assert set(added) == {p["name"] for p in readybin.listed()["programs"]} | {s["name"] for s in readybin.collections()}
    assert readybin.program("gorilla-size").is_file() and (root / "toolbox" / "pfind" / "PROVENANCE.json").is_file()
    assert readybin.bring(root, say=said.append) == [] and len(said) == 1, "the second time nothing is fetched"


def test_a_program_that_differs_from_the_published_sum_is_not_kept(tmp_path, monkeypatch):
    from fieldkit.core import relupdate
    _release(tmp_path, monkeypatch, wrong=b"another")
    with pytest.raises(relupdate.Refused, match="holds no sound"):
        readybin.bring(tmp_path / "copy", say=lambda _: None)
    assert readybin.program("gorilla-size") is None


def test_the_release_packs_everything_and_opens_the_zip_before_it_goes_on():
    flows = ROOT / ".github" / "workflows"
    jobs = yaml.safe_load((flows / "release.yml").read_text(encoding="utf-8"))["jobs"]
    assert jobs["ready-programs"]["uses"] == "./.github/workflows/ready-binaries.yml"
    assert "ready-programs" in jobs["archive"]["needs"]
    run = next(s["run"] for s in jobs["archive"]["steps"] if "git archive" in s.get("run", ""))
    assert run.index("readybin pack") < run.index("auditbin built") < run.index("git archive") < run.index("readybin check")
    made = yaml.safe_load((flows / "ready-binaries.yml").read_text(encoding="utf-8"))
    assert [m["name"] for m in made["jobs"]["build"]["strategy"]["matrix"]["include"]] == readybin.listed()["systems"]
    assert "workflow_call" in (made.get("on") or made[True])


def test_an_administrator_step_finds_the_helper_that_ships(tmp_path, monkeypatch):
    """2 January 2027: these looked only into the owner's private folder; a new computer had nothing to start."""
    from fieldkit.kits import wifiradios
    from fieldkit.leakgate import sensors
    from fieldkit.mandate import guarded, machine
    shipped = ROOT / "fieldkit" / "kits" / "elevate.py"
    monkeypatch.setattr(machine, "_root", lambda: tmp_path)
    monkeypatch.setattr(wifiradios, "ELEVATE", None)
    assert machine._elevate_py().resolve() == shipped == guarded._elevate_kits()[-1]
    assert sensors.ELEVATE_LEGACY.is_file() or sensors.ELEVATE_LEGACY == shipped
    assert wifiradios._paths()[0].is_file()


def test_the_helper_starts_by_its_path_from_any_folder(tmp_path):
    r = subprocess.run([sys.executable, str(ROOT / "fieldkit" / "kits" / "elevate.py"), "check"], cwd=tmp_path,
                       capture_output=True, text=True, env={**__import__("os").environ, "PYTHONPATH": ""})
    assert r.returncode == 0 and "elevated" in r.stdout, r.stderr


def test_the_search_program_is_not_listed_twice():
    assert not {p["name"] for p in readybin.listed()["programs"]} & {Path(n).stem for n in findbin.PROGRAMS}
