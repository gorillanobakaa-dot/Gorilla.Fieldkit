"""G19.173: a change that adds an fk short name runs the message sweep, and the push runs that one name."""
import contextlib
import fnmatch
import json
from pathlib import Path
from types import SimpleNamespace

from fieldkit import testcost
from fieldkit.method import shortname

ROOT = Path(__file__).resolve().parents[1]
SWEEP = {f"tests/test_command_sweep_{i}.py" for i in range(1, 5)}
OLD = "aliases:\n  a: {run: x, does: y}\n"
NEW = OLD + "  zz-new: {run: x, does: y}\n"


def test_a_change_to_the_alias_files_selects_the_sweep():
    for path in ("fieldkit/desk/aliases.yaml", "fieldkit/desk/aliases_generated.yaml", "fieldkit/ui/message_rules.yaml",
                 "fieldkit/desk/tester_skip.yaml"):
        got = {t for g, ts in testcost.testmap_also(ROOT) if fnmatch.fnmatch(path, g) for t in ts}
        assert SWEEP <= got, path


def test_added_names_are_the_new_ones_only():
    assert shortname.added(OLD, NEW) == ["zz-new"]
    assert shortname.added(NEW, OLD) == []


def _fake(diff, old, new_text, tmp_path):
    (tmp_path / "fieldkit/desk").mkdir(parents=True)
    (tmp_path / shortname.ALIASES).write_text(new_text, encoding="utf-8")
    return lambda argv, **kw: SimpleNamespace(returncode=0, stdout=diff if "diff" in argv else old, stderr="")


def test_the_gate_names_a_new_name_with_a_problem(tmp_path, monkeypatch):
    from fieldkit.method import tester_path
    seen = []
    monkeypatch.setattr(tester_path, "skipped", lambda: {})
    monkeypatch.setattr(tester_path, "own_copy", lambda root: contextlib.nullcontext(tmp_path))
    judge = lambda c, i, r: seen.append(c) or {"command": c, "exit": 0, "problems": ["internal-code: G15.10"], "output": "G15.10"}
    got = shortname.gate(tmp_path, run=_fake(shortname.ALIASES, OLD, NEW, tmp_path), judge=judge)
    assert seen == ["fk zz-new"] and "internal-code" in got and "content:" in got


def test_every_added_name_is_run_however_many_there_are(tmp_path, monkeypatch):
    """The gate ran the first five names and passed the rest unseen."""
    from fieldkit.method import tester_path
    monkeypatch.setattr(tester_path, "skipped", lambda: {})
    monkeypatch.setattr(tester_path, "own_copy", lambda root: contextlib.nullcontext(tmp_path))
    seven = OLD + "".join(f"  zz-{i}: {{run: x, does: y}}\n" for i in range(1, 8))
    judge = lambda c, i, r: {"command": c, "exit": 0, "problems": ["internal-code: G1"] if c == "fk zz-7" else [], "output": ""}
    got = shortname.gate(tmp_path, run=_fake(shortname.ALIASES, OLD, seven, tmp_path), judge=judge)
    assert got and "fk zz-7" in got and "zz-1" not in got


def test_the_gate_passes_when_aliases_did_not_change(tmp_path):
    run = _fake("README.md", "", "aliases: {}\n", tmp_path)
    assert shortname.gate(tmp_path, run=run, judge=lambda *a: 1 / 0) is None


def test_a_failed_git_read_is_not_checked(tmp_path):
    run = lambda argv, **kw: SimpleNamespace(returncode=128, stdout="", stderr="fatal")
    assert shortname.gate(tmp_path, run=run).startswith("NOT CHECKED")


def test_the_gate_is_a_push_gate_on_the_alias_file():
    from fieldkit.core.settings import load_yaml
    gates = load_yaml((ROOT / "fieldkit/method/preflight.yaml").read_text(encoding="utf-8"))["gates"]
    row = next(g for g in gates if g["id"] == "new-short-name")
    assert row["fn"] == "fieldkit.method.shortname:gate" and "fieldkit/desk/aliases.yaml" in row["when"] and row["at"] == "push"


def _chosen(path):
    return {Path(t).name for t in testcost.plan(ROOT, paths=[path], diff_lines=lambda q: [])["tests"]}


def test_a_change_to_a_commands_code_selects_the_sweep_of_its_names():
    """`fk plan-close` runs fieldkit/planclose.py: a change there selected no sweep at all."""
    assert "test_changed_command_sweep.py" in _chosen("fieldkit/planclose.py")
    assert "test_changed_command_sweep.py" not in _chosen("docs/plan/rows/G19.173.md")


def test_the_files_behind_plan_close_are_read_from_the_code():
    got = shortname.files_of(["plan", "master", "close"], ROOT, {})
    assert {"fieldkit/masterplan.py", "fieldkit/planclose.py"} <= got
    assert "fieldkit/roadmap/cli.py" not in got


CLI = """
def main(args):
    if args[0] == "one":
        from . import one
        return one.main(args[1:])
    if args[0] == "two":
        from . import two
        return two.main(args[1:])
"""


def test_only_the_names_that_run_a_changed_file_are_affected(tmp_path):
    files = {"cli.py": CLI, "one.py": "def main(a): pass\n", "two.py": "def main(a): pass\n", "__init__.py": "",
             "desk/tools.yaml": "tools: []\n", "desk/aliases_generated.yaml": "aliases: {}\n",
             "desk/tester_skip.yaml": "verbs: {two-skipped: acts}\n",
             "desk/aliases.yaml": "aliases:\n  o: {run: one, does: x}\n  t: {run: two, does: x}\n"
                                  "  two-skipped: {run: two, does: x}\n"}
    (tmp_path / "fieldkit/desk").mkdir(parents=True)
    for name, text in files.items():
        (tmp_path / "fieldkit" / name).write_text(text, encoding="utf-8")
    assert shortname.affected(tmp_path, ["fieldkit/one.py"]) == ["o"]
    assert shortname.affected(tmp_path, ["fieldkit/two.py"]) == ["t"]
    assert shortname.affected(tmp_path, ["README.md"]) == []
    with open(tmp_path / shortname.ALIASES, "a", encoding="utf-8") as f:
        f.write("  lost: {run: nowhere, does: x}\n")
    assert shortname.affected(tmp_path, ["README.md"]) == ["lost"]      # not followed: run, never passed over


def test_the_sweep_of_a_change_steps_aside_only_for_the_whole_sweep(tmp_path):
    from tests.test_changed_command_sweep import whole_sweep_runs
    chosen = tmp_path / "fieldkit-selection.json"
    assert whole_sweep_runs(chosen) is False
    for tests, whole in ((None, True), (["tests/test_command_sweep_1.py"], True), (["tests/test_x.py"], False)):
        chosen.write_text(json.dumps({"tests": tests}), encoding="utf-8")
        assert whole_sweep_runs(chosen) is whole
