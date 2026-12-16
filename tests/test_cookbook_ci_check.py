"""P55: CI check that a new project without a cookbook fails."""

from pathlib import Path

from fieldkit.cookbook import cli, registry


def test_new_project_without_cookbook_fails_check(tmp_path: Path, monkeypatch, capsys):
    """A registered project whose cookbook file is missing must fail cookbook check."""
    reg_file = tmp_path / "projects.yaml"
    reg_file.write_text(
        "projects:\n"
        "  - id: demo\n"
        "    name: Demo Project\n"
        "    repo: https://example.com/demo\n"
        f"    cookbook: {tmp_path / 'missing-cookbook.yaml'}\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(registry, "PROJECTS_FILE", reg_file)

    probs = registry.check()
    assert probs, "Expected registry.check() to report missing cookbook"

    rc = cli.main(["check", "--json"])
    assert rc == 3
    out = capsys.readouterr().out
    assert '"ok": false' in out
