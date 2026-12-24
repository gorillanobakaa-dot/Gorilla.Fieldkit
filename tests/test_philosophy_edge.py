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


def test_the_founding_documents_say_who_it_is_for():
    """Owner, 2026-12-24: said for months, saved nowhere. Scope and limits stay written where every agent reads them."""
    def flat(name):
        return " ".join((ROOT / name).read_text(encoding="utf-8").split()).lower()

    needed = {
        "docs/VISION.md": ("autistic people who do not speak", "a lifeline", "often by voice", "what we owe them",
                           "never cut the lifeline", "4 gb", "2010"),
        "docs/MANIFESTO.md": ("for some people it is a lifeline",),
        "PHILOSOPHY.md": ("autistic people who do not speak",),
        "rules/CORE.md": ("non-speaking", "unclear orders do no harm", "2010 laptop", "dusty fan"),
        "README.md": ("you do not speak", "adhd", "autis", "dyslexi", "bipolar", "never studied it", "4 gb"),
    }
    missing = [f"{name}: {word}" for name, words in needed.items() for word in words if word not in flat(name)]
    assert not missing, missing
