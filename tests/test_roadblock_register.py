"""G15.46: one register for every roadblock, one yes/no per costly one, and a report that names a blocker needs its id."""
import pytest

from fieldkit.github import findings
from fieldkit.sitrep import check, parse, roadblock_problems


@pytest.fixture
def env(tmp_path):
    (tmp_path / "f.yaml").write_text("findings: []\n", encoding="utf-8")
    asked = []

    def add_item(title, why, **kw):
        asked.append((title, why, kw))
        return {"n": len(asked), "routed": "owner", "kind": kw.get("kind")}
    return {"path": tmp_path / "f.yaml", "reg": tmp_path / "r.json", "add_item": add_item, "asked": asked}


def add(env, title, cost, owner=True, kind="rule"):
    return findings.add_roadblock(title, "seen", cost, kind, owner, "change X", path=env["path"], reg=env["reg"],
                                  now=1_800_000_000, add_item=env["add_item"])


def rows(env):
    return findings.load_all(env["path"], env["reg"])


def test_add_registers_and_the_question_is_one_short_line(env):
    row, new = add(env, "a rule clashes", 5)
    assert new and row["id"].startswith("R-")
    title, why, kw = env["asked"][0]
    assert kw["kind"] == "roadblock" and "\n" not in why
    assert why.startswith("Eliminate this roadblock? a rule clashes. It costs 5.0 a day. YES = change X. NO = keep it, because")
    assert row["id"] in {r["id"] for r in rows(env)}


def test_the_same_roadblock_is_never_asked_twice(env):
    a, _ = add(env, "a rule clashes", 5)
    b, new = add(env, "A  rule clashes", 7)
    assert a["id"] == b["id"] and not new and len(env["asked"]) == 1
    assert [r["cost_per_day"] for r in rows(env)] == [7.0]


def test_a_fourth_question_waits_and_the_costliest_goes_first(env):
    for i, c in enumerate((1, 2, 3)):
        add(env, f"rb{i}", c)
    add(env, "low", 0.5)
    add(env, "high", 99)
    assert len(env["asked"]) == 3
    by = {r["what"]: r for r in rows(env)}
    assert not by["low"].get("asked") and not by["high"].get("asked")
    findings.answer(by["rb0"]["id"], True, path=env["path"], reg=env["reg"])
    add(env, "rb0", 1)
    asked_now = {r["what"] for r in rows(env) if r.get("asked")}
    assert "high" in asked_now and "low" not in asked_now


def test_a_no_needs_its_reason_and_is_asked_again_only_when_the_cost_doubles(env):
    r, _ = add(env, "slow gate", 10)
    with pytest.raises(ValueError):
        findings.answer(r["id"], False, "", path=env["path"], reg=env["reg"])
    findings.answer(r["id"], False, "the gate protects us", path=env["path"], reg=env["reg"])
    add(env, "slow gate", 15)
    assert len(env["asked"]) == 1
    kept = rows(env)[0]
    assert kept["status"] == "kept" and kept["no_because"] == "the gate protects us"
    add(env, "slow gate", 20)
    assert len(env["asked"]) == 2


def test_a_kept_roadblock_never_makes_the_command_exit_3(env):
    r, _ = add(env, "slow gate", 10)
    findings.answer(r["id"], False, "worth it", path=env["path"], reg=env["reg"])
    assert findings.overdue(rows(env), 4_000_000_000) == []


def test_the_cli_verb_add(env, capsys):
    rc = findings.verb_main(["add", "t", "--proof", "p", "--cost-per-day", "2", "--kind", "timer"], path=env["path"],
                            reg=env["reg"], add_item=env["add_item"])
    assert rc == 0 and "added" in capsys.readouterr().out and not env["asked"]
    assert findings.verb_main(["add", "t2", "--kind", "timer"], path=env["path"], reg=env["reg"]) == 2


REPORT = """# Sitrep
## One line
All done.
## What I need from you
Nothing.
## Where we started
A job.
## What happened
We fixed it.
## What was achieved
Merged.
## Where we are now
{now}
## What is left
{left}
"""


def sec(now, left):
    return parse(REPORT.format(now=now, left=left))["sections"]


def test_a_blocker_line_without_an_id_fails_and_names_the_command():
    p = roadblock_problems(sec("The upload is stuck on the gate.", "Nothing."))
    assert len(p) == 1 and "fk gh-findings add" in p[0] and "stuck on the gate" in p[0]


@pytest.mark.parametrize("line", ["The upload is stuck on the gate (F28).", "Waiting on the owner, inbox 412.",
                                  "Blocked by R-1a2b3c.", "All merged."])
def test_a_blocker_line_with_an_id_or_no_blocker_passes(line):
    assert roadblock_problems(sec(line, line)) == []


def test_romanian_words_and_other_sections_are_handled():
    assert roadblock_problems(sec("Totul e blocat de poarta.", "Nothing."))
    other = parse(REPORT.format(now="ok", left="ok").replace("Merged.", "It was blocked once."))["sections"]
    assert roadblock_problems(other) == []


def test_check_runs_it():
    r = check(REPORT.format(now="Nothing is stuck on the gate again.", left="Nothing."))
    assert any("roadblock without an id" in p for p in r["problems"])


def test_a_roadblock_question_reaches_the_owner_inbox_not_the_ledger(tmp_path, monkeypatch):
    from inbox_labels import LABELS
    from fieldkit.autopilot import inbox
    monkeypatch.setattr(inbox, "INBOX", tmp_path / "inbox")
    monkeypatch.setattr(inbox, "ledger_file", lambda: tmp_path / "ledger.jsonl")
    monkeypatch.setattr(inbox, "_refresh", lambda: None)
    res = inbox.add("Eliminate roadblock R-1?", "Eliminate this roadblock? x. It costs 1 a day. YES = y. NO = keep it, because z.",
                    kind="roadblock", explain=LABELS)
    assert res.get("routed") != "ledger" and res["kind"] == "roadblock" and res["n"] == 1
    assert (tmp_path / "inbox" / "0001-roadblock.json").is_file()
