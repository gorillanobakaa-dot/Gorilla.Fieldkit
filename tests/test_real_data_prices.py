"""G10.5 audit (owner 2026-12-14): the model facts typed in one data file must agree with the price table, and every
model the harness can start must have a price (an unpriced model is estimated at the fallback and the bill is wrong)."""
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1] / "fieldkit"
PRICES = json.loads((ROOT / "tokens" / "prices.json").read_text(encoding="utf-8"))["providers"]
MODELS = yaml.safe_load((ROOT / "lifecycle" / "models.yaml").read_text(encoding="utf-8"))
NAMES = yaml.safe_load((ROOT / "lifecycle" / "modelnames.yaml").read_text(encoding="utf-8"))["models"]


def _all_prices():
    out = {}
    for p in PRICES.values():
        for name, rows in p["models"].items():
            out.setdefault(name, rows)
    return out


def test_codex_models_table_matches_the_price_table():
    openai = PRICES["openai"]["models"]
    for name, row in MODELS["codex_models"].items():
        if name not in openai:
            continue
        p = openai[name][0]
        assert row["input_per_1m_usd"] == p["input"], name
        assert row["output_per_1m_usd"] == p["output"], name
        assert row["cached_per_1m_usd"] == p["cache_read"], name


def test_every_startable_claude_model_has_a_price():
    prices = _all_prices()
    for name in NAMES:
        assert name in prices, f"{name} is startable but has no price in tokens/prices.json"


def test_a_cheap_model_never_costs_more_than_the_dearest_worker():
    """sonnet-5-5 ($2/$10) is the worker yardstick: nothing listed cheap may cost more than twice its output price."""
    prices = _all_prices()
    limit = prices["claude-sonnet-5-5"][-1]["output"] * 2
    for name in MODELS["cheap"]:
        if name in prices:
            assert prices[name][-1]["output"] <= limit, f"{name} is listed cheap but costs {prices[name][-1]['output']} out per 1M"


def test_owner_decisions_typed_twice_agree():
    """Two files carry a copy of one owner decision (2026-12-14): they must agree with the one source."""
    lim = yaml.safe_load((ROOT / "github" / "limits.yaml").read_text(encoding="utf-8"))["measured"]
    kpi = yaml.safe_load((ROOT / "github" / "kpi.yaml").read_text(encoding="utf-8"))
    assert kpi["limit_fallback"]["absolute"] == lim["total"]
    keeper = yaml.safe_load((ROOT / "lifecycle" / "keeper.yaml").read_text(encoding="utf-8"))
    from fieldkit.lifecycle import slotfill
    assert keeper["rules"]["slot_fill"]["rows_per_job"] == slotfill.ROWS_PER_JOB
