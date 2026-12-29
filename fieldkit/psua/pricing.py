"""Dollar figures for Gorilla PSUA, read from the one price table of the cost tool (fieldkit/tokens/prices.json)."""

from __future__ import annotations

from fieldkit.lifecycle import scorecard_cost as cost

# The model whose cache rates the plugin-overhead scenario uses; a test holds that the table lists it.
OVERHEAD_MODEL = "claude-sonnet-5-5"


def price_rows() -> dict:
    """The price file's providers: the one table every cost figure reads."""
    return cost.price_file()["providers"]


def reference_sources() -> dict[str, str]:
    """{provider label: the vendor's own price page}."""
    return {p["label"]: p["source"] for p in price_rows().values() if p.get("source")}


def rates_checked() -> str:
    return cost.prices_date()


def estimate_api_value_usd(model: str, usage: tuple[int, int, int, int]) -> float | None:
    """Value usage (input, output, cache read, cache write) at the table's price. An unlisted model is None."""
    price = cost.price_of(cost.prices(), (model or "").strip().lower())
    if price is None:
        return None
    tok = {"input": usage[0], "output": usage[1], "cache_read": usage[2], "cache_write_5m": usage[3], "cache_write_1h": 0}
    return cost.dollars(tok, price)


def estimate_plugin_overhead_usd(startup_tokens: int, turns: int) -> float:
    """Scenario: startup tokens re-read each turn, 95% cache reads and 5% writes, at OVERHEAD_MODEL's table price."""
    if startup_tokens <= 0 or turns <= 0:
        return 0.0
    price = cost.price_of(cost.prices(), OVERHEAD_MODEL)
    blended = 0.95 * price["cache_read"] + 0.05 * price.get("cache_write_5m", price["input"])
    return round(startup_tokens * turns * blended / 1_000_000.0, 6)
