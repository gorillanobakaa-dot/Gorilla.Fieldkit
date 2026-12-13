"""Plan G11.19: compaction is automatic; no hook or agent ever asks anyone to compact."""
import re
from pathlib import Path

from fieldkit.tokens import rotate

ROOT = Path(__file__).resolve().parents[1]
ASKS = re.compile(r"(?:\b(?:run|type|use|press)\s+/compact\b|\(/compact\)|\bcompact this session\b|compacts by hand)", re.I)


def test_the_lines_for_the_zero_seat_ask_nobody_to_compact():
    for compactable in (True, False):
        row = {"level": "COMPACT", "why": ["over the line"], "compactable": compactable}
        said = rotate.compact_line(row)
        assert not ASKS.search(said), said
    assert "by itself" in rotate.compact_line({"why": ["x"], "compactable": True})
    assert "DISABLE_AUTO_COMPACT" in rotate.compact_line({"why": ["x"], "compactable": False})


def test_no_code_or_rule_asks_anyone_to_compact():
    files = [*ROOT.glob("fieldkit/**/*.py"), *ROOT.glob("rules/*.*"), *ROOT.glob("skills/**/*.md"),
             ROOT / "docs" / "AGENTS-REFERENCE.md"]
    hits = [f"{p.relative_to(ROOT)}: {m.group(0)}" for p in files if p.is_file()
            for m in [ASKS.search(p.read_text(encoding="utf-8", errors="replace"))] if m]
    assert not hits, hits
