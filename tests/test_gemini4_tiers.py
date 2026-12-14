"""Gemini 4 spend tiers follow the real prices (owner 2026-12-14): Hydrogen and Neon cheap, Carbon and Argon premium."""
from fieldkit.lifecycle import models


def test_hydrogen_and_neon_are_cheap():
    for name in ("gemini-4-hydrogen-low", "gemini-4-hydrogen-high", "gemini-4-neon-low", "gemini-4-neon-medium"):
        assert models.tier_of(name) == "cheap", name


def test_carbon_and_argon_are_premium():
    for name in ("gemini-4-carbon-low", "gemini-4-carbon-high", "gemini-4-argon"):
        assert models.tier_of(name) == "premium", name
