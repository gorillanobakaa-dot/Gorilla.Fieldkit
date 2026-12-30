"""Rule message.say-gorilla-opencode (row G19.544 step 2): no NEW text a person reads says bare 'OpenCode'.
The files that still do are in tests/bare_opencode_baseline.txt, a list that only shrinks."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BARE = re.compile(r"(?<!Gorilla )(?<!Gorilla\.)(?<![\w/.-])OpenCode(?![\w.-])")


def offenders(root=ROOT):
    root = Path(root)
    files = list(root.glob("*.md")) + list((root / "docs").glob("*.md")) + list((root / "rules").glob("*.md"))
    return sorted(p.relative_to(root).as_posix() for p in files
                  if BARE.search(p.read_text(encoding="utf-8", errors="replace")))


def test_no_new_text_says_bare_opencode():
    known = set((ROOT / "tests" / "bare_opencode_baseline.txt").read_text(encoding="utf-8").split())
    assert known, "the baseline is the case: it must name the old files"
    new = [n for n in offenders() if n not in known]
    assert not new, f"write 'Gorilla OpenCode' (upstream only as upstream): {new}"


def test_the_scan_sees_a_planted_bare_name(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "a.md").write_text("Use OpenCode here.\n", encoding="utf-8")
    (tmp_path / "docs" / "b.md").write_text("Use Gorilla OpenCode here.\n", encoding="utf-8")
    assert offenders(tmp_path) == ["docs/a.md"]
