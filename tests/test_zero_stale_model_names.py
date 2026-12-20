from __future__ import annotations

from pathlib import Path

from fieldkit.lifecycle import choice, models


def test_zero_stale_model_names_in_menu_and_tier_data_and_check_can_fail(tmp_path: Path, monkeypatch):
    """P39: no stale name in choice.yaml agents/providers, in models.yaml tiers or the codex table; the check fails on one."""
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path))
    data = choice.load()
    assert choice.check(data) == []
    stale = set(data["stale"])
    mdata = models.load()
    listed = set()
    for key in ("cheap", "review", "premium"):
        listed |= set(mdata.get(key) or [])
    listed |= set(mdata.get("codex_models") or {})
    assert not listed & stale, sorted(listed & stale)
    # mutation: a stale name in an agent's list must be reported
    claude = data["agents"]["claude"]
    bad = {**data, "agents": {**data["agents"],
                              "claude": {**claude, "models": list(claude.get("models") or []) + [sorted(stale)[0]]}}}
    assert any("stale model" in f for f in choice.check(bad))
