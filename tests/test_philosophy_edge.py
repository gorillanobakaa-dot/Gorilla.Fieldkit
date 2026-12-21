"""P136: PHILOSOPHY.md names the product's edge, and the README and release page open with the same claim."""
from pathlib import Path

from fieldkit.gdocs import releasepage

ROOT = Path(__file__).resolve().parents[1]


def test_philosophy_states_the_edge():
    t = (ROOT / "PHILOSOPHY.md").read_text(encoding="utf-8")
    assert "first AI harness built for neurodivergent people" in t
    for w in ("ADHD", "autism", "dyslexia", "decision paralysis", "inbox", "numbered lines"):
        assert w in t


def test_readme_and_release_page_open_with_it():
    assert "first AI harness built for neurodivergent people" in (ROOT / "README.md").read_text(encoding="utf-8")
    assert "first AI harness built for neurodivergent people" in releasepage.HEADLINE
