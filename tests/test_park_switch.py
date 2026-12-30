"""P171 today or park: with the owner's switch on, no command adds a plan row and every finding is in the ideas list."""
import pytest

from fieldkit import gaps, ideas, masterplan, parkswitch, planrows
from fieldkit.core import settings
from fieldkit.gaps import roadblock
from fieldkit.lifecycle import keeper

GAP = {"id": "G11.45-hook-x", "kind": "hook", "what": "a hook", "fix": "install it"}


@pytest.fixture
def root(tmp_path, monkeypatch):
    from fieldkit.autopilot import inbox
    from fieldkit.buildh import task
    monkeypatch.setattr(inbox, "INBOX", tmp_path / "inbox")
    monkeypatch.setattr(task, "owner_terminal", lambda: True)
    monkeypatch.setattr(ideas, "state_root", lambda _root=None: tmp_path)
    monkeypatch.setattr(settings, "state_root", lambda _root=None: tmp_path)
    return tmp_path


def _rows(root):
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*.md")
                  if p.parent.name in ("rows", "done"))


def _add_everywhere(root):
    planrows.put("P900", state="OPEN", text="by hand", root=root)
    (root / "TODO.md").write_text("- [ ] from a second list\n", encoding="utf-8")
    masterplan.merge_list(root, "TODO.md")
    keeper.write_gap_row("G11.45-places-low", "OPEN", "places are low")
    roadblock.write("roadblock: the door is shut", "a test", where=root / "state" / "gaps" / "rows")
    gaps.rows([GAP], write=True, folder=root / "docs" / "plan" / "rows")


def test_on_no_command_adds_a_row_and_every_finding_is_an_idea(root, capsys):
    parkswitch.set_on(True, root)
    _add_everywhere(root)
    assert _rows(root) == []
    found = ideas.listing(root=root)
    assert len(found) == 5
    text = " ".join(e["title"] + " " + e["what"] for e in found)
    for word in ("by hand", "second list", "places are low", "door is shut", "G11.45-hook-x"):
        assert word in text
    assert "park switch is on" in capsys.readouterr().out
    _add_everywhere(root)                                       # a loop's next round parks nothing twice
    assert len(ideas.listing(root=root)) == 5


def test_off_the_same_commands_add_rows(root):
    _add_everywhere(root)
    assert len(_rows(root)) == 5
    assert ideas.listing(root=root) == []


def test_on_a_row_already_on_the_list_is_still_written(root):
    planrows.put("P900", state="OPEN", text="old work", root=root)
    parkswitch.set_on(True, root)
    path, row = planrows.put("P900", state="DONE", root=root)
    assert path.is_file() and row["state"] == "DONE"


def test_on_accepting_an_idea_leaves_it_parked(root):
    e = ideas.add("t", "w", root=root)
    parkswitch.set_on(True, root)
    with pytest.raises(ideas.Refused, match="park switch"):
        ideas.set_status([e["id"]], "accepted", root=root)
    assert ideas.listing("parked", root=root)[0]["id"] == e["id"]
    assert _rows(root) == []


def test_on_an_approve_all_still_approves_the_other_items(root, monkeypatch):
    """Zero's reading of the change, 2026-12-30: the first idea stopped the whole approval."""
    from fieldkit import review
    e = ideas.add("t", "w", root=root)
    parkswitch.set_on(True, root)
    done, said = [], []

    class Box:
        option_answer = staticmethod(lambda raw, words: "")
        done = staticmethod(lambda n, note: done.append(n))
        keep_approved = staticmethod(lambda n, answer="": done.append(n))
    monkeypatch.setattr(review, "_inbox", lambda: Box)
    monkeypatch.setattr(review, "held", lambda raw: "no command")
    monkeypatch.setattr(review, "owner_hand", lambda raw: False)
    chosen = [{"type": "idea", "raw": {"id": e["id"]}, "ref": e["id"], "words": False},
              {"type": "inbox", "raw": {"n": 7}, "ref": "#7", "words": False}]
    review.apply(chosen, "a", "", root, say=said.append)
    assert done == [7]
    assert e["id"] in said[0] and "park switch is on" in said[0]
    assert ideas.listing("parked", root=root)[0]["id"] == e["id"]


def test_only_the_owner_sets_it_and_anybody_reads_it(root, monkeypatch):
    from fieldkit.buildh import task
    monkeypatch.setattr(task, "owner_terminal", lambda: False)
    with pytest.raises(ideas.Refused, match="only the owner"):
        parkswitch.set_on(True, root)
    assert parkswitch.is_on(root) is False
    monkeypatch.setattr(task, "owner_terminal", lambda: True)
    parkswitch.set_on(True, root)
    parkswitch.set_on(False, root)
    assert parkswitch.is_on(root) is False


def test_a_state_file_that_cannot_be_read_counts_as_on(root):
    parkswitch.path(root).parent.mkdir(parents=True)
    parkswitch.path(root).write_text("{", encoding="utf-8")
    assert parkswitch.is_on(root) is True
