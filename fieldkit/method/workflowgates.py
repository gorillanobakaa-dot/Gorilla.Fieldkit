"""Two push gates on the GitHub workflow files (G19.159 part 2, 2026-12-26). Both read YAML files only, under a second.

    pinned_gate   every action CI runs is pinned to a full commit SHA, never a moving tag (P132)
    slots_gate    the runner budget fits the account, and every workflow has the shared concurrency form (C3)

The tests in CI (tests/test_actions_pinned.py, test_workflow_actions_pinned.py, test_ci_slots.py) call the same functions,
so each rule is written once. A gate answers None (pass) or the findings as one line (fieldkit/method/preflight.yaml).
"""
import re
from pathlib import Path

USES = re.compile(r"^\s*-?\s*uses:\s*['\"]?([^\s'\"#]+)", re.M)
SHA = re.compile(r"@[0-9a-f]{40}$")
MAIN_BATCH = "(github.event_name == 'push' && 'main') || "      # tests.yml only: main pushes share one group on purpose


def _yaml_files(folder):
    return sorted(p for p in Path(folder).rglob("*") if p.suffix in (".yml", ".yaml"))


def unpinned(text):
    """-> every action a workflow text uses that is neither a file of this repository nor pinned to a 40-hex commit SHA."""
    return [u for u in USES.findall(text) if not u.startswith("./") and not SHA.search(u)]


def pinned_gate(root):
    """The push gate `actions-pinned`: None, or each moving action as `file: action`."""
    root = Path(root)
    return "; ".join(f"{f.relative_to(root).as_posix()}: {u}" for f in _yaml_files(root / ".github")
                     for u in unpinned(f.read_text(encoding="utf-8"))) or None


def concurrency_problems(name, doc):
    """-> what is wrong with the `concurrency` block of one workflow. GitHub keeps ONE pending run per group and cancels
    the older one, so only a pull request shares a group; every main, tag, schedule or manual run has its own."""
    c = (doc or {}).get("concurrency")
    if not isinstance(c, dict):
        return [f"{name} has no concurrency block with a group and cancel-in-progress"]
    group, out = str(c.get("group")), []
    if "== 'pull_request'" not in str(c.get("cancel-in-progress")):
        out.append(f"{name}: cancel-in-progress must be on for a pull request only")
    if name == "tests.yml":
        group = group.replace(MAIN_BATCH, "")
    if "github.run_id" not in group or "github.ref }}" in group or "github.sha" in group:
        out.append(f"{name}: a main, tag or schedule run must get its own group: {group}")
    return out


def slots_gate(root):
    """The push gate `workflow-slots`: None, or the budget and concurrency problems as one line."""
    from ..core.settings import load_yaml
    from . import ciplan
    root = Path(root)
    cfg = ciplan.load_config(root / ".github" / "ci.yaml")
    found = ciplan.slot_problems(cfg) + ciplan.slot_problems(ciplan.for_event(cfg, "pull_request"))
    for f in _yaml_files(root / ".github" / "workflows"):
        found += concurrency_problems(f.name, load_yaml(f.read_text(encoding="utf-8")))
    return "; ".join(dict.fromkeys(found)) or None
