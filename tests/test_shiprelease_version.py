"""`ship release` compares the tag with the version the package declares, for Python, Rust and Node projects."""
from fieldkit.method import shiprelease


def test_a_rust_project_declares_its_version_in_cargo_toml(tmp_path):
    (tmp_path / "Cargo.toml").write_text('[package]\nname = "demo"\nversion = "0.4.1"\nedition = "2021"\n',
                                         encoding="utf-8")
    assert shiprelease.package_version(tmp_path) == "0.4.1"


def test_a_rust_workspace_declares_its_version_in_workspace_package(tmp_path):
    (tmp_path / "Cargo.toml").write_text('[workspace]\nmembers = ["a"]\n\n[workspace.package]\nversion = "2.0.0"\n',
                                         encoding="utf-8")
    assert shiprelease.package_version(tmp_path) == "2.0.0"


def test_a_node_project_declares_its_version_in_package_json(tmp_path):
    (tmp_path / "package.json").write_text('{"name": "demo", "version": "1.2.3"}', encoding="utf-8")
    assert shiprelease.package_version(tmp_path) == "1.2.3"


def test_pyproject_still_wins_and_nothing_declared_is_none(tmp_path):
    assert shiprelease.package_version(tmp_path) is None
    (tmp_path / "Cargo.toml").write_text('[package]\nname = "demo"\nversion = "9.9.9"\n', encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "demo"\nversion = "1.0.0"\n', encoding="utf-8")
    assert shiprelease.package_version(tmp_path) == "1.0.0"
