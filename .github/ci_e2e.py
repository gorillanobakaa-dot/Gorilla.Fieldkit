"""Select existing E2E jobs before their runners are provisioned."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml


WORKFLOWS = ("e2e", "e2e_l15")


def workflow_path(name):
    return Path(".github/workflows") / (name.replace("_", "-") + ".yml")


def jobs_of(name):
    """-> {job: the text of its run steps}."""
    data = yaml.safe_load(workflow_path(name).read_text(encoding="utf-8"))
    return {job: " ".join(str(s.get("run", "")) for s in body.get("steps") or []) for job, body in data["jobs"].items()}


def select(paths):
    """A pull request runs only the e2e jobs whose own script it adds or changes, so a new proof proves itself before
    the merge. Every other e2e job runs on main after the merge and nightly (the GitHub fast path, G3)."""
    scripts = [p for p in paths or [] if p.startswith(".github/e2e/") and p.endswith(".py")]
    # a Rust program's own tests run where its e2e script does (G17.22, 2026-12-21: PR 2154 changed rust/gorilla-audit,
    # merged green and turned main red, because only main ran `cargo test`): rust/NAME/... selects .github/e2e/NAME.py
    for p in paths or []:
        parts = p.split("/")
        if len(parts) > 2 and parts[0] == "rust":
            own = f".github/e2e/{parts[1].replace('-', '_')}.py"
            if Path(own).is_file() and own not in scripts:
                scripts.append(own)
    return {name: sorted(job for job, run in jobs_of(name).items() if any(s in run for s in scripts))
            for name in WORKFLOWS}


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
    choices = dict.fromkeys(WORKFLOWS, ["*"]) if base == "full" else select(changed(base))
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        for workflow, jobs in choices.items():
            print(f"{workflow}={json.dumps(jobs, separators=(',', ':'))}", file=output)
            print(f"{workflow}: {', '.join(jobs) if jobs else 'none on this pull request (they run on main)'}")


if __name__ == "__main__":
    main(sys.argv[1])
