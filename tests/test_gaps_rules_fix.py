"""P76: a rules-file gap names the command that really rewrites the file (rules install), not rules sync (hashes only)."""
from pathlib import Path

from fieldkit import gaps, rules


def test_rules_gap_fix_names_rules_install(monkeypatch, tmp_path):
    monkeypatch.setattr(rules, "check", lambda root, home: [
        {"path": str(tmp_path / "AGENTS.md"), "problems": ["8291 bytes, over the 8192 limit"]}])
    out = gaps.scan_rules(Path(tmp_path), {})
    assert len(out) == 1
    assert "fieldkit rules install" in out[0]["fix"]
    assert not out[0]["fix"].startswith("run fieldkit rules sync")
