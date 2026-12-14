"""Plan G3.10: no command without a card."""
from fieldkit.desk import cards, command_cards

TREE = {"v": {"alpha": {"v": {}}, "beta": {"v": {"go": {"v": {}}, "stop": {"v": {}}}}}}


def test_no_command_is_without_a_card():
    rows, missing, stale = command_cards.catalogue()
    assert rows and not missing and not stale, \
        f"run `fieldkit cards commands --write`; without a card: {missing}; gone: {stale}"


def test_the_gate_names_a_new_command_and_a_gone_one():
    have = [{"id": "t", "title": "Beta go", "entry": ["python", "-m", "fieldkit", "beta", "go"]}]
    rows, missing, stale = command_cards.catalogue(have, {"gone": {"title": "x"}}, TREE)
    assert missing == ["alpha", "beta stop"] and stale == ["gone"]
    assert rows == [{"command": "fieldkit beta go", "title": "Beta go", "card": "t"}]


def test_a_card_for_the_verb_covers_its_sub_commands():
    have = [{"id": "t", "title": "Beta", "entry": ["fk", "beta", "--json"]}]
    assert command_cards.catalogue(have, {}, TREE)[1] == ["alpha"]


def test_a_draft_title_comes_from_the_help():
    said = {("beta",): "Stops and starts. More.", ("alpha",): ""}
    assert command_cards.draft_title(("beta", "go"), said) == "go: Stops and starts"
    assert command_cards.draft_title(("alpha",), said) == ""


def test_the_exported_catalogue_lists_every_command():
    out = cards.catalogue(cards.all_cards(), {})
    assert {c["command"] for c in out["commands"]} >= {"fieldkit cards", "fieldkit privacy"}


def test_platform_lines_are_checked():
    bad, unchecked = command_cards.platform_issues({
        "a": {"title": "x", "platforms": ["windows"]},
        "b": {"title": "x", "platforms": ["beos"], "platforms_why": "w"},
        "c": {"title": "x", "platforms": ["linux"], "platforms_why": "dpkg"},
        "d": {"title": "reads the Windows registry"}, "e": {"title": "plain"}})
    assert [b.split(":")[0] for b in bad] == ["a", "b"] and unchecked == ["d"]
    assert command_cards.platforms_of("e", {"e": {}}) == ["windows", "linux", "macos"]


def test_the_shipped_command_lines_have_no_bad_platform():
    assert command_cards.platform_issues()[0] == []
