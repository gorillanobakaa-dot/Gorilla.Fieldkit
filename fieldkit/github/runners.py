"""G12.9: the gate for self-hosted GitHub runners. Threat model first, then a switch that stays off.

    fk gh runners          check the switch, the threat model and every workflow that names a self-hosted runner
    fk gh runners --json   the same as data
    fk gh runners --repo O/R   also: every self-hosted label a workflow names must be a runner GitHub lists

Rules (data: fieldkit/github/runners.yaml): `enabled` may be true only when the threat model file exists with every
required section and `threat_model_ref` names its merged PR. A job on a self-hosted runner needs the same-repo
condition (never a fork) and a timeout; a workflow using one never triggers on pull_request_target or workflow_run.
While `enabled` is false no workflow may use a self-hosted runner at all.
LONG HORIZON: reads files only; nothing waits, kills or touches GitHub.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from fieldkit.core.settings import load_yaml

HERE = Path(__file__).parent
FILE = HERE / "runners.yaml"
ROOT = HERE.parents[1]


def load(path=None):
    return load_yaml(Path(path or FILE).read_text(encoding="utf-8")) or {}


def _uses_self_hosted(job):
    ro = job.get("runs-on")
    flat = json.dumps(ro) if not isinstance(ro, str) else ro
    return "self-hosted" in flat


def _triggers(wf):
    on = wf.get("on", wf.get(True))      # YAML 1.1 reads a bare `on` as True
    if isinstance(on, str):
        return [on]
    if isinstance(on, list):
        return [str(x) for x in on]
    return list((on or {}).keys())


def check_workflow(name, wf, cfg, enabled):
    out = []
    jobs = [(k, j) for k, j in (wf.get("jobs") or {}).items() if isinstance(j, dict) and _uses_self_hosted(j)]
    if not jobs:
        return out
    if not enabled:
        return [f"{name}: uses a self-hosted runner while the switch is off"]
    for t in _triggers(wf):
        if t in cfg.get("banned_triggers", []):
            out.append(f"{name}: trigger {t} with a self-hosted runner (a fork's code in a trusted context)")
    cond = cfg.get("same_repo_condition", "")
    for k, j in jobs:
        if cond not in str(j.get("if", "")):
            out.append(f"{name}: job {k} on a self-hosted runner lacks the same-repo condition (forks could reach it)")
        if not j.get("timeout-minutes"):
            out.append(f"{name}: job {k} on a self-hosted runner has no timeout-minutes")
    return out


def _labels(job):
    ro = job.get("runs-on")
    ro = ro.get("labels", []) if isinstance(ro, dict) else ro
    return [x for x in ([ro] if isinstance(ro, str) else list(ro or [])) if isinstance(x, str) and "${{" not in x]


def check_labels(name, wf, listed):
    """Release lesson 5 (0.1.175): runners `fieldkit-release-inputs` and `mac-bridge` never existed and blocked every
    release two weeks. `listed` = the runner labels GitHub reports (`gh api repos/O/R/actions/runners`); a job that names
    a self-hosted label outside it is a finding. None = not asked (offline)."""
    if listed is None:
        return []
    have = {"self-hosted"} | {str(x).lower() for x in listed}
    out = []
    for k, j in (wf.get("jobs") or {}).items():
        if isinstance(j, dict) and _uses_self_hosted(j):
            bad = [x for x in _labels(j) if x.lower() not in have]
            if bad:
                out.append(f"{name}: job {k} names runner label(s) {', '.join(bad)} that GitHub does not list: no such runner, the job never starts")
    return out


def listed_labels(slug):
    """-> the labels of the repository's registered runners (needs `gh`), or None when GitHub cannot be read."""
    from fieldkit import proc as fkproc
    try:
        r = fkproc.run(["gh", "api", f"repos/{slug}/actions/runners", "--jq", "[.runners[].labels[].name]"],
                           capture_output=True, text=True, timeout=60)
        return json.loads(r.stdout) if r.returncode == 0 else None
    except Exception:
        return None


def check(root=None, cfg=None, listed=None):
    """-> list of plain findings; empty = fine."""
    root = Path(root or ROOT)
    c = cfg or load()
    out = []
    enabled = bool(c.get("enabled"))
    doc = root / c.get("threat_model", "docs/RUNNER-THREAT-MODEL.md")
    text = doc.read_text(encoding="utf-8") if doc.exists() else None
    missing = [s for s in c.get("required_sections", []) if text is None or s.lower() not in text.lower()]
    if enabled:
        if text is None:
            out.append(f"switch is on but {c.get('threat_model')} does not exist")
        elif missing:
            out.append("switch is on but the threat model lacks: " + ", ".join(missing))
        if not c.get("threat_model_ref"):
            out.append("switch is on but threat_model_ref (the merged PR of the threat model) is empty")
    wfdir = root / ".github" / "workflows"
    for p in sorted(wfdir.glob("*.y*ml")) if wfdir.exists() else []:
        try:
            wf = load_yaml(p.read_text(encoding="utf-8")) or {}
        except Exception as e:           # an unreadable workflow is a finding, not a crash
            out.append(f"{p.name}: cannot read ({e})")
            continue
        wf = wf if isinstance(wf, dict) else {}
        out += check_workflow(p.name, wf, c, enabled)
        if enabled or listed is not None:
            out += [x for x in check_labels(p.name, wf, listed) if x not in out]
    return out


def _found(cfg, slug):
    """-> the findings; with a repository named, its runner labels are asked, and no answer is a finding too."""
    listed = listed_labels(slug) if slug else None
    f = check(cfg=cfg, listed=listed)
    if slug and listed is None:
        f.append(f"the runners of {slug} could not be read from GitHub, so no runner label was checked (gh auth status)")
    return f


def main(argv=None):
    a = list(argv if argv is not None else sys.argv[1:])
    if a and a[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    c = load()
    slug = a[a.index("--repo") + 1] if "--repo" in a else None
    f = _found(c, slug)
    if "--json" in a:
        print(json.dumps({"enabled": bool(c.get("enabled")), "findings": f}, indent=1))
    else:
        print(f"self-hosted runners: switch {'ON' if c.get('enabled') else 'off'}; threat model {c.get('threat_model')}")
        for x in f:
            print("FINDING  " + x)
        print("NEXT: " + ("fix the findings above" if f else "nothing: the gate is closed and clean" if not c.get("enabled") else "fk gh"))
    return 3 if f else 0


if __name__ == "__main__":
    sys.exit(main())
