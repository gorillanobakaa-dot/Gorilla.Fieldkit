"""Every `fieldkit WORD` a failure signature tells a reader to run is a real command (G11.45, history audit 2026-12-14).

A fix text that names a command that does not exist (`fieldkit desk`) sends a small model or a person into a dead end
at the moment they are already stuck."""
import glob
import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
TREE = json.loads((ROOT / "fieldkit" / "core" / "cmdtree.json").read_text(encoding="utf-8"))["v"]
# names that are front-door aliases (`fk NAME`) or prose after the word "fieldkit", not top-level verbs
ALIASES = {"ci-board", "keep", "step"}     # step: fieldkit/desk/aliases.yaml (cookbook next)
CMD = re.compile(r"`?\b(?:fieldkit|fk) ([a-z][a-z0-9-]*)")


def _signatures():
    for f in sorted(glob.glob(str(ROOT / "fieldkit" / "build" / "signatures" / "*.yaml"))):
        for s in yaml.safe_load(Path(f).read_text(encoding="utf-8")).get("signatures", []):
            yield Path(f).name, s


def test_every_command_named_in_a_signature_fix_exists():
    bad = [(f, s["id"], m.group(1)) for f, s in _signatures() for m in CMD.finditer(s.get("fix", ""))
           if m.group(1) not in TREE and m.group(1) not in ALIASES]
    assert not bad, f"signature fixes name commands that do not exist: {bad}"


def test_the_check_can_fail():
    assert "desk" not in TREE and CMD.search("run `fieldkit desk` now").group(1) == "desk"
