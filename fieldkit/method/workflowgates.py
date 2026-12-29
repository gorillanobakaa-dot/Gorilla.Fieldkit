"""Two push gates on the GitHub workflow files (G19.159 part 2, 2026-12-26). Both read YAML files only, under a second.

    pinned_gate   every action CI runs is pinned to a full commit SHA, never a moving tag (P132)
    slots_gate    the runner budget fits the account, and every workflow has the shared concurrency form (C3)
    pass_gate     a job that holds the shared job pass is listed with its reason in .github/token_jobs.yaml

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


PASS_LIST = ".github/token_jobs.yaml"
E2E_L15, BATCH_READERS = "e2e-l15.yml", "e2e-ship-batch-"      # those jobs read the open PRs through the one snapshot


def pass_lists(root):
    """-> ({(file, job): why}, own workflow names) of .github/token_jobs.yaml."""
    from ..core.settings import load_yaml
    doc = load_yaml((Path(root) / PASS_LIST).read_text(encoding="utf-8")) or {}
    return ({(a["file"], a["job"]): a["why"] for a in doc.get("allowed") or []}, tuple(doc.get("own_workflows") or ()))


def holds_pass(job):
    text = str(job)
    return "github.token" in text or "GITHUB_TOKEN" in text


def unknown_pass_jobs(jobs, allowed, own):
    """(file, job) pairs of (file, name, job) that hold the shared pass and are neither listed nor a snapshot reader."""
    return [(f, n) for f, n, job in jobs
            if holds_pass(job) and (f, n) not in allowed and f not in own
            and not (f == E2E_L15 and n.startswith(BATCH_READERS))]


def pass_gate(root):
    """The push gate `pass-holders`: None, or each job that holds the job pass without a listed reason. 2026-12-28: a
    change gave a job the pass; only tests/test_ci_gh_budget.py knew the list, so five shards went red after the push."""
    from ..core.settings import load_yaml
    allowed, own = pass_lists(root)
    jobs = [(f.name, n, job) for f in sorted((Path(root) / ".github" / "workflows").glob("*.yml"))
            for n, job in ((load_yaml(f.read_text(encoding="utf-8")) or {}).get("jobs") or {}).items()]
    found = unknown_pass_jobs(jobs, allowed, own)
    return (", ".join(f"{f}: {n}" for f, n in found) + f" hold(s) the job pass and stand(s) in no line of {PASS_LIST}") if found else None


REPORT, KEPT_LOG = "junit-", "keep the shard log"


def unkept_reports(jobs):
    """Pure. `jobs`: {name: job} of tests.yml. -> a line per test job whose report or own log is lost after a failed
    test (2026-12-29 00:55: the report step ran only when every test passed, so the red run named no failed test)."""
    out = []
    for name, job in jobs.items():
        steps = job.get("steps") or []
        report = [s for s in steps if REPORT in str((s.get("with") or {}).get("name", ""))]
        if not report:
            continue
        if "always()" not in str(report[0].get("if", "")):
            out.append(f"{name}: the report is saved only when every test passed")
        if not any(KEPT_LOG in str(s.get("name", "")) and str(s.get("if")) == "always()" for s in steps):
            out.append(f"{name}: no kept log after a failed or cancelled job")
    return out


def report_gate(root):
    """The push gate `report-kept`: None, or each test job of tests.yml that loses its report or log on a failure."""
    from ..core.settings import load_yaml
    text = (Path(root) / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
    found = unkept_reports((load_yaml(text) or {}).get("jobs") or {})
    return "; ".join(found) if found else None


def _test_steps(job, data):
    """The steps of a job that runs a command of kept_logs.yaml `runs`; [] for any other job."""
    steps = [s for s in ((job or {}).get("steps") or []) if isinstance(s, dict)]
    runs = " ".join(str(s.get("run", "")) for s in steps)
    return steps if any(r in runs for r in data["runs"]) else []


def _saves_always(steps, step):
    return any(s.get("uses") == step and "always()" == str(s.get("if")) for s in steps)


def unkept_output(wf, jobs, data):
    """G19.535: each job of one workflow that runs a command of kept_logs.yaml `runs` and has no saving step that
    also runs after a failure."""
    own = data.get("own_step") or {}
    tests = {name: _test_steps(job, data) for name, job in (jobs or {}).items() if f"{wf}/{name}" not in own}
    return [f"{wf}/{name}: runs tests and saves no output after a failure"
            for name, steps in tests.items() if steps and not _saves_always(steps, data["step"])]


def unkept_scripts(root, texts):
    """Each e2e script a workflow names that does not write its output to a file (no `import keep_output`)."""
    named = sorted({m for t in texts for m in re.findall(r"\.github/e2e/(\w+)\.py", t)})
    folder = Path(root) / ".github" / "e2e"
    return [f".github/e2e/{n}.py: no `import keep_output`" for n in named
            if (folder / f"{n}.py").is_file() and "import keep_output" not in (folder / f"{n}.py").read_text(encoding="utf-8")]


def output_gate(root):
    """The push gate `output-kept`: None, or the test jobs and e2e scripts that keep no output file."""
    from ..core.settings import load_yaml
    base = Path(root) / ".github"
    data = load_yaml((base / "kept_logs.yaml").read_text(encoding="utf-8"))
    texts = [(wf, (base / "workflows" / wf).read_text(encoding="utf-8")) for wf in data["workflows"]]
    found = [line for wf, text in texts for line in unkept_output(wf, (load_yaml(text) or {}).get("jobs"), data)]
    found += unkept_scripts(root, [text for _, text in texts])
    return "; ".join(found[:6]) + (f"; and {len(found) - 6} more" if len(found) > 6 else "") if found else None


def kept_logs_standard(root):
    """G19.535: the one standard of kept test logs (.github/kept_logs.yaml): {folder, name, workflows}, or None when absent."""
    from ..core.settings import load_yaml
    path = Path(root) / ".github" / "kept_logs.yaml"
    return (load_yaml(path.read_text(encoding="utf-8")) or None) if path.is_file() else None


def kept_logs_unlisted(root):
    """Workflows that run tests (a pytest or e2e step) but are missing from the standard."""
    std = kept_logs_standard(root) or {}
    listed = set(std.get("workflows") or {})
    flows = sorted(p.name for p in (Path(root) / ".github" / "workflows").glob("*.yml")
                   if "pytest" in p.read_text(encoding="utf-8", errors="replace"))
    return [f for f in flows if f not in listed]
