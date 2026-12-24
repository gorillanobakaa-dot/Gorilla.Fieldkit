"""Pre-push gates mined from GitHub's failed runs (I-57 step 3, owner-approved 2026-12-10; plan row G11.30).

`fieldkit analytics` clustered 3,046 failed CI jobs. The clusters below kept coming back and each is a check that
reads files in a second, so `fieldkit ship preflight` runs it before the push (fieldkit/method/preflight.yaml), and
the matching signature in fieldkit/build/signatures/ci-gates.yaml names the gate (the lesson loop):

    crossos            a command for one system has no row in fieldkit/core/crossos.yaml (tests/test_crossos.py)
    emerge-inventory   fieldkit/emerge/inventory.yaml and the recipes name each other (tests/test_emerge.py)

Run as `python -m fieldkit.method.registrygates NAME` from the repository folder, so the branch's own files are read,
never the installed copy's. Exit 0 pass, 3 finding (one line says what to add), 2 bad usage.
"""
import sys
from fieldkit.core.settings import load_yaml


def crossos_missing():
    """-> the single-system commands with no row in fieldkit/core/crossos.yaml (as tests/test_crossos.py reads it)."""
    from ..core import crossos
    return [r["command"] for r in crossos.table() if r["route"] == "MISSING"]


def crossos_gate():
    missing = crossos_missing()
    return (f"add these to fieldkit/core/crossos.yaml (dispatch, offload or none): {missing[:10]}" if missing else None)


def inventory_drift():
    """-> (recipes no project names, projects' recipes that do not exist, projects without a recipe)."""
    from ..emerge import recipe as R
    inv = load_yaml((R.HERE / "inventory.yaml").read_text(encoding="utf-8"))["projects"]
    named = set()
    for p in inv.values():
        r = p.get("recipe")
        named.update(r if isinstance(r, list) else [r] if r else [])
    have = set(R.available())
    return sorted(have - named), sorted(named - have), sorted(n for n, p in inv.items() if not p.get("recipe"))


def emerge_inventory_gate():
    unnamed, unknown, bare = inventory_drift()
    out = []
    if unnamed:
        out.append(f"recipes no project in fieldkit/emerge/inventory.yaml names: {unnamed[:10]}")
    if unknown:
        out.append(f"inventory recipes with no recipe file: {unknown[:10]}")
    if bare:
        out.append(f"inventory projects without a recipe: {bare[:10]}")
    return "; ".join(out) or None


GATES = {"crossos": crossos_gate, "emerge-inventory": emerge_inventory_gate}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1 or argv[0] not in GATES:
        print("usage: python -m fieldkit.method.registrygates " + "|".join(GATES), file=sys.stderr)
        return 2
    finding = GATES[argv[0]]()
    print(f"FAIL {argv[0]}: {finding}" if finding else f"PASS {argv[0]}")
    return 3 if finding else 0


if __name__ == "__main__":
    sys.exit(main())
