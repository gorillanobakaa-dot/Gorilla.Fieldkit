"""Dependency gate (plan row G18.89, rule code.standard-library-first).

    python -m fieldkit.method.depgate [--changed FILE ...] [--base REF]    exit 0 fine, 3 findings

Reads pyproject.toml, requirements*.txt and rust/*/Cargo.toml (only the changed ones when --changed is given) and checks every
name against fieldkit/desk/dependencies.yaml. Findings: a name with no row, a row missing a field, a Rust crate with default
features on and no `default_features_on: WHY` in its row. With --base REF a publisher no row of REF's table names is printed as
a NOTE: a new outside party, one `fieldkit inbox add` yes/no (never a finding: the job goes on).
"""
from __future__ import annotations

import re
import sys
import tomllib
from pathlib import Path
from fieldkit.core.settings import load_yaml


TABLE = "fieldkit/desk/dependencies.yaml"
FIELDS = ("for", "publisher", "why_not_stdlib", "features")
RUST_SECTIONS = ("dependencies", "dev-dependencies", "build-dependencies")


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _spec_name(spec: str) -> str | None:
    m = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", spec)
    return norm(m.group(1)) if m else None


def python_names(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    if path.name == "pyproject.toml":
        data = tomllib.loads(text)
        proj = data.get("project", {})
        specs = list(proj.get("dependencies", []))
        for group in proj.get("optional-dependencies", {}).values():
            specs += group
        for group in data.get("dependency-groups", {}).values():
            specs += [g for g in group if isinstance(g, str)]
    else:
        specs = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith(("#", "-"))]
    return [n for n in (_spec_name(s) for s in specs) if n]


def rust_deps(path: Path) -> list[tuple[str, bool]]:
    """(crate, default features on) for every dependency, also under [target.*]."""
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    tables = [data.get(s, {}) for s in RUST_SECTIONS]
    for tgt in data.get("target", {}).values():
        tables += [tgt.get(s, {}) for s in RUST_SECTIONS]
    out = []
    for table in tables:
        for name, spec in table.items():
            on = not (isinstance(spec, dict) and spec.get("default-features", spec.get("default_features", True)) is False)
            out.append((norm(spec.get("package", name)) if isinstance(spec, dict) else norm(name), on))
    return out


def load_table(text: str) -> dict:
    return (load_yaml(text) or {}).get("packages") or {}


def check(root: Path, changed: list[str] | None = None) -> list[str]:
    table = load_table((root / TABLE).read_text(encoding="utf-8"))
    table = {norm(k): v for k, v in table.items()}
    files = [p for p in sorted(root.glob("pyproject.toml")) + sorted(root.glob("requirements*.txt")) + sorted(root.glob("rust/*/Cargo.toml"))]
    if changed is not None:
        want = {c.replace("\\", "/") for c in changed}
        files = [p for p in files if p.relative_to(root).as_posix() in want]
    found = []
    for path in files:
        rel = path.relative_to(root).as_posix()
        if path.name == "Cargo.toml":
            pairs = rust_deps(path)
        else:
            pairs = [(n, False) for n in python_names(path)]
        for name, defaults_on in pairs:
            row = table.get(name)
            if row is None:
                found.append(f"{rel}: {name} has no row in {TABLE}: add what for, publisher, why_not_stdlib, features")
                continue
            miss = [f for f in FIELDS if not str(row.get(f, "")).strip()]
            if miss:
                found.append(f"{TABLE}: {name} lacks {', '.join(miss)}")
            if defaults_on and not row.get("default_features_on"):
                found.append(f"{rel}: {name} leaves default features on: add default-features = false and name each feature, or give the row default_features_on: WHY")
    return found


def new_parties(root: Path, base_table_text: str) -> list[str]:
    old = {str(v.get("publisher", "")).strip() for v in load_table(base_table_text).values()}
    now = load_table((root / TABLE).read_text(encoding="utf-8"))
    return sorted({str(v.get("publisher", "")).strip() for v in now.values()} - old - {""})


def main(argv: list[str]) -> int:
    changed = None
    base = None
    args = list(argv)
    if "--base" in args:
        i = args.index("--base")
        base = args[i + 1]
        del args[i:i + 2]
    if "--changed" in args:
        i = args.index("--changed")
        changed = args[i + 1:]
    root = Path.cwd()
    found = check(root, changed)
    for line in found:
        print(line)
    if base:
        from fieldkit import proc
        r = proc.run(["git", "show", f"{base}:{TABLE}"], capture_output=True, text=True, cwd=root)
        if r.returncode == 0:
            for who in new_parties(root, r.stdout):
                print(f"NOTE: new outside party {who!r}: file one yes/no once: fieldkit inbox add \"New outside party: {who}\" WHY --kind hardline")
    if found:
        print("NEXT: add the row to fieldkit/desk/dependencies.yaml in the same change, then run python -m fieldkit.method.depgate")
    return 3 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
