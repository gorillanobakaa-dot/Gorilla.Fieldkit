"""The e2e menu check accepts both row wordings, so a menu wording change never breaks main (emergency 2026-12-12)."""
import importlib.util
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".github" / "e2e"))   # the script imports keep_output
spec = importlib.util.spec_from_file_location("at_terminal", Path(__file__).resolve().parents[1] / ".github" / "e2e" / "at_terminal.py")
at = importlib.util.module_from_spec(spec)
spec.loader.exec_module(at)


def test_both_wordings_match():
    assert at.has_row("For x:\n\n1. My computer is slow\n2. Back\n", 1, "My computer is slow")
    assert at.has_row("Type 1 for: My computer is slow\nType 2 for: Back\n", 1, "My computer is slow")


def test_other_rows_and_labels_do_not_match():
    assert not at.has_row("2. My computer is slow\n", 1, "My computer is slow")
    assert not at.has_row("Type 1 for: My computer is fast\n", 1, "My computer is slow")
    assert not at.has_row("Traceback (most recent call last):\n", 1, "My computer is slow")
