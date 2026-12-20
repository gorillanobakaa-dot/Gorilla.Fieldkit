"""P55: CI check that a project without a cookbook fails `fieldkit cookbook check`."""
import functools
import shutil

from fieldkit.cookbook import cli, registry
from fieldkit.emerge import recipe as _recipe

RECIPES = set(_recipe.available())


def test_new_project_without_cookbook_fails_check(tmp_path, monkeypatch, capsys):
    """A project whose cookbook.yaml is missing must fail cookbook check (exit 3)."""
    root = tmp_path / "p"
    shutil.copytree(registry.PROJECTS, root)
    (root / "fieldkit" / "cookbook.yaml").unlink()

    probs = registry.check(root=root, recipes=RECIPES, github=False)
    assert any("no cookbook.yaml" in p for p in probs), probs

    monkeypatch.setattr(registry, "PROJECTS", root)
    monkeypatch.setattr(registry, "check", functools.partial(registry.check, recipes=RECIPES, github=False))
    rc = cli.main(["check", "--json"])
    assert rc == 3
    assert '"ok": false' in capsys.readouterr().out
