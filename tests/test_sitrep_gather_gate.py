"""Unhobbling item 7: what `sitrep gather --render` prints passes `sitrep check`, so the archive gate has no deadlock."""
from fieldkit import sitrep
from fieldkit.sitrep import gather


def test_plain_headings_and_wrapped_items_parse():
    text = ("One line\n--------\n\nAll fine.\n\nWhat happened\n-------------\n\n"
            "1. Done: a long item that the renderer\n   wrapped onto a second line.\n2. Done: short.\n")
    got = sitrep.parse(text)["sections"]
    assert got["One line"] == ["All fine."]
    assert got["What happened"] == ["Done: a long item that the renderer wrapped onto a second line.", "Done: short."]


def test_a_gathered_ask_cites_its_inbox_item():
    f = {"hours": 24, "tasks": {"error": "x"}, "prs": [], "builds": [], "net": [], "watchers": [], "ideas": [],
         "defects": {"open": 0}, "inbox": [{"n": 415, "title": "Run `fieldkit x`", "why": ""}]}
    assert "Decide: Run `fieldkit x` (inbox [415])." in gather.build_text(f)
