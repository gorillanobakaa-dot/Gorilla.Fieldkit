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
    for head in ("ITEM 7", "WORDS", "WHEN IT IS DONE"):
        assert head in out
    head = next(r for r in out if r in ("COPY THIS AND RUN IT YOURSELF", "NOTHING TO COPY"))
    assert out[out.index(head) - 1] == ""


def test_a_command_the_review_runs_asks_for_no_copy():
    rows = inbox.how_to_run(ITEM, here=True, by_owner="")
    text = "\n".join(rows)
    assert rows[0] == "NOTHING TO COPY" and "Press a now" in text and "Ctrl+C" not in text
    assert rows[-1] == ITEM["command"]


def test_a_command_the_owner_runs_says_where_to_paste_it(monkeypatch):
    monkeypatch.setattr(inbox.sys, "platform", "win32")
    rows = inbox.how_to_run(ITEM, here=True, by_owner="it is done at the laptop, by you")
    text = " ".join(rows)
    assert rows[0] == "COPY THIS AND RUN IT YOURSELF" and "Open PowerShell" in text and "Ctrl+C" in text
    assert "right-click" in text and "press Enter" in text and "press d" in text and rows[-1] == ITEM["command"]
    admin = dict(ITEM, title="Let Windows audit starts", command='auditpol /set /subcategory:"Process Creation"')
    assert "Run as administrator" in " ".join(inbox.how_to_run(admin, here=False, by_owner="x"))
    assert "Run as administrator" not in text


def test_an_item_done_at_the_laptop_shows_the_paste_steps():
    out = inbox.detail(dict(ITEM, at_laptop=True), here=True)
    assert "COPY THIS AND RUN IT YOURSELF" in out and "NOTHING TO COPY" not in out


def test_items_of_several_projects_are_grouped_and_one_project_can_be_kept():
    """G15.50: 20 projects x 50 jobs; each group has a heading with its count and the command that keeps it alone."""
    its = [dict(ITEM, n=1, project="Gorilla OpenCode"), dict(ITEM, n=2), dict(ITEM, n=3, project="Firefox"),
           dict(ITEM, n=4, project="firefox")]
    out = inbox.lines(its)
    heads = [row for row in out if row.startswith("== ")]
    assert [h.split(" (")[0] for h in heads] == ["== Fieldkit", "== Firefox", "== Gorilla OpenCode"]
    assert heads[1].startswith("== Firefox (2) ==")
    assert out[-1] == "  fk inbox show 2"
    assert 'fk inbox list --project "Gorilla OpenCode"' in heads[-1]
    assert [i["n"] for i in inbox.for_project(its, "FIREFOX")] == [3, 4]
    assert [i["n"] for i in inbox.for_project(its, "fieldkit")] == [2]
    one = inbox.lines(inbox.for_project(its, "Gorilla OpenCode"))
    assert not any(row.startswith("== ") for row in one)
