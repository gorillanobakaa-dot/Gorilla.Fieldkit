"""Every `fieldkit WORD` a failure signature tells a reader to run is a real command (G11.45, history audit 2026-12-14).

A fix text that names a command that does not exist (`fieldkit desk`) sends a small model or a person into a dead end
at the moment they are already stuck."""
import glob
import json
import re
from pathlib import Path

import yaml

from fieldkit.core import cmdtree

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
    bad = cmdtree.signature_findings(ROOT, {"v": TREE})          # the same reader the push gate uses
    assert not bad, f"signature fixes name commands that do not exist: {bad}"
    assert cmdtree.SIG_NAMES == ALIASES and cmdtree._SIG_CMD.pattern == CMD.pattern


def test_the_push_gate_names_the_line_before_ci_does(tmp_path):
    # 2026-12-22: "a fieldkit module" in a fix line was found by CI, one red run; the gate finds it in a second
    folder = tmp_path / "fieldkit" / "build" / "signatures"
    folder.mkdir(parents=True)
    (folder / "x.yaml").write_text(yaml.safe_dump({"signatures": [
        {"id": "s1", "fix": "a pull request that changes a fieldkit module also runs the scripts"},
        {"id": "s2", "fix": "run `fieldkit doctor`, then fk keep"}]}), encoding="utf-8")
    assert cmdtree.signature_findings(tmp_path, {"v": {"doctor": {}}}) == [("x.yaml", "s1", "module")]
    said = cmdtree.signature_gate(tmp_path)
    assert "signature s1" in said and "`module`" in said
    assert cmdtree.signature_gate(ROOT) is None


def test_the_push_gate_reads_the_commands_a_plan_row_names(tmp_path):
    # 2026-12-23: two rows named commands that do not exist; CI found each a run later, one of them on main
    rows = tmp_path / "docs" / "plan" / "rows"
    rows.mkdir(parents=True)
    (rows / "X1.md").write_text("---\nstate: OPEN\nplan: p\n---\nRun `fieldkit cmd check --file F` first.\n", encoding="utf-8")
    assert cmdtree.plan_rows_gate(tmp_path) is None
    (rows / "X2.md").write_text("---\nstate: OPEN\nplan: p\n---\nText.\nThen `fieldkit nosuchverbzz place` does it.\n",
                                encoding="utf-8")
    said = cmdtree.plan_rows_gate(tmp_path)
    assert said.startswith("docs/plan/rows/X2.md:6:") and "`nosuchverbzz`" in said
    assert cmdtree.plan_rows_gate(ROOT) is None                  # the rows of this repository pass their own gate
    import yaml as _yaml
    gates = {g["id"]: g for g in _yaml.safe_load((ROOT / "fieldkit" / "method" / "preflight.yaml").read_text(encoding="utf-8"))["gates"]}
    assert gates["plan-row-commands"]["fn"] == "fieldkit.core.cmdtree:plan_rows_gate"
    assert gates["plan-row-commands"]["when"] == ["docs/plan/rows/*.md"]


def test_the_check_can_fail():
    assert "desk" not in TREE and CMD.search("run `fieldkit desk` now").group(1) == "desk"
