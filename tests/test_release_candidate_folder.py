"""`fieldkit release candidate`: the release folder holds the files one GitHub run proved, and nothing else."""
import hashlib
from pathlib import Path

import pytest
import yaml

from fieldkit.build import relfiles

POLICY = {"targets": {"windows-x86_64": {"installer": r"app-{version}-setup\.exe"},
                      "debian-x86_64": {"installer": r"app_{version}_amd64\.deb"}}}
MADE = {"windows-x86_64": "app-1.2.3-setup.exe", "debian-x86_64": "app_1.2.3_amd64.deb"}


@pytest.fixture
def made(tmp_path, monkeypatch):
    (tmp_path / "policy.yaml").write_text(yaml.safe_dump(POLICY, sort_keys=False), encoding="utf-8")
    (tmp_path / "notes.md").write_text("# App\n\nWords.\n", encoding="utf-8")
    files = dict(MADE)

    def gh(args, *a):
        assert args[:3] == ["run", "download", "77"]
        folder = Path(args[args.index("-D") + 1])
        folder.mkdir(parents=True)
        target = folder.name
        (folder / files[target]).write_bytes(target.encode())
    monkeypatch.setattr(relfiles, "_gh", gh)
    return lambda out="out": relfiles.candidate("1.2.3", "o/App", 77, tmp_path / "notes.md", tmp_path / out,
                                                tmp_path / "policy.yaml"), files, tmp_path


def test_the_folder_holds_the_proven_files_their_sums_and_the_page(made):
    make, _, tmp = made
    plan = yaml.safe_load(make().read_text(encoding="utf-8"))
    assert plan["title"] == "App 1.2.3" and plan["runs"] == {"windows-x86_64": 77, "debian-x86_64": 77}
    assert plan["assets"] == list(MADE.values())
    sums = relfiles.parse_sums(tmp / "out" / "SHA256SUMS-v1.2.3.txt")
    assert sums == {n: hashlib.sha256(t.encode()).hexdigest() for t, n in MADE.items()}
    page = (tmp / "out" / "page.md").read_text(encoding="utf-8")
    assert page.startswith("# App") and relfiles.check_table(page, sums, {}) == []


def test_a_file_of_another_version_is_refused(made):
    make, files, _ = made
    files["debian-x86_64"] = "app_1.2.2_amd64.deb"
    with pytest.raises(ValueError, match="debian-x86_64: 0 file"):
        make()


def test_a_folder_with_old_files_is_refused(made):
    make, _, tmp = made
    (tmp / "out").mkdir()
    (tmp / "out" / "app-1.2.2-setup.exe").write_bytes(b"old")
    with pytest.raises(ValueError, match="not empty"):
        make()
