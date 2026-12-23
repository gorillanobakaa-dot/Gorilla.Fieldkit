"""P78: model profiles with prices (fk profile): one file, tiers, crunch = approval, extraordinary degrades, freshness."""
import json

import pytest

from fieldkit.lifecycle import modelexception, modelpolicy, profiles, roles

D = profiles.load()


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_MODEL_PROFILE", str(tmp_path / "active.json"))
    monkeypatch.setenv("FIELDKIT_MODEL_EXCEPTIONS", str(tmp_path / "exceptions.json"))
    monkeypatch.delenv("FIELDKIT_AUTOPILOT", raising=False)
    return tmp_path


def test_prices_agree_with_the_owner_table():
    """The owner's table of 2026-12-14 (prices.json is the one price source)."""
    want = {"claude-haiku-5-5": (0.1, 0.5), "claude-sonnet-5-5": (2, 10), "claude-opus-5-5": (4, 20),
            "claude-fable-5-2": (8, 40), "gemini-4-hydrogen": (1.5, 7.5), "gemini-4-neon": (3, 15),
            "gemini-4-carbon": (4, 20), "gpt-6-luna": (0.1, 0.5), "gpt-6.1-terra": (1, 5), "gpt-6.2-sol": (2, 10),
            "gpt-6.3-astra": (8, 40)}
    for m, (i, o) in want.items():
        p = profiles.model_price(m, D, today="2026-12-14")
        assert (p["in"], p["out"]) == (i, o), m
    assert profiles.model_price("claude-opus-5-5", D, fast=True)["out"] == 40


def test_pair_costs_and_tiers_match_the_owner_table():
    assert profiles.pair_cost(["gemini-4-neon", "gemini-4-hydrogen"], D)[2] == 27
    assert profiles.pair_cost(["gpt-6-luna", "gpt-6-luna"], D)[2] == 1.2
    assert profiles.pair_cost(["gpt-6.3-astra", "gpt-6.3-astra"], D)[3] == "ruin"
    assert profiles.pair_cost(["gpt-6-luna", "gpt-6-luna"], D)[3] == "cheap"
    assert profiles.tier_of(36, D) == "medium" and profiles.tier_of(37, D) == "expensive"


def test_every_model_named_has_a_price_and_every_agent_a_pair_per_task():
    assert profiles.check_prices(D, "2026-12-14") == []
    for t in D["tasks"].values():
        assert set(t["pairs"]) == set(D["agents"])
    for m in D["modes"].values():
        for ag in D["agents"]:
            assert set(m[ag]) == set(profiles.ROLES)


def test_economy_is_the_default_and_jobs_start_on_sonnet(env):
    assert profiles.default_mode(D) == "economy"
    assert profiles.worker_default() is None
    assert roles.worker_model() == roles.load()["worker"]["default"]
    assert modelpolicy.worker_choice()["model"] == "claude-sonnet-5-5"


def test_crunch_needs_a_terminal_and_then_jobs_start_on_opus_with_no_question(env):
    assert profiles.use("crunch", say=lambda *_: None, isatty=False) == 3          # a model cannot pick it
    assert profiles.read_active() is None
    assert profiles.use("crunch", say=lambda *_: None, isatty=True) == 0           # the owner at a terminal
    assert profiles.worker_default() == "claude-opus-5-5"
    assert roles.worker_model() == "claude-opus-5-5"                               # the spend guard lets it through
    assert modelpolicy.worker_choice()["source"] == "models allow until until revoked" or "profile" in modelpolicy.worker_choice()["source"]
    assert modelexception.active("claude-opus-5-5")


def test_leaving_crunch_closes_what_it_opened(env):
    profiles.use("crunch", say=lambda *_: None, isatty=True)
    assert profiles.use("economy", say=lambda *_: None, isatty=False) == 0
    assert modelexception.active("claude-opus-5-5") is None
    assert profiles.worker_default() == "claude-sonnet-5-5"


def test_budget_runs_jobs_on_haiku_without_any_approval(env):
    assert profiles.use("budget", say=lambda *_: None, isatty=False) == 0
    assert profiles.worker_default() == "claude-haiku-5-5"


def test_unknown_mode_is_refused(env):
    assert profiles.use("nope", say=lambda *_: None) == 2


def test_above_the_ceiling_degrades_and_never_stops():
    assert profiles.degrade("claude-fable-5-2", "claude", data=D) == "claude-opus-5-5"
    assert profiles.degrade("gpt-6.3-astra", "codex", data=D) == "gpt-6.2-sol"
    assert profiles.degrade("claude-fable-5-2", "claude", allowed=lambda m: True, data=D) == "claude-fable-5-2"
    assert profiles.degrade("claude-sonnet-5-5", "claude", data=D) == "claude-sonnet-5-5"


def test_ask_prints_one_command_and_names_what_runs_meanwhile(capsys):
    out = []
    assert profiles.ask("fable", "release is broken", say=out.append, add_inbox=False) == 0
    text = "\n".join(out)
    assert "fieldkit models allow claude-fable-5-2 --why" in text and "claude-opus-5-5 and goes on" in text


def test_a_stale_price_page_is_flagged_never_edited():
    f = profiles.check_prices(D, today="2027-03-01")
    assert f and all("never edited silently" in x for x in f)
    before = profiles.PRICES.read_bytes()
    profiles.check_prices(D, today="2027-03-01")
    assert profiles.PRICES.read_bytes() == before


def test_a_model_with_no_price_is_flagged():
    d = json.loads(json.dumps(D))
    d["models"]["claude-haiku-5-5"]["price"] = "no-such-model"
    assert any("no price" in x for x in profiles.check_prices(d, "2026-12-14"))


def test_read_only_helpers_are_flagged(tmp_path):
    a = tmp_path / "agents"
    a.mkdir()
    (a / "ro.md").write_text("---\nname: ro\ntools: Read, Grep, Glob\nmodel: haiku\n---\nx", encoding="utf-8")
    (a / "rw.md").write_text("---\nname: rw\ntools: Read, Write, Grep\nmodel: haiku\n---\nx", encoding="utf-8")
    got = profiles.read_only_helpers([a])
    assert [p.endswith("ro.md") for p in got] == [True]


def test_menu_lists_every_agent_with_price_and_tier():
    m = profiles.menu(D)
    for word in ("claude", "antigravity", "codex", "[cheap]", "[ruin]", "crunch", "budget", "economy"):
        assert word in m


def test_the_cli_runs(env, capsys):
    from fieldkit.lifecycle import models
    assert models.main(["profile", "cost", "light", "--agent", "codex"]) == 0
    assert "GPT-6.1 Terra" in capsys.readouterr().out
    assert models.main(["profile", "helper"]) == 0
    assert "write" in capsys.readouterr().out.lower()


def test_the_keeper_says_a_stale_price_once_a_day_and_changes_nothing(monkeypatch):
    from fieldkit.lifecycle import keeper
    monkeypatch.setattr(profiles, "check_prices", lambda *a, **k: ["price page X was last checked 2026-01-01"])
    from fieldkit.tokens import session_cost
    monkeypatch.setattr(session_cost, "unpriced_models_since", lambda *a, **k: [])
    st, ctx = {}, {"now": 1000.0, "wake": []}
    assert keeper.rule_price_check(None, {"every_h": 24}, st, ctx) == []
    assert len(ctx["wake"]) == 1 and "fk profile check" in ctx["wake"][0]["next"]
    keeper.rule_price_check(None, {"every_h": 24}, st, ctx)
    assert len(ctx["wake"]) == 1                                  # asked again within the day: nothing


def test_the_economy_policy_prices_agree_with_the_one_price_table():
    """economy/policy.yaml keeps a copy of some prices for its own readers; it must equal tokens/prices.json."""
    import yaml
    pol = yaml.safe_load((profiles.DATA.parents[1] / "economy" / "policy.yaml").read_text(encoding="utf-8"))
    for name, row in pol["model_table"].items():
        key = name.rsplit("-low", 1)[0]
        p = profiles.price_row(key, "2026-12-14")[0]
        if p:
            assert (row["input_per_1m_usd"], row["output_per_1m_usd"]) == (p["input"], p["output"]), name


def test_profile_names_resolve_in_the_model_name_table():
    from fieldkit.lifecycle import modelnames
    for m, info in D["models"].items():
        if info["agent"] == "claude":
            assert modelnames.resolve(m), m


def test_g18_15_the_tables_know_opus_5_6_but_the_ladder_is_unchanged():
    """G18.15: the name and price tables learn claude-opus-5-6; no profile CHOOSES it (that is the owner's one yes/no)."""
    from pathlib import Path

    from fieldkit.lifecycle import modelnames
    text = (Path(profiles.__file__).parent / "profiles.yaml").read_text(encoding="utf-8")
    assert text.count("claude-opus-5-6") == 1 and "claude-opus-5-6:" in text      # named in the model table, chosen nowhere
    assert modelnames.canonical("opus-5.6") == "claude-opus-5-6"
    assert modelnames.canonical("opus") == "claude-opus-5-5"
