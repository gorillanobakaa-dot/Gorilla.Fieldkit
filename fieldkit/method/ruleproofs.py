"""Count the rules, cookbook steps and mistake records that have a check that runs by itself (row G19.544, step 1).

    fieldkit lessons proofs [--json]    exit 3 when an entry has no check that exists; each one is named

A don't rule has a check when its `proof` names a file that exists. A cookbook step has one when it names `enforced_by`
or a `check` command. A mistake record has one when a barrier names a test (`ci_test`) or `hook`. Words alone are no check.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _rule_has(root, rule):
    from .mistakes import proof_there
    p = str(rule.get("proof") or "").strip()
    return bool(p) and not p.lower().startswith("open") and proof_there(root, p.split()[0].split("::")[0])


def _steps(data):
    for proc in data.get("procedures") or []:
        for st in proc.get("steps") or []:
            if isinstance(st, dict) and not st.get("uses"):
                yield f"{proc.get('id')}/{st.get('id')}", st


def _mistake_has(rec):
    b = rec.get("barriers") or {}
    return bool(str(b.get("ci_test") or "").strip() or str(b.get("hook") or "").strip())


def count(root=ROOT):
    from ..core import settings
    from .mistakes import dont_load
    root = Path(root)
    rules = dont_load(root / "fieldkit/method/dont.yaml")
    book = settings.read_file(root / "projects/fieldkit/cookbook.yaml") or {}
    mist = (settings.read_file(root / "fieldkit/method/mistakes.yaml") or {}).get("entries") or []
    out = {"dont": [len(rules), [r.get("id") for r in rules if not _rule_has(root, r)]]}
    steps = list(_steps(book))
    out["cookbook"] = [len(steps), [i for i, s in steps if not (s.get("enforced_by") or s.get("check"))]]
    out["mistakes"] = [len(mist), [str(m.get("id")) for m in mist if not _mistake_has(m)]]
    return out


def count_projects(root=ROOT):
    """Per project under projects/: cookbook steps with a check, and the steps without one (G19.559 step 1)."""
    from ..core import settings
    root = Path(root)
    out = {}
    for f in sorted((root / "projects").glob("*/cookbook.yaml")):
        steps = list(_steps(settings.read_file(f) or {}))
        out[f.parent.name] = [len(steps), [i for i, s in steps if not (s.get("enforced_by") or s.get("check"))]]
    return out


def main(as_json=False, root=ROOT):
    res = count(root)
    projects = count_projects(root)
    bare = sum(len(v[1]) for v in res.values())
    if as_json:
        print(json.dumps({**res, "projects": projects}))
    else:
        for k, (n, none) in res.items():
            print(f"{k}: {n - len(none)} of {n} have a check that runs; {len(none)} have none")
            for i in none:
                print(f"  NO CHECK: {k} {i}")
        for name, (n, none) in projects.items():
            print(f"project {name}: {n - len(none)} of {n} steps have a check; {len(none)} NOT LEARNED")
        print("NEXT: fieldkit lessons proofs" if bare else "NEXT: none")
    return 3 if bare else 0


def new_rules_gate(root):
    """Push gate (row G19.544, step 3): a don't rule new on this branch has a proof file that exists, never `open:`.
    -> "" or the findings. Old rules keep their `open:` until step 2 gives them a check."""
    import subprocess
    from ..proc import run
    from .mistakes import dont_load
    root = Path(root)
    f = root / "fieldkit/method/dont.yaml"
    if not f.is_file():
        return ""
    try:
        old = run(["git", "-C", str(root), "show", "origin/main:fieldkit/method/dont.yaml"],
                             capture_output=True, text=True, encoding="utf-8", moving=True)
    except (OSError, subprocess.SubprocessError):
        return ""
    if old.returncode:
        return ""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        t = Path(d) / "dont.yaml"
        t.write_text(old.stdout, encoding="utf-8")
        known = {r.get("id") for r in dont_load(t)}
    return "; ".join(f"{r.get('id')}: a new rule needs a proof file that exists, not `{r.get('proof')}`"
                     for r in dont_load(f) if r.get("id") not in known and not _rule_has(root, r))
