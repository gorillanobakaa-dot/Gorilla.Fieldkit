import json

from fieldkit.emerge import _last_ok


def test_status_exit_follows_last_report(tmp_path):
    bad = tmp_path / "last-report.json"
    bad.write_text(json.dumps({"ok": False}), encoding="utf-8")
    assert _last_ok(bad) is False
    bad.write_text(json.dumps({"ok": True}), encoding="utf-8")
    assert _last_ok(bad) is True
    assert _last_ok(tmp_path / "none.json") is True
