"""A recipe must not hardcode the program suffix: a build on the other system would miss its declared output
(agy-tools on Windows, P58 F5). Use `exe: auto` or `${EXE}`."""
from pathlib import Path

import yaml

RECIPES = Path(__file__).resolve().parents[1] / "fieldkit" / "emerge" / "recipes"


def test_no_recipe_hardcodes_the_exe_suffix():
    bad = []
    for p in sorted(RECIPES.glob("*.yaml")):
        spec = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        exe = (spec.get("vars") or {}).get("exe")
        if exe in ("", ".exe"):
            bad.append(f"{p.name}: exe={exe!r}")
    assert not bad, "hardcoded exe suffix (use auto): " + ", ".join(bad)
