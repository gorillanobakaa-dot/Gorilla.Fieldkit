"""Public reference rates for usage estimates and legacy scenario pricing."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_DEFAULT_PRICING: dict[str, Any] = {
    "suffixes_stripped": ["-low", "-medium", "-high", "-xhigh", "-max", "-thinking"],
    "default": {"input": 2.00, "output": 10.00, "cache_read": 0.15, "cache_write": 2.50},
    "models": {
        "claude-opus-5-5": {"input": 4.00, "output": 20.00, "cache_read": 0.20, "cache_write": 5.00},
        "claude-sonnet-5-5": {"input": 2.00, "output": 10.00, "cache_read": 0.10, "cache_write": 2.50},
        "claude-sonnet-4-5": {"input": 3.00, "output": 15.00, "cache_read": 0.30, "cache_write": 3.75},
        "claude-haiku-5-5": {"input": 0.10, "output": 0.50, "cache_read": 0.01, "cache_write": 0.125},
        "gemini-4-carbon": {"input": 4.00, "output": 20.00, "cache_read": 0.20, "cache_write": 5.00},
        "gemini-4-neon": {"input": 3.00, "output": 15.00, "cache_read": 0.15, "cache_write": 3.75},
        "gpt-5.3-codex": {"input": 1.75, "output": 14.00, "cache_read": 0.175, "cache_write": 1.75},
        "codex": {"input": 1.75, "output": 14.00, "cache_read": 0.175, "cache_write": 1.75},
    },
}


# Standard text rates in USD per million tokens, checked 2026-12-16.
# Order: uncached input, output, cache reads, cache writes (Claude assumes 5m).
REFERENCE_PRICE_SOURCES = {
    "Claude": "https://platform.claude.com/docs/en/about-claude/pricing",
    "OpenAI": "https://developers.openai.com/api/docs/pricing",
    "GPT-5.3-Codex": "https://developers.openai.com/api/docs/models/gpt-5.3-codex",
    "GPT-5.4": "https://developers.openai.com/api/docs/models/gpt-5.4",
}
_STANDARD_RATES = {
    "claude-sonnet-5-5": (2, 10, .10, 2.50),
    "claude-opus-5-5": (4, 20, .20, 5),
    "claude-opus-5": (5, 25, .50, 6.25),
    "claude-opus-4-8": (5, 25, .50, 6.25),
    "claude-opus-4-7": (5, 25, .50, 6.25),
    "claude-opus-4-6": (5, 25, .50, 6.25),
    "claude-sonnet-4-6": (3, 15, .30, 3.75),
    "claude-sonnet-4-5": (3, 15, .30, 3.75),
    "claude-sonnet-4-5-20250929": (3, 15, .30, 3.75),
    "claude-fable-5-2": (8, 40, .20, 10),
    "gpt-5.3-codex": (1.75, 14, .175, None),
    "gpt-5.4": (2.50, 15, .25, None),
    "gpt-6-luna": (.10, .50, .01, .125),
    "gpt-6.1-terra": (1, 5, .05, 1.25),
    "gpt-6.2-sol": (2, 10, .10, 2.50),
    "gpt-6.3-astra": (8, 40, .40, 10),
}


def estimate_api_value_usd(model: str, usage: tuple[int, int, int, int]) -> float | None:
    """Value recorded usage at a listed reference rate. Unknown rates remain unknown."""
    model = model.strip().lower()
    rates = _STANDARD_RATES.get(model)
    if rates is None:
        return None
    if (model.startswith("gpt-6") or model == "gpt-5.4") and usage[0] + usage[2] + usage[3] > 272_000:
        return None  # The reference table above covers the standard short context.
    if any(tokens and rate is None for tokens, rate in zip(usage, rates)):
        return None
    return sum(tokens * (rate or 0) for tokens, rate in zip(usage, rates)) / 1_000_000


def load_pricing(pricing_path: Path | None = None) -> dict[str, Any]:
    """Load pricing.json from the app root, falling back to built-in defaults."""
    if pricing_path is None:
        pricing_path = Path(__file__).resolve().parent / "pricing.json"
    if pricing_path.exists():
        try:
            data = json.loads(pricing_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and "models" in data and "default" in data:
                return data
        except Exception:
            pass
    return _DEFAULT_PRICING


# Model families, tried in this order, with the table row each one is priced as.
_FAMILIES = (
    (("opus",), "claude-opus-5-5"),
    (("sonnet",), "claude-sonnet-5-5"),
    (("haiku",), "claude-haiku-5-5"),
    (("flash",), "gemini-3.8-flash"),
    (("gemini", "carbon", "neon"), "gemini-4-neon"),
    (("codex", "gpt"), "gpt-5.3-codex"),
)


def _model_key(model_name: str, pricing: dict[str, Any]) -> str:
    """The model string in lower case without [1m], thinking or effort suffixes."""
    m = (model_name or "").lower().strip()
    if "[" in m:
        m = m.split("[", 1)[0].strip()
    for suf in pricing.get("suffixes_stripped", _DEFAULT_PRICING["suffixes_stripped"]):
        if m.endswith(suf):
            m = m[: -len(suf)]
    return m


def get_rates(model_name: str, pricing: dict[str, Any] | None = None) -> dict[str, float]:
    """Match a model string (stripping thinking/effort/[1m] suffixes) to per-1M-token USD rates."""
    if pricing is None:
        pricing = load_pricing()
    m = _model_key(model_name, pricing)
    models = pricing.get("models", {})
    if m in models:
        return models[m]
    # Longest-prefix match so claude-opus-5-5-20261001 matches claude-opus-5-5 before claude-opus-5
    for key in sorted(models.keys(), key=len, reverse=True):
        if key in m:
            return models[key]
    for words, row in _FAMILIES:
        if any(w in m for w in words):
            return models.get(row, pricing["default"])
    return pricing.get("default", _DEFAULT_PRICING["default"])


def calculate_cost_usd(
    model_name: str,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cache_read_tokens: int = 0,
    cache_write_tokens: int = 0,
    pricing: dict[str, Any] | None = None,
) -> float:
    """Value a legacy scenario using its configured fallback rates."""
    r = get_rates(model_name, pricing)
    cost = (
        (max(0, input_tokens) * float(r.get("input", 0.0)))
        + (max(0, output_tokens) * float(r.get("output", 0.0)))
        + (max(0, cache_read_tokens) * float(r.get("cache_read", 0.0)))
        + (max(0, cache_write_tokens) * float(r.get("cache_write", 0.0)))
    ) / 1_000_000.0
    return round(cost, 6)


def estimate_plugin_overhead_usd(startup_tokens: int, turns: int, pricing: dict[str, Any] | None = None) -> float:
    """Model a scenario assuming 95% cache reads and 5% cache writes."""
    if startup_tokens <= 0 or turns <= 0:
        return 0.0
    if pricing is None:
        pricing = load_pricing()
    d = pricing.get("default", _DEFAULT_PRICING["default"])
    blended_per_1m = 0.95 * float(d.get("cache_read", 0.15)) + 0.05 * float(d.get("cache_write", 2.50))
    return round((startup_tokens * turns * blended_per_1m) / 1_000_000.0, 6)
