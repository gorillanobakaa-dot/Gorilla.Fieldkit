"""Where the seconds of a keeper pass go, and which plan rows say DONE without proof (G18.106, words 4 and 5).

    fk kpi seconds        the rules of the last keeper pass that were slow, longest first, with wall and CPU seconds
    fk kpi rows           plan rows marked DONE that name no pull request, commit or check

Local files only: the keeper's state file and docs/plan/rows. No network, no model.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

PROOF = re.compile(r"\bPRs?\s*#?\d+|#\d+|\b[0-9a-f]{7,40}\b|checked|merged", re.I)


def pass_steps(state):
    """-> [(wall seconds, cpu seconds or None, rule)] longest first; only rules the keeper named as slow."""
    walls, cpus = state.get("slow_walls") or {}, state.get("slow_rules") or {}
    return sorted(((w, cpus.get(k), k) for k, w in walls.items()), reverse=True) + \
        sorted(((None, c, k) for k, c in cpus.items() if k not in walls), key=lambda x: -x[1])


def done_without_proof(rows_dir):
    """-> [row id] of rows whose state line says DONE and holds no PR, commit or check."""
    out = []
    for p in sorted(Path(rows_dir).glob("*.md")):
        try:
            with open(p, encoding="utf-8") as f:
                head = [next(f, "") for _ in range(4)]
        except OSError:
            continue
        state = next((h[6:].strip() for h in head if h.startswith("state:")), "")
        if state.upper().startswith("DONE") and not PROOF.search(state):
            out.append(p.stem)
    return out


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="fieldkit kpi", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["seconds", "rows"])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.what == "rows":
        bad = done_without_proof(Path(a.repo) / "docs" / "plan" / "rows")
        print(json.dumps({"done_without_proof": bad}) if a.json else
              "\n".join([f"{len(bad)} rows say DONE with no pull request, commit or check named (source: docs/plan/rows)"]
                        + [f"  {r}" for r in bad[:50]]))
        return 3 if bad else 0
    from ..lifecycle import keeper
    try:
        state = json.loads(keeper._state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    steps = pass_steps(state)
    if a.json:
        print(json.dumps({"steps": steps}))
    else:
        print("\n".join([f"{len(steps)} slow rules in the last keeper pass (source: keeper.json)"] +
                        [f"  {'not measured' if w is None else str(w) + ' s wall'}, "
                         f"{'-' if c is None else str(c) + ' s cpu'}  {k}" for w, c, k in steps]))
    return 0
