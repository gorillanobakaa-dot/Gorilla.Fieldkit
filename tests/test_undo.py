"""fk undo: one action journal; each covered verb's undo restores the exact prior state; a changed-since case is
refused; an owner decision is undone only by a person. Same on Windows and Linux (paths via tmp_path, no shell)."""
import json

import pytest

from fieldkit import ideas
from fieldkit.autopilot import inbox as ib
from fieldkit.method import undo

NOW = 1798000000.0


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(ib, "INBOX", tmp_path / "state" / "inbox")
    monkeypatch.setattr(ib, "_refresh", lambda: None)
    monkeypatch.delenv("FIELDKIT_UNDO_DIR", raising=False)
    return tmp_path


@pytest.fixture
def person(monkeypatch):
    from fieldkit.buildh import task
    monkeypatch.setattr(task, "owner_terminal", lambda: True)


def _tree(d):
    return {str(p.relative_to(d)): p.read_bytes() for p in sorted(d.rglob("*")) if p.is_file()}


def test_idea_add_is_journaled_and_undone_exactly(root):
    ideas.add("First", "does a", root=root, now=NOW)
    before = _tree(ideas.store_dir(root))
    ideas.add("Second", "does b", root=root, now=NOW)
    rows = undo.listing(root=root)
    assert len(rows) == 2 and "parked idea I-02" in rows[0]["words"] and rows[0]["reversible"]
    undo.undo(rows[0], root=root)
    assert _tree(ideas.store_dir(root)) == before
    assert "I-01" in undo.listing(root=root)[0]["words"]          # the undone one is gone from the list


def test_accept_idea_removes_its_brief_and_restores_the_store(root, person):
    ideas.add("Idea", "why", root=root, now=NOW)
    before = _tree(ideas.store_dir(root))
    ideas.set_status(["I-01"], "accepted", root=root, now=NOW)
    assert any("briefs" in k for k in _tree(ideas.store_dir(root)))
    e = undo.listing(root=root)[0]
    assert e["owner_only"] and "you accepted idea I-01" in e["words"]
    undo.undo(e, root=root)
    assert _tree(ideas.store_dir(root)) == before


def test_forget_is_undone(root, person):
    ideas.add("Idea", "why", root=root, now=NOW)
    before = _tree(ideas.store_dir(root))
    ideas.set_status(["I-01"], "forgotten", root=root, now=NOW)
    undo.undo(undo.listing(root=root)[0], root=root)
    assert _tree(ideas.store_dir(root)) == before


def test_changed_since_is_refused_with_a_reason(root):
    ideas.add("One", "a", root=root, now=NOW)
    ideas.add("Two", "b", root=root, now=NOW)
    older = undo.listing(root=root)[1]                  # undo the FIRST add after the second happened
    with pytest.raises(undo.Refused, match="changed since"):
        undo.undo(older, root=root)
    assert len(json.loads((ideas.store_dir(root) / "ideas.json").read_text())["ideas"]) == 2


def test_owner_decision_cannot_be_undone_by_a_model(root, person, monkeypatch):
    ideas.add("Idea", "why", root=root, now=NOW)
    ideas.set_status(["I-01"], "forgotten", root=root, now=NOW)
    e = undo.listing(root=root)[0]
    from fieldkit.buildh import task
    monkeypatch.setattr(task, "owner_terminal", lambda: False)
    monkeypatch.setattr(task, "owner_terminal_why", lambda: "an agent's shell")
    with pytest.raises(undo.Refused, match="only the owner"):
        undo.undo(e, root=root)
    assert json.loads((ideas.store_dir(root) / "ideas.json").read_text())["ideas"][0]["status"] == "forgotten"


@pytest.mark.parametrize("action,words", [("a", "approved inbox"), ("x", "dismissed inbox"), ("d", "marked inbox")])
def test_inbox_choices_are_undone(root, person, action, words):
    from fieldkit import review
    n = ib.add("Check this", "because", kind="hardline")["n"]
    before = _tree(ib.INBOX)
    e = {"type": "inbox", "ref": f"inbox {n}", "raw": ib.items("open")[0], "words": "", "title": "t"}
    review.apply([e], action, "", root=root, say=lambda *_: None, run=lambda *a, **k: None)
    assert _tree(ib.INBOX) != before
    jd = ib.INBOX.parent / "undo"
    row = undo.listing(journal=jd)[0]
    assert words in row["words"] and row["owner_only"]
    undo.undo(row, journal=jd)
    assert _tree(ib.INBOX) == before and ib.items("open")


def test_irreversible_verb_warns_before_and_is_listed_as_final(root):
    assert undo.final_warning("push") == "This cannot be undone."
    assert undo.final_warning("idea-add") == ""
    undo.record_final("push", "you pushed branch x", root=root)
    row = undo.listing(root=root)[0]
    assert not row["reversible"]
    with pytest.raises(undo.Refused, match="cannot be undone"):
        undo.undo(row, root=root)


def test_command_entry_runs_the_tools_own_inverse(root):
    seen = []
    undo.record_command("setting", "you changed the setting x", ["tool", "undo"], root=root)
    row = undo.listing(root=root)[0]

    class R:
        returncode = 0
    undo.undo(row, root=root, run=lambda argv, **k: seen.append(argv) or R())
    assert seen == [["tool", "undo"]]


def test_a_failed_action_that_changed_nothing_leaves_no_line(root):
    with pytest.raises(ideas.Refused):
        ideas.add("", "", root=root)
    assert undo.listing(root=root) == []


def test_journal_is_one_file_per_month_and_append_only(root):
    ideas.add("A", "a", root=root, now=NOW)
    files = list((root / "state" / "undo").glob("journal-*.jsonl"))
    assert len(files) == 1 and len(files[0].read_text().splitlines()) == 2     # begin + end


def test_json_listing_for_small_models(root, capsys, monkeypatch):
    ideas.add("A", "a", root=root, now=NOW)
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(root / "state" / "undo"))
    assert undo.main(["--json"]) == 0
    row = json.loads(capsys.readouterr().out)[0]
    assert row["reversible"] is True and row["n"] == 1 and "parked idea" in row["words"]


def test_unknown_verb_is_a_bug_not_silence(root):
    with pytest.raises(KeyError):
        with undo.record("nope", [root], root=root):
            pass
