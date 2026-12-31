"""Wiring tests for fieldkit tidy: cards, hooks, keeper rule, sitrep line, and skill."""
import io
import json
from pathlib import Path

from fieldkit import cli
from fieldkit.desk import cardcheck, cards, registry
from fieldkit.lifecycle import keeper, permanence
from fieldkit.sitrep import gather
from fieldkit.tokens import rotate


def test_tidy_and_subcommand_cards_are_valid_and_discoverable():
    by_id = {c["id"]: c for c in cards.all_cards()}
    for cid in ("tidy",):
        assert cid in by_id, cid
        problems, _ = cardcheck.check_card(by_id[cid])
        assert not problems, (cid, problems)
    rows = registry.load()
    for query in ("drift", "stale branches", "local vs github", "unmerged", "cleanup", "sync repo",
                  "what is not in the release"):
        hits = [t["id"] for t in cli.tools_find(query.split(), rows)]
        assert any(h == "tidy" or h.startswith("tidy-") for h in hits), (query, hits)


def test_permanence_check_says_the_tidy_line_and_the_end_of_a_turn_never_counts_it(monkeypatch, capsys):
    seen = []

    def fake_tidy(repo=None):
        seen.append(repo)
        return "TIDY 2 open"

    monkeypatch.setattr(permanence, "scan", lambda repos, tp: [])
    monkeypatch.setattr(permanence, "tidy_status_quiet", fake_tidy)
    assert permanence.main(["check", "--repo", "/tmp/demo"]) == 0
    out = capsys.readouterr().out
    assert "TIDY 2 open" in out and seen == ["/tmp/demo"]

    monkeypatch.setattr(keeper, "stop_guard", lambda: "")
    stdin = io.StringIO(json.dumps({"cwd": "/tmp/demo"}))
    assert rotate.stop_hook(stdin=stdin) == 0
    err = capsys.readouterr().err
    # it read every work folder of the repository at every turn of every session (2 to 4 s); the keeper does it every 2 h
    assert "TIDY" not in err and seen == ["/tmp/demo"]


def test_keeper_tidy_rule_runs_every_two_hours_and_notifies_zero():
    class FakePorts:
        repo = "/tmp/demo"

        def __init__(self, verdict):
            self.verdict = verdict
            self.calls = 0

        def tidy_status(self):
            self.calls += 1
            return [{"repo": "/tmp/demo", "verdict": self.verdict, "open": ["1 branch behind"]}]

    st = {}
    p = FakePorts("TIDY 1 open")
    ctx = {"wake": [], "now": 10000.0}
    assert keeper.rule_tidy(p, {"every_h": 2}, st, ctx) == []
    assert p.calls == 1 and ctx["wake"] and ctx["wake"][0]["key"] == "tidy:demo"

    # Within 2 hours: skipped
    ctx2 = {"wake": [], "now": 10000.0 + 3600}
    keeper.rule_tidy(p, {"every_h": 2}, st, ctx2)
    assert p.calls == 1 and ctx2["wake"] == []

    # After 2 hours with TIDY OK: runs again, wakes nobody
    p.verdict = "TIDY OK"
    ctx3 = {"wake": [], "now": 10000.0 + 7201}
    keeper.rule_tidy(p, {"every_h": 2}, st, ctx3)
    assert p.calls == 2 and ctx3["wake"] == []


def test_sitrep_embeds_tidy_line_and_passes_check():
    f = {
        "at": "2026-12-02 12:00",
        "hours": 24,
        "tasks": {"running": [], "blocked": [], "died": [], "done": [], "failed": [], "not-started": []},
        "prs": [],
        "builds": [],
        "inbox": [],
        "ideas": [],
        "defects": {"open": 0},
        "watchers": [],
        "net": {"zero": "z", "epoch": 1, "stations": {}},
        "tidy": {"verdict": "TIDY OK", "open": []},
    }
    text, chk = gather.render(f, "en")
    assert chk["ok"], chk["problems"]
    assert "TIDY OK" in text


def test_tidy_skill_has_weak_model_recipe():
    skill = Path(__file__).resolve().parents[1] / "skills" / "fieldkit-tidy" / "SKILL.md"
    text = skill.read_text(encoding="utf-8")
    assert "fieldkit tidy run" in text and "NEXT" in text and "TIDY OK" in text
