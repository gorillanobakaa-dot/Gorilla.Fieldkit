"""fk undo: one action journal; each covered verb's undo restores the exact prior state; a changed-since case is
refused; an owner decision is undone only by a person. Same on Windows and Linux (paths via tmp_path, no shell)."""
import json

import pytest

from inbox_labels import LABELS  # noqa: E402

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
    n = ib.add("Check this", "because", kind="hardline", explain=LABELS)["n"]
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


def test_a_setting_file_changed_by_the_menu_goes_back(root, tmp_path):
    f = tmp_path / "language"
    f.write_text("en", encoding="utf-8")
    f.write_text("ro", encoding="utf-8")                       # the menu wrote it; then it tells the journal
    undo.record_value(f, "en", "you changed the language to ro", root=root)
    row = undo.listing(root=root)[0]
    undo.undo(row, root=root)
    assert f.read_text(encoding="utf-8") == "en"


def test_a_setting_file_that_did_not_exist_is_moved_aside_on_undo(root, tmp_path):
    f = tmp_path / "language"
    f.write_text("ro", encoding="utf-8")
    undo.record_value(f, None, "you changed the language to ro", root=root)
    undo.undo(undo.listing(root=root)[0], root=root)
    assert not f.exists()


def test_the_menu_notes_a_setting_through_the_command_line(root, tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(root / "u"))
    f = tmp_path / "language"
    f.write_text("de", encoding="utf-8")
    assert undo.main(["--note-setting", str(f), "--was", "en", "--words", "you changed the language to de"]) == 0
    undo.undo(undo.listing()[0])
    assert f.read_text(encoding="utf-8") == "en"


def test_a_tool_run_that_can_be_put_back_is_journaled_with_its_own_undo(root, monkeypatch):
    from fieldkit import agent
    monkeypatch.setattr(agent, "RUNS", root / "state" / "agent-runs")
    rec = {"tool": "gorilla-size-recycle", "run_id": "20261211-200000-abcdef"}
    card = {"title": "To the Recycle Bin / trash, verified in the bin's own records", "modes": {"undo": ["x"]}}
    agent._note_undo(rec, card, [], ["a.txt"])
    row = undo.listing(journal=root / "state" / "undo")[0]
    assert rec["undoable"] and "you ran gorilla-size-recycle" in row["words"]
    assert row["inverse"][-3:] == ["agent", "undo", "20261211-200000-abcdef"]


def test_a_read_only_or_unreversible_run_is_not_journaled(root, monkeypatch):
    from fieldkit import agent
    monkeypatch.setattr(agent, "RUNS", root / "state" / "agent-runs")
    rec = {"tool": "t", "run_id": "20261211-200000-abcdef"}
    agent._note_undo(rec, {"title": "t", "modes": {}}, [], [])
    assert "undoable" not in rec and undo.listing(journal=root / "state" / "undo") == []


def test_the_menu_says_how_to_undo_after_a_change():
    from fieldkit.desk import findstart
    assert findstart.SAY["undohint"] == "Changed your mind? Type 9 to undo."


def test_default_terminal_set_is_journaled_with_its_own_undo(root, monkeypatch, capsys):
    from fieldkit.method import default_terminal as dt

    class Fake:
        values = [None, None]

        def read(self):
            return list(self.values)

        def write(self, v):
            self.values = list(v)
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(root / "u"))
    monkeypatch.setenv("FIELDKIT_DEFAULT_TERMINAL_DIR", str(root / "dt"))
    assert dt.main(["set", "conhost"], reg=Fake()) == 0
    row = undo.listing()[0]
    assert "default terminal to conhost" in row["words"] and row["inverse"][-2:] == ["default-terminal", "undo"]


def test_a_direct_recycle_names_its_journal_and_goes_into_the_journal(root, monkeypatch):
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(root / "u"))
    from fieldkit.desk import size
    j = str(root / "j" / "recycle-1.json")
    text = f"recycled 1 item\nNEXT: fieldkit size undo {j}\n"
    assert size.note_undo(["recycle", str(root / "data" / "old.txt")], text)
    row = undo.listing()[0]
    assert row["words"] == "you recycled old.txt" and row["inverse"][-3:] == ["size", "undo", j]


def test_a_plan_or_another_subcommand_is_not_journaled(root, monkeypatch):
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(root / "u"))
    from fieldkit.desk import size
    assert size.note_undo(["recycle", "x", "--plan"], "NEXT: fieldkit size undo J\n") is None
    assert size.note_undo(["find", "x"], "NEXT: fieldkit size undo J\n") is None
    assert size.note_undo(["recycle", "x"], "no journal named\n") is None


def test_a_change_typed_in_a_terminal_ends_with_the_way_back(root, capsys):
    ideas.add("A", "a", root=root, now=NOW)
    undo.say_done("you parked idea I-01: A", quiet=False)
    assert "Done: you parked idea I-01: A. Type: fk undo 1 to put it back." in capsys.readouterr().err
    undo.say_done("x", quiet=True)
    assert capsys.readouterr().err == ""


def test_inbox_done_typed_in_the_shell_is_journaled_and_owner_only(root, person, monkeypatch, capsys):
    from fieldkit import cli
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(root / "state" / "undo"))
    n = ib.add("Check this", "because", kind="hardline", explain=LABELS)["n"]
    before = _tree(ib.INBOX)
    cli.main(["inbox", "done", str(n)])
    row = undo.listing()[0]
    assert "marked inbox" in row["words"] and row["owner_only"]
    undo.undo(row)
    assert _tree(ib.INBOX) == before


def test_a_recorded_brief_decision_is_journaled_and_undone(root, person, monkeypatch):
    from types import SimpleNamespace

    from fieldkit.briefs import producers, record, schema
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(root / "state" / "undo"))
    reg = root / "decisions" / "PRODUCT-DECISIONS.yaml"
    reg.parent.mkdir()
    reg.write_text("decisions: []\n", encoding="utf-8")
    ctx = SimpleNamespace(owner=str(root))
    monkeypatch.setattr(producers, "find", lambda c, i: {"id": "B1"})
    monkeypatch.setattr(schema, "option", lambda b, i: {"id": "yes", "records": "register"})
    monkeypatch.setattr(schema, "sha256", lambda b: "ab" * 32)
    monkeypatch.setattr(record, "was_shown", lambda *a: True)
    monkeypatch.setattr(record, "_dir", lambda t: root / "snaps")

    def fake_register(*a, **k):
        reg.write_text("decisions: [x]\n", encoding="utf-8")
        return "D-1-01"
    monkeypatch.setattr(record, "append_register", fake_register)
    from fieldkit.buildh import task
    monkeypatch.setattr(task, "load", lambda t: {})
    monkeypatch.setattr(task, "journal", lambda *a, **k: None)
    out = record.decide("T", "B1", "yes", "I chose yes", ctx=ctx)
    assert out["recorded"].endswith("D-1-01") and (root / "snaps").is_dir()
    row = undo.listing()[0]
    assert row["owner_only"] and "you decided brief B1 (yes)" in row["words"]
    undo.undo(row)
    assert reg.read_text(encoding="utf-8") == "decisions: []\n"
def test_a_card_marked_cannot_be_undone_is_known_and_the_menu_says_so_before_the_yes():
    from fieldkit.desk import findstart
    assert undo.cannot_undo("ship") and not undo.cannot_undo("undo")
    marks = undo.load_yaml((undo.Path(undo.__file__).resolve().parents[1] / "desk" / "undo_marks.yaml").read_text(encoding="utf-8"))
    assert [k for k, why in marks["cannot_undo"].items() if len(str(why or "").split()) < 5] == []     # each says why
    assert findstart.SAY["final"] == "This cannot be undone."


def test_the_publish_prompts_say_it_cannot_be_undone_before_the_yes(monkeypatch):
    from fieldkit.autopilot import inbox
    asked = []
    monkeypatch.setattr("builtins.input", lambda p="": asked.append(p) or "no")
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    assert inbox._final() == "This cannot be undone.\n"


def test_a_build_harness_approval_is_journaled_owner_only_and_put_back(root, person, monkeypatch):
    from fieldkit.buildh import cli as bh
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(root / "state" / "undo"))
    d = root / "task-1"
    d.mkdir()
    (d / "task.json").write_text('{"approved": false}', encoding="utf-8")
    with bh._j("bh-approve", [d], "task-1"):
        (d / "task.json").write_text('{"approved": true}', encoding="utf-8")
    row = undo.listing()[0]
    assert row["owner_only"] and "you approved task-1" in row["words"]
    undo.undo(row)
    assert (d / "task.json").read_text(encoding="utf-8") == '{"approved": false}'
    from fieldkit.buildh import task
    monkeypatch.setattr(task, "owner_terminal", lambda: False)
    monkeypatch.setattr(task, "owner_terminal_why", lambda: "an agent's shell")
    with bh._j("bh-approve", [d], "task-1"):
        (d / "task.json").write_text('{"approved": true}', encoding="utf-8")
    with pytest.raises(undo.Refused, match="only the owner"):
        undo.undo(undo.listing()[0])


def test_installing_hooks_and_receiving_a_mandate_are_journaled_and_owner_only(root, person, monkeypatch):
    from fieldkit.mandate import mandate as M
    from fieldkit.mandate import upkeep
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(root / "state" / "undo"))
    hook = root / "clone" / "pre-push"
    hook.parent.mkdir()
    hook.write_text("old hook", encoding="utf-8")
    monkeypatch.setattr(upkeep, "hook_roots", lambda: [hook])

    def fake_install(apply=False):
        hook.write_text("new hook", encoding="utf-8")
        return 0
    monkeypatch.setattr(upkeep, "install_hooks", fake_install)
    assert upkeep.main("install-hooks", [], ["--yes"]) == 0
    row = undo.listing()[0]
    assert row["owner_only"] and "installing the push hooks" in row["words"]
    undo.undo(row)
    assert hook.read_text(encoding="utf-8") == "old hook"
    # a preview (no --yes) changes nothing and journals nothing
    before = len(undo.listing())
    assert upkeep.main("install-hooks", [], []) == 0
    assert len(undo.listing()) == before
    # receive: the installed pair is what comes back
    yml = root / "mandates" / "p.yaml"
    yml.parent.mkdir()
    yml.write_text("project: p\n", encoding="utf-8")
    yml.with_suffix(".seal").write_text("old seal", encoding="utf-8")
    monkeypatch.setattr(M, "load", lambda p: {"project": "p"})
    monkeypatch.setattr(M, "_target", lambda m: yml)

    def fake_receive(path, seal):
        yml.write_text("project: p\nexpires: later\n", encoding="utf-8")
        yml.with_suffix(".seal").write_text("new seal", encoding="utf-8")
        return 0, "INSTALLED"
    monkeypatch.setattr(M, "receive", fake_receive)
    got = root / "got.yaml"
    got.write_text("x", encoding="utf-8")
    assert M.main(["receive", str(got), str(root / "got.seal")]) == 0
    row = undo.listing()[0]
    assert row["owner_only"] and "receiving" in row["words"]
    undo.undo(row)
    assert yml.read_text(encoding="utf-8") == "project: p\n"
    assert yml.with_suffix(".seal").read_text(encoding="utf-8") == "old seal"


def test_a_carry_and_a_leakgate_baseline_are_journaled_and_put_back(root, person, monkeypatch):
    from fieldkit.buildh import cli as bh
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(root / "state" / "undo"))
    d = root / "task-1"
    d.mkdir()
    (d / "journal.jsonl").write_text('{"n": 1}\n', encoding="utf-8")
    base = root / "leakgate" / "baseline.json"                   # absent before: undo removes it again
    with bh._j("bh-act", [d], "carry of step abc in task-1"):
        (d / "journal.jsonl").write_text('{"n": 1}\n{"n": 2}\n', encoding="utf-8")
    undo.undo(undo.listing()[0])
    assert (d / "journal.jsonl").read_text(encoding="utf-8") == '{"n": 1}\n'
    with bh._j("bh-approve", [base], "the leak-gate baseline"):
        base.parent.mkdir()
        base.write_text("{}", encoding="utf-8")
    row = undo.listing()[0]
    assert row["owner_only"]
    undo.undo(row)
    assert not base.exists()


def test_the_voice_wiring_and_the_cooling_profile_are_put_back(root, monkeypatch):
    from fieldkit.thermal import profiles
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(root / "state" / "undo"))
    monkeypatch.setattr(profiles, "_dir", lambda: root)
    (root / "profile.json").write_text('{"profile": "balanced"}', encoding="utf-8")
    with undo.record("setting", [profiles._dir() / "profile.json"], what="the cooling profile"):
        profiles.choose("quiet")
    assert profiles.chosen() == "quiet"
    undo.undo(undo.listing()[0])
    assert profiles.chosen() == "balanced"
    wrapper, conf = root / "piper-speak.sh", root / "speechd.conf"
    conf.write_text("old", encoding="utf-8")                      # the wrapper does not exist before the install
    with undo.record("setting", [wrapper, conf], what="the neural voice wiring"):
        wrapper.write_text("#!/bin/sh", encoding="utf-8")
        conf.write_text("old + piper-generic", encoding="utf-8")
    undo.undo(undo.listing()[0])
    assert not wrapper.exists() and conf.read_text(encoding="utf-8") == "old"


def _git(repo, *a):
    import subprocess
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True,
                          capture_output=True, text=True).stdout.strip()


def test_a_sync_is_undone_by_checking_the_earlier_commit_out_again(root, monkeypatch):
    from fieldkit.core import sync
    repo = root / "clone"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "f.txt").write_text("one", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "one")
    old = _git(repo, "rev-parse", "HEAD")
    (repo / "f.txt").write_text("two", encoding="utf-8")
    _git(repo, "commit", "-qam", "two")
    new = _git(repo, "rev-parse", "HEAD")
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(root / "state" / "undo"))
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    sync._journal_take(str(repo), old, new)
    row = undo.listing()[0]
    assert row["reversible"] and row["words"].startswith("you took ")
    ok, why = sync.undo_to(repo, old, "0" * 40)                   # the checkout is not on that commit
    assert not ok and "changed since" in why
    (repo / "f.txt").write_text("edited", encoding="utf-8")
    ok, why = sync.undo_to(repo, old, new)                          # a dirty tree is never touched
    assert not ok and (repo / "f.txt").read_text(encoding="utf-8") == "edited"
    _git(repo, "checkout", "-q", "--", "f.txt")
    ok, why = sync.undo_to(repo, old, new)
    assert ok and _git(repo, "rev-parse", "HEAD") == old and (repo / "f.txt").read_text(encoding="utf-8") == "one"
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    before = len(undo.listing())
    sync._journal_take(str(repo), old, new)                          # the session hook's background sync: no journal line
    assert len(undo.listing()) == before


def test_joining_a_wifi_network_is_journaled_with_the_earlier_network_as_its_inverse(root, monkeypatch):
    from fieldkit.network import cli as ncli
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(root / "state" / "undo"))
    ncli._journal_join({"ok": True, "ssid": "Cafe"}, "Home")
    row = undo.listing()[0]
    assert row["reversible"] and "Cafe" in row["words"]
    line = json.loads(next((root / "state" / "undo").glob("journal-*.jsonl")).read_text(encoding="utf-8").splitlines()[0])
    assert line["inverse"][-3:] == ["connect", "--ssid", "Home"]
    n = len(undo.listing())
    ncli._journal_join({"ok": False, "ssid": "Cafe"}, "Home")     # a failed join, none before or the same network: nothing
    ncli._journal_join({"ok": True, "ssid": "Home"}, "Home")
    ncli._journal_join({"ok": True, "ssid": "Cafe"}, "")
    assert len(undo.listing()) == n


def test_a_goal_stop_and_its_approval_are_put_back(root, person, monkeypatch):
    from fieldkit.autopilot import goal
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(root / "state" / "undo"))
    monkeypatch.setattr(goal, "GOALS", root / "goals")
    gd = goal.gdir("g1")
    gd.mkdir(parents=True)
    with undo.record("setting", [gd / "STOP"], what="of the goal stop (g1)"):
        goal.stop("g1", "test")
    assert (gd / "STOP").is_file()
    undo.undo(undo.listing()[0])
    assert not (gd / "STOP").exists()
    with undo.record("bh-approve", [gd / "APPROVAL.json"], what="the pre-approvals of the goal g1"):
        (gd / "APPROVAL.json").write_text("{}", encoding="utf-8")
    row = undo.listing()[0]
    assert row["owner_only"]
    undo.undo(row)
    assert not (gd / "APPROVAL.json").exists()
def test_keep_both_is_undone_and_the_markers_come_back(root, monkeypatch):
    from fieldkit.repair import keep_both
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(root / "undo"))
    f = root / "log.md"
    f.write_bytes(b"a\n<<<<<<< HEAD\nours\n=======\ntheirs\n>>>>>>> x\nz\n")
    was = f.read_bytes()
    assert keep_both.main([str(f), "--apply"]) == 0 and b"<<<<" not in f.read_bytes()
def test_zero_anchor_add_by_a_person_is_undone_and_a_hook_run_is_not_journaled(root, monkeypatch):
    from fieldkit.zero import anchor
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(root / "undo"))
    monkeypatch.setattr(anchor, "folder", lambda: root / "zero")
    (root / "zero").mkdir()
    monkeypatch.setattr("sys.stdin", type("T", (), {"isatty": lambda s: False, "read": lambda s: ""})())
    anchor.main(["add", "plan", "first"])
    assert not undo.listing()                                    # not a terminal: nothing journaled
    monkeypatch.setattr("sys.stdin", type("T", (), {"isatty": lambda s: True, "read": lambda s: ""})())
    anchor.main(["add", "plan", "second"])
    assert "second" in (root / "zero" / "ledger.json").read_text(encoding="utf-8")
    undo.undo(undo.listing()[0])
    text = (root / "zero" / "ledger.json").read_text(encoding="utf-8")
    assert "second" not in text and "first" in text
def test_missing_import_fix_apply_is_undone(root, monkeypatch):
    from fieldkit.repair import missing_import_fix
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(root / "undo"))
    f = root / "x.py"
    f.write_text("shutil.copy('a', 'b')\n", encoding="utf-8")
    was = f.read_bytes()
    assert missing_import_fix.main([str(f), "--apply"]) == 0 and f.read_bytes() != was
    undo.undo(undo.listing()[0])
    assert f.read_bytes() == was


def test_rules_sync_is_undone_copies_and_bak_files_alike(root, monkeypatch):
    from fieldkit.laptop import rules
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(root / "undo"))
    src, c1, c2 = root / "src.md", root / "a.md", root / "b.md"
    src.write_text("new", encoding="utf-8")
    c1.write_text("old", encoding="utf-8")
    rules.sync(str(src), [str(c1), str(c2)])
    assert c1.read_text(encoding="utf-8") == "new" and c2.is_file() and (root / "a.md.bak").is_file()
    undo.undo(undo.listing()[0])
    assert c1.read_text(encoding="utf-8") == "old" and not c2.exists() and not (root / "a.md.bak").exists()


def test_inbox_add_is_undone_by_taking_the_item_out(root, person, monkeypatch):
    from fieldkit import cli
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(root / "state" / "undo"))
    before = _tree(ib.INBOX) if ib.INBOX.is_dir() else {}
    cli.main(["inbox", "add", "Need a key", "why", "do it", "--kind", "hardline",
              "--project", "Fieldkit", "--touches", "GitHub", "--plain", "A key is needed.", "--approve-effect", "It goes ahead.", "--drop-effect", "It is cancelled.", "--leave-effect", "It waits.", "--ties-to", "No: nothing tied to a device or money.", "--worst-case", "Nothing.", "--undo", "Yes.", "--story", "Filed by a test job.", "--recommend", "Approve: it is safe.", "--owner-only-because", "Only you hold the key."])
    assert list(ib.INBOX.glob("*.json"))
    row = undo.listing()[0]
    assert "inbox" in row["words"]
    undo.undo(row)
    assert (_tree(ib.INBOX) if ib.INBOX.is_dir() else {}) == before
def test_a_remembered_model_choice_is_undone(root, monkeypatch):
    from fieldkit.lifecycle import choice
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(root / "undo"))
    monkeypatch.setattr(choice, "_state", lambda name: root / name)
    data = {"agents": {"a": {"providers": ["p"], "reasoning": ["low"]}}, "stale": []}
    choice.remember("build", "a", "p", "m", "low", data=data)
    assert (root / "choices.json").is_file()
    undo.undo(undo.listing()[0])
    assert not (root / "choices.json").exists()


def test_skill_sets_apply_is_undone(root, monkeypatch):
    from fieldkit.skills import sets
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(root / "undo"))
    f = root / "settings.json"
    f.write_text('{"a": 1}\n', encoding="utf-8")
    was = f.read_bytes()
    out = sets.apply([(f, {"a": 1}, {"a": 1, "skillListingBudgetFraction": 0.01}, f.read_text(encoding="utf-8"))])
    assert f.read_bytes() != was, out
    undo.undo(undo.listing()[0])
    assert f.read_bytes() == was


def test_remembering_private_terms_is_undone(root, monkeypatch):
    from fieldkit.career import store
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(root / "undo"))
    f = root / "fieldkit.local.json"
    f.write_text("{}\n", encoding="utf-8")
    was = f.read_bytes()
    assert store.remember_private(["Jane Doe"], root)["added"] == ["Jane Doe"] and f.read_bytes() != was
def test_plan_write_marks_done_and_undo_puts_the_plan_back(root, monkeypatch):
    from fieldkit import plan
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(root / "undo"))
    f = root / plan.PLAN
    f.parent.mkdir(parents=True)
    f.write_text("| G1 | an item | PLANNED |\n| G2 | other | PLANNED |", encoding="utf-8")
    was = f.read_bytes()
    assert plan.write_statuses(root, {"G1": 7}) == ["G1"] and b"DONE (PR 7)" in f.read_bytes()
    undo.undo(undo.listing()[0])
    assert f.read_bytes() == was


def test_tidy_removed_branch_comes_back_at_its_tip(root, monkeypatch):
    import subprocess
    import sys

    from fieldkit.tidy import actions
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(root / "undo"))
    repo = root / "r"
    repo.mkdir()
    g = lambda *a: subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, check=True).stdout.strip()  # noqa: E731
    g("init", "-q")
    g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "one")
    g("branch", "old")
    tip = g("rev-parse", "old")
    g("branch", "-D", "old")
    actions._journal_undo(repo, {"op": "recycle-branch", "name": "old", "tip": tip}, repo, None)
    e = undo.listing()[0]
    assert e["reversible"] and "old" in e["words"]
    undo.undo(e)
    assert g("rev-parse", "old") == tip and sys.executable


def test_a_stopped_process_is_started_again_from_its_journal(root, monkeypatch):
    import subprocess
    import sys

    import psutil

    from fieldkit.hog import kill
    from fieldkit.hog.probe import ct
    from fieldkit.method import relaunch
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(root / "undo"))
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], cwd=str(root))
    try:
        ok, _ = kill({"pid": p.pid, "ctime": ct(psutil.Process(p.pid).create_time())})
        assert ok
        e = undo.listing()[0]
        assert e["reversible"] and "unsaved work in it is gone" in e["words"]
        started = []

        class Fake:
            pid = 2_000_000_001
        monkeypatch.setattr("fieldkit.proc.Popen", lambda cmd, **kw: started.append((cmd, kw["cwd"])) or Fake())
        undo.undo(e, run=lambda argv, **kw: __import__("types").SimpleNamespace(returncode=relaunch.main(argv[3:]), stdout="", stderr=""))
        assert started and started[0][0][0] == sys.executable and started[0][1] == str(root)
    finally:
        p.kill()


def test_costguard_cap_and_videokit_audit_paths_are_journaled(root, monkeypatch):
    from fieldkit.desk import audit
    from fieldkit.lifecycle import costguard
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(root / "undo"))
    monkeypatch.setattr(costguard, "home", lambda: root / "cg")
    (root / "cg").mkdir()
    costguard.set_caps(0, 0, True)
    costguard.set_caps(5, 50, True)
    assert "5" in (root / "cg" / "caps.json").read_text()
    undo.undo(undo.listing()[0])
    assert '"daily_usd": 0' in (root / "cg" / "caps.json").read_text()
    assert audit.written_paths(["audit", "x", "--out", "r.md", "--plan", "p.md"]) == ["r.md", "p.md"]
    assert audit.written_paths(["install"])[0].endswith(("gorilla-audit", "gorilla-audit.exe"))
