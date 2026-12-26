"""G19.173: a change that adds an fk short name runs the message sweep, and the push runs that one name."""
import contextlib
import fnmatch
from pathlib import Path
from types import SimpleNamespace

from fieldkit import testcost
from fieldkit.method import shortname

ROOT = Path(__file__).resolve().parents[1]
SWEEP = {f"tests/test_command_sweep_{i}.py" for i in range(1, 5)}
OLD = "aliases:\n  a: {run: x, does: y}\n"
NEW = OLD + "  zz-new: {run: x, does: y}\n"


def test_a_change_to_the_alias_files_selects_the_sweep():
    for path in ("fieldkit/desk/aliases.yaml", "fieldkit/desk/aliases_generated.yaml", "fieldkit/ui/message_rules.yaml"):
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
