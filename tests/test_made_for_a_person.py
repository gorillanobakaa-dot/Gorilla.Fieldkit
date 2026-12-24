"""Condition 8 of `fieldkit integration check`: a new tool says what a person must hold in mind, four things at most
(Cowan, 2001), and what a second press does (owner, 2026-12-24)."""
from pathlib import Path

import pytest
import yaml

from fieldkit.integration import core, scaffold, selftest

ROOT = Path(__file__).resolve().parent.parent
TWICE = "the second press changes nothing"


class _Repo:
    def __init__(self, backlog=None):
        self.backlog = backlog

    def text(self, rel):
        return self.backlog if rel == "fieldkit/desk/person_baseline.txt" else None


@pytest.mark.parametrize("person,ok", [
    ({"holds": ["a"], "twice": TWICE}, True), ({"holds": list("abcd"), "twice": TWICE}, True),
    ({"holds": list("abcde"), "twice": TWICE}, False), ({"holds": [], "twice": TWICE}, False),
    ({"holds": [" "], "twice": TWICE}, False), ({"holds": ["a"], "twice": ""}, False), (None, False), ("yes", False)])
def test_four_things_at_most_and_an_answer_for_the_second_press(person, ok):
    card = {"id": "new", "person": person}
    assert (core.person_gap(_Repo(), card, "w") is None) == ok
    assert core.person_gap(_Repo("# old cards\nnew\n"), card, "w") is None        # an older card waits in the backlog


def test_the_check_names_a_tool_made_without_it(tmp_path):
    selftest.build(tmp_path, "fieldkit", ("tool", "8-person"))
    gaps = {g["surface"] for g in core.run_check(tmp_path, strict=True)["gaps"] if g["capability"] == "alpha"}
    assert "8-person" in gaps


def test_the_person_who_builds_a_tool_reads_the_reason_in_the_template():
    text = scaffold.blank()
    assert "Cowan, 2001" in text and "holds" in yaml.safe_load(text)["person"]


def test_the_backlog_names_only_real_cards_that_still_lack_it():
    cards = {str(c["id"]): c for c in yaml.safe_load((ROOT / "fieldkit/desk/tools.yaml").read_text(encoding="utf-8"))["tools"]}
    ids = core._backlog_ids(core.Repo(ROOT), "fieldkit/desk/person_baseline.txt")
    assert ids <= set(cards), sorted(ids - set(cards))[:5]
    assert not [i for i in ids if not core.person_problems(cards[i].get("person"))]
