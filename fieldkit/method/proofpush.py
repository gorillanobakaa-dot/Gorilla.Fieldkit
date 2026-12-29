"""A changed proof list is run at GitHub on the pushed branch, before the merge (G19.532).

Until 2026-12-29 a proof list (a `*mutations*.yaml` file) ran only in the whole proofs run on main: at night, or when
somebody started it. A new row that does not catch its swap merged green and turned that run red hours later.
`fieldkit ship push --auto` now starts the proofs workflow for the lists the branch changed; the run stands on the
pushed head, so the merge train reads it with the other runs of that head.
"""
from fieldkit import proc as fkproc

WORKFLOW = "proofs.yml"
MARK = "mutations"
SAID = "PROOFS"


def is_list(path):
    """Is `path` a proof list: a YAML file with `mutations` in its name, outside the hidden folders."""
    name = path.rsplit("/", 1)[-1]
    return MARK in name and name.endswith(".yaml") and not path.startswith(".")


def changed_lists(names):
    """-> the proof lists among the changed file names, sorted, each once."""
    return sorted({n.strip() for n in names if is_list(n.strip())})


def changed_names(repo, base, run=fkproc.run):
    """-> the files the branch changed against origin/BASE (three dots: what the branch itself did)."""
    r = run(["git", "diff", "--name-only", f"origin/{base}...HEAD"], cwd=str(repo), capture_output=True, text=True)
    return (r.stdout or "").splitlines() if r.returncode == 0 else []


def start(branch, lists, gh):
    """Start the proofs workflow on `branch` for `lists`. `gh(*args)` -> (ok, out, err). -> the line the push says."""
    ok, _out, err = gh("workflow", "run", WORKFLOW, "--ref", branch, "-f", "only=" + ",".join(lists))
    if ok:
        return f". {SAID} started at GitHub for {len(lists)} changed proof list(s): {', '.join(lists)}"
    return f". {SAID} NOT started ({str(err)[:120]}): gh workflow run {WORKFLOW} --ref {branch} -f only={','.join(lists)}"


def after_push(repo, branch, base, gh, real, run=fkproc.run):
    """The line `fieldkit ship push --auto` adds when the branch changed a proof list. A fault never fails the push."""
    if not real:
        return ""
    try:
        lists = changed_lists(changed_names(repo, base, run))
        return start(branch, lists, gh) if lists else ""
    except Exception as e:  # noqa: BLE001 - the push and the pull request stand
        return f". {SAID} NOT started: {type(e).__name__}: {str(e)[:120]}"
