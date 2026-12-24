"""fk update for a folder that came from a release (P59): the upgrade from the older release to the newer one, the
refusals that leave the folder untouched, the roll-back, and the undo. Runs on Windows and Linux in CI. No network:
the release feed is a file:// address (FIELDKIT_RELEASES_URL), as FIELDKIT_ZIP_URL is for the setup scripts."""
import hashlib
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from fieldkit.core import relupdate as ru

REPO = Path(__file__).resolve().parents[1]


def make_zip(path, version, files=None, top="Fieldkit", init=None):
    body = {"fieldkit/__init__.py": init if init is not None else f'__version__ = "{version}"\n',
            "fieldkit/core/doctor.py": "# doctor\n", "README.md": f"readme {version}\n"}
    body.update(files or {})
    with zipfile.ZipFile(path, "w") as z:
        for name, text in body.items():
            if text is not None:
                z.writestr(f"{top}/{name}", text)
    return path


def publish(tmp, version, zip_bytes_edit=None, sums_name=None, **kw):
    """A fake GitHub release v<version> in tmp/feed; returns the feed's file:// address."""
    feed = tmp / "feed"
    feed.mkdir(exist_ok=True)
    zname, sname = f"fieldkit-v{version}.zip", f"SHA256SUMS-v{version}.txt"
    z = make_zip(feed / zname, version, **kw)
    digest = hashlib.sha256(z.read_bytes()).hexdigest()
    (feed / sname).write_text(f"{digest}  {sums_name or zname}\n", encoding="utf-8")
    if zip_bytes_edit:                                   # damage the zip AFTER its checksum was written
        z.write_bytes(z.read_bytes() + zip_bytes_edit)
    row = {"tag_name": f"v{version}", "assets": [{"name": n, "browser_download_url": (feed / n).as_uri()}
                                                  for n in (zname, sname)]}
    (feed / "latest.json").write_text(json.dumps(row), encoding="utf-8")
    return (feed / "latest.json").as_uri()


@pytest.fixture
def old(tmp_path):
    """A release folder on 0.0.1: code, a file the next release drops, and the person's own files."""
    d = tmp_path / "Fieldkit"
    for name, text in {"fieldkit/__init__.py": '__version__ = "0.0.1"\n', "fieldkit/core/doctor.py": "# doctor\n",
                       "fieldkit/gone.py": "dropped in 0.0.2\n", "README.md": "readme 0.0.1\n",
                       "state/mine.txt": "my plan\n", ".venv/marker": "env\n", "INSTALLED.txt": "installed\n"}.items():
        (d / name).parent.mkdir(parents=True, exist_ok=True)
        (d / name).write_text(text, encoding="utf-8")
    return d


def run_update(old, url, monkeypatch, do_apply=True):
    monkeypatch.setenv("FIELDKIT_RELEASES_URL", url)
    monkeypatch.setenv("FIELDKIT_SKIP_PIP", "1")
    return ru.row(do_apply, root=old)


def test_kind_tells_a_git_checkout_from_a_release_folder(old, tmp_path):
    assert ru.kind(old) == "release"
    (old / ".git").mkdir()
    assert ru.kind(old) == "git"
    assert ru.kind(tmp_path) == ""
    assert ru.row(True, root=old) is None                # a git checkout is sync's own row


def real_start(version):
    """The files that a release really starts with: this tree's own fieldkit/__init__.py and what it imports first."""
    start = (REPO / "fieldkit/__init__.py").read_text(encoding="utf-8")
    start = start.replace(f'__version__ = "{ru.version_of(REPO)}"', f'__version__ = "{version}"')
    return {"init": start, "files": {f: (REPO / f).read_text(encoding="utf-8")
                                     for f in ("fieldkit/core/__init__.py", "fieldkit/core/gitenv.py",
                                               "fieldkit/core/offline.py")}}    # tests/conftest.py switches it on


@pytest.fixture
def wheel(old, tmp_path):
    """The same copy where a wheel puts it: beside the other packages of that Python."""
    d = old.rename(tmp_path / "site-packages")
    for name in ("numpy/core.py", "pip/main.py", "fieldkit-0.0.1.dist-info/METADATA"):
        (d / name).parent.mkdir(parents=True, exist_ok=True)
        (d / name).write_text("another package\n", encoding="utf-8")
    return d


def others(d):
    return sorted(p.relative_to(d).as_posix() for p in d.rglob("*") if p.is_file() and b"another package" in p.read_bytes())


def test_a_release_is_never_unpacked_over_the_other_packages_of_a_python(wheel, tmp_path, monkeypatch):
    """2026-12-24: 9,272 files of one computer's Python would have been moved away by the next release."""
    url = publish(tmp_path, "0.0.2")
    assert ru.kind(wheel) == "" and run_update(wheel, url, monkeypatch) is None
    assert len(others(wheel)) == 3 and not (wheel / ".update-backup").exists()
    renamed = wheel.rename(tmp_path / "packages")              # a target folder with another name
    assert ru.kind(renamed) == ""


def test_an_older_copy_that_still_does_it_is_made_to_put_everything_back(wheel, tmp_path, monkeypatch):
    """0.12.0 has no such check and is already out there: the new version refuses to load from a package folder."""
    monkeypatch.setattr(ru, "packaged", lambda root: False)    # the code of 0.12.0
    before = others(wheel)
    got = run_update(wheel, publish(tmp_path, "0.0.2", **real_start("0.0.2")), monkeypatch)
    assert got["verdict"] == "REFUSED" and "put back" in got["why"], got
    assert others(wheel) == before and ru.version_of(wheel) == "0.0.1"
    # and the wheel of the new version, installed afterwards, loads although the failed try left its backup folder
    assert (wheel / ".update-backup").is_dir()
    new = real_start("0.0.2")
    for name, text in {"fieldkit/__init__.py": new["init"], **new["files"]}.items():
        (wheel / name).write_text(text, encoding="utf-8")
    assert ru._loads(wheel, "0.0.2")
    (wheel / "state/release-manifest.json").write_text("{}", encoding="utf-8")
    assert not ru._loads(wheel, "0.0.2")
    (wheel / "fieldkit-0.0.2.dist-info").mkdir()               # installed by pip: that is no unpacked release
    assert ru._loads(wheel, "0.0.2")


def test_the_folder_of_the_installers_with_its_own_python_inside_is_updated(old, tmp_path, monkeypatch):
    inside = old / ".venv/Lib/site-packages/pip/main.py"
    inside.parent.mkdir(parents=True)
    inside.write_text("another package\n", encoding="utf-8")
    assert ru.kind(old) == "release" and ru.kind(inside.parents[1]) == ""
    got = run_update(old, publish(tmp_path, "0.0.2", **real_start("0.0.2")), monkeypatch)
    assert got["verdict"] == "UPDATED" and ru.version_of(old) == "0.0.2" and inside.is_file(), got


def test_update_moves_a_release_folder_to_the_newer_release_and_undo_puts_it_back(old, tmp_path, monkeypatch):
    url = publish(tmp_path, "0.0.2", files={"fieldkit/new.py": "new in 0.0.2\n"})
    behind = run_update(old, url, monkeypatch, do_apply=False)
    assert behind["verdict"] == "BEHIND" and not behind["ok"] and "fk update" in behind["why"]
    assert ru.version_of(old) == "0.0.1"                 # a report changes nothing

    got = run_update(old, url, monkeypatch)
    assert got["verdict"] == "UPDATED" and got["ok"], got
    assert "0.0.1 -> 0.0.2" in got["why"] and "fk undo" in got["why"]
    assert ru.version_of(old) == "0.0.2"
    assert (old / "fieldkit/new.py").read_text(encoding="utf-8") == "new in 0.0.2\n"
    assert not (old / "fieldkit/gone.py").exists()
    assert (old / "README.md").read_text(encoding="utf-8") == "readme 0.0.2\n"
    # the person's own files are untouched
    assert (old / "state/mine.txt").read_text(encoding="utf-8") == "my plan\n"
    assert (old / ".venv/marker").is_file() and (old / "INSTALLED.txt").is_file()
    # nothing was deleted: the old copies are in the backup
    backup = next((old / ".update-backup").iterdir())
    assert (backup / "fieldkit/gone.py").read_text(encoding="utf-8") == "dropped in 0.0.2\n"
    assert (backup / "README.md").read_text(encoding="utf-8") == "readme 0.0.1\n"

    again = run_update(old, url, monkeypatch)             # the newest release is already here
    assert again["verdict"] == "LEVEL" and again["ok"]

    ok, text = ru.undo(old, backup.name)
    assert ok and "0.0.1" in text, text
    assert ru.version_of(old) == "0.0.1"
    assert (old / "fieldkit/gone.py").is_file() and not (old / "fieldkit/new.py").exists()
    assert (old / "README.md").read_text(encoding="utf-8") == "readme 0.0.1\n"
    ok, text = ru.undo(old, backup.name)                  # a second undo has nothing to undo
    assert not ok and "changed since" in text


def test_a_tampered_download_is_refused_and_nothing_changes(old, tmp_path, monkeypatch):
    url = publish(tmp_path, "0.0.2", zip_bytes_edit=b"\0tampered")
    got = run_update(old, url, monkeypatch)
    assert got["verdict"] == "REFUSED" and not got["ok"]
    assert "does not match SHA256SUMS" in got["why"]
    assert ru.version_of(old) == "0.0.1" and (old / "fieldkit/gone.py").is_file()
    assert not (old / ".update-backup").exists()


def test_a_zip_without_its_line_in_the_sums_is_refused(old, tmp_path, monkeypatch):
    url = publish(tmp_path, "0.0.2", sums_name="some-other-file.zip")
    got = run_update(old, url, monkeypatch)
    assert got["verdict"] == "REFUSED" and "no line in SHA256SUMS" in got["why"]
    assert ru.version_of(old) == "0.0.1"


@pytest.mark.parametrize("version", ["0.0.1", "0.0.0"])
def test_an_equal_or_older_release_is_never_installed(old, tmp_path, monkeypatch, version):
    got = run_update(old, publish(tmp_path, version), monkeypatch)
    assert got["verdict"] == "LEVEL" and ru.version_of(old) == "0.0.1"
    with pytest.raises(ru.Refused, match="not newer"):
        ru.apply(old, {"version": version, "tag": f"v{version}", "assets": {}, "local": True})


@pytest.mark.parametrize("what", ["outside", "two-tops", "not-fieldkit", "wrong-version"])
def test_a_zip_that_is_not_the_release_is_refused(tmp_path, what):
    z = tmp_path / "z.zip"
    if what == "outside":
        make_zip(z, "0.0.2")
        with zipfile.ZipFile(z, "a") as f:
            f.writestr("Fieldkit/../../evil.txt", "x")
    elif what == "two-tops":
        make_zip(z, "0.0.2")
        with zipfile.ZipFile(z, "a") as f:
            f.writestr("Other/x.txt", "x")
    elif what == "not-fieldkit":
        make_zip(z, "0.0.2", files={"fieldkit/core/doctor.py": None})
    else:
        make_zip(z, "0.0.9")
    with pytest.raises(ru.Refused):
        ru.read_zip(z, "0.0.2")


def test_a_new_version_that_does_not_load_is_put_back(old, tmp_path, monkeypatch):
    url = publish(tmp_path, "0.0.2", init='__version__ = "0.0.2"\nraise RuntimeError("broken release")\n')
    got = run_update(old, url, monkeypatch)
    assert got["verdict"] == "REFUSED" and "FAILED and put back" in got["why"], got
    assert ru.version_of(old) == "0.0.1"
    assert (old / "fieldkit/gone.py").is_file()
    assert (old / "README.md").read_text(encoding="utf-8") == "readme 0.0.1\n"


def test_only_github_hosts_over_https_may_serve_a_download():
    hosts = ru.cfg()["hosts"]
    assert ru._allowed("https://github.com/o/r/releases/download/v1/x.zip", hosts, False)
    assert not ru._allowed("http://github.com/o/r/x.zip", hosts, False)
    assert not ru._allowed("https://evil.example/x.zip", hosts, False)
    assert not ru._allowed("https://github.com.evil.example/x.zip", hosts, False)
    assert not ru._allowed("file:///etc/passwd", hosts, False)           # a file feed only by the explicit override
    with pytest.raises(ru.Refused):
        ru._get("https://evil.example/x.zip", hosts, False)


def test_the_published_archive_is_a_release_the_updater_accepts(tmp_path):
    """git archive of this tree is what the release workflow publishes: read_zip must take it."""
    if not (REPO / ".git").exists():
        pytest.skip("not a git checkout")
    out = tmp_path / "fieldkit-vX.zip"
    version = ru.version_of(REPO)
    subprocess.run(["git", "-C", str(REPO), "archive", "--format=zip", f"--prefix=Fieldkit-{version}/", "-o", str(out), "HEAD"],
                   check=True)
    files = ru.read_zip(out, version)
    assert "fieldkit/core/relupdate.py" in files and "fieldkit/core/release_update.yaml" in files


def test_the_release_workflow_builds_the_archive_the_updater_downloads():
    c = ru.cfg()
    wf = (REPO / ".github/workflows/release.yml").read_text(encoding="utf-8")
    assert c["archive"] == "fieldkit-v{version}.zip" and c["sums"] == "SHA256SUMS-v{version}.txt"
    assert 'archive/fieldkit-$TAG.zip"' in wf and 'sums="SHA256SUMS-$TAG.txt"' in wf
    assert "source_archive: true" in (REPO / ".github/fieldkit-release.yaml").read_text(encoding="utf-8")


def test_sync_reports_a_release_folder(monkeypatch, tmp_path):
    from fieldkit.core import sync
    monkeypatch.setattr(sync, "repos", lambda extra=(): [])
    monkeypatch.setattr(ru, "row", lambda do_apply=False, root=None, fetch=True, run=None:
                        {"repo": "x", "ok": False, "verdict": "BEHIND", "why": "fk update"})
    rows = sync.run(do_apply=False, fetch=False)
    assert any(r["verdict"] == "BEHIND" and r["why"] == "fk update" for r in rows)
    assert not sync.in_sync(rows)


def test_the_release_gate_takes_exactly_the_archive_and_its_sums(tmp_path):
    """The publisher side: a source release carries fieldkit-vX.zip and SHA256SUMS-vX.txt, and nothing else."""
    from fieldkit.method import releasecandidate as rc
    z, s = tmp_path / "fieldkit-v1.2.3.zip", tmp_path / "SHA256SUMS-v1.2.3.txt"
    z.write_bytes(b"zip")
    digest = rc.file_digest(z)
    s.write_text(f"{digest}  {z.name}\n", encoding="utf-8")
    assets = {z.name: digest, s.name: rc.file_digest(s)}
    assert rc.source_archive_assets(assets, tmp_path, "1.2.3") == assets
    with pytest.raises(rc.Refused, match="exactly"):
        rc.source_archive_assets({z.name: digest}, tmp_path, "1.2.3")
    s.write_text(f"{'0' * 64}  {z.name}\n", encoding="utf-8")
    with pytest.raises(rc.Refused, match="one line"):
        rc.source_archive_assets(assets, tmp_path, "1.2.3")
    policy = {"schema": 1, "distribution": "source", "source_archive": True}
    with pytest.raises(rc.Refused, match="source_workflow"):
        rc.validate_policy(policy)
    assert rc.validate_policy(dict(policy, source_workflow=".github/workflows/release.yml"))["source_archive"]
