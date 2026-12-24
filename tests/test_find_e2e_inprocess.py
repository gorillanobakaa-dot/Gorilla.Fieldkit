from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / ".github" / "e2e" / "fieldkit_find.py"


def test_the_language_pairs_search_in_process_not_by_a_python_start_each():
    """G19.55: 16 searches (8 pairs, English screens then the language) no longer start `python -m fieldkit find`."""
    text = SRC.read_text(encoding="utf-8")
    loop = text.split('for screens in ("en", code):', 1)[1].split("back = find(", 1)[0]
    assert "finder.search(" in loop and "ids(" not in loop
    assert text.count("def find(") == 1                  # the real terminal runs stay
