"""A pull request that changes only plan text is "plan-only" (plan W8, owner 2026-12-15).

Why: text cannot break a test, yet plan cleanup PR 1708 sat 4 h red because main was red. A diff whose every path is plan
bookkeeping needs only the doc/plan gates (plan rows check, master check, privacy scan); test shards, the whole-repo
coverage gates and a red main do not block it. ONE path outside the list and the normal rules apply. Code, tests,
workflows, rules files and guards are never on the list; the whole suite still runs on main after the merge.
CLI (the CI workflow calls it): `python -m fieldkit.method.planonly BASE` prints true|false for BASE...HEAD."""
import re
from fieldkit import proc as fkproc
import sys

PLAN_PATHS = (re.compile(r"^docs/plan/(?:rows|done)/[^/]+\.md$"), re.compile(r"^docs/HARNESS-PLAN\.md$"),
              re.compile(r"^docs/P53-ACTION-PLAN\.md$"), re.compile(r"^state/coordination/PLAN\.md$"))
# checks a plan-only PR may leave red: the test/e2e shards and their aggregate. `coverage` stays required (it runs the plan gates).
SKIPPABLE_CHECK = re.compile(r"^(test|shard|e2e)\b", re.I)


def is_plan_only(paths):
    """Pure. True when there is at least one path and every path is plan bookkeeping."""
    paths = [str(p).replace("\\", "/") for p in paths or [] if str(p).strip()]
    return bool(paths) and all(any(rx.match(p) for rx in PLAN_PATHS) for p in paths)


def red_is_skippable(failed_checks):
    """Pure. True when every failed check is one a plan-only PR does not need (never `coverage`, the plan gates)."""
    failed = [c for c in failed_checks or [] if c]
    return bool(failed) and all(SKIPPABLE_CHECK.match(c) for c in failed)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    base = argv[0] if argv else ""
    r = fkproc.run(["git", "diff", "--name-only", f"{base}...HEAD"], capture_output=True, text=True)
    print("true" if r.returncode == 0 and is_plan_only(r.stdout.splitlines()) else "false")
    return 0


if __name__ == "__main__":
    sys.exit(main())
