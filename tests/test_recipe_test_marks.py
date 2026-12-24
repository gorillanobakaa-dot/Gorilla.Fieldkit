"""G15.5 items 37 and 8: every recipe stage that runs a test suite says where it runs; the exam kit's unload is honest."""
import sys

import pytest

from fieldkit.core.settings import load_yaml
from fieldkit.emerge import recipe as R
from fieldkit.exam import guard


def test_a_suite_stage_without_a_mark_is_refused(tmp_path):
    bad = {"name": "x", "stages": [{"id": "t", "run": {"cmd": ["cargo", "test", "--release"]}}]}
    with pytest.raises(R.RecipeError, match="tests: ci"):
        R.Recipe(bad, state_root=tmp_path)
    assert R.unmarked_suites([{"id": "checks", "run": {"cmd": ["bash", "-c", "test -s f"]}}]) == []
    assert R.unmarked_suites([{"id": "go", "run": {"cmd": ["go", "test", "./..."]}, "tests": "ci"}]) == []
    assert R.unmarked_suites([{"id": "go", "run": {"cmd": ["go", "test", "./..."]}, "tests": "x"}]) == ["go"]


def test_a_persons_own_recipe_still_builds_and_is_told(tmp_path, capsys):
    mine = tmp_path / "mine.yaml"
    mine.write_text("name: x\nstages:\n- {id: t, run: {cmd: [cargo, test]}}\n", encoding="utf-8")
    assert R.Recipe(load_yaml(mine.read_text(encoding="utf-8")), source=mine, state_root=tmp_path / "s").name == "x"
    assert "tests: ci" in capsys.readouterr().err


def test_every_shipped_recipe_marks_its_suites(tmp_path):
    names = R.available()
    assert names
    for name in names:
        spec = dict(load_yaml((R.RECIPES / f"{name}.yaml").read_text(encoding="utf-8")))
        spec.pop("latest", None)                 # no network: the check does not read versions
        R.Recipe(spec, source=name, state_root=tmp_path, strict=False)


def test_unload_after_a_failing_lms_says_so(monkeypatch):
    monkeypatch.setattr(guard, "_lms", lambda: sys.executable)       # `python unload ID` exits non-zero: a false lms
    monkeypatch.setattr(guard, "_lms_json", lambda *a: [{"identifier": "m1", "modelKey": "m1"}])
    out = guard.after("m1", {"loaded_before": False})
    assert out.startswith("not unloaded") and "lms unload --all" in out


def test_unload_survives_an_lms_that_cannot_start(monkeypatch):
    monkeypatch.setattr(guard, "_lms", lambda: "no-such-lms-program")
    monkeypatch.setattr(guard, "_lms_json", lambda *a: [{"identifier": "m1", "modelKey": "m1"}])
    assert guard.after("m1", {"loaded_before": False}).startswith("not unloaded")
