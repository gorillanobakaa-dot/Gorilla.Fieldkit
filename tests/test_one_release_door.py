"""One release entry point: `fieldkit publish` pushes only; a release goes through `fieldkit ship`."""
import hashlib

from fieldkit.autopilot import inbox
from fieldkit.method import ship


def test_publish_refuses_a_release_and_names_the_door(tmp_path, monkeypatch):
    monkeypatch.delenv("FIELDKIT_AUTOPILOT", raising=False)
    said, ran = [], []
    code = inbox.publish(tmp_path, release="v1.0.0", confirm=True, say=said.append,
                         run=lambda *a, **k: ran.append(a))
    assert code == 3 and not ran
    assert "fieldkit ship gh-release" in " ".join(said)


def test_a_shipped_sums_file_must_match_the_shipped_files(tmp_path):
    (tmp_path / "app.tar.gz").write_bytes(b"app")
    page = tmp_path / "page.md"
    page.write_text("| File | Bytes | SHA-256 |\n", encoding="utf-8")
    sums = tmp_path / "SHA256SUMS.txt"
    extra = ["--notes-file", "page.md", "app.tar.gz", "SHA256SUMS.txt"]
    sums.write_text("0" * 64 + "  app.tar.gz\n", encoding="utf-8")
    assert "wrong hash" in ship.release_is_empty(tmp_path, extra, tag="v1.0.0")
    sums.write_text(hashlib.sha256(b"app").hexdigest() + "  app.tar.gz\n", encoding="utf-8")
    assert ship.release_is_empty(tmp_path, extra, tag="v1.0.0") == ""
