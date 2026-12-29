"""G19.551: a parked defect says what leaving it unbuilt costs the goal, in numbers, or says nothing-measured."""
import json

import pytest

from fieldkit import ideas

NOW = lambda: 1_700_000_000  # noqa: E731


@pytest.fixture
def root(tmp_path, monkeypatch):
    from fieldkit.autopilot import inbox
    monkeypatch.setattr(inbox, "INBOX", tmp_path / "inbox")
    monkeypatch.setattr(ideas, "ROOT", tmp_path)
    return tmp_path


def _run(root, *args):
    return ideas.main(["add", "One bundle at a time", "--why", "slow", "--from", "agent:x", "--defect", *args])


def test_defect_without_costs_is_refused_with_exit_2_and_the_fix(root, capsys):
    assert _run(root) == 2
    err = capsys.readouterr().err
    assert "--costs" in err and "nothing-measured WHY" in err
    with pytest.raises(ideas.NeedsCosts):
        ideas.add("t", "w", source="agent:x", root=root, defect=True, costs="a lot, soon")  # no number


def test_costs_with_a_number_prints_three_lines_and_is_saved(root, capsys):
    assert _run(root, "--costs", "caps the merge door at 430 merges a day") == 0
    out = capsys.readouterr().out.splitlines()
    assert "!! Parked, and it costs the goal" in out
    assert "   One bundle at a time: caps the merge door at 430 merges a day" in out
    assert "   Say to the AI: build it today, or: leave it parked." in out
    saved = json.loads((ideas.store_dir(root) / "ideas.json").read_text())["ideas"][0]
    assert saved["costs"] == "caps the merge door at 430 merges a day"


def test_nothing_measured_needs_a_why_and_prints_no_warning(root, capsys):
    assert _run(root, "--costs", "nothing-measured") == 2
    capsys.readouterr()
    assert _run(root, "--costs", "nothing-measured only a typo") == 0
    assert "!!" not in capsys.readouterr().out


def test_an_idea_without_defect_is_unchanged(root, capsys):
    assert ideas.main(["add", "Plain idea", "--why", "w"]) == 0
    assert "!!" not in capsys.readouterr().out


def test_review_shows_the_cost_on_the_first_screen(root):
    from fieldkit import review
    e = ideas.add("Bundle", "w", source="agent:x", root=root, defect=True, costs="430 merges a day")
    data = ideas._load(root)
    data["ideas"][0].pop("defect")
    ideas._save(data, root)
    rows = [r for r in review.entries(root) if r.get("ref") == e["id"]]
    assert rows and "430 merges a day" in rows[0]["what"]


def test_job_order_names_costs():
    from fieldkit.lifecycle import slotfill
    assert "--costs" in slotfill.ALL_STEPS and "nothing-measured" in slotfill.ALL_STEPS
