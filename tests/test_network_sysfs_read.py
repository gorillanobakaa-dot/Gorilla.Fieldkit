from fieldkit.network import triage


def test_sysfs_read_unreadable_returns_empty(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise OSError(22, "Invalid argument")
    monkeypatch.setattr("builtins.open", boom)
    assert triage._sysfs_read(str(tmp_path / "speed")) == ""


def test_sysfs_read_missing_and_present(tmp_path):
    f = tmp_path / "operstate"
    assert triage._sysfs_read(str(f)) == ""
    f.write_text("up\n", encoding="utf-8")
    assert triage._sysfs_read(str(f)) == "up"
