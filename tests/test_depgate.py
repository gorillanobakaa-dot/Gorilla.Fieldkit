"""Dependency gate on a throwaway repository (plan row G18.89)."""
from pathlib import Path

from fieldkit.method import depgate

ROW = {"for": "x", "publisher": "Acme", "why_not_stdlib": "big", "features": "none"}


def _repo(tmp_path: Path, rows: dict, pyproject: str = "", cargo: str = "") -> Path:
    import yaml

    (tmp_path / "fieldkit" / "desk").mkdir(parents=True)
    (tmp_path / "fieldkit/desk/dependencies.yaml").write_text(yaml.safe_dump({"packages": rows}), encoding="utf-8")
    if pyproject:
        (tmp_path / "pyproject.toml").write_text(pyproject, encoding="utf-8")
    if cargo:
        (tmp_path / "rust/t").mkdir(parents=True)
        (tmp_path / "rust/t/Cargo.toml").write_text(cargo, encoding="utf-8")
    return tmp_path


PY = '[project]\nname="x"\nversion="1"\ndependencies=["Foo_Bar>=1", "baz"]\n'


def test_new_name_without_row_is_refused(tmp_path):
    root = _repo(tmp_path, {"foo-bar": ROW}, PY)
    found = depgate.check(root)
    assert len(found) == 1 and "baz has no row" in found[0]


def test_name_with_row_passes(tmp_path):
    assert depgate.check(_repo(tmp_path, {"foo-bar": ROW, "baz": ROW}, PY)) == []


def test_row_missing_a_field_is_refused(tmp_path):
    bad = dict(ROW, publisher="")
    found = depgate.check(_repo(tmp_path, {"foo-bar": ROW, "baz": bad}, PY))
    assert any("lacks publisher" in f for f in found)


def test_rust_default_features_left_on_is_refused(tmp_path):
    cargo = '[package]\nname="t"\nversion="1"\n[dependencies]\nserde = "1"\n'
    found = depgate.check(_repo(tmp_path, {"serde": ROW}, cargo=cargo))
    assert len(found) == 1 and "default features" in found[0]


def test_rust_default_features_off_passes_and_target_tables_are_read(tmp_path):
    cargo = (
        '[package]\nname="t"\nversion="1"\n[dependencies]\nserde = { version = "1", default-features = false }\n'
        '[target.\'cfg(windows)\'.dependencies]\nwinx = { version = "1", default-features = false }\n'
    )
    found = depgate.check(_repo(tmp_path, {"serde": ROW}, cargo=cargo))
    assert len(found) == 1 and "winx has no row" in found[0]


def test_default_features_on_with_a_reason_passes(tmp_path):
    cargo = '[package]\nname="t"\nversion="1"\n[dependencies]\nserde = "1"\n'
    assert depgate.check(_repo(tmp_path, {"serde": dict(ROW, default_features_on="locked")}, cargo=cargo)) == []


def test_only_changed_files_are_read(tmp_path):
    root = _repo(tmp_path, {}, PY)
    assert depgate.check(root, ["README.md"]) == []
    assert depgate.check(root, ["pyproject.toml"]) != []


def test_new_publisher_is_noted(tmp_path):
    root = _repo(tmp_path, {"a": ROW, "b": dict(ROW, publisher="Other")})
    old = "packages:\n  a:\n    publisher: Acme\n"
    assert depgate.new_parties(root, old) == ["Other"]


def test_every_dependency_of_the_repository_is_in_the_table():
    root = Path(__file__).resolve().parents[1]
    assert depgate.check(root) == []
