"""Select existing E2E jobs before their runners are provisioned."""
import fnmatch
import json
import os
import re
import subprocess
import sys


TRIGGERS = {
    "e2e": (
        "fieldkit/session_review.py", "fieldkit/session_selection.py", "tests/test_session_review.py", "tests/fixtures/session-review.json",
        "fieldkit/office/convert.py", "tests/test_office_convert.py", "tests/fixtures/office-convert.csv",
        "fieldkit/leakgate/**", "fieldkit/integration/**", "fieldkit/capture/**", "fieldkit/zero/**",
        "fieldkit/lifecycle/pool*", "fieldkit/lifecycle/choice*", "fieldkit/core/prepare*", "fieldkit/once.py",
        "fieldkit/web/**", "tests/test_web_fetch.py",
    ),
    "e2e_l15": (
        "fieldkit/tidy/**", "rust/gorilla-tidy/**", "fieldkit/emerge/recipes/gorilla-tidy.yaml",
        "fieldkit/buildh/installertest.py", "fieldkit/buildh/cli.py", "fieldkit/lifecycle/keeper.py",
        "fieldkit/lifecycle/onestart.py", "fieldkit/lifecycle/permanence.py", "fieldkit/parity.py",
        "fieldkit/rules.py", "fieldkit/rules_song.py", "fieldkit/rules_lint.py", "fieldkit/method/batch.py",
        "fieldkit/method/train.py", "fieldkit/desk/tools.yaml", "rust/fieldkit-find/**", "rust/gorilla-audit/**", "fieldkit/desk/find*",
        "fieldkit/mandate/inboxauto.py", "fieldkit/autopilot/inbox.py", "fieldkit/review.py",
        "fieldkit/desk/goals.yaml", "fieldkit/academic/shortcut.py", "fieldkit/cookbook/**", "projects/**",
    ),
}
SHARED = (".github/e2e/**", ".github/workflows/e2e*.yml", ".github/workflows/tests.yml",
          ".github/ci_e2e.py", "pyproject.toml", "fieldkit/cli.py")
LEAK_GATE_JOBS = ["e2e-leakgate-linux", "e2e-bh-leakgate-ci-linux", "e2e-bh-leakgate-ci-windows",
                  "e2e-cmd-check-linux", "e2e-cmd-check-windows"]


def both(*names):
    return [f"e2e-{name}-{system}" for name in names for system in ("linux", "windows")]


# Keep this limited to inputs audited against the named E2E entry points. Shared CLI, configuration
# and unreviewed changes in an active workflow retain its existing coverage.
SCOPES = (
    ("e2e", {"fieldkit/session_review.py", "fieldkit/session_selection.py", "tests/test_session_review.py", "tests/fixtures/session-review.json"},
     both("session-review") + ["e2e-session-review-darwin"]),
    ("e2e", {"fieldkit/agentsessions/adapters.py", "fieldkit/agentsessions/cli.py", "fieldkit/agentsessions/core.py",
             "tests/test_agent_sessions.py", "tests/agent_sessions_fixtures.py", ".github/e2e/agent_sessions.py"},
     both("agent-sessions")),
    ("e2e", {"fieldkit/leakgate/gate.py", "fieldkit/leakgate/status.py", "fieldkit/leakgate/restart.py",
             "fieldkit/leakgate/linux.py"}, LEAK_GATE_JOBS),
    ("e2e", {"fieldkit/office/convert.py", "tests/test_office_convert.py", "tests/fixtures/office-convert.csv"},
     both("office-convert") + ["e2e-office-convert-darwin"]),
    ("e2e", {"fieldkit/once.py"}, both("once")),
    ("e2e", {"fieldkit/lifecycle/pool.py"}, both("pool")),
    ("e2e_l15", {"fieldkit/method/batch.py", "fieldkit/method/train.py"},
     both("ship-batch-status", "ship-batch-collect", "ship-batch-select", "ship-batch-build", "ship-batch-run")),
    ("e2e_l15", {"fieldkit/method/shippreflight.py", "fieldkit/method/preflight.yaml", "fieldkit/method/ciwatch.py",
                 "fieldkit/method/lessons.py", "fieldkit/build/signatures/ci-gates.yaml"},
     both("ship-preflight", "ship-watch", "lessons")),
    ("e2e_l15", {"fieldkit/mandate/inboxauto.py", ".github/e2e/mandate_inbox.py"}, both("mandate-inbox")),
    ("e2e_l15", {"fieldkit/method/dispatch.py", "fieldkit/method/dispatch.yaml", "fieldkit/method/duration.py",
                 ".github/e2e/dispatch.py"}, both("dispatch")),
    ("e2e_l15", {"fieldkit/cookbook/schema.py", "fieldkit/cookbook/steps.py", "fieldkit/cookbook/registry.py",
                 "fieldkit/cookbook/cli.py", "fieldkit/cookbook/skeleton.py", "projects/recipes.yaml",
                 "projects/fieldkit/cookbook.yaml", "projects/firefox/cookbook.yaml", "projects/gorilla-opencode/cookbook.yaml",
                 "projects/debian-kernel/cookbook.yaml", "projects/gorilla-web/cookbook.yaml",
                 "projects/gorilla-tpfancontrol/cookbook.yaml"}, both("cookbook-install")),
)


def matches(paths, patterns):
    return any(fnmatch.fnmatchcase(path, pattern) for path in paths for pattern in patterns)


def select(paths):
    """Only narrow explicitly audited changes. Shared files select the full E2E set."""
    if paths is None or matches(paths, SHARED):
        return dict.fromkeys(TRIGGERS, ["*"])
    fixtures = {"tests/test_leakgate_status.py", "tests/test_once.py", "tests/test_pool.py", "tests/test_batch.py",
                "tests/test_train.py", "tests/test_ci_wait.py"}
    code = set(paths) - fixtures
    audited = set().union(*(files for _workflow, files, _jobs in SCOPES))
    if code and code <= audited:
        selected = {workflow: set() for workflow in TRIGGERS}
        for workflow, files, jobs in SCOPES:
            if code & files:
                selected[workflow].update(jobs)
        return {workflow: sorted(jobs) for workflow, jobs in selected.items()}
    return {workflow: ["*"] if matches(paths, patterns) else [] for workflow, patterns in TRIGGERS.items()}


def changed(base):
    if not re.fullmatch(r"[0-9a-f]{40}", base) or base == "0" * 40:
        return None
    try:
        raw = subprocess.check_output(["git", "diff", "--no-renames", "--name-only", "-z", base, "HEAD", "--"],
                                      stderr=subprocess.PIPE)
        return raw.decode("utf-8").split("\0")[:-1]
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def main(base):
    choices = dict.fromkeys(TRIGGERS, []) if base == "full" else select(changed(base))
    from pathlib import Path

    import yaml

    for name, jobs in choices.items():
        if jobs and jobs != ["*"]:
            path = Path(".github/workflows") / (name.replace("_", "-") + ".yml")
            workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
            if not set(jobs) <= workflow["jobs"].keys():
                choices[name] = ["*"]
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        for workflow, jobs in choices.items():
            print(f"{workflow}={json.dumps(jobs, separators=(',', ':'))}", file=output)
            print(f"{workflow}: {', '.join(jobs) if jobs else 'no matching changes'}")


if __name__ == "__main__":
    main(sys.argv[1])
