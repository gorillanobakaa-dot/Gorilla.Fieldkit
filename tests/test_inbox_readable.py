"""The owner reads the inbox (2026-12-01: "just a wall of text"): a short list, then one item at a time."""
from fieldkit.autopilot import inbox

ITEM = {"n": 7, "kind": "hardline", "title": "P19: renew the mandate " + "and more words " * 8,
        "why": "The run cannot sign it. Only you can; nothing was deleted. " * 4,
        "command": "cd C:\\x; & C:\\y\\fieldkit.exe " + "mandate renew " * 12}


def test_the_list_is_one_short_paragraph_per_item_and_says_how_to_open_one():
    long = dict(ITEM, why="word " * 300)
    out = inbox.lines([long, dict(long, n=8)])
    assert all(len(row) < 80 for row in out) and not any("fieldkit.exe" in row for row in out)
    paragraphs = "\n".join(out).split("\n\n")
    assert len(paragraphs) == 3 and all(len(p.split()) <= 100 for p in paragraphs)
    assert out[-1] == "  fk inbox show 7"


def test_one_item_has_parts_short_rows_and_the_command_whole_on_its_own_line():
    out = inbox.detail(ITEM)
    assert ITEM["command"] in out
    assert all(len(row) < 80 for row in out if row != ITEM["command"])
    for head in ("ITEM 7", "COPY THIS (one line)", "WORDS", "WHEN IT IS DONE"):
        assert head in out
    assert out[out.index("COPY THIS (one line)") - 1] == ""
