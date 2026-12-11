"""P53 G8.9: what Gorilla OpenCode carries. Its fieldkit_find reads find.tsv, fieldkit_describe reads catalogue.json and
fieldkit_run asks this Fieldkit by id: all three must name the same tools with the same cards."""
from fieldkit import agent
from fieldkit.desk import cards, finder, findlist


def _export():
    every = cards.all_cards()
    cat = cards.catalogue(every)
    return every, cat, finder.carried(findlist.export(), cat)


def test_find_offers_exactly_the_tools_the_catalogue_describes():
    _, cat, listed = _export()
    found = {key[len("tool:"):] for key, row in listed.items() if row[1] == "tool"}
    described = {t["id"] for t in cat["tools"]}
    assert described and found == described, sorted(found ^ described)[:20]


def test_every_carried_tool_runs_from_the_same_card_it_was_described_from():
    every, cat, _ = _export()
    wrong = []
    for t in cat["tools"]:
        card = agent.describe(t["id"], every)
        if (card["id"] != t["id"] or card.get("safety") != t["safety"]
                or [i["name"] for i in card.get("inputs") or []] != [i["name"] for i in t["inputs"]]
                or not card.get("entry")):
            wrong.append(t["id"])
    assert not wrong, wrong[:20]
