"""The commit check's cheap gates as ONE program (owner 2026-12-28: a swarm of small programs filled the processor).

hooks/pre-commit started a new Python for every gate: five before the tests and up to five after them, on every
commit. On 28 December 3,895 programs were started in ten minutes and the laptop stood at 100 % processor; the commit
check was 64 of the 206 starts counted in 30 seconds. Here each group ("head", "tail") runs in one interpreter:

    python -m fieldkit.method.hookrun head     before the tests
    python -m fieldkit.method.hookrun tail     after them

Every gate is the same call the hook made, with the same words and the same exit code when it refuses. A gate that
breaks (any error) refuses the commit: a check that cannot run has verified nothing.
"""
import contextlib
import os
import re
import sys
import tempfile
import traceback


def _cli(*argv):
    def call():
        from .. import cli
        return cli.main(list(argv))
    return call


def _identity():
    from . import identity
    return identity.main(["config"])


def _mergedriver():
    from . import mergedriver
    return mergedriver.main(["install", "--quiet"])


def _has_head():
    from .. import proc
    return proc.run(["git", "rev-parse", "-q", "--verify", "HEAD"], capture_output=True).returncode == 0


def _stage_groups(text):
    """docs assign put a new module into its folder's group: say so and stage the map (owner 2026-10-14)."""
    lines = [x for x in text.splitlines() if x.startswith("assigned ")]
    if lines:
        from .. import proc
        print("\n".join("pre-commit: " + x for x in lines))
        proc.run(["git", "add", "docs/groups.yaml"])


def _last_line(text):
    lines = text.strip().splitlines()
    if lines:
        print("pre-commit: " + lines[-1])


def _prefixed(text):
    for x in text.splitlines():
        print("pre-commit: merge driver " + x)


# name, call, staged: the gate runs only when a staged path matches (None = always), needs: a condition of the
# checkout, refuse: the hook's sentence, code: its exit code, then: what a pass prints, first: the sentence comes
# before the gate's own words (the privacy refusal), never: the step never refuses a commit (the merge driver)
GROUPS = {
    "head": [
        {"name": "merge driver", "call": _mergedriver, "never": True, "then": _prefixed,
         "needs": lambda: os.path.isfile("fieldkit/method/mergedriver.py")},
        {"name": "docs assign", "call": _cli("docs", "assign"), "needs": lambda: os.path.isfile("docs/groups.yaml"),
         "then": _stage_groups,
         "refuse": "pre-commit: a new module could not be put in a documentation group - commit refused (see above)"},
        {"name": "cards rationale", "call": _cli("cards", "rationale"), "staged": r"^fieldkit/desk/(rationale/|tools\.yaml)",
         "refuse": "pre-commit: a card's rationale breaks the rules (see above) - commit refused; CI would be red for it"},
        {"name": "identity", "call": _identity, "code": 2,
         "refuse": "pre-commit: this commit would carry a stranger's email - commit refused (one setting: git config user.email)"},
        {"name": "mutate staged", "call": _cli("mutate", "--staged"),
         "refuse": "pre-commit: a deliberately broken test line would be committed - commit refused"},
        {"name": "one master plan", "call": _cli("plan", "master", "check"),
         "refuse": "pre-commit: a second list was found (one master plan only) - commit refused; run the fk master merge line above"},
    ],
    "tail": [
        {"name": "skills", "call": _cli("skills", "validate"), "then": _last_line,
         "staged": r"^(skills/|third_party/anthropic-skills/|install_skills\.py$|fieldkit/skills/)",
         "refuse": "pre-commit: a skill breaks the Agent Skills spec or an adopted skill has an unaccepted door - commit refused"},
        {"name": "rules size", "call": _cli("rules", "check", "--repo-only"), "staged": r"^(AGENTS\.md|rules/CORE\.md)$",
         "refuse": "pre-commit: a rules file is over its size limit or repeats the core - commit refused"},
        {"name": "built in", "call": _cli("integration", "check", "--repo", ".", "--changed", "HEAD"), "needs": _has_head,
         "refuse": "pre-commit: a capability is not built in (docs/INTEGRATION.md) - commit refused"},
        {"name": "repair health", "call": _cli("repair", "ps-compat-check", "--repo", "."), "then": _last_line,
         "staged": r"^(fieldkit/repair/[^_][^/]+\.py|fieldkit/desk/tools\.yaml|skills/fieldkit-repair/SKILL\.md|"
                   r"fieldkit/core/cmdtree\.json|fieldkit/desk/platform_index\.json|docs/PLATFORMS\.md|.*\.ps1|"
                   r"\.github/workflows/.*\.yml)",
         "refuse": "pre-commit: pre-CI health check failed (registration/BOM/stale/PS compat) - commit refused"},
        {"name": "privacy", "call": _cli("privacy", "scan", ".", "--git"), "first": True,
         "refuse": "pre-commit: privacy findings in files git would publish - commit refused"},
    ],
}


def staged_names():
    from .. import proc
    r = proc.run(["git", "diff", "--cached", "--name-only"], capture_output=True, text=True)
    return [x for x in (r.stdout or "").splitlines() if x]


def wanted(step, names):
    """Does this gate run for this commit? The same questions the hook asked in the shell."""
    pat = step.get("staged")
    if pat and not any(re.search(pat, n) for n in names):
        return False
    needs = step.get("needs")
    return bool(needs()) if needs else True


def _code(rc):
    if rc is None:
        return 0
    return rc if isinstance(rc, int) else 1


def inside(call):
    """-> the gate's exit code; an exit or an error inside it is a code too, the error with its trace."""
    try:
        return _code(call())
    except SystemExit as e:
        return _code(e.code)
    except Exception:
        traceback.print_exc()
        return 1


def quiet(call):
    """-> (exit code, everything the gate AND the programs it started wrote). The two outputs are turned to a file
    below Python and inside it, so a child's words are caught too."""
    sys.stdout.flush()
    sys.stderr.flush()
    keep = os.dup(1), os.dup(2)
    with tempfile.TemporaryFile() as f:
        os.dup2(f.fileno(), 1)
        os.dup2(f.fileno(), 2)
        words = open(f.fileno(), "w", encoding="utf-8", errors="replace", closefd=False)
        try:
            with contextlib.redirect_stdout(words), contextlib.redirect_stderr(words):
                rc = inside(call)
        finally:
            words.flush()
            os.dup2(keep[0], 1)
            os.dup2(keep[1], 2)
            os.close(keep[0])
            os.close(keep[1])
        f.seek(0)
        return rc, f.read().decode("utf-8", "replace")


def refuse(step, text):
    """Print the refusal the way the hook did; -> the exit code."""
    parts = [step["refuse"], text.rstrip("\n")] if step.get("first") else [text.rstrip("\n"), step["refuse"]]
    print("\n".join(p for p in parts if p))
    return step.get("code", 1)


def run_group(steps, names, run=quiet):
    """Run the gates in order; the first refusal ends the group. -> exit code."""
    for step in steps:
        if not wanted(step, names):
            continue
        rc, text = run(step["call"])
        if rc and not step.get("never"):
            return refuse(step, text)
        if step.get("then"):
            step["then"](text)
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 1 or argv[0] not in GROUPS:
        print("usage: python -m fieldkit.method.hookrun head|tail\n" + __doc__)
        return 2
    return run_group(GROUPS[argv[0]], staged_names())


if __name__ == "__main__":
    sys.exit(main())
