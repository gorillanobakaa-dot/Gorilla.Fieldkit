"""Tests for fieldkit.desk.readiness product vs collection separation (Stage F8)."""
from fieldkit.desk import readiness


def test_readiness_separates_product_and_collection(monkeypatch):
    fake_cards = [
        {
            "id": "pub-ready",
            "draft": False,
            "safety": "read-only",
            "entry": ["python", "-m", "fieldkit", "pub"],
            "tests": ["tests/test_pub.py"],
            "portable": True,
            "probe": "safe",
        },
        {
            "id": "pub-untested",
            "draft": False,
            "safety": "reversible",
            "entry": ["python", "-m", "fieldkit", "pub2"],
            "portable": True,
        },
        {
            "id": "ext/draft-script",
            "draft": True,
            "path": "ext/draft.py",
            "probe": "unsafe",
        },
        {
            "id": "ext/lib-mod",
            "draft": True,
            "path": "ext/lib.py",
            "probe": "library",
        },
    ]
    monkeypatch.setattr(readiness.cardmod, "test_results", lambda: {"pub-ready": {"passed": True}})
    monkeypatch.setattr(readiness.cardmod, "trust", lambda c, res: (
        ("verified", []) if c["id"] == "pub-ready"
        else ("carded", ["no test"]) if not c.get("draft")
        else ("gathered", ["draft"])
    ))

    r = readiness.report(cards=fake_cards)
    assert r["product"] == {"total": 2, "ready": 1}
    assert r["collection"] == {"total": 1}
    assert r["library"] == 1

    text = "\n".join(readiness.lines(r))
    assert "product (public tools): 2 total (1 ready" in text
    assert "collection (gathered drafts): 1" in text

    doc = readiness.docs_block(r)
    assert "Product (public tools a user gets): 2 total (1 ready" in doc
    assert "Collection (gathered draft scripts): 1." in doc

    # A card of local/tools.yaml (the owner's own, or written by `fieldkit cards adopt`) is not a public tool.
    split = readiness.report(cards=fake_cards, public={"pub-ready"})
    assert split["product"] == {"total": 1, "ready": 1} and split["private"] == {"total": 1}
    assert "private cards (local/tools.yaml): 1;" in readiness.lines(split)[0]


def test_g81_no_public_tool_has_unknown_safety():
    """G8.1 ratchet: every card of the shipped tools.yaml names its safety class (unknown is written as irreversible,
    fail closed). Fails on the 22 cards that were left at unknown or unset."""
    from fieldkit.core import settings
    from fieldkit.desk import registry
    tools = settings.read_file(registry.REGISTRY)["tools"]
    bad = sorted(t["id"] for t in tools
                 if not t.get("retired") and t.get("safety", "unknown") in (None, "unknown") and t.get("changes") is not False)
    assert not bad, f"tools with no safety class: {bad}"
