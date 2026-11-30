"""F3.4: what the hooks keep instead of computing again."""
import os

import pytest

from fieldkit.capture import workflows

RECIPE = "id: r1\naccepted: true\nintent: release\nsteps:\n- {id: s1}\n"


@pytest.fixture()
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_ROOM_DIR", str(tmp_path / "room"))
    d = tmp_path / "workflows"
    d.mkdir()
    (d / "r1.yaml").write_text(RECIPE, encoding="utf-8")
    return d


def test_unchanged_recipes_are_not_parsed_again(folder, monkeypatch):
    first = workflows._cached(folder)
    monkeypatch.setattr(workflows, "load", lambda *a: pytest.fail("parsed again"))
    assert workflows._cached(folder) == first


def test_a_changed_or_new_recipe_is_parsed_again(folder):
    workflows._cached(folder)
    (folder / "r1.yaml").write_text(RECIPE.replace("release", "something-longer"), encoding="utf-8")
    assert workflows._cached(folder)["r1"]["intent"] == "something-longer"
    (folder / "r2.yaml").write_text(RECIPE.replace("r1", "r2"), encoding="utf-8")
    assert set(workflows._cached(folder)) == {"r1", "r2"}


def test_the_parent_map_is_built_once_and_restored():
    psutil = pytest.importorskip("psutil")
    from fieldkit.hog import registry
    real = psutil._ppid_map
    calls = []

    def counted():
        calls.append(1)
        return real()
    psutil._ppid_map = counted
    try:
        with registry.one_ppid_map():
            me = psutil.Process(os.getpid())
            me.children(recursive=True)
            me.children(recursive=True)
        assert len(calls) == 1
        assert psutil._ppid_map is counted
    finally:
        psutil._ppid_map = real
