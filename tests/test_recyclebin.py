"""G9.9: the Recycle Bin viewer parses `$I` files, copies without overwriting, never deletes, and is Windows-only."""
import struct

import pytest

from fieldkit.desk import recyclebin


def _ft(year_ticks: int = 133_000_000_000_000_000) -> int:
    return year_ticks


def i_v1(path, size=5):
    return struct.pack("<qqq", 1, size, _ft()) + path.encode("utf-16-le").ljust(520, b"\x00")


def i_v2(path, size=5):
    raw = (path + "\x00").encode("utf-16-le")
    return struct.pack("<qqqi", 2, size, _ft(), len(path) + 1) + raw


@pytest.mark.parametrize("build", [i_v1, i_v2])
def test_parse_both_versions(build):
    info = recyclebin.parse_i(build(r"D:\work\Pictures\shot 1.png", 1234))
    assert info["original"] == r"D:\work\Pictures\shot 1.png"
    assert info["size"] == 1234
    assert info["deleted"].startswith("20")


@pytest.mark.parametrize("bad", [b"", b"x" * 10, struct.pack("<qqq", 9, 1, 1) + b"\x00" * 600,
                                 struct.pack("<qqqi", 2, 1, 1, 0)])
def test_parse_refuses_garbage(bad):
    assert recyclebin.parse_i(bad) is None


def test_kind_and_split():
    assert recyclebin.kind("a.PNG") == "image" and recyclebin.kind("n.md") == "text" and recyclebin.kind("v.m4a") == "other"
    assert recyclebin._split(r"C:\a\b.txt") == (r"C:\a", "b.txt")


def test_copy_never_overwrites_and_keeps_source(tmp_path):
    src = tmp_path / "$R1.txt"
    src.write_text("hi")
    row = {"name": "note.txt", "data": str(src), "dir": False, "id": "C:$I1.txt"}
    dest = tmp_path / "out"
    a = recyclebin.copy_out([row], dest)
    b = recyclebin.copy_out([row], dest)
    assert a[0].name == "note.txt" and b[0].name == "note (2).txt"
    assert src.exists() and a[0].read_text() == "hi"


def test_copy_folder(tmp_path):
    d = tmp_path / "$R2"
    d.mkdir()
    (d / "f.txt").write_text("x")
    out = recyclebin.copy_out([{"name": "dir", "data": str(d), "dir": True, "id": "C:$I2"}], tmp_path / "o")
    assert (out[0] / "f.txt").read_text() == "x" and d.exists()


def test_read_text_decodes_utf16_and_utf8(tmp_path):
    f = tmp_path / "t.txt"
    f.write_bytes("héllo".encode("utf-16"))
    assert recyclebin.read_text({"data": str(f), "dir": False}) == "héllo"
    f.write_bytes("héllo".encode("utf-8"))
    assert recyclebin.read_text({"data": str(f), "dir": False}) == "héllo"


def test_pick_reports_missing():
    pool = [{"id": "C:$IAB.txt"}]
    assert recyclebin.pick(["c:$iab.txt"], pool) == pool
    with pytest.raises(KeyError):
        recyclebin.pick(["C:$IZZ"], pool)


def test_linux_returns_nothing(monkeypatch, capsys):
    monkeypatch.setattr(recyclebin.sys, "platform", "linux")
    assert recyclebin.items() == []
    assert recyclebin.main(["list"]) == 0
    assert "not-this-platform" in capsys.readouterr().out


def test_module_never_deletes():
    """The tool reads, copies and restores: no delete or empty call may appear in it."""
    src = open(recyclebin.__file__, encoding="utf-8").read()
    for word in ("os.remove", "os.unlink", "rmtree", "SHEmptyRecycleBin", "Clear-RecycleBin", "send2trash", ".unlink("):
        assert word not in src


def test_verb_hidden_from_ordinary_files():
    assert "$Recycle.Bin" in recyclebin.APPLIES_TO
    assert recyclebin.KEYS[0].endswith(recyclebin.VERB) and recyclebin.BIN_CLSID in recyclebin.KEYS[0]
