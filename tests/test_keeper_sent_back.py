"""G17.111: a job the reviewer sent back gets one second round by itself, with the reviewer's finding in its brief.
Read from the ledger on 2026-12-23: 12 jobs ended `failed, verdict send_back` in 21 hours and no rule followed them."""
import pytest

from fieldkit.lifecycle import keeper
from tests.test_lifecycle_keeper import CFG, NOW, Fake, ledger_row

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")

SCFG = dict(CFG, rules=dict(CFG["rules"], sent_back={"enabled": True, "max_rounds": 1}))
WHY = "tests/heat_wait_mutations.yaml has only two of the three required mutations"


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "k"))
    monkeypatch.setenv("FIELDKIT_KEEPER_NO_SCHEDULE", "1")
    return Fake(tmp_path)


def sent_back(tid, brief, **kw):
    return ledger_row(tid, "failed", brief, "gone-folder", verdict="send_back", verdict_why=WHY, plan="", **kw)


def brief_of(tmp_path, name="heat.md"):
    b = tmp_path / name
    b.write_text("# Work waits for a cool processor\nSTEP 1: write the three mutations.\n", encoding="utf-8")
    return b


def rounds(env):
    return [(b.name, kw) for b, kw in env.started if b.name.startswith("round2-")]


def test_a_sent_back_job_gets_a_second_round_with_the_finding(env, tmp_path):
    env.led = {"T-a": sent_back("T-a", brief_of(tmp_path), pr="https://x/pull/7", branch="fix/heat",
                                note_file=str(tmp_path / "whole-report.md"))}
    r = keeper.tick(env, SCFG, NOW)
    (name, kw), = rounds(env)
    assert name == "round2-T-a.md" and kw["again"] == "the reviewer sent T-a back" and "worktree" not in kw
    text = env.started[-1][0].read_text(encoding="utf-8")
    assert text.startswith("# Work waits for a cool processor") and "ROUND 2 (keeper" in text
    assert f"THE REVIEWER FOUND:\n{WHY}" in text and "pull request https://x/pull/7, branch fix/heat" in text
    assert "whole-report.md" in text
    assert any(a["rule"] == "sent_back" and a["ok"] and "second round for T-a" in a["what"] for a in r["actions"])


def test_it_is_asked_once_not_at_every_pass(env, tmp_path):
    env.led = {"T-a": sent_back("T-a", brief_of(tmp_path))}
    said = []
    for i in range(4):
        said += [a for a in keeper.tick(env, SCFG, NOW + 300 * i)["actions"] if a["rule"] == "sent_back"]
    assert len(rounds(env)) == 1 and len(said) == 1


def test_a_full_computer_makes_it_wait_and_nothing_is_dropped(env, tmp_path):
    env.led = {"T-a": sent_back("T-a", brief_of(tmp_path))}
    env.slot = False
    keeper.tick(env, SCFG, NOW)
    assert rounds(env) == []
    env.slot = True
    keeper.tick(env, SCFG, NOW + 300)
    assert len(rounds(env)) == 1


def test_it_does_not_count_as_a_job_nobody_asked_for(env, tmp_path):
    assert "sent_back" not in keeper.UNASKED
    env.led = {"T-a": sent_back("T-a", brief_of(tmp_path))}
    st = keeper.load_state()
    st.setdefault("own", {}).update({f"T-o{i}": {"rule": "wake", "at": NOW - 60} for i in range(9)})   # the daily limit is used up
    keeper.save_state(st)
    keeper.tick(env, SCFG, NOW)
    assert len(rounds(env)) == 1


def test_a_second_send_back_is_said_once_and_gets_no_third_round(env, tmp_path):
    env.led = {"T-a": sent_back("T-a", brief_of(tmp_path))}
    keeper.tick(env, SCFG, NOW)
    bp = env.started[-1][0]
    env.led["T-new1"] = sent_back("T-new1", bp, title="other title", hash="h-other")
    said = []
    for i in (1, 2, 3):
        r = keeper.tick(env, SCFG, NOW + 300 * i)
        said += [a["what"] for a in r["actions"] if a["rule"] == "sent_back"]
    assert len(rounds(env)) == 1
    assert len(said) == 1 and "sent back again" in said[0] and WHY[:40] in said[0]


def test_a_later_job_on_the_same_plan_row_carries_the_finding(env, tmp_path):
    b = brief_of(tmp_path)
    env.led = {"T-a": dict(sent_back("T-a", b), plan="G17.29"),
               "T-b": dict(ledger_row("T-b", "started", tmp_path / "row-G17.29.md", "w", title="row job", hash="h-row"),
                           plan="G17.29", at="2026-11-12 12:00:00")}
    keeper.tick(env, SCFG, NOW)
    assert rounds(env) == []


def test_an_older_or_failed_job_on_the_row_is_no_follow_up(env, tmp_path):
    b = brief_of(tmp_path)
    env.led = {"T-a": dict(sent_back("T-a", b), plan="G17.29"),
               "T-old": dict(ledger_row("T-old", "done", tmp_path / "x.md", "w", title="older", hash="h-old"),
                             plan="G17.29", at="2026-11-12 09:00:00"),
               "T-bad": dict(ledger_row("T-bad", "blocked", tmp_path / "y.md", "w", title="later bad", hash="h-bad"),
                             plan="G17.29", at="2026-11-12 12:00:00")}
    keeper.tick(env, SCFG, NOW)
    assert len(rounds(env)) == 1


def test_the_row_id_is_also_read_from_the_part_of_line(env, tmp_path):
    assert keeper._plan_id({"plan": None, "part_of": "G17.34: Every big job keeps a page"}) == "G17.34"
    assert keeper._plan_id({"plan": "G1.2", "part_of": "G9: x"}) == "G1.2" and keeper._plan_id({}) == ""


def test_other_endings_are_not_this_rules(env, tmp_path):
    b = brief_of(tmp_path)
    env.led = {"T-ok": ledger_row("T-ok", "done", b, "w", verdict="accept", hash="h1", title="a"),
               "T-fx": ledger_row("T-fx", "failed", b, "w", verdict="fix_itself", hash="h2", title="b", plan=""),
               "T-no": ledger_row("T-no", "failed", b, "w", hash="h7", title="f", plan=""),
               "T-acc": ledger_row("T-acc", "failed", b, "w", verdict="send_back", accept_failed=True, hash="h3", title="c",
                                   plan=""),
               "T-peer": dict(sent_back("T-peer", b, hash="h4", title="d"), on="vaio"),
               "T-closed": sent_back("T-closed", b, hash="h5", title="e", note="closed by Zero: done elsewhere"),
               "T-wake": sent_back("T-wake", b, hash="h6", title=keeper.OWN_TITLE + ": red-unproven:7:abc")}
    keeper.tick(env, SCFG, NOW)
    assert rounds(env) == []


def test_a_missing_brief_is_said_once_with_the_finding(env, tmp_path):
    env.led = {"T-a": sent_back("T-a", tmp_path / "waiting" / "gone.md")}
    said = []
    for i in range(3):
        r = keeper.tick(env, SCFG, NOW + 300 * i)
        said += [a["what"] for a in r["actions"] if a["rule"] == "sent_back"]
    assert rounds(env) == [] and len(said) == 1 and "its brief is gone" in said[0] and WHY[:40] in said[0]


def test_the_rule_ships_switched_on():
    import yaml
    from pathlib import Path
    cfg = yaml.safe_load((Path(keeper.__file__).parent / "keeper.yaml").read_text(encoding="utf-8"))
    assert cfg["rules"]["sent_back"] == {"enabled": True, "max_rounds": 1}
    assert list(keeper.RULES).index("sent_back") < list(keeper.RULES).index("slot_fill")     # before rows take the place


def test_a_named_refusal_is_said_once_and_not_retried_blind(env, tmp_path):
    env.led = {"T-a": sent_back("T-a", brief_of(tmp_path))}

    def refused(brief, **kw):
        raise ValueError("the brief names no plan item")
    env.start = refused
    said = []
    for i in range(3):
        said += [a["what"] for a in keeper.tick(env, SCFG, NOW + 300 * i)["actions"] if a["rule"] == "sent_back"]
    assert len(said) == 1 and "not started (ValueError: the brief names no plan item)" in said[0]
