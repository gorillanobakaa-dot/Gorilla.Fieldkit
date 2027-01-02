# Version: 1.1.0 · updated 26-10-28-20-45
"""fieldkit sync: the Windows and the Linux machine on the same harness, pulled and verified, never pushed at them.

Owner, 2026-10-16: "the claude from the windows and linux can get in sync, and the harness always stays updated".
Until now the two machines met only through hand-carried handover zips (kits/catchup).

Door statement (CLAUDE.md: every channel is a door). The channel is GitHub (Microsoft, US jurisdiction): whoever
controls or compels it can serve a commit to `git fetch`. What this tool lets through:
  - only on command (a session start or end), never on a timer;
  - only a FAST-FORWARD of the branch this checkout tracks: history that was rewritten or diverged is refused, so a
    replaced commit cannot slip in under an existing one;
  - only a commit whose CI ran green on BOTH windows-latest and ubuntu-latest (the check runs GitHub reports): the
    NEWEST such commit on the upstream's first-parent line, never one past it (2026-10-28, plan item 30: PRs merge
    every few minutes, main's tip is always mid-CI, and a tip-only rule left the L15 30 commits behind);
  - never with uncommitted work in the tree.
Residual: GitHub itself could forge both the commit and its check runs; signed commits checked against a key kept off
GitHub would close that, and are not set up. Private files (local/, memory) are not in git and still travel by
catchup.

I-45 (HARNESS-PLAN, owner-approved): the primary checkout of this Fieldkit is held DETACHED at origin/main, so it
tracks no upstream and was never updated. Detached AND primary (.git is a folder) is compared with origin/main and
moved under the same rules (clean tree, no commit of its own, green CI) by `git checkout --detach`; a checked-out
branch is never switched, and the checkout guard on agents' own git commands is unchanged. pip install -e is re-run
only when the packaging files changed AND this tree is the one the `fieldkit` command is installed from.
`fieldkit update` is `sync --apply`; the room hook starts it once per session in the background (auto_update).

    fieldkit sync [--apply] [--repo DIR ...]     report, or take the verified upstream commits (exit 3 when not in sync)
                                                 and install the agent skills of this checkout (an "agent skills" row)

A waiter reads the exit code (0 = every row in sync, 3 = not) or `--json` ({"in_sync", "exit", "repos"}), never the
words: 2026-10-28 a wait matched "IN SYNC" inside "NOT IN SYNC". The summary line is "SYNC: OK" or "SYNC: DIFFERS",
and no text this tool prints for a row not in sync contains "IN SYNC" or "IN-SYNC".
"""
import json
import os
import subprocess
import sys
import time
from fieldkit import proc as fkproc
from fieldkit.core import nowindow
from pathlib import Path

from . import ghhidden
from fieldkit.core.settings import load_yaml

ROOT = Path(__file__).resolve().parents[2]
MAIN = "origin/main"
PACKAGING = ("pyproject.toml", "setup.py", "setup.cfg")
NEED_OS = ("windows", "ubuntu")
# A repository whose job names do not say the system: which job proves which one, as data (plan P14, idea I-11)
OS_JOBS_FILE = Path(__file__).resolve().parents[1] / "method" / "ci_os_jobs.yaml"


def os_jobs(slug, path=None):
    """-> {system: (job names)} for a repository whose CI job names do not say the system (ci_os_jobs.yaml)."""
    import yaml
    try:
        data = load_yaml(Path(path or OS_JOBS_FILE).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {}
    return {o: tuple(names or ()) for o, names in (data.get(slug) or {}).items()}


def derive_os_jobs(names, workflow_dir):
    """-> {system: [check names]} read from the workflows: which of the required check `names` runs on Ubuntu and
    which on Windows, by each job's `runs-on` (a literal, or a matrix list the check name's "(...)" part picks from).
    For a repository ci_os_jobs.yaml does not list (G11.45: a new user's repositories need no YAML edit)."""
    import re

    import yaml
    jobs = []                                   # (name prefix, id, [runs-on words, one per matrix cell])
    for f in sorted(Path(workflow_dir).glob("*.y*ml")):
        try:
            data = load_yaml(f.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError):
            continue
        for jid, job in ((data.get("jobs") or {}) if isinstance(data, dict) else {}).items():
            if not isinstance(job, dict):
                continue
            ro = job.get("runs-on")
            cells = [str(x) for x in ro] if isinstance(ro, list) else [str(ro)]
            m = re.search(r"matrix\.(\w+)", " ".join(cells))
            if m:
                vals = ((job.get("strategy") or {}).get("matrix") or {}).get(m.group(1))
                cells = [str(v) for v in vals] if isinstance(vals, list) else cells
            jobs.append((str(job.get("name") or jid), str(jid), cells))
    out = {"ubuntu": [], "windows": []}
    for n in names:
        low = n.lower()
        base = re.sub(r"\s*\(.*\)\s*$", "", n).strip()
        system = None
        for system_word, key in (("windows", "windows"), ("ubuntu", "ubuntu"), ("linux", "ubuntu")):
            if system_word in low:
                system = key
        if system is None:
            for jname, jid, cells in jobs:
                if base in (jname, jid) or n in (jname, jid):
                    words = [c.lower() for c in cells if c.lower() in low] or [c.lower() for c in cells]
                    for w in words:
                        key = "windows" if "windows" in w else "ubuntu" if ("ubuntu" in w or "linux" in w) else None
                        if key:
                            system = key
                            break
                if system:
                    break
        if system and n not in out[system]:
            out[system].append(n)
    return {k: v for k, v in out.items() if v}


def missing_os(runs, need, slug, path=None):
    """-> the systems in `need` with no check run: a job named in ci_os_jobs.yaml for `slug`, else one whose name
    contains the system's word."""
    named = os_jobs(slug, path) if slug else {}
    return [o for o in need if not any(x["name"] in named.get(o, ()) if o in named else o in x["name"].lower()
                                       for x in runs)]


def _git(repo, *a, check=True, env=None):
    r = fkproc.run(["git", "-C", str(repo), *a], capture_output=True, text=True, **({"env": env} if env else {}))
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(a)}: {(r.stderr or r.stdout).strip()[:200]}")
    return r.stdout.strip()


def _slug(repo):
    from ..lifecycle import slotfill                     # one keeper round asks once per repository (G19.132)
    url = slotfill.origin_url(repo, lambda: _git(repo, "remote", "get-url", "origin"))
    url = url.split("@github.com")[-1] if "@github.com" in url else url.split("github.com")[-1]
    return url.lstrip(":/").removesuffix(".git")


def json_pages(text):
    """-> every JSON value in `text`: `gh api --paginate` prints one per page, one after the other."""
    out, at, read = [], 0, json.JSONDecoder()
    text = (text or "").strip()
    while at < len(text):
        value, at = read.raw_decode(text, at)
        out.append(value)
        while at < len(text) and text[at].isspace():
            at += 1
    return out


def check_runs_cmd(slug, sha, fields):
    """The gh command for EVERY check run of a commit. Without --paginate GitHub answers with 30 of them: on 2026-12-20
    a commit with 292 check runs and six red ones read as "30 check run(s) green". Read it with `check_runs`."""
    return ["gh", "api", "--paginate", f"repos/{slug}/commits/{sha}/check-runs?per_page=100", "--jq",
            f"[.check_runs[] | {{{fields}}}]"]


def check_runs(text):
    return [x for page in json_pages(text) for x in page]


def _public_check_runs(slug, sha, timeout=15):
    """-> the check runs of a PUBLIC repository's commit from api.github.com, with no credential (the headless job on
    the other computer has none, 2026-10-31). Who learns what: GitHub sees this address ask about this commit, as a
    `git fetch` already tells it. Raises on any failure (the caller fails closed)."""
    import urllib.request
    rows, page = [], 1
    while True:
        req = urllib.request.Request(
            f"https://api.github.com/repos/{slug}/commits/{sha}/check-runs?per_page=100&page={page}",
            headers={"Accept": "application/vnd.github+json", "User-Agent": "fieldkit-sync"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed https host
            got = json.loads(resp.read().decode("utf-8")).get("check_runs") or []
        rows += [{"name": x.get("name"), "status": x.get("status"), "conclusion": x.get("conclusion")} for x in got]
        if len(got) < 100:
            return rows
        page += 1


def read_check_runs(slug, sha, run=fkproc.run, public=_public_check_runs):
    """-> (check runs, why-not): each {name, status, conclusion, url}. Read with gh; when gh cannot (no login, not
    installed), from the public API without a credential; neither -> None and both reasons."""
    try:
        r = run(check_runs_cmd(slug, sha, "name, status, conclusion, url: .html_url"), capture_output=True, text=True)
        if not r.returncode:
            return check_runs(r.stdout), ""
        err = (r.stderr or "").strip()[:160]
    except OSError as e:
        err = str(e)[:160]
    try:
        return public(slug, sha), ""
    except Exception as e:  # noqa: BLE001 - fail closed, say both
        return None, f"gh: {ghhidden.explain(err)}; public API: {str(e)[:120]}"


def ci_green(slug, sha, run=fkproc.run, public=_public_check_runs):
    """-> (ok, evidence): every check run of `sha` completed with success, and NEED_OS each had one."""
    runs, why = read_check_runs(slug, sha, run, public)
    if runs is None:
        return False, f"CI unreadable ({why})"
    if not runs:
        return False, f"no CI run for {sha[:10]}"
    bad = [x["name"] for x in runs if x["status"] != "completed" or x["conclusion"] not in ("success", "skipped")]
    if bad:
        return False, f"CI not green for {sha[:10]}: {', '.join(bad[:4])}"
    missing = missing_os(runs, NEED_OS, slug)
    if missing:
        return False, f"CI for {sha[:10]} has no {', '.join(missing)} job"
    return True, f"CI green on {', '.join(NEED_OS)} for {sha[:10]} ({len(runs)} check runs)"


def _ref_and_upstream(repo, ref, check):
    """-> `REF UPSTREAM` as git says it, kept by the keeper until git's settings change (they alone decide it)."""
    from . import installed
    from ..lifecycle import filekept
    gitdir, common = installed._gitdirs(repo)
    settings_of_git = [common / "config", gitdir / "config.worktree", Path.home() / ".gitconfig"]
    return filekept.ask(f"upstream:{repo}:{ref}", settings_of_git, lambda: _git(
        repo, "for-each-ref", "--format=%(refname) %(upstream)", ref, check=check) or None) or ""


def never_upstream(repo):
    """G19.132: -> the NO-UPSTREAM row `state` would give, without the network, or None on any doubt. Git itself answers
    from its settings, one local program: this branch has no upstream, or the repository's fetch rule leaves it out (a
    checkout that fetches only `master` and stands on a repair branch). No fetch can change that answer."""
    from . import installed
    gitdir = installed._gitdirs(repo)[0]
    try:
        top = (gitdir / "HEAD").read_text(encoding="utf-8").strip() if gitdir else ""
    except OSError:
        return None
    if not top.startswith("ref: refs/heads/"):
        return None
    ref = top[5:].strip()
    if _ref_and_upstream(repo, ref, check=False) != ref:
        return None
    branch = ref.removeprefix("refs/heads/")
    return {"repo": str(repo), "ok": False, "branch": branch, "verdict": "NO-UPSTREAM",
            "why": f"{branch} tracks no remote branch", "quick": True}


def _upstream_read(repo):
    """-> (upstream name or "", why git failed or ""). No upstream configured is an answer ("", "")."""
    r = fkproc.run(["git", "-C", str(repo), "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"],
                   capture_output=True, text=True)
    err = (r.stderr or "").strip()
    if not r.returncode:
        return r.stdout.strip(), ""
    known = any(w in err for w in ("no upstream", "does not point to a branch", "ambiguous argument",
                                   "not stored as a remote-tracking branch"))    # G19.132: the fetch rule leaves it out
    return "", "" if known else err[:160] or f"git exit {r.returncode}"


def _upstream(repo, row):
    """-> the upstream name, or "" with the row's verdict set: NO-UPSTREAM (git answered: none configured) or UNKNOWN
    (git failed another way: never read as "nothing to sync"). The detached primary checkout follows origin/main."""
    up, unread = ("", "") if row["branch"] == "HEAD" else _upstream_read(repo)      # a detached HEAD has none: git is not asked
    if unread:
        row["verdict"], row["why"] = "UNKNOWN", f"could not read the upstream: {unread}"
        return ""
    if not up and row["branch"] == "HEAD" and primary(repo) and _known(repo, MAIN):
        up, row["detached"] = MAIN, True
    if not up:
        row["verdict"], row["why"] = "NO-UPSTREAM", f"{row['branch']} tracks no remote branch"
    return up


def _known(repo, name):
    """Does the remote branch `name` exist here? From git's files, else git is asked."""
    from .installed import commit_of
    return bool(commit_of(repo, f"refs/remotes/{name}") or _git(repo, "rev-parse", "--verify", "-q", name, check=False))


def _apart(repo, up):
    """-> (commits HEAD has and `up` lacks, commits it misses). Both on one commit: nothing to count, no program."""
    from .installed import level_at
    if level_at(repo, f"refs/remotes/{up}"):
        return 0, 0
    ahead, behind = _git(repo, "rev-list", "--left-right", "--count", f"HEAD...{up}").split()
    return int(ahead), int(behind)


def _branch(repo):
    """-> the branch `repo` stands on, "HEAD" when detached."""
    from .installed import branch_of
    on = branch_of(repo)                                 # G19.132: read from git's files, no program; None: git is asked
    return (on or "HEAD") if on is not None else _git(repo, "rev-parse", "--abbrev-ref", "HEAD")


def _sha(repo, name="HEAD", ref="HEAD"):
    """-> the commit `name` stands on: from git's files by its full name `ref`, else git is asked."""
    from .installed import commit_of
    return commit_of(repo, ref) or _git(repo, "rev-parse", name)


def state(repo, fetch=True):
    repo = Path(repo)
    row = {"repo": str(repo), "ok": False}
    if fetch:
        _git(repo, "fetch", "--quiet", "origin")
    row["branch"] = _branch(repo)
    up = _upstream(repo, row)
    if not up:
        return row
    row["upstream"] = up
    ahead, behind = _apart(repo, up)
    porc = _git(repo, "status", "--porcelain", "--untracked-files=no")
    row.update(ahead=ahead, behind=behind, dirty=bool(porc), upstream_sha=_sha(repo, up, f"refs/remotes/{up}"),
               dirty_files=[ln.split(None, 1)[1].strip().strip('"') for ln in porc.splitlines() if len(ln.split(None, 1)) == 2])
    if ahead and row.get("detached"):
        row["verdict"], row["why"] = "DIVERGED", f"detached HEAD has {ahead} commit(s) {MAIN} lacks: left alone"
    elif ahead and behind:
        row["verdict"], row["why"] = "DIVERGED", f"{ahead} local and {behind} upstream commits: a person merges this"
    elif behind:
        row["verdict"], row["why"] = "BEHIND", f"{behind} upstream commit(s) to take"
    elif ahead:
        row["verdict"], row["why"] = "AHEAD", f"{ahead} local commit(s) not pushed (a push needs the owner's yes)"
        row["ok"] = True
    else:
        row["verdict"], row["why"], row["ok"] = "IN-SYNC", f"{row['branch']} = {up}", True
    if row["dirty_files"] and primary(repo):
        # G17.30: a dirty main checkout blocks the fast-forward for days unseen: a finding that names the files
        shown = ", ".join(row["dirty_files"][:5]) + (f" (+{len(row['dirty_files']) - 5} more)" if len(row["dirty_files"]) > 5 else "")
        row["why"] += f"; FINDING: main checkout has uncommitted files: {shown}"
        if not _rows_only(repo):
            row["ok"] = False
    # the other machine may push to the default branch while this one works on a feature branch: its tools would
    # never arrive here. Not merged by this tool (a person merges); reported, and the row is not in sync.
    default = "" if row.get("detached") else _git(repo, "rev-parse", "--abbrev-ref", "origin/HEAD", check=False)
    if default and default != up:
        missing = int(_git(repo, "rev-list", "--count", f"HEAD..{default}"))
        row["behind_default"] = missing
        if missing:
            row["ok"] = False
            row["why"] += f"; {default} has {missing} commit(s) this branch lacks: merge {default} in (a person)"
    return row


def required_checks(slug, gh=None, branch="main"):
    """-> the check names GitHub requires before a merge to `branch` (rulesets, else classic branch protection), or
    None when none are set or they cannot be read. Read through fk gh's cached core (a repeat is a free 304)."""
    from fieldkit.github import ghcore
    gh = gh or ghcore.reader()
    d, _ = gh.json("api", f"repos/{slug}/rules/branches/{branch}")
    names = [c.get("context") for r in (d if isinstance(d, list) else []) if r.get("type") == "required_status_checks"
             for c in (r.get("parameters") or {}).get("required_status_checks") or []]
    if not names:
        d, _ = gh.json("api", f"repos/{slug}/branches/{branch}/protection/required_status_checks")
        names = list((d or {}).get("contexts") or []) if isinstance(d, dict) else []
    names = tuple(dict.fromkeys(n for n in names if n))
    return names or None


def required_green(slug, sha, names, gh=None):
    """-> (ok, evidence): every REQUIRED check of `sha` has its newest run completed with success. Other checks (e2e
    still queued, a cancelled extra) do not hold a commit back: GitHub itself merges on these alone (I-76)."""
    from urllib.parse import quote

    from fieldkit.github import ghcore
    gh = gh or ghcore.reader()
    for name in names:
        try:
            d, why = gh.json("api", f"repos/{slug}/commits/{sha}/check-runs?check_name={quote(name)}&filter=latest")
        except Exception as e:              # a paused reader (rate limit low) stops the walk, never a guess
            d, why = None, str(e)
        if d is None:
            return False, f"CI unreadable ({(why or 'no answer').strip()[:120]})"
        runs = sorted(d.get("check_runs") or [], key=lambda x: x.get("id") or 0)
        if not runs:
            return False, f"required check {name} has not run on {sha[:10]}"
        last = runs[-1]
        if last.get("status") != "completed":
            return False, f"required check {name} is {last.get('status')} on {sha[:10]}"
        if last.get("conclusion") not in ("success", "skipped", "neutral"):
            return False, f"required check {name} ended {last.get('conclusion')} on {sha[:10]}"
    return True, f"required checks green ({', '.join(names)}) for {sha[:10]}"


def unproven_heads(slug, gh, branch="main"):
    """-> {sha: word} for the commits among the newest 30 runs of `branch` of which no run came to a result: every one is
    waiting, running or cancelled. One question. While many merges land, only the newest commit is tested and the
    others are cancelled: the walk asked for each of them again in every round of the keeper (16 questions,
    2026-12-24). A commit that is not in the answer, or has any result, is asked by itself as before. 30 runs name 25
    commits in 0.4 MB; 100 were an answer of 1.5 MB that raised the keeper's memory by 5 MB (2026-12-30)."""
    d, _ = gh.json("api", f"repos/{slug}/actions/runs?branch={branch}&per_page=30")
    words = {}
    for run in (d.get("workflow_runs") or []) if isinstance(d, dict) else []:
        words.setdefault(run.get("head_sha"), []).append(run.get("conclusion") or run.get("status") or "waiting")
    return {sha: said[0] for sha, said in words.items()
            if not set(said) - {"cancelled", "queued", "pending", "waiting", "requested", "in_progress"}}


def default_ci(slug):
    """-> ci(slug, sha): the repository's required checks when it has any, else every check on both systems. One reader
    for the whole walk: a new one starts `gh auth token` again for every question."""
    from fieldkit.github import ghcore
    try:
        gh = ghcore.reader()
        names = required_checks(slug, gh) if not os.environ.get("FIELDKIT_SYNC_ALL_CHECKS") else None
        unproven = unproven_heads(slug, gh) if names else {}
    except Exception:                       # no login, no network: the old rule, which also reads the public API
        names = None
    if not names:
        return ci_green

    def ci(s, sha):
        if sha in unproven:
            return False, f"the tests of {sha[:10]} have no result ({unproven[sha]})"
        return required_green(s, sha, names, gh)
    return ci


ROW_DIR = ("docs/plan/rows/", "docs/plan/done/")     # open and finished rows (G19.166)


def _rows_only(repo):
    """G15.46: `fk row` and the keeper edit plan-row files in the main checkout; those edits alone must not block a
    fast-forward for days (2026-12-18: 50 hours, 260 commits). git carries them across and refuses on a real conflict."""
    paths = [ln.split(None, 1)[1].strip().strip('"') for ln in
             _git(repo, "status", "--porcelain", "--untracked-files=no").splitlines() if ln.strip()]
    return bool(paths) and all(p.replace("\\", "/").startswith(ROW_DIR) for p in paths)


def dirty_in_the_way(repo, target, dirty_files):
    """G18.23/L35: -> the uncommitted files that the commits HEAD..target also change (they block a fast-forward).
    Files those commits do not touch are carried across by git. If the change list cannot be read: all of them."""
    try:
        touched = {p.replace("\\", "/") for p in _git(repo, "diff", "--name-only", f"HEAD..{target}").splitlines() if p}
    except Exception:  # noqa: BLE001 - cannot say: fail closed, as before
        return list(dirty_files)
    return [f for f in dirty_files if f.replace("\\", "/") in touched]


def apply(row, ci=None):
    """Fast-forward a BEHIND row when the tree is clean, to the newest upstream first-parent commit CI proved green.
    The walk goes from the tip down, however deep (I-76: with ~70 merges a day a 40-commit window held no green
    commit and the main checkout stayed 92 behind for hours), and stops at the first green one: every commit above it
    (red, pending or cancelled) stays out. A row that stayed below the tip is TAKEN-PART and not ok (the next run
    takes the rest)."""
    if row.get("verdict") != "BEHIND":
        return row
    # G18.23/L35: an uncommitted file stops the take only when the commits to take change it (git itself fast-forwards
    # over a changed file they do not touch). That is decided below, once the commit to take is known.
    slug = _slug(row["repo"])
    ci = ci or default_ci(slug)
    line = _git(row["repo"], "rev-list", "--first-parent", f"HEAD..{row['upstream']}").split()
    skipped, target, ev = [], None, "no upstream commit to check"
    for sha in line:
        ok, ev = ci(slug, sha)
        if ok:
            target = sha
            break
        skipped.append(ev)
        if ev.startswith("CI unreadable"):
            break
    if target is None:
        row["ci"] = skipped[0] if skipped else ev
        row["why"] += f"; refused: {row['ci']}" + (f" (and {len(skipped) - 1} commit(s) below it)" if len(skipped) > 1 else "")
        if len(skipped) > 1 and ev.startswith("CI unreadable"):
            # G15.15: the walk stopped here, not at the tip; say why, or a green commit below reads as none
            row["ci"] = ev
            row["why"] += f"; the walk stopped {len(skipped)} commit(s) down: {ev}; sync again to read the rest"
        return row
    row["ci"] = ev
    if row["dirty"] and not _rows_only(row["repo"]):
        hit = dirty_in_the_way(row["repo"], target, row.get("dirty_files") or [])
        if hit:
            row["why"] += (f"; refused: uncommitted {', '.join(hit[:3])} is changed by the commits to take: "
                           "commit or restore it (its owner decides), then sync again")
            return row
    from . import checkout_hold            # P29: a running build holds this checkout
    held = checkout_hold.busy(row["repo"])
    if held:
        row["why"] += f"; refused: {held}; the build reads it, sync again when it ends"
        return row
    old = _sha(row["repo"])
    # git's hook leaves the compiling and the generated files to warm_background below (351 s of the keeper, 2026-12-24)
    later = dict(os.environ, FIELDKIT_COMPILE_LATER="1", FIELDKIT_GENERATE_LATER="1")
    if row.get("detached"):
        # asked again now: a branch checked out or a commit made since state() read it stays untouched
        if _branch(row["repo"]) != "HEAD" or int(
                _git(row["repo"], "rev-list", "--count", f"{target}..HEAD")):
            row["why"] += "; refused: the checkout changed while CI was read"
            return row
        _git(row["repo"], "checkout", "--detach", "--quiet", target, env=later)
    else:
        _git(row["repo"], "merge", "--ff-only", "--quiet", target, env=later)
    row["why"] += _journal_take(row["repo"], old, target)
    pip_ok, pip = reinstall(row["repo"], old, target)
    from ..pycache.core import warm_background
    warm_background(row["repo"])               # P9: new sources after a pull: compile them now, not in the next hook
    left = _apart(row["repo"], row["upstream"])[1]
    took = row["behind"] - left
    if not left:
        row.update(verdict="TAKEN", ok=True, behind=0, why=f"fast-forwarded {took} commit(s); {ev}")
    else:
        row.update(verdict="TAKEN-PART", ok=False, behind=left, taken_sha=target,
                   why=f"fast-forwarded {took} commit(s) to {target[:10]}, the newest green; stayed {left} commit(s) "
                       f"behind the tip: {skipped[0]}; {ev}")
    if pip:
        row["why"] += f"; {pip}"
        row["ok"] = row["ok"] and pip_ok
    return row


def _journal_take(repo, old, new):
    """A person's own sync is journaled (fk undo checks the earlier commit out again); the session hook's background
    sync is the machine's upkeep and has no terminal, so it writes nothing to the journal.
    -> "" or "; this sync cannot be undone: WHY" when the journal write failed."""
    try:
        if old == new or not sys.stdin.isatty():
            return ""
        from ..method import undo
        undo.record_command("setting", f"you took {new[:10]} into {Path(repo).name}",
                            [sys.executable, "-m", "fieldkit.core.sync", "undo-to", str(repo), old, new])
        return ""
    except Exception as e:  # noqa: BLE001 - the journal never breaks the sync, but says it did not write
        return f"; this sync cannot be undone: {type(e).__name__}: {str(e)[:100]}"


def undo_to(repo, old, new):
    """-> (ok, text). Put the checkout back on `old`, only when it is still on `new` and the tree is clean: nothing
    that was done since is touched (git reset --keep refuses to overwrite a changed file)."""
    here = _git(repo, "rev-parse", "HEAD")
    if here != new:
        return False, f"changed since: the checkout is on {here[:10]}, not on {new[:10]}; nothing was changed"
    if _git(repo, "status", "--porcelain"):
        return False, "changed since: the tree has uncommitted changes; nothing was changed"
    if _git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "HEAD":
        _git(repo, "checkout", "--detach", "--quiet", old)
    else:
        _git(repo, "reset", "--keep", "--quiet", old)
    return True, f"back on {old[:10]}"


def primary(repo):
    """The main checkout (its .git is a folder), not a linked worktree."""
    return (Path(repo) / ".git").is_dir()


def main_checkout(tree=ROOT):
    """-> the primary checkout `tree` belongs to (itself, or the one a linked worktree points into), else None."""
    dot = Path(tree) / ".git"
    if dot.is_dir():
        return Path(tree)
    try:
        gitdir = dot.read_text(encoding="utf-8").split("gitdir:", 1)[1].strip()
    except (OSError, IndexError):
        return None
    p = (Path(tree) / gitdir).resolve()                   # <main>/.git/worktrees/NAME
    return p.parents[2] if p.parent.name == "worktrees" and p.parents[1].name == ".git" else None


def reinstall(repo, old, new, run=fkproc.run, installed_from=None):
    """pip install --no-deps -e, only when packaging changed old..new and the command is installed from `repo`.
    -> (ok, text); text is "" when nothing had to run."""
    if not _git(repo, "diff", "--name-only", old, new, "--", *PACKAGING):
        from . import installed as _inst               # 2026-12-15: a wheel copy runs old code until it is rebuilt
        txt = _inst._wheel_level(run, tree=repo)
        return ("FAILED" not in txt), txt.lstrip("; ")
    from . import installed
    tree = installed_from if installed_from is not None else installed.locate()
    if not tree or Path(tree).resolve() != Path(repo).resolve():
        # G19.505 step 2: packaging changed and the command runs from another folder: the copy it runs is still rebuilt
        from . import installed as _inst
        txt = _inst._wheel_level(run, tree=repo)
        return ("FAILED" not in txt), txt.lstrip("; ")
    from . import editable
    if editable.install_mode()[0] == "wheel":          # a wheel stays a wheel: the sandboxed agent needs it
        if editable.wheel(repo, run=run):
            return False, "wheel rebuild FAILED"
        return True, "wheel rebuilt (packaging changed)"
    r = run(nowindow.pip("install", "--no-deps", "-q", "-e", str(repo)), capture_output=True,
            text=True, timeout=600)
    if r.returncode:
        return False, f"pip install -e FAILED: {(r.stderr or '').strip()[-120:]}"
    return True, "pip install -e re-run (packaging changed)"


def published(root, *paths):
    """These files are what was merged or released. A release folder has no git, so nobody's unmerged work lies in it;
    until 2026-12-24 git was asked there too, failed, and an update never brought the new rules and hooks. A wheel whose
    source folder is gone holds none of them, so nothing is written from it."""
    from . import relupdate
    if relupdate.packaged(root):
        raise RuntimeError("this copy holds no rules, hooks or skills and its source folder is gone: run the installer again")
    return not (Path(root) / ".git").exists() or not _git(root, "diff", "--name-only", "origin/main", "--", *paths)


def source_tree(root=ROOT, stamp=None):
    """-> the folder this copy was built from, when it runs as a wheel (no git, no rules/, no skills/ of its own), else None."""
    from . import editable, installed, relupdate
    if (Path(root) / ".git").exists() or not relupdate.packaged(root):
        return None
    for tree in (editable.read_stamp(stamp).get("source"), installed._sibling_installed(os.environ)):
        if tree and (Path(tree) / "fieldkit" / "core" / "sync.py").is_file() and not relupdate.packaged(tree):
            return Path(tree)
    return None


def words_of(a):
    """-> the words after `fieldkit sync` that say what the read arguments `a` say."""
    flags = [w for w, on in (("--apply", a.apply), ("--no-fetch", a.no_fetch), ("--json", getattr(a, "json", False))) if on]
    return [*flags, *(w for r in a.repo for w in ("--repo", str(r)))]


def from_source(argv, tree=None, run=fkproc.run, env=None):
    """The same command, run by the folder a wheel was built from. -> its exit code, or None when this copy does it itself.
    The wheel holds the package alone: `sync --apply` run by it said "[ok] SKIPPED" for the rules, the hooks and the
    instruction files at every update from 2026-12-11 to 2026-12-24."""
    env = os.environ if env is None else env
    tree = None if env.get("FIELDKIT_SYNC_FROM_SOURCE") else tree or source_tree()
    if not tree:
        return None
    here = cwd_checkout()
    sys.stdout.flush()
    return run([sys.executable, "-m", "fieldkit", "sync", *argv, *(["--repo", str(here)] if here else [])], cwd=str(tree),
               env={**env, "FIELDKIT_SYNC_FROM_SOURCE": "1"}).returncode


def rules_row(root=ROOT, home=None, run=fkproc.run):
    """The common rules into every agent's file after an update (owner 2026-12-08: a change of the one source reaches
    every agent by itself). Only where the rules are installed already (the first time is a person's choice), and only
    from rules that are exactly origin/main's: a worktree with unmerged rules never writes them. A new process, so the
    code just pulled runs. -> row | None."""
    from .. import rules
    if not rules.carried(home):
        return None
    if not published(root, "rules"):
        return {"repo": "agent rules", "ok": True, "verdict": "SKIPPED", "why": "rules/ here is not origin/main's"}
    r = run([sys.executable, "-m", "fieldkit.rules", "install", "--json", *(["--home", str(home)] if home else [])],
            cwd=str(root), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    if r.returncode:
        return {"repo": "agent rules", "ok": False, "verdict": "ERROR", "why": (r.stderr or r.stdout or "").strip()[-160:]}
    done = json.JSONDecoder().raw_decode(r.stdout[r.stdout.index("["):])[0]
    new = [Path(x["path"]).name for x in done if x["done"].startswith(("updated", "created"))]
    return {"repo": "agent rules", "ok": True, "verdict": "WRITTEN" if new else "OK",
            "why": ", ".join(new) if new else "every agent has the current rules"}


def _machine_news(portable, home):
    """The hooks and skills are in place: the watchers, timers and menus an update brought that are new here (2027-01-02).
    Nothing for a home folder that is not this person's own."""
    fine = {"repo": "portable items", "ok": True, "verdict": "OK", "why": "every hook, skill and setting is in place"}
    if home != Path.home() or portable.computer.mark() and not portable.new_items():
        return fine                                            # most updates: one small file is read, nothing started
    if not published(ROOT, "fieldkit", "skills", "rules"):
        return fine
    done, hint = portable.news(home)
    bad = [d for d in done if "NOT set up" in d]
    return dict(fine, ok=not bad, verdict="ERROR" if bad else "WRITTEN" if done else "OK",
                why="; ".join(filter(None, [f"set up: {', '.join(done)}" if done else fine["why"], hint])))


def portable_row(home=None):
    """G11.32: where the rules are carried, every other item of `fieldkit portable` (guard hooks, skills, subagent
    settings) is checked after an update and put back when missing, never over the user's own settings (merge, backup).
    Only from a checkout that is origin/main's code: a worktree with unmerged changes never writes them. -> row | None."""
    from .. import portable, rules
    if not rules.carried(home):
        return None
    home = Path(home or Path.home())
    bad = [r["id"] for r in portable.check(home) if not r["ok"]]
    if not bad:
        return _machine_news(portable, home)
    if not published(ROOT, "fieldkit", "skills", "rules"):
        return {"repo": "portable items", "ok": True, "verdict": "SKIPPED", "why": "this checkout is not origin/main's"}
    portable.apply(home)
    left = [r["id"] for r in portable.check(home) if not r["ok"]]
    return {"repo": "portable items", "ok": not left, "verdict": "WRITTEN" if not left else "ERROR",
            "why": ("put back: " + ", ".join(bad)) if not left else "still missing: " + ", ".join(left)}


def auto_update(now=None, spawn=fkproc.Popen, home=None, every=600):
    """Start `fieldkit sync --apply` in the background (never waited for: a hook must stay fast), at most once per
    `every` seconds; output goes to ~/.fieldkit/update.log. -> True when started."""
    if os.environ.get("FIELDKIT_AUTO_UPDATE") == "off" or os.environ.get("FIELDKIT_AUTOPILOT") == "1":
        return False
    folder = Path(home or Path.home() / ".fieldkit")
    log = folder / "update.log"
    now = time.time() if now is None else now
    if log.exists() and now - log.stat().st_mtime < every:
        return False
    folder.mkdir(parents=True, exist_ok=True)
    exe = sys.executable.replace("pythonw", "python")
    with open(log, "w", encoding="utf-8") as out:
        out.write("fieldkit update (sync --apply), started by the session hook\n")
        out.flush()
        spawn([exe, "-m", "fieldkit", "sync", "--apply"], stdin=subprocess.DEVNULL, stdout=out, stderr=out,
              cwd=str(Path.home()))
    return True


def cwd_checkout(cwd=None):
    """-> the primary Fieldkit checkout the folder `cwd` (default: here) lies in, else None.
    G15.15 (2026-12-14): `fieldkit` installed from a release folder has no git tree and no fieldkit.local.json, so
    `fieldkit sync --apply` run inside the main checkout listed no repository, said SYNC: OK, and left that checkout
    18 commits behind main while every keeper tick and session start trusted it."""
    here = Path(cwd or os.getcwd()).resolve()
    for d in (here, *here.parents):
        if (d / ".git").exists():
            top = main_checkout(d)
            return top if top and (top / "fieldkit" / "core" / "sync.py").is_file() else None
    return None


def repos(extra=(), cwd=None):
    out = [ROOT]
    try:
        from .settings import local_settings
        out += [Path(p) for p in (local_settings().get("sync") or {}).get("repos", [])]
    except Exception:  # noqa: BLE001 - no local settings: Fieldkit alone
        pass
    if not (ROOT / ".git").exists():                         # run from a release folder: the checkout it runs in
        here = cwd_checkout(cwd)
        if here:
            out.append(here)
            try:
                from .settings import LOCAL_FILES, read_file
                local = next((here / n for n in LOCAL_FILES if (here / n).is_file()), None)
                out += [Path(p) for p in ((read_file(local) or {}).get("sync") or {}).get("repos", [])] if local else []
            except Exception:  # noqa: BLE001 - an unreadable local file: the checkout alone
                pass
    out += [Path(p) for p in extra]
    out += [p for p in [main_checkout(ROOT)] if p]          # run from the installed worktree: the main checkout too
    seen, uniq = set(), []
    for p in out:
        k = str(p.resolve())
        if k not in seen and (p / ".git").exists():
            seen.add(k)
            uniq.append(p)
    return uniq


def skills_row(do_apply=False, installer=None):
    """The agent skills on this machine against this checkout (2026-10-26, owner: "align our standard with theirs for
    maximum compatibility and interoperability"): every agent folder that reads the Agent Skills standard
    (~/.claude/skills, ~/.agents/skills, ~/.gemini/skills) holds the same set on every machine. --apply installs
    from the checkout just verified (install_skills.py: only Fieldkit's own names and receipted third-party ones)."""
    if installer is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location("install_skills", ROOT / "install_skills.py")
        installer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(installer)
    stale = [r for r in installer.status() if r[2] in ("missing", "outdated", "off-os")]
    row = {"repo": "agent skills", "ok": True, "verdict": "IN-SYNC", "why": "every installed copy matches"}
    if stale and do_apply:
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            installer.main([])
        left = [r for r in installer.status() if r[2] in ("missing", "outdated", "off-os")]
        row.update(verdict="INSTALLED" if not left else "ERROR", ok=not left,
                   why=f"{len(stale) - len(left)} copy(ies) installed" + (f", {len(left)} still stale" if left else ""))
        # an off-os copy leaves only through the recycle bin; when that fails the installer says why: show it
        # (2026-10-31, VAIO: 12 stale for days because gorilla-size was not built, and sync hid the reason)
        kept = sorted({ln.split("(recycle failed: ", 1)[1].rstrip(")") for ln in buf.getvalue().splitlines()
                       if ln.startswith("kept") and "(recycle failed: " in ln})
        if left and kept:
            row["why"] += "; not recycled: " + "; ".join(kept)
    elif stale:
        row.update(verdict="STALE", ok=False, why=f"{len(stale)} copy(ies) missing, outdated or off this OS: fieldkit sync --apply")
    foreign = [f"{t.parent.name}/{n}" for t, n, s in installer.status() if s == "foreign"]
    if foreign:
        row["why"] += "; name taken by someone else's folder, left alone: " + ", ".join(foreign)
    return row


def unseen(what, error):
    """The row of a part that could not be looked at: never "ok" (four such rows hid a broken update for two weeks)."""
    return {"repo": what, "ok": False, "verdict": "UNKNOWN", "why": f"could not look: {error}"[:160]}


def run(do_apply=False, extra=(), fetch=True):
    from ..pycache.core import ensure_pth
    ensure_pth()                               # P9: a rebuilt venv loses the bytecode .pth; every session start puts it back
    from ..hookd import switch as hookd_switch
    hookd_switch.upgrade()                     # G15.18: hooks an update added join the resident server
    rows = []
    for r in repos(extra):
        try:
            row = state(r, fetch=fetch)
            rows.append(apply(row) if do_apply else row)
        except RuntimeError as e:
            rows.append({"repo": str(r), "ok": False, "verdict": "ERROR", "why": str(e)})
    try:                                              # P59: a folder from a release (no git) follows the newest release
        from . import relupdate
        rel_row = relupdate.row(do_apply, fetch=fetch)
        if rel_row:
            rows.append(rel_row)
    except Exception as e:  # noqa: BLE001 - reported as a row, never a crash
        rows.append({"repo": "release folder", "ok": False, "verdict": "ERROR", "why": str(e)[:150]})
    if (ROOT / "install_skills.py").is_file():
        here = next((x for x in rows if Path(x["repo"]).resolve() == ROOT.resolve()), None)
        if here is None or here.get("verdict") in ("IN-SYNC", "TAKEN", "TAKEN-PART", "AHEAD", "NO-UPSTREAM"):
            try:
                rows.append(skills_row(do_apply))
            except Exception as e:  # noqa: BLE001 - a broken installer is reported as a row, never a crash
                rows.append({"repo": "agent skills", "ok": False, "verdict": "ERROR", "why": str(e)})
    try:                                              # the copy the `fieldkit` command runs (detached worktree)
        from . import installed
        tree = installed.locate()
        # a linked worktree only (a primary checkout is a row above, and is never detached off its branch)
        if tree and (Path(tree) / ".git").is_file():
            r = installed.sync(tree, fetch=fetch) if do_apply else installed.inspect(tree, fetch=fetch)
            ok = r.get("ok", r["verdict"] == "OK") if do_apply else r["verdict"] == "OK"
            rows = [x for x in rows if x.get("verdict") != "NO-UPSTREAM"
                    or Path(x["repo"]).resolve() != Path(tree).resolve()]
            rows.append({"repo": str(tree), "ok": ok, "verdict": "LEVEL" if ok else r["verdict"], "why": installed.plain_line(r) if r["verdict"] == "BEHIND" else r["why"]})
    except Exception as e:  # noqa: BLE001 - informational row, never a crash
        rows.append(unseen("installed copy", e))
    try:                                              # P37: the private store of untracked instruction files
        from .. import rules_song
        stored = rules_song.store_apply(rules_song.inventory(), restore=False) if do_apply else []
        rows.append({"repo": "instruction files", "ok": True, "verdict": "STORED" if stored else "OK",
                     "why": "; ".join(stored) or "fieldkit rules sync (hashes), rules lint --files (duplicates)"})
    except Exception as e:  # noqa: BLE001 - informational: never fails the session-start sync
        rows.append(unseen("instruction files", e))
    if do_apply:
        try:
            row = rules_row()
            if row:
                rows.append(row)
        except Exception as e:  # noqa: BLE001 - informational: never fails the session-start sync
            rows.append(unseen("agent rules", e))
        try:                                          # G11.32: hooks, skills, subagent settings follow every update
            row = portable_row()
            if row:
                rows.append(row)
        except Exception as e:  # noqa: BLE001 - informational: never fails the session-start sync
            rows.append(unseen("portable items", e))
        try:
            from .. import compileonce
            compileonce.build(ROOT)
        except Exception:  # noqa: BLE001 - bytecode pre-compile is best-effort inside sync
            pass
    return rows


def in_sync(rows):
    return bool(rows) and all(r["ok"] for r in rows)


def exit_code(rows):
    return 0 if in_sync(rows) else 3


def as_json(rows):
    return {"in_sync": in_sync(rows), "exit": exit_code(rows), "repos": rows}


def lines(rows):
    out = []
    for r in rows:
        # a row that is not ok never prints its IN-SYNC verdict (a branch level with upstream but behind main)
        verdict = r["verdict"] if r["ok"] or r["verdict"] != "IN-SYNC" else "LEVEL"
        out.append(f"  [{'ok' if r['ok'] else 'NO'}] {verdict:<11} {r['repo']}: {r['why']}")
    bad = sum(1 for r in rows if not r["ok"])
    out.append("SYNC: OK" if in_sync(rows) else f"SYNC: DIFFERS ({bad or 'no'} of {len(rows)} rows; exit 3)")
    return out


if __name__ == "__main__":
    if sys.argv[1:2] == ["undo-to"] and len(sys.argv) == 5:
        ok, text = undo_to(*sys.argv[2:5])
        print(text)
        raise SystemExit(0 if ok else 3)
    raise SystemExit("python -m fieldkit.core.sync undo-to REPO OLD NEW (what fk undo runs after fk sync --apply)")
