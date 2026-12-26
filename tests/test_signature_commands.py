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


def test_the_push_gate_reads_the_commands_every_document_names(tmp_path):
    # 2026-12-23: two plan rows; 2026-12-17..24: 8 of 250 red runs were a document or a printed line, found by CI
    import subprocess
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "docs").mkdir()
    (tmp_path / "fieldkit").mkdir()
    (tmp_path / "docs" / "X1.md").write_text("Run `fieldkit cmd check --file F` first.\n", encoding="utf-8")
    assert cmdtree.named_commands_gate(tmp_path) is None
    (tmp_path / "docs" / "X2.md").write_text("Text.\nThen `fieldkit nosuchverbzz place` does it.\n", encoding="utf-8")
    said = cmdtree.named_commands_gate(tmp_path)
    assert said.startswith("docs/X2.md:2:") and "`nosuchverbzz`" in said
    (tmp_path / "docs" / "X2.md").unlink()
    (tmp_path / "fieldkit" / "a.py").write_text('LINE = "python -m fieldkit nosuchverbzz place"\n', encoding="utf-8")
    assert "fieldkit/a.py:1:" in cmdtree.named_commands_gate(tmp_path)


def test_the_push_gate_wakes_on_every_file_the_reader_reads():
    import fnmatch
    gates = {g["id"]: g for g in yaml.safe_load((ROOT / "fieldkit" / "method" / "preflight.yaml").read_text(encoding="utf-8"))["gates"]}
    g = gates["named-commands"]
    assert g["fn"] == "fieldkit.core.cmdtree:named_commands_gate"
    files = cmdtree.naming_files(ROOT)
    assert len(files) > 1000 and "AGENTS.md" in files
    assert not [f for f in files if not any(fnmatch.fnmatch(f, w) for w in g["when"])]


def test_a_closed_plan_is_history_and_no_command_is_taken_from_it(tmp_path):
    """2026-12-26: the first close of the master plan was refused at the push. A row written on 2026-12-11 names a
    command that was removed later, and a closed plan may never be edited (gate plan-closed)."""
    import subprocess
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for rel in ("docs/plan/closed/2026-12-11--2026-12-26/rows/G11.31.md", "docs/plan/rows/G19.1.md", "docs/guide.md"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("run `fieldkit desk` now\n", encoding="utf-8")
    assert sorted(cmdtree.naming_files(tmp_path)) == ["docs/guide.md", "docs/plan/rows/G19.1.md"]


def test_a_folder_that_cannot_be_listed_is_not_a_pass(tmp_path):
    import pytest
    (tmp_path / ".git").write_text("gitdir: nowhere\n", encoding="utf-8")       # git refuses this folder
    with pytest.raises(RuntimeError):
        cmdtree.naming_files(tmp_path)


def test_the_check_can_fail():
    assert "desk" not in TREE and CMD.search("run `fieldkit desk` now").group(1) == "desk"
