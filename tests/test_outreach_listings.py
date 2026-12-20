"""docs/outreach/listings.md: the prepared registry and awesome-list entries stay complete, English and personal-data free (G16.5, G16.6)."""
import pathlib
import re

DOC = pathlib.Path(__file__).resolve().parents[1] / "docs" / "outreach" / "listings.md"


def test_every_place_has_a_section():
    text = DOC.read_text(encoding="utf-8")
    for place in ("PyPI", "MCP registry", "winget", "Scoop", "Debian",
                  "punkpeye/awesome-mcp-servers", "hesreallyhim/awesome-claude-code",
                  "e2b-dev/awesome-ai-agents", "rafska/awesome-local-llm", "lukeslp/awesome-accessibility"):
        assert place in text, place


def test_states_nothing_is_submitted_and_what_is_not_verified():
    text = DOC.read_text(encoding="utf-8")
    assert "NOTHING SUBMITTED" in text and "NOT verified" in text


def test_no_personal_identity_or_secret():
    text = DOC.read_text(encoding="utf-8")
    assert "gorillanobakaa" not in text and "@gmail" not in text
    assert not re.search(r"pypi-[A-Za-z0-9_-]{20,}", text)
