"""docs/AGENTS-REFERENCE.md agrees with rules/CORE.md (unhobbling item 6): no local pytest, no blanket "archive yourself"."""
from pathlib import Path

from fieldkit.lifecycle import protocol

DOC = Path(__file__).resolve().parents[1] / "docs" / "AGENTS-REFERENCE.md"


def test_the_lifecycle_block_is_the_one_from_rules_yaml():
    text = DOC.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert protocol.rule_text() in text


def test_no_local_pytest_and_no_archive_yourself():
    text = DOC.read_text(encoding="utf-8")
    assert "Run `python -m pytest`" not in text
    assert "archive yourself" not in text
