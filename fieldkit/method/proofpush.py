"""A changed proof list is run at GitHub on the pushed branch, before the merge (G19.532).

Until 2026-12-29 a proof list (a `*mutations*.yaml` file) ran only in the whole proofs run on main: at night, or when
somebody started it. A new row that does not catch its swap merged green and turned that run red hours later.
`fieldkit ship push --auto` now starts the proofs workflow for the lists the branch changed; the run stands on the
pushed head, so the merge train reads it with the other runs of that head.

G19.482: so do the lists with a row that swaps text inside a function the branch edited. 2026-12-28: a change to
slotfill.own_request made an old test pass either way; nobody ran its list, and main's proofs run turned red.
Measured on the ten newest merges of 2026-12-30: 0 to 9 lists a change, under a second on the laptop.
"""
import ast
import re
from pathlib import Path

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


def edited_lines(diff):
    """-> {file: [(first, last)]} of the new side, from a `git diff -U0`. A pure removal counts as the line before it."""
    out, name = {}, ""
    for ln in diff.splitlines():
        if ln.startswith("+++ "):
            name = ln[6:].strip() if ln.startswith("+++ b/") else ""
        m = re.match(r"@@ -\S+ \+(\d+)(?:,(\d+))? @@", ln)
        if m and name:
            a = int(m[1])
            out.setdefault(name, []).append((a, a + max(int(m[2] or 1), 1) - 1))
    return out


def edited_functions(src, spans):
    """-> the source text of every function in `src` that one of the line spans touches."""
    lines = src.splitlines(True)
    return ["".join(lines[d.lineno - 1:d.end_lineno]) for d in ast.walk(ast.parse(src))
            if isinstance(d, (ast.FunctionDef, ast.AsyncFunctionDef))
            and any(a <= d.end_lineno and b >= d.lineno for a, b in spans)]


def _bodies(repo, spans):
    """-> {file: [source of each edited function]}; a file that is gone or does not parse has none."""
    out = {}
    for name, at in spans.items():
        try:
            out[name] = edited_functions((Path(repo) / name).read_text(encoding="utf-8"), at)
        except (OSError, SyntaxError, ValueError):
            continue
    return out


def touched_lists(repo, base, run=fkproc.run):
    """-> the proof lists with a row that swaps text inside a function the branch edited."""
    from .mutate import plan_rows
    def git(*args):
        r = run(["git", *args], cwd=str(repo), capture_output=True, text=True, encoding="utf-8", errors="replace")
        return (r.stdout or "") if r.returncode == 0 else ""
    bodies = _bodies(repo, edited_lines(git("diff", "-U0", f"origin/{base}...HEAD", "--", "*.py")))
    if not any(bodies.values()):
        return []
    hit = set()
    for path in filter(is_list, git("ls-files", "--", f"*{MARK}*.yaml").splitlines()):
        rows = plan_rows((Path(repo) / path).read_text(encoding="utf-8")) or []
        if any(old.strip("\n") in body for _n, name, old, _c in rows for body in bodies.get(name, ())):
            hit.add(path)
    return sorted(hit)


def start(branch, lists, gh):
    """Start the proofs workflow on `branch` for `lists`. `gh(*args)` -> (ok, out, err). -> the line the push says."""
    ok, _out, err = gh("workflow", "run", WORKFLOW, "--ref", branch, "-f", "only=" + ",".join(lists))
    if ok:
        return f". {SAID} started at GitHub for {len(lists)} proof list(s) this change can break: {', '.join(lists)}"
    return f". {SAID} NOT started ({str(err)[:120]}): gh workflow run {WORKFLOW} --ref {branch} -f only={','.join(lists)}"


def after_push(repo, branch, base, gh, real, run=fkproc.run):
    """The line `fieldkit ship push --auto` adds when the branch changed a proof list or a function one swaps in. A fault never fails the push."""
    if not real:
        return ""
    try:
        lists = sorted({*changed_lists(changed_names(repo, base, run)), *touched_lists(repo, base, run)})
        return start(branch, lists, gh) if lists else ""
    except Exception as e:  # noqa: BLE001 - the push and the pull request stand
        return f". {SAID} NOT started: {type(e).__name__}: {str(e)[:120]}"
