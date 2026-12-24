"""No shell file Fieldkit ships moves a file onto /dev/null: as root that replaces the device (dont: port.dev-null-is-not-a-bin)."""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MOVE = re.compile(r"\bmv\s[^|;&<>]*\s/dev/null(\s|$)")


def test_the_pattern_knows_a_move_from_a_quiet_command():
    assert MOVE.search('mv "$old" /dev/null')
    assert not MOVE.search('mv "$old" "$new" 2>/dev/null')


def test_no_shipped_shell_file_moves_a_file_onto_dev_null():
    out = subprocess.run(["git", "ls-files", "*.sh"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    files = out.split()
    assert files
    bad = [f for f in files if MOVE.search((ROOT / f).read_text(encoding="utf-8", errors="replace"))]
    assert bad == []
