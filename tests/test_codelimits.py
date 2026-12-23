from pathlib import Path

from fieldkit.method import codelimits


def _table(tmp_path: Path) -> Path:
    t = tmp_path / "limits.yaml"
    t.write_text("binaries:\n  demo:\n    linux: 100\n    windows: 100\n", encoding="utf-8")
    return t


def test_size_under_cap_passes(tmp_path):
    b = tmp_path / "b"
    b.write_bytes(b"x" * 100)
    assert codelimits.check_size("demo", b, _table(tmp_path))[0]


def test_padded_binary_fails(tmp_path):
    b = tmp_path / "b"
    b.write_bytes(b"x" * 101)
    ok, line = codelimits.check_size("demo", b, _table(tmp_path))
    assert not ok and "over the cap" in line


def test_unknown_binary_has_no_cap(tmp_path):
    b = tmp_path / "b"
    b.write_bytes(b"x")
    assert not codelimits.check_size("other", b, _table(tmp_path))[0]


def test_real_table_has_gorilla_hook():
    assert codelimits.cap_for("gorilla-hook", system="linux") and codelimits.cap_for("gorilla-hook", system="windows")
