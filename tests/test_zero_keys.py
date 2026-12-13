"""Key rotation: lines signed before a re-pair still verify; a signature from a key never paired here does not."""
from fieldkit.peers import link
from fieldkit.zero import net


def test_old_lines_verify_after_a_rotation(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "coord"))
    monkeypatch.setenv("FIELDKIT_LINK_HOME", str(tmp_path / "link"))
    link._write_key(b"a" * 32)
    net.append("msg", "claude:a@H", text="before", now=1.0, epoch=0)
    link._write_key(b"b" * 32)
    net.append("msg", "claude:a@H", text="after", now=2.0, epoch=0)
    assert link.key() == b"b" * 32 and link.old_keys() == [b"a" * 32]
    assert net.verify()["ok"], net.verify()["problems"]
    (tmp_path / "link" / "link-old.key").unlink()
    assert any("bad signature" in p for p in net.verify()["problems"])
