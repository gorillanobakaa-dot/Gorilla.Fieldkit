"""G19.12: a grant with no --uses covers max_uses refused calls (gates.yaml), not one."""
import json

from fieldkit.autopilot import override


def test_default_uses_is_the_cap(tmp_path):
    ok, _, p = override.grant("archive-sitrep", "three refusals of one gate in one run", session="S1", root=tmp_path)
    assert ok and p["uses"] == int(override.fast()["defaults"]["max_uses"]) > 1
    ok, _, p = override.grant("archive-sitrep", "one call only, asked for", uses=1, session="S1", root=tmp_path)
    assert p["uses"] == 1
    ok, _, p = override.grant("archive-sitrep", "more than the cap is cut", uses=99, session="S1", root=tmp_path)
    assert p["uses"] == int(override.fast()["defaults"]["max_uses"])
    assert len(list((tmp_path / "passes").glob("*.json"))) == 3
