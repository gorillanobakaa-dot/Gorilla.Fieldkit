"""Ship a change the same way every time: the git side (docs/METHODS.md #11).

    fieldkit ship status [--base main]     where the branch stands against its remote and the base, and what to do
    fieldkit ship plan JOB [--paths P ...] [--release TAG]   record one job; `ship status JOB` reads back what Git
                                           and GitHub did and names the first thing missing (shipjob.py);
                                           `ship push --auto --resume JOB` continues it after an interruption
    fieldkit ship sync   [--base main]     make the next push a fast-forward, safely (see below); never force
    fieldkit ship push   [--base main]     sync if needed, then push with retries on network errors; the push carries
                                           FIELDKIT_SHIP_PUSH=1, so a repository's pre-push hook asks the mandate gate
    fieldkit ship push --auto [--title T] [--body-file F]
                                           push the branch, open its PR if none, turn GitHub auto-merge on for the pushed
                                           commit, exit; GitHub merges on green CI. 3 OWN red commits on one model (strikes.whose_red; main's and unproven reds never count) climb to a stronger model; PARKED only past the strongest allowed, exit 3
    fieldkit ship doctor [--all|--check]   repository settings against desk/github-settings.yaml: adds protection under the
                                           mandate, anything that removes it goes to the owner's inbox (shipdoctor.py)
    fieldkit ship numbers                  the old name of `fk kpi`: merges per day, minutes from green to merged
    fieldkit ship push --tag vX.Y.Z        push ONE new tag (never moved) under a mandate's tags: pattern, and only when
                                           its commit can publish: version, notes, page, CI green (tagguard.py)
    fieldkit ship release-ready vX.Y.Z     the same checks as a dry run: what is missing, in order, and the fix for each
    fieldkit ship gh-release vX.Y.Z -- ARGS   gh release create --verify-tag of a tag on origin, under a mandate's
                                           release: from_tag, once CI is green on the tag's commit; does nothing when
                                           the repository's release.yml publishes on tags
    fieldkit ship gh-release TAG -- --candidate FILE   verify required installers and promote the complete draft to Latest
    fieldkit ship gh-release TAG -- --check-candidate FILE   verify a candidate with read-only GitHub access
    fieldkit ship gh-release TAG -- --draft-inputs --title T --notes-file PAGE [FILES]   make or fill the DRAFT release
                                           that GitHub's release checks read; it never publishes (releasedraft.py)
    fieldkit ship gh-release vX.Y.Z --add FILE...   add files to that published release, same mandate: each hashed,
                                           SHA256SUMS-vX.Y.Z.txt regenerated and re-uploaded, a page table row each
    (gh-release, push --tag and release refuse inside releasegate.yaml's min_hours of the repository's last release:
     one release per batch; `--hotfix "WHY"` is the logged escape, one per window)
    fieldkit ship commit --message TEXT    (or --message-file F) commit what is staged; a known hook refusal fixed and tried again, the same
                                           one twice or an unknown one stops and is reported; never --no-verify
    fieldkit ship merge  [--base main]     merge the branch into main ONLY when a project mandate allows it, every
                                           condition proven by the tool (fieldkit/mandate); otherwise the owner does it
    fieldkit ship audit  [--offline]       is the work on main, is the checkout on main, is main released (shiprelease.py)
    fieldkit ship release vX.Y.Z [--scaffold]   tag and publish, only when main, CI, version and notes all agree
    fieldkit ship prune                    delete remote branches proven done by commit; logged; never a tag
    fieldkit ship tags   [--repo R | --all] [--fix-local]   tags classed, only real candidates flagged; never deletes on GitHub
    fieldkit ship gaps                     every owner repo: latest release and commits not in it (shipgaps.py, read only)
    fieldkit ship prune|audit --all        every non-archived repo of the owner, one before/after table (shiptags.py)
    fieldkit ship update [--base B]        merge origin/main into the branch the train's way: generated files
                                           regenerated, cards merged entry by entry, proven only a merge (mergeproof.py)
    fieldkit ship proof OURS THEIRS [R]    what each path of a merge is; exit 0 only a merge
    fieldkit ship ci-record SHA            remember GitHub's green CI for SHA, for the offline pre-commit hook
    fieldkit ship ready PR [--pending T]   the session declares its PR final (label + head sha); --pending: not yet
    fieldkit ship train [--dry-run]        merge the declared PRs one at a time, dependencies first, never red, with
                                           --match-head-commit; resumable (train.py); --modes lists what it prevents
    fieldkit ship ci-wait PR [--merge]     one wake when the PR's CI ends (run it in the background): green, or red
    fieldkit ship ci-wait --run ID         one wake when a workflow run (dispatched or pushed, any ref) completes: 0 success, 1 failed
    fieldkit ship ci-wait --main           one wake when main's own run of its head ends (a main run id works too)
                                           with the failed log tail; --merge merges on green (train.py); a runner
                                           DNS / apt / network red (build/signatures/ci-infra.yaml) is re-run by
                                           itself with backoff, 3 times per head, never a strike
    fieldkit ship batch collect|build|run|status|select   many green PRs -> one branch -> one CI -> one merge; on red
                                           the culprit is found by its failing tests, dropped, the rest re-run (batch.py)
    fieldkit ship ci-local PR [--os OS]    GitHub's runner down (a ci-infra red, or the job never started): the SAME
                                           workflow steps at the PR head in a clean worktree here (Windows: over the
                                           cable); green = a signed proof posted as the job's status; a red check
                                           step = a strike; never for a test failure (cilocal.py; owner 2026-11-11)
    fieldkit ship preflight [--all]        every static gate CI runs (method/preflight.yaml), in seconds; push runs it
                                           first and refuses with the exact fix (shippreflight.py; `fk preflight`)
    fieldkit ship watch                    the shared CI board: main and every open PR from ONE poll per computer;
                                           a red main stops every push but fix/main-* (ciwatch.py; `fk ci-board`)
    fieldkit ship overlap [--files F...]   open PRs and live stations on the same files as this work
    fieldkit ship freeze|unfreeze          a checkout that must not move: ff pending, then parity baseline --set

The one hard case it handles: a branch whose pull request was SQUASH-merged. The remote branch still holds the old
commits; the base holds the same tree as one new commit; the local branch was restarted from the base. A plain
push is rejected (non-fast-forward), and the tempting fix - force-push - rewrites published history. Instead,
when the remote branch's tree is IDENTICAL to a commit already on the base (so nothing on it is lost), it is
recorded with `git merge -s ours`: history is kept, the local tree is unchanged, and the push fast-forwards.
Anything else that is not a fast-forward (someone else pushed, real divergence) is refused with what to do.

Never: force-push, rebase a published branch, push to the base, or skip the pre-commit hook. The one exception to
"push to the base" is `ship merge`, and only under an approved project mandate (owner, 2026-10-23: one approval per
project): fast-forward (`how: fast-forward`, a push of HEAD to main that git refuses unless it only adds) or the
branch's pull request (`how: pull-request`, merged by gh only if its head is the proven commit). A push or merge the
mandate covers is written to the mandate's log.
The merge commit carries the lines in `git config --get-all fieldkit.trailer` (co-author or session lines).
The pull request itself (open, watch CI, merge) is the host's job; the fieldkit-ship skill says how.
Exit 0 done or nothing to do, 3 refused (with the reason and the next step), 2 bad input.
"""
import argparse
import json
import os
import re
import subprocess
from fieldkit import proc as fkproc
import sys
import time
from pathlib import Path

from . import emit


def git(repo, *args, check=False, timeout=600, env=None):
    r = fkproc.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout, env=env)   # git output is UTF-8; cp1252 crashed --all (2026-11-09)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {(r.stderr or r.stdout).strip()[-300:]}")
    return r


def _rev(repo, ref):
    r = git(repo, "rev-parse", "--verify", "--quiet", ref)
    return r.stdout.strip() or None


def _tree(repo, ref):
    return _rev(repo, f"{ref}^{{tree}}")


def note_base_wait(repo, base, pr, now=None):
    """G19.272: a pull request held because its base requires no CI check is written down with the time it was first
    held; `ship status` says it and the settings doctor's pass reads the base again. -> the line."""
    from . import mergeproof
    now = time.time() if now is None else now
    path = mergeproof.state_dir(repo) / "base-waits.json"
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        rows = {}
    row = rows.setdefault(str(pr), {"base": base, "since": now})
    path.write_text(json.dumps(rows), encoding="utf-8", newline="\n")
    return f"PR #{pr} waits for a required check on {base} since {time.strftime('%Y-%m-%d', time.localtime(row['since']))}"


def base_waits(repo):
    """-> [line] for every pull request held for a missing required check (cleared by clear_base_wait)."""
    from . import mergeproof
    try:
        rows = json.loads((mergeproof.state_dir(repo) / "base-waits.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [f"PR #{n} waits for a required check on {r['base']} since "
            f"{time.strftime('%Y-%m-%d', time.localtime(r['since']))}" for n, r in sorted(rows.items())]


def clear_base_wait(repo, pr):
    from . import mergeproof
    path = mergeproof.state_dir(repo) / "base-waits.json"
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if rows.pop(str(pr), None) is not None:
        path.write_text(json.dumps(rows), encoding="utf-8", newline="\n")


def _open_head(run, repo, n):
    """-> (head sha, '') for an open pull request, ('', 'closed') when it is not open, ('', '') when unreadable."""
    ok, o, _e = _gh(run, repo, "pr", "view", n, "--json", "headRefOid,state")
    try:
        info = json.loads(o or "{}") if ok else {}
    except ValueError:
        info = {}
    if info and info.get("state") != "OPEN":
        return "", "closed"
    return info.get("headRefOid") or "", ""


def _waiting_rows(repo):
    """{pr: row} from base-waits.json, read from files: a quiet round starts no program for this. {} when unreadable."""
    from ..core import installed
    common = installed._gitdirs(repo)[1]
    try:
        return json.loads((common / "fieldkit" / "base-waits.json").read_text(encoding="utf-8")) or {}
    except (OSError, ValueError, TypeError):
        return {}


def rearm_base_waits(repo, run=fkproc.run):
    """G19.272: each pull request held for a missing required check is looked at again; when its base now requires both
    OS checks, GitHub's auto-merge (or the train label) is switched on for its head and the wait is cleared.
    Unreadable settings change nothing. -> [line] for each one released."""
    from . import batch
    from .shiprelease import repo_slug
    rows = _waiting_rows(repo)
    if not rows:
        return []
    out, train = [], batch.train_on(repo_slug(repo)) and batch.keeper_runs_train(repo_slug(repo))
    for n, r in sorted(rows.items()):
        missing, _ = unrequired(run, repo, r["base"])
        if missing is None or missing:
            continue
        head, state = _open_head(run, repo, n)
        if state:
            clear_base_wait(repo, n)
        elif head:
            args = (("pr", "edit", n, "--add-label", batch.train_label()) if train else
                    ("pr", "merge", n, "--auto", "--merge", "--match-head-commit", head))
            if _gh(run, repo, *args)[0]:
                clear_base_wait(repo, n)
                out.append(f"PR #{n}: {r['base']} requires the checks now; it goes its normal way")
    return out


def status(repo=".", base="main", fetch=True):
    branch = git(repo, "branch", "--show-current").stdout.strip()
    if not branch:
        return {"ok": False, "state": "detached", "next": "check out a branch first"}
    if branch == base:
        return {"ok": False, "state": "on-base", "branch": branch,
                "next": f"never push to {base}: git switch -c NEW-BRANCH"}
    if fetch:
        git(repo, "fetch", "--quiet", "origin", base)
        git(repo, "fetch", "--quiet", "origin", branch)
    local, remote, base_ref = _rev(repo, "HEAD"), _rev(repo, f"origin/{branch}"), _rev(repo, f"origin/{base}")
    dirty = bool(git(repo, "status", "--porcelain").stdout.strip())
    from . import releasegate
    rep = {"branch": branch, "base": base, "local": local, "remote": remote, "dirty": dirty,
           "hotfix_limit": releasegate.limit_in_force()}   # the number in force (G19.288 / W55)
    if remote is None:
        rep.update(ok=True, state="new-branch", next="push: fieldkit ship push")
    elif remote == local:
        rep.update(ok=True, state="in-step", next="nothing to push")
    elif git(repo, "merge-base", "--is-ancestor", remote, local).returncode == 0:
        rep.update(ok=True, state="ahead", next="push: fieldkit ship push")
    elif git(repo, "merge-base", "--is-ancestor", local, remote).returncode == 0:
        rep.update(ok=False, state="behind", next=f"someone pushed to {branch}: git merge --ff-only origin/{branch}")
    else:
        tree = _tree(repo, remote)
        squashed = base_ref and tree in git(repo, "log", "--format=%T", "--max-count=200", base_ref).stdout.split()
        if squashed:
            rep.update(ok=True, state="squash-merged", next="fieldkit ship sync records it (merge -s ours), then push")
        else:
            rep.update(ok=False, state="diverged",
                       next=f"the remote branch has work that is not on {base}: merge origin/{branch} into yours and "
                            "resolve; never force-push")
    return dict(rep, waits=base_waits(repo))


def sync(repo=".", base="main"):
    st = status(repo, base)
    if st.get("state") != "squash-merged":
        return dict(st, synced=False)
    msg = f"Record the squash-merged head of {st['branch']} (tree unchanged)"
    trailers = git(repo, "config", "--get-all", "fieldkit.trailer").stdout.strip()   # e.g. Co-Authored-By lines
    if trailers:
        msg += "\n\n" + trailers
    from .mergeproof import identity
    git(repo, *identity(repo), "merge", "-s", "ours", "--no-edit", f"origin/{st['branch']}", "-m", msg, check=True)
    if _tree(repo, "HEAD") != _tree(repo, "HEAD~1"):
        raise RuntimeError("the merge changed the tree: stop and look (git show HEAD)")
    return dict(status(repo, base, fetch=False), synced=True)


def _mandate(action, **kw):
    """-> (verdict, why, mandate path or None); a broken mandate module never opens anything."""
    try:
        from ..mandate import mandate as M
        return M.decide(action, **kw)
    except Exception as e:  # noqa: BLE001
        return "ask", f"the mandate could not be read ({e})", None


def _mandate_log(path, what, detail, **extra):
    if path is not None:
        from ..mandate import mandate as M
        M.log(path, what, detail, **extra)


def stale_lock(repo):
    """-> the worktree's index.lock when no git process is running to own it, else ''."""
    here = Path(repo).resolve()                  # file reads only: push refuses other things before git starts
    top = next((d for d in (here, *here.parents) if (d / ".git").exists()), None)
    if top is None:
        return ""
    gd = top / ".git"
    if gd.is_file():                             # a linked worktree
        gd = top / gd.read_text(encoding="utf-8").split("gitdir:", 1)[1].strip()
    lock = gd / "index.lock"
    if not lock.is_file():
        return ""
    from ..buildh import preflight
    return "" if preflight._running("git.exe" if os.name == "nt" else "git") else str(lock)


def lock_refusal(lock):
    return f'stale {lock} (no git process is running): fieldkit size recycle "{lock}"'


def stale_proofs(repo):
    """-> the rules/proofs.yaml anchors that no longer hold, in a checkout that has them (CI would fail on them)."""
    top = git(repo, "rev-parse", "--show-toplevel").stdout.strip()
    if not top or not (Path(top) / "rules" / "proofs.yaml").is_file():
        return []
    from .. import rules_lint as L
    return [f"{f['rule']}: {f['evidence']}" for rid, _, e in L.entries(L.load(Path(top)))
            for f in L.proof_findings(rid, e, Path(top))]


def join_main(repo, base, st):
    """A head GitHub cannot join with main gets NO test run and waits for ever (2026-12-24: 5 of 72 open pull requests).
    So main is brought in here first, by our merge driver. -> the branch state to push."""
    from . import mergeproof
    paths = mergeproof.conflicts_on_github(repo, base)
    if not paths:
        return st
    got = mergeproof.update(repo, base, ci=False, fetch=False)
    if got["state"] == "merged":
        return dict(status(repo, base, fetch=False), synced=st.get("synced", False))
    if got["state"] == "commit-refused":
        git(repo, "merge", "--abort")
    print(f"CONFLICT with {base} in {', '.join(paths[:5])} ({got['state']}): GitHub runs no test on this head until it is "
          f"joined: git merge origin/{base}, resolve, commit, push again", file=sys.stderr)
    return st


def _preflight(repo, base, at="push"):
    from . import shippreflight
    return shippreflight.preflight(repo, base, at=at)


def note_push(repo, branch, began):
    """The seconds from the command to the branch on GitHub, gates included; `fk where` reads the end of this file."""
    from . import mergeproof
    row = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "branch": branch, "s": round(time.monotonic() - began, 1)}
    with (mergeproof.state_dir(repo) / "pushes.jsonl").open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row) + "\n")


RETRY_AFTER_S = 300                                    # the next try of a send the network refused (the keeper's pass reads it)


def note_retry(repo, kind, ref, head="", now=None, after=RETRY_AFTER_S):
    """G19.273: a push or tag push the network refused 4 times is written down (kind, ref, head, time of the next
    try) in the ship state, and the line says when. The record goes when the send succeeds (clear_retry)."""
    from . import mergeproof
    now = time.time() if now is None else now
    path = mergeproof.state_dir(repo) / "retry.json"
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        rows = []
    rows = [r for r in rows if (r.get("kind"), r.get("ref")) != (kind, ref)]
    first = now
    rows.append({"kind": kind, "ref": ref, "head": head or "", "next_at": now + after, "first_at": first})
    path.write_text(json.dumps(rows), encoding="utf-8", newline="\n")
    return f"tried again at {time.strftime('%H:%M', time.localtime(now + after))} by the keeper"


def clear_retry(repo, kind, ref):
    from . import mergeproof
    path = mergeproof.state_dir(repo) / "retry.json"
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    path.write_text(json.dumps([r for r in rows if (r.get("kind"), r.get("ref")) != (kind, ref)]),
                    encoding="utf-8", newline="\n")


def due_retries(repo, now=None):
    """The records whose time has come: what the keeper's pass runs again through the same gates."""
    from . import mergeproof
    now = time.time() if now is None else now
    try:
        rows = json.loads((mergeproof.state_dir(repo) / "retry.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [r for r in rows if float(r.get("next_at") or 0) <= now]


def queue_push(repo=".", base="main", **kw):
    """The merge queue's push (batch, train, revert): the gates marked `at: push` are a session's own (G19.172)."""
    return push(repo, base, preflight=lambda r, b: _preflight(r, b, at="batch"), **kw)


def push(repo=".", base="main", mandate=_mandate, preflight=_preflight):
    began = time.monotonic()
    lock = stale_lock(repo)
    if lock:
        return {"ok": False, "state": "stale-lock", "pushed": False, "error": lock_refusal(lock),
                "next": "recycle the lock, then run the same command again"}
    st = sync(repo, base)
    if not st.get("ok"):
        return st
    st = join_main(repo, base, st)
    if st["state"] == "in-step":
        # really nothing to push: say so and nothing else (no NEXT that reads like a step)
        return dict(st, pushed=False, next="",
                    said=f"nothing to push: origin/{st['branch']} is already at {(st.get('local') or '')[:12]}")
    from . import strikes
    if strikes.parked_for(st["branch"], head=st.get("local")):    # parked on this very head: no more rounds
        return dict(st, ok=False, pushed=False, state="parked", error=strikes.refusal([st["branch"]]),
                    next="parked, go on with the plan; nothing was pushed")
    from ..integration import gate                       # docs/INTEGRATION.md: a branch that adds a capability not built in
    ig = gate.guard(repo, base)                          # in is not pushed (exit 3)
    if not ig["ok"]:
        return dict(st, ok=False, pushed=False, state="integration-gap", error=gate.refusal(ig),
                    next="fix the files named after `fix`, then `fieldkit integration check --repo . --changed " + base + "`")
    pf = preflight(repo, base)                         # G11.23: every static gate CI runs, here, in seconds
    if not pf.get("ok"):
        from .shippreflight import refusal
        return dict(st, ok=False, pushed=False, state="preflight", error=refusal(pf), preflight=pf,
                    next="fix each gate as its FIX says, commit, then push again (`fk preflight` re-checks)")
    stale = stale_proofs(repo)
    if stale:
        return dict(st, ok=False, pushed=False, state="stale-proofs", error="; ".join(stale[:5]),
                    next="re-point rules/proofs.yaml at the enforcer's current line (`fieldkit rules lint`), commit, push")
    # an unattended push reaches here only through the hard line, which asked the mandate first; here it is logged
    verdict, why, mpath = mandate("push", repo_path=repo)
    # G19.321 W189/W195: one try per call; a network failure is queued in the retry journal and the keeper's pass sends it
    r = git(repo, "push", "-u", "origin", st["branch"], env=ship_env())
    if r.returncode == 0:
        note_push(repo, st["branch"], began)
        clear_retry(repo, "branch", st["branch"])
        if verdict == "allow":
            _mandate_log(mpath, "push", why, branch=st["branch"], commit=st.get("local"))
        return overlap_note(repo, base, pushed_report(repo, base, st, why if verdict == "allow" else ""))
    last = (r.stderr or r.stdout).strip()
    if refused_not_network(last):
        return dict(st, ok=False, pushed=False, error=last[-1500:],
                    next="the push was refused, not lost: fieldkit ship status says why")
    when = note_retry(repo, "branch", st["branch"], st.get("local"))
    return dict(st, ok=False, pushed=False, error=last[-300:], retry=when,
                next=f"the network failed; queued: {when}")


STRIKES_AT = 3                                         # STRIKES (rules/CORE.md; = strikes.LIMIT): own red commits per model


def _gh(run, repo, *args):
    """-> (ok, stdout, error text) of one gh call, in ship's environment (the autopilot credential comes back)."""
    r = run(["gh", *args], cwd=str(repo), capture_output=True, text=True, env=ship_env())
    return r.returncode == 0, (r.stdout or "").strip(), (r.stderr or r.stdout or "").strip()[-500:]


def _why_no_login(err):
    """A gh call failed for want of a login: add ship whoami's one-line verdict, so the next worker reads the cause."""
    if "gh auth login" not in (err or "") and "not logged" not in (err or "").lower():
        return err
    try:
        from . import shipwho
        return f"{err} | {shipwho.one_line(shipwho.facts())}"
    except Exception:  # noqa: BLE001 - the original error stands
        return err


def _inbox_add(title, why, command=""):
    from ..autopilot import inbox
    return inbox.add(title, why, command)


def _own_reds(run, repo, branch, pr, runs, base, runner=None):
    """F4: -> the number of this branch's OWN red commits. Each distinct red head is judged by strikes.whose_red (a
    failed test that passes on the merge base with main); main's reds are not counted, unproven ones are recorded and
    forgiven up to FLAKE_LIMIT. Nothing is filed in the owner's inbox. A head judged before is not judged again: every
    push fetched its log once more, 7 s for each red commit of the branch (2026-12-24)."""
    from . import strikes
    known = strikes.load()["strikes"].get(branch, {})
    judged = {r["head"] for r in known.get("rounds", []) + known.get("unproven", [])}
    for sha, rn in strikes.red_heads(runs).items():
        if sha in judged:
            continue
        log = []
        if rn.get("databaseId"):
            ok, out, _ = _gh(run, repo, "run", "view", str(rn["databaseId"]), "--log-failed")
            log = strikes.telling_lines(out.splitlines()) if ok else []
        strikes.count_red(branch, sha, log, strikes.merge_base(sha, base, repo), rn.get("name") or "red", pr=pr,
                          job=rn.get("name") or "", runner=runner, inbox=lambda *a, **k: None)
    return len(strikes.load()["strikes"].get(branch, {}).get("rounds", []))


REQUIRED_CONTEXTS = ("test (ubuntu-latest)", "test (windows-latest)")


def expected_contexts(slug):
    """Exact required job names for both platforms, including repository overrides."""
    from ..core.sync import os_jobs
    named = os_jobs(slug)
    return tuple(job for os_name, default in zip(("ubuntu", "windows"), REQUIRED_CONTEXTS)
                 for job in (named.get(os_name) or (default,)))


def required_contexts(rules, classic=None):
    """The one parser of a base's required checks. rules: the JSON list of repos/{owner}/{repo}/rules/branches/{base}
    (or ruleset rules); classic: the JSON of .../branches/{base}/protection/required_status_checks.
    -> {context: the app id it is pinned to, or None}."""
    got = {}
    for r in rules if isinstance(rules, list) else []:
        if isinstance(r, dict) and r.get("type") == "required_status_checks":
            for c in (r.get("parameters") or {}).get("required_status_checks") or []:
                if isinstance(c, dict) and c.get("context"):
                    got[c["context"]] = got.get(c["context"]) or c.get("integration_id")
    if isinstance(classic, dict):
        for name in classic.get("contexts") or []:
            got.setdefault(name, None)
        for c in classic.get("checks") or []:
            got[c["context"]] = got.get(c["context"]) or c.get("app_id")
    return got


def missing_contexts(rules, wanted=REQUIRED_CONTEXTS):
    """-> the wanted contexts no required_status_checks rule names (all of them when the answer is not that list)."""
    have = required_contexts(rules)
    return [c for c in wanted if c not in have]


def unrequired(run, repo, base):
    """-> (the REQUIRED_CONTEXTS the base does not require, '') or (None, error): unreadable is never 'required'."""
    ok, out, err = _gh(run, repo, "api", f"repos/{{owner}}/{{repo}}/rules/branches/{base}")
    if not ok:
        return None, err
    try:
        rules = json.loads(out or "[]")
    except ValueError:
        return None, f"not JSON: {out[:200]}"
    from .shiprelease import repo_slug
    slug = repo_slug(repo)
    wanted = expected_contexts(slug)
    missing = missing_contexts(rules, wanted)
    if not missing:
        return missing, ""
    # 2026-11-29: classic branch protection counts too (Gorilla.Opencode requires both OS checks there, not by a ruleset)
    okc, outc, _ = _gh(run, repo, "api", f"repos/{{owner}}/{{repo}}/branches/{base}/protection/required_status_checks")
    try:
        classic = json.loads(outc or "null") if okc else None
    except ValueError:
        classic = None
    have = required_contexts(rules, classic if isinstance(classic, dict) else None)
    return [c for c in derived_wanted(slug, have, repo, wanted)
            if c not in have], ""


def derived_wanted(slug, have, repo, wanted):
    """The contexts a repository must require. A repository ci_os_jobs.yaml does not list gets its names from the base
    branch itself: the required checks, each mapped to Ubuntu or Windows by the workflow's `runs-on`; when both systems
    are covered those names are the answer, else the default names stand (G11.45)."""
    from ..core.sync import derive_os_jobs, os_jobs
    if os_jobs(slug) or not have:
        return wanted
    try:
        d = derive_os_jobs(list(have), Path(repo or ".") / ".github" / "workflows")
    except Exception:
        return wanted
    if d.get("ubuntu") and d.get("windows"):
        return tuple(d["ubuntu"] + d["windows"])
    return wanted


def _required_now(run, repo, base):
    """-> {context: app} the base requires now (rulesets and classic), or None when unreadable."""
    ok, out, _ = _gh(run, repo, "api", f"repos/{{owner}}/{{repo}}/rules/branches/{base}")
    if not ok:
        return None
    try:
        rules = json.loads(out or "[]")
    except ValueError:
        return None
    okc, outc, _ = _gh(run, repo, "api", f"repos/{{owner}}/{{repo}}/branches/{base}/protection/required_status_checks")
    try:
        classic = json.loads(outc or "null") if okc else None
    except ValueError:
        classic = None
    return required_contexts(rules, classic if isinstance(classic, dict) else None)


def _timer_start():
    from ..lifecycle import keeper
    return keeper.ensure_timer()


def auto(repo=".", base="main", title="", body_file="", run=fkproc.run, pusher=None, inbox=_inbox_add, counter=None,
         timer_start=None, bootstrapper="default"):
    """push, then the branch's PR (found or created), then auto-merge on for the pushed commit. The push stands whatever
    gh says. Exit 3 for PARKED (2+ commits of the branch red on CI): no auto-merge, a note in the owner's inbox."""
    st = (pusher or push)(repo, base)
    if not st.get("ok"):
        return st
    branch, sha = st["branch"], st.get("local") or _rev(repo, "HEAD")
    rep = dict(st, auto=False)

    def fail(what, err):
        err = _why_no_login(err)
        return dict(rep, ok=False, state="auto-failed", error=f"{what}: {err}", gh_failed=True,
                    next="the push stands; fix the gh problem and run `fieldkit ship push --auto` again")
    # 2026-11-25: a fork's PR or a PR to another base may share the head branch NAME; only a PR from this repository
    # to this base is ours (shiprefs.same_repo).
    ok, out, err = _gh(run, repo, "pr", "list", "--head", branch, "--state", "open", "--json",
                       "number,url,baseRefName,isCrossRepository,headRepository,headRepositoryOwner")
    if not ok:
        return fail("gh pr list", err)
    try:
        prs = json.loads(out or "[]")
    except ValueError:
        return fail("gh pr list", f"not JSON: {out[:200]}")
    from . import shiprefs
    from .shiprelease import repo_slug
    slug = repo_slug(repo)
    prs = [p for p in prs if p.get("baseRefName") == base and shiprefs.same_repo(p, slug)]
    if prs:
        pr = prs[0]
    else:
        cmd = ["pr", "create", "--head", branch, "--base", base]
        if title or body_file:                         # gh wants a title and a body, or --fill
            cmd += ["--title", title or branch, *(["--body-file", body_file] if body_file else ["--body", ""])]
        else:
            from . import codegate
            cmd += codegate.fill(repo, f"origin/{base}", sha)
        from . import shipjournal as sj

        def _find():
            o, u, _e = _gh(run, repo, "pr", "list", "--head", branch, "--base", base, "--state", "all",
                           "--json", "url", "-q", ".[0].url")
            return u.strip() if o else ""
        how, res = sj.guarded(sj.journal_path(repo), "pr-send", f"{slug}:{branch}", _find,
                              lambda: _gh(run, repo, *cmd))
        ok, out, err = (True, res, "") if how == "adopted" else res
        if not ok:
            return fail("gh pr create", err)
        m = re.search(r"https?://\S+/pull/(\d+)", out)
        if not m:
            return fail("gh pr create", f"no PR url in: {out[:200]}")
        pr = {"number": int(m.group(1)), "url": m.group(0)}
        from ..lifecycle import pushhint
        rep["new_pr_hint"] = pushhint.new_pr_hint(branch)
    rep.update(pr=pr["number"], pr_url=pr["url"])
    ok, out, err = _gh(run, repo, "run", "list", "--branch", branch, "--json", "conclusion,headSha,databaseId,name", "--limit", "100")
    if not ok:
        return fail("gh run list", err)
    try:
        # P14 (I-11): a strike is a red COMMIT, not a red run (Opencode PR 47: one red commit, two workflow triggers,
        # read as TWO STRIKES). F4 (plan P9): and only a red the branch owns (strikes.whose_red), never main's.
        runs = json.loads(out or "[]")
    except ValueError:
        return fail("gh run list", f"not JSON: {out[:200]}")
    reds = (counter or _own_reds)(run, repo, branch, pr["number"], runs, base)
    from . import strikes
    if reds >= STRIKES_AT or strikes.parked_for(branch):
        why = (f"PR #{pr['number']} ({pr['url']}), branch {branch}: {reds} commits failed CI by their own failures "
               f"(main's reds and unproven reds are not counted). Auto-merge NOT enabled.")
        parked = strikes.parked_for(branch)
        step = strikes.ladder_step(strikes.load()["strikes"].get(branch, {}).get("rounds", []))
        if parked or step is None or step["next"] is None:   # past the top allowed model, or the ladder is off
            return dict(rep, ok=False, state="parked", reds=reds, escalate_to=None,
                        error=why + (f" Parked: {parked.get('why', '')}" if parked else ""),
                        next="PARKED (past the strongest allowed model, or the ladder is off): left open for the owner "
                             "or a stronger model; go on with the plan")
        if not step["same"]:                            # P9: the ladder is not at its top yet: climb, do not park
            return dict(rep, ok=False, state="escalate", reds=reds, error=why, escalate_to=step["next"],
                        next=f"ESCALATE (ladder on): next attempt with {step['next']}")
        # the same model retries (below its own limit): nothing blocks the new head
    # 2026-10-31: on a repository whose base branch requires no status check (Gorilla.Opencode: no ruleset, auto-merge
    # off) `gh pr merge --auto` merges AT ONCE, before CI ends: PRs #42-#44 there merged 1-4 min ahead of their checks.
    # Main moves only on green CI, so without a required check there is no auto-merge: the PR stays open.
    # 2026-11-25: a required_status_checks rule that names other contexts (or one OS only) lets GitHub merge before
    # both OS checks pass: both REQUIRED_CONTEXTS must be required.
    # G11.45: GitHub's native auto-merge is the path. `fk gh-doctor` keeps "up to date" off, so merges do not serialize.
    missing, err = unrequired(run, repo, base)
    if missing is None:
        return fail("gh api rules", err)
    boot_why = ""
    if bootstrapper == "default":                         # the real one only against the real gh; tests pass their own
        from .shipbootstrap import bootstrap as bootstrapper
        if run is not fkproc.run:
            bootstrapper = None
    if missing and bootstrapper is not None:             # G11.45: no check required at all yet -> the PR's own green ones
        have = _required_now(run, repo, base)
        if have == {}:
            from .shiprelease import repo_slug as _slug_of
            b = bootstrapper(_gh, run, repo, _slug_of(repo), sha)
            boot_why = b.get("why", "")
            if b.get("ok"):
                missing, err = unrequired(run, repo, base)
                if missing is None:
                    return fail("gh api rules", err)
                rep["bootstrapped"] = b["names"]
    if missing:
        why = (f"PR #{pr['number']} ({pr['url']}): {base} does not require {', '.join(missing)}, so GitHub could merge "
               f"it before both OS checks pass. Auto-merge NOT enabled; the PR stays open."
               + (f" Bootstrap waits: {boot_why}." if boot_why else ""))
        note_base_wait(repo, base, pr["number"])
        try:                                            # F2.4: a Board line, not an inbox item; the PR stays open
            from ..lifecycle import board
            board.note(f"No required CI check on {base}: PR #{pr['number']} left open", why)
        except Exception:  # noqa: BLE001
            pass
        return dict(rep, ok=False, state="no-required-checks", error=why,
                    next="the PR stays open; it merges once the base branch requires CI (owner: repository settings)")
    clear_base_wait(repo, pr["number"])                 # the base requires the checks now: the PR goes its normal way
    from . import batch
    # the merge train (batch.yaml train): the PR is labelled, not auto-merged, so green PRs merge together
    by_train = (not branch.startswith("night/batch-") and batch.train_on(slug)
                and batch.keeper_runs_train(slug))
    if by_train:
        label, number = batch.train_label(), str(pr["number"])
        ok, out, err = _gh(run, repo, "pr", "edit", number, "--add-label", label)
        if not ok:                                  # label missing: make it once, then add (was a create on every push)
            _gh(run, repo, "label", "create", label, "--color", "1D76DB", "--description",
                "waits for the merge train (fieldkit ship batch)")
            ok, out, err = _gh(run, repo, "pr", "edit", number, "--add-label", label)
        if not ok:
            return fail("gh pr edit --add-label", err)
        _gh(run, repo, "pr", "merge", number, "--disable-auto")            # an earlier push may have left it on
        from . import train as _train
        try:                                       # P54: pushing with --auto IS the declaration of "final"
            _train.record_pushed(repo, branch, sha)
            d = _train.declare(repo, pr["number"], _train.GH(repo, run=run), sha, {}, on_train=True)
        except Exception as e:  # noqa: BLE001
            d = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        if not d.get("ok"):
            return fail("declare final", d.get("error", "refused"))
        nxt = (f"declared final ({sha[:12]}); the merge train takes {pr['url']} once its checks pass "
               "(with the other green PRs); nothing more to do")
    else:
        ok, out, err = _gh(run, repo, "pr", "merge", str(pr["number"]), "--auto", "--merge", "--match-head-commit", sha)
        if not ok:
            if "auto merge is not allowed" in err.lower().replace("-", " "):
                err += " (the repository setting is off: `fieldkit ship doctor` switches it on)"
            return fail("gh pr merge --auto", err)
        from . import redleft
        nxt = (f"GitHub merges {pr['url']} when both checks pass on {sha[:12]}; nothing more to do"
               + redleft.auto_line(runs, expected_contexts(slug)))
    timer = timer_start if timer_start is not None else (_timer_start if run is fkproc.run else None)
    if timer:                                           # a PR now waits on GitHub: the keeper timer runs until nothing is open
        try:
            said = timer()
            if str(said).startswith("ERROR"):
                nxt += f". Keeper timer NOT on ({said}): run `fieldkit keeper install`"
        except Exception as e:  # noqa: BLE001 - the push and the PR stand
            nxt += f". Keeper timer NOT on ({type(e).__name__}): run `fieldkit keeper install`"
    how = "waits for the merge train" if by_train else "auto-merge on"
    from ..core import livehere                      # G19.475: a repair that passed its checks runs here at once
    nxt += livehere.after_push(repo, branch, run is fkproc.run)
    from . import proofpush                          # G19.532: a changed proof list runs before the merge
    nxt += proofpush.after_push(repo, branch, base, lambda *a: _gh(run, repo, *a), run is fkproc.run)
    return dict(rep, ok=True, auto=True, train=by_train, said=f"{st.get('said', 'pushed')}; {pr['url']} {how}", next=nxt)


def overlap_note(repo, base, rep, check=None, say=None):
    """G17.90: after a push that worked, tell who else touches the same files (PRs, stations, other work folders).
    It informs: the result of the push is never changed. -> rep with `overlap_lines` (OVERLAP ... lines)."""
    try:
        from . import train
        from ..autopilot import room
        train._NOT_READ["n"] = 0
        hits = (check or (lambda: train.overlap(repo, train.GH(repo), base)))()
        lines = [f"OVERLAP {h['who']}: {', '.join(h['files'])}" for h in hits]
        lines += [f"overlap: {x}" for x in train.not_read_line()]      # silence is never read as "nobody else"
        if hits:
            note = "; ".join(f"{', '.join(h['files'][:3])} also in {h['who']}" for h in hits)[:500]
            line = room.line_for(None, str(repo), "overlap", rep.get("branch") or "?", note)
            (say or room.append)(line)
        return dict(rep, overlap=hits, overlap_lines=lines)
    except Exception as e:  # noqa: BLE001 - the push stands
        return dict(rep, overlap=[], overlap_lines=[f"OVERLAP check not run: {type(e).__name__}: {e}"[:300]])


def _overlap_out(d):
    return list(d.get("overlap_lines") or [])


def pushed_report(repo, base, before, mandate_why=""):
    """After a push that worked: what moved (OLD..NEW, how many commits) and the real next step.
    2026-10-27: a push that reached origin printed `in-step (pushed)` then `NEXT: nothing to push`; two sessions read
    it as "nobody pushed"."""
    old, new = before.get("remote"), before.get("local")
    after = status(repo, base, fetch=False)
    since = old or _rev(repo, f"origin/{base}")
    n = git(repo, "rev-list", "--count", f"{since}..{new}" if since else new).stdout.strip()
    rng = f"{old[:12]}..{new[:12]}" if old else f"{new[:12]} (new branch)"
    nxt = (f"open the pull request if none is open yet ({before['branch']} -> {base}); it merges after green CI on "
           f"{new[:12]}")
    return dict(after, pushed=True, mandate=mandate_why, range=rng, commits=int(n) if n.isdigit() else None,
                said=f"pushed {rng} to origin/{before['branch']} ({n or '?'} commit(s))", next=nxt)


def refused_not_network(out):
    """A push git or a hook REFUSED (never retried: 2026-10-25, a pre-push hook's refusal was retried five times as
    "the network kept failing", its reasons cut to the last 300 characters)."""
    low = out.lower()
    if "connection refused" in low:                    # the network's word, not a refusal (G19.321 W190)
        return False
    return any(s in low for s in ("rejected", "non-fast-forward", "denied", "refused", "pre-push hook",
                                  "hook declined", "failed to push some refs",
                                  # no credential (an autopilot run has none, 2026-10-27): not the network either
                                  "could not read username", "authentication failed", "terminal prompts disabled"))


def _default_gh_config(env):
    import os
    if os.name == "nt":
        return os.path.join(env.get("APPDATA") or os.path.expanduser("~"), "GitHub CLI")
    return os.path.join(env.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "gh")


def _hidden_folder(path):
    """True for the empty folder an autopilot run points gh at (autopilot/run.py `no-credentials`)."""
    import os
    return os.path.basename(os.path.normpath(path or "")) == "no-credentials"


def _real_gh_config(env):
    """gh's own config folder (where it keeps the account), as it was before an autopilot run hid it.
    G12.2 (2026-12-20): a job started from inside another run was handed the HIDDEN folder as "the real one", so
    ship restored an empty folder and gh said "gh auth login". A hidden folder is never the real one; the first
    candidate that holds hosts.yml wins, else the system default."""
    import os
    given = env.get("FIELDKIT_REAL_GH_CONFIG_DIR") or ""
    for c in (given, _default_gh_config(env)):
        if c and not _hidden_folder(c) and os.path.isfile(os.path.join(c, "hosts.yml")):
            return c
    return _default_gh_config(env) if (not given or _hidden_folder(given)) else given


def ship_env():
    """The environment of a push made by this tool: FIELDKIT_SHIP_PUSH=1 tells a repository's pre-push hook to ask the
    mandate gate (fieldkit/mandate/gate.py) instead of wanting the owner's flag. A marker, not a credential.
    FIELDKIT_SHIP_PYTHON (2026-10-26) is the Python running this tool, so the hook asks the SAME Fieldkit's gate even
    where fieldkit is not on PATH (a Mac installed from the zip keeps it in FOLDER/.venv). Same-user, like PATH.

    Inside an autopilot run (FIELDKIT_AUTOPILOT=1, fieldkit/autopilot/run.py hides every git/gh credential) the owner
    decided, 2026-10-28 on inbox #145, "Yes, ship only": "headless autopilot runs may use the GitHub credential for
    `fieldkit ship push` / ship ci-wait --merge only". So for ship's own git and gh calls the hiding is undone: git's
    credential helper and gh's config folder come back, and each tool reads the credential itself at call time. No
    token is ever put in the environment, an argument or a log; the run's own environment stays without one."""
    import os
    env = dict(os.environ, FIELDKIT_SHIP_PUSH="1", FIELDKIT_SHIP_PYTHON=sys.executable)
    if env.get("FIELDKIT_AUTOPILOT") == "1":
        for k in ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN", "GIT_ASKPASS",
                  "SSH_ASKPASS"):
            if not env.get(k):                        # the run's blanks; a real value was never put there
                env.pop(k, None)
        if env.get("GIT_CONFIG_PARAMETERS") == "'credential.helper='":      # the run's reset (run.NO_HELPER)
            env.pop("GIT_CONFIG_PARAMETERS")
        if env.get("GIT_CONFIG_KEY_0") == "credential.helper" and not env.get("GIT_CONFIG_VALUE_0"):
            for k in ("GIT_CONFIG_COUNT", "GIT_CONFIG_KEY_0", "GIT_CONFIG_VALUE_0"):
                env.pop(k, None)
        env["GH_CONFIG_DIR"] = _real_gh_config(env)
        env.pop("FIELDKIT_REAL_GH_CONFIG_DIR", None)
    return env


def push_tag(repo=".", tag="", mandate=_mandate, guard=None, hotfix="", gate=None):
    """Push ONE new tag, never moved: allowed when a mandate's `tags:` pattern matches and its commit is on origin,
    and the tagged commit can publish (tagguard: version, release notes, page, CI, tag not on origin)."""
    if not tag or not _rev(repo, f"refs/tags/{tag}"):
        return {"ok": False, "state": "no-tag", "tag": tag, "next": f"make the tag first: git tag -a {tag} -m ..."}
    verdict, why, mpath = mandate("tag", repo_path=repo, tag=tag)
    if verdict != "allow":
        return {"ok": False, "state": "not-mandated", "tag": tag, "error": why,
                "next": "pushing this tag is the owner's unless a mandate allows it"}
    from . import releasegate
    from ..core import sync
    slug = sync._slug(repo)
    rg = gate(slug, tag, hotfix) if gate else releasegate.guard(slug, tag, hotfix, published_only=True)
    if not rg["ok"]:
        return rg
    from . import mustinclude
    mi = mustinclude.check(repo, slug, tag)
    if not mi["ok"]:
        return mi
    from . import tagguard
    # CI is read with gh: inside an autopilot run only ship's own environment has the credential back (#145, "ship only")
    g = (guard or (lambda r, t: tagguard.check(r, t, run=lambda *a, **k: fkproc.run(
        *a, **{**k, "env": ship_env()}))))(repo, tag)
    if not g["ok"]:
        bad = [x for x in g["rows"] if not x["ok"]]
        return {"ok": False, "state": "not-release-ready", "tag": tag, "rows": g["rows"],
                "error": "; ".join(f"{x['check']}: {x['say']}" for x in bad),
                "next": bad[0]["run"] or f"fieldkit ship release-ready {tag}"}
    # G19.321 W191/W195: one try per call; a network failure is queued in the retry journal (never lost)
    from . import shipjournal as sj
    how, r = sj.guarded(sj.journal_path(repo), "tag-send", tag,
                        lambda: bool(git(repo, "ls-remote", "--tags", "origin", f"refs/tags/{tag}",
                                         env=ship_env()).stdout.strip()),
                        lambda: git(repo, "push", "origin", f"refs/tags/{tag}", env=ship_env()))
    if how == "adopted" or r.returncode == 0:
        clear_retry(repo, "tag", tag)
        _mandate_log(mpath, "tag", why, tag=tag)
        return {"ok": True, "state": "tag-pushed", "tag": tag, "pushed": True, "mandate": why}
    last = (r.stderr or r.stdout).strip()
    if refused_not_network(last):
        return {"ok": False, "state": "refused", "tag": tag, "error": last[-1500:],
                "next": f"nothing was forced; read the reason with: fieldkit ship status {tag}"}
    when = note_retry(repo, "tag", tag)
    return {"ok": False, "state": "network", "tag": tag, "error": last[-300:], "retry": when, "next": when}


def release_is_empty(repo, extra, tag=""):
    """Why `gh release create` with EXTRA would publish an empty, page-less, or installer-less Windows release
    ('' when it would not): it needs at least one file argument that exists, a page (--notes-file/-F FILE that
    exists, or --notes TEXT), and for Windows releases a click-to-install .exe/.msi."""
    args, files, notes, notes_path, i = list(extra), [], False, None, 0
    while i < len(args):
        a = args[i]
        if a in ("--notes-file", "-F") and i + 1 < len(args) or a.startswith("--notes-file="):
            nf = Path(a.split("=", 1)[1] if "=" in a else args[i + 1])
            nf = nf if nf.is_absolute() else Path(repo) / nf
            if nf.is_file():
                notes, notes_path = True, nf
            i += 1 if "=" in a else 2
            continue
        elif a == "--generate-notes":
            notes = True
        elif a in ("--notes", "-n") and i + 1 < len(args):
            notes = notes or bool(args[i + 1].strip())
            i += 2
            continue
        elif a in ("--title", "-t", "--notes-start-tag", "--discussion-category", "--target") and i + 1 < len(args):
            i += 2
            continue
        elif not a.startswith("-"):
            files.append(Path(a.split("#", 1)[0]))
        i += 1
    real = [f for f in files if (f if f.is_absolute() else Path(repo) / f).is_file()]
    missing = [str(f) for f in files if f not in real]
    if missing:
        return f"file(s) not found: {' '.join(missing[:5])}"
    if not real:
        return "no release files given: a release is never created empty"
    if not notes:
        return "no page given (--notes-file PAGE): a release is never created without its page"
    if notes_path is not None and not re.search(r"(?m)^\|\s*File\s*\|\s*Bytes\s*\|\s*SHA-256\s*\|", notes_path.read_text(
            encoding="utf-8", errors="replace")):
        return "the page has no 'File | Bytes | SHA-256' table (v0.1.164 shipped without one): add the Files section"
    sums = [f for f in real if f.name.upper().startswith("SHA256SUMS")]
    if sums:           # a checksum file that is shipped matches what is shipped (it was `publish`'s check)
        from ..autopilot import inbox
        wrong = inbox.sums_blockers([f if f.is_absolute() else Path(repo) / f for f in real])
        if wrong:
            return wrong[0]
    from . import releasegate
    win_blocker = releasegate.windows_installer_blocker(tag, [f.name for f in real])
    if win_blocker:
        return win_blocker
    return ""


def gh_release(repo=".", tag="", extra=(), mandate=_mandate, run=fkproc.run, hotfix="", gate=None):
    """gh release create TAG --verify-tag -R <origin> EXTRA..., only when a mandate allows release_tag (the tag is on
    origin, matches, release: from_tag, CI green on its commit). Never creates or moves a tag (--verify-tag)."""
    from ..core import sync
    from . import releasecandidate, releasedoor, releasegate

    draft = bool(extra) and extra[0] == "--draft-inputs"
    refused = releasedoor.folder_clash(repo, tag) or releasedoor.door(repo, tag, publish=True, draft=draft)       # G12.11: first, before any queue or network
    if refused:
        return refused
    bad = [x for x in extra if x in ("--target", "-t", "-R", "--repo") or x.startswith(("--target=", "--repo=", "-R"))]
    if bad:
        return {"ok": False, "state": "bad-input", "tag": tag, "error": f"not allowed here: {' '.join(bad)}",
                "next": "the tag's commit and the repository come from git, never from the caller"}
    if draft:
        from . import releasedraft
        return releasedraft.run(repo, tag, extra[1:], mandate, _mandate_log, hotfix=hotfix, gate=gate)
    if extra and extra[0] in ("--candidate", "--check-candidate"):
        try:
            slug = sync._slug(repo)
        except RuntimeError as exc:
            return {"ok": False, "state": "bad-input", "tag": tag, "error": str(exc)}
        if len(extra) != 2 or not slug or not re.fullmatch(r"v[0-9][a-zA-Z0-9.+-]*", tag):
            return {"ok": False, "state": "bad-input", "error": "expected a GitHub repo, version tag and one candidate file"}
        if extra[0] == "--candidate":
            verdict, why, _ = mandate("release_tag", repo_path=repo, tag=tag, single_publisher=True)
            if verdict != "allow":
                return {"ok": False, "state": "candidate-refused", "tag": tag, "error": why,
                        "next": "publishing a release is the owner's unless a mandate allows it"}

        if not Path(repo, extra[1]).is_file() and not Path(extra[1]).is_file():     # fail fast: seconds, not a queue
            return {"ok": False, "state": "candidate-refused", "tag": tag, "error": f"candidate file {extra[1]} not found",
                    "next": "write the candidate file named in the release procedure, then run the same command"}
        def authorize():
            verdict, why, path = mandate("release_tag", repo_path=repo, tag=tag, single_publisher=True)
            if verdict != "allow":
                raise releasecandidate.Refused(why)
            return why, path

        try:
            if extra[0] == "--check-candidate":
                releasecandidate.verify(repo, releasecandidate.GitHub(slug), tag, extra[1])
                return {"ok": True, "state": "candidate-verified", "tag": tag}
            releasecandidate.effective_policy(repo, f"refs/tags/{tag}", slug)
            why, path = authorize()
            url = releasecandidate.publish(repo, slug, tag, extra[1], authorize, hotfix=hotfix, gate=gate)
            _mandate_log(path, "release", why, tag=tag, url=url)
        except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError, releasecandidate.yaml.YAMLError) as exc:
            return {"ok": False, "state": "candidate-refused", "tag": tag, "error": str(exc),
                    "next": "resolve the candidate failure and resume with the same tag"}
        return {"ok": True, "state": "released", "tag": tag, "mandate": why, "next": url}
    try:
        slug = sync._slug(repo)
    except RuntimeError:
        slug = ""
    blocker = releasecandidate.legacy_blocker(repo, slug, tag)
    if blocker:
        return {"ok": False, "state": "candidate-required", "tag": tag,
                "error": blocker}
    wf = Path(repo) / ".github" / "workflows" / "release.yml"
    if wf.is_file() and re.search(r"(?m)^\s*tags\s*:", wf.read_text(encoding="utf-8", errors="replace")):
        return {"ok": True, "state": "tag-workflow-publishes", "tag": tag,
                "next": "the tag workflow publishes; do not run gh-release"}
    verdict, why, mpath = mandate("release_tag", repo_path=repo, tag=tag)
    if verdict != "allow":
        return {"ok": False, "state": "not-mandated", "tag": tag, "error": why,
                "next": "publishing a release is the owner's unless a mandate allows it"}
    if not releasecandidate.SLUG.fullmatch(slug):
        return {"ok": False, "state": "bad-input", "tag": tag, "error": "expected a GitHub origin"}
    g = (gate or releasegate.guard)(slug, tag, hotfix)
    if not g["ok"]:
        return g
    from . import mustinclude
    mi = mustinclude.check(repo, slug, tag)
    if not mi["ok"]:
        return mi
    empty = release_is_empty(repo, extra, tag=tag)
    if empty:          # v0.1.164 (2026-11-16) was created with no files and no page: its own install checks failed
        return {"ok": False, "state": "bad-input", "tag": tag, "error": empty,
                "next": "give the release files and --notes-file PAGE after --; nothing was published"}
    from . import shipjournal as sj

    def _exists():
        v = run(["gh", "release", "view", tag, "-R", slug, "--json", "url", "-q", ".url"], cwd=str(repo),
                capture_output=True, text=True, env=ship_env())
        return (v.stdout or "").strip() if v.returncode == 0 else ""
    how, r = sj.guarded(sj.journal_path(repo), "release-send", f"{slug}@{tag}", _exists,
                        lambda: run(["gh", "release", "create", tag, "--verify-tag", "-R", slug, *extra],
                                    cwd=str(repo), capture_output=True, text=True, env=ship_env()))
    if how == "adopted":
        _mandate_log(mpath, "release", why, tag=tag, url=r[-200:])
        return {"ok": True, "state": "released", "tag": tag, "mandate": why, "next": r[-200:], "adopted": True}
    if r.returncode != 0:
        releasegate.give_back_hotfix(slug, tag)                 # W223: a failed publish uses no hotfix
        return {"ok": False, "state": "refused", "tag": tag, "error": (r.stderr or r.stdout).strip()[-300:],
                "next": "nothing was published"}
    _mandate_log(mpath, "release", why, tag=tag, url=(r.stdout or "").strip()[-200:])
    return {"ok": True, "state": "released", "tag": tag, "mandate": why, "next": (r.stdout or "").strip()[-200:]}


def merge_sums(text, files):
    """SHA256SUMS text with each {name: sha256} of FILES added, or its line replaced; the other lines kept in order."""
    from ..build import relfiles
    sums = relfiles.parse_sums(text if "\n" in text else text + "\n") if text.strip() else {}
    sums.update(files)
    return "".join(f"{sha}  {name}\n" for name, sha in sums.items())


def add_rows(page, rows):
    """The page with each (name, size, sha256) row put in its 'File | Bytes | SHA-256' table: a row of the same name
    replaced, a new one after the table's last row. Raises ValueError when the page has no such table."""
    from ..build import relfiles
    page = page or ""
    found = list(relfiles.ROW.finditer(page))
    if not found:
        # a page written before the build has the header and a placeholder row ("(filled in by ...)"): that row is
        # replaced by the first measured one (v0.1.163 shipped with it unfilled and `release verify` found no table)
        head = re.search(r"^\|\s*File\s*\|\s*Bytes\s*\|\s*SHA-256\s*\|\s*\n\|[-\s|:]+\n(\|[^\n]*\|[ \t]*\n?)?", page, re.M)
        if not head:
            # a page composed without its files table (v0.1.164, 2026-11-16) gets one: the rows come from SHA256SUMS,
            # never typed, so adding the section is safe
            page = page.rstrip("\n") + "\n\n## Files\n\n| File | Bytes | SHA-256 |\n|---|---|---|\n"
            head = re.search(r"^\|\s*File\s*\|\s*Bytes\s*\|\s*SHA-256\s*\|\s*\n\|[-\s|:]+\n(\|[^\n]*\|[ \t]*\n?)?", page, re.M)
        rows = list(rows)
        name, size, sha = rows.pop(0)
        page = page[:head.start(1) if head.group(1) else head.end()] + f"| `{name}` | {size:,} | `{sha}` |\n" \
            + page[head.end():]
        if not rows:
            return page
    def end(m):                                        # ROW's trailing \s* also takes the newlines after the row
        return m.start() + len(m.group(0).rstrip())

    for name, size, sha in rows:
        line = f"| `{name}` | {size:,} | `{sha}` |"
        same = [m for m in relfiles.ROW.finditer(page) if m.group(1).strip() == name]
        if same:
            page = page[:same[0].start()] + line + page[end(same[0]):]
        else:
            last = end(list(relfiles.ROW.finditer(page))[-1])
            page = page[:last] + "\n" + line + page[last:]
    return page


def gh_release_add(repo=".", tag="", files=(), mandate=_mandate, run=fkproc.run, workdir=None):
    """Add FILES to the published release TAG through the same mandate door as gh-release (release_tag): each file
    hashed, SHA256SUMS-TAG.txt downloaded, its lines added and uploaded again (--clobber), the files uploaded, and a
    row per file put in the page's 'File | Bytes | SHA-256' table. Never creates a release or touches a tag."""
    import tempfile
    from ..build import relfiles
    from ..core import sync
    from . import releasecandidate

    paths = [Path(f) for f in files]
    missing = [str(p) for p in paths if not p.is_file()]
    sums_name = f"SHA256SUMS-{tag}.txt"
    if not paths or missing or any(p.name.startswith("SHA256SUMS") for p in paths):
        return {"ok": False, "state": "bad-input", "tag": tag,
                "error": f"missing: {' '.join(missing)}" if missing else "no files, or a SHA256SUMS file given",
                "next": f"give the files to add; {sums_name} is regenerated, never given"}
    try:
        slug = sync._slug(repo)
    except RuntimeError as exc:
        return {"ok": False, "tag": tag, "state": "bad-input", "error": str(exc)}
    blocker = releasecandidate.legacy_blocker(repo, slug, tag)
    if blocker:
        return {"ok": False, "tag": tag, "state": "candidate-required",
                "error": blocker}
    verdict, why, mpath = mandate("release_tag", repo_path=repo, tag=tag)
    if verdict != "allow":
        return {"ok": False, "state": "not-mandated", "tag": tag, "error": why,
                "next": "changing a release is the owner's unless a mandate allows it"}
    def gh(*args):
        r = run(["gh", *args, "-R", slug], cwd=str(repo), capture_output=True, text=True, env=ship_env())
        if r.returncode != 0:
            raise RuntimeError(f"gh {' '.join(args[:2])}: {(r.stderr or r.stdout or '').strip()[-300:]}")
        return r.stdout or ""

    work = Path(workdir or tempfile.mkdtemp(prefix="gh-release-add-"))
    try:
        view = json.loads(gh("release", "view", tag, "--json", "body,assets"))
        if sums_name not in [a.get("name") for a in view.get("assets", [])]:
            return {"ok": False, "state": "no-sums", "tag": tag, "error": f"{sums_name} is not on the release",
                    "next": "nothing was changed"}
        new = {p.name: relfiles.sha256(p) for p in paths}
        gh("release", "download", tag, "-p", sums_name, "-D", str(work), "--clobber")
        sums = work / sums_name
        merged = merge_sums(sums.read_text(encoding="utf-8"), new)
        sums.write_text(merged, encoding="utf-8", newline="\n")
        # one page row per SHA256SUMS line (sizes from the release's own asset list), not only for the added files:
        # a page whose table is empty or short is completed here
        have = {a["name"]: a.get("size") for a in view.get("assets", [])}
        rows = [(n, p.stat().st_size, new[n]) for p in paths for n in [p.name]]
        rows += [(n, have[n], sha) for n, sha in relfiles.parse_sums(merged).items()
                 if n not in new and have.get(n)]
        page = add_rows(view.get("body", ""), rows)
        notes = work / "page.md"
        notes.write_text(page, encoding="utf-8", newline="\n")
        gh("release", "upload", tag, *[str(p) for p in paths], str(sums), "--clobber")
        gh("release", "edit", tag, "--notes-file", str(notes))
    except (RuntimeError, ValueError) as e:
        return {"ok": False, "state": "refused", "tag": tag, "error": str(e)[-300:],
                "next": "read the error; files already uploaded stay, run it again to finish"}
    rerun = rerun_release_checks(slug, tag, run)
    _mandate_log(mpath, "release-add", why, tag=tag, files=sorted(new))
    return {"ok": True, "state": "assets-added", "tag": tag, "mandate": why, "files": new, "rerun": rerun,
            "next": f"fieldkit release verify {tag} --repo {slug}"}


def gh_release_page(repo=".", tag="", page_file="", why="", mandate=_mandate, run=fkproc.run, keep_dir=None):
    """Replace the page (body) of the PUBLISHED release TAG with PAGE_FILE: the one route to correct a page that went
    out wrong (2026-12-20: Fieldkit's tagline opened the Gorilla OpenCode v0.1.190 page and nothing could fix it).
    Through the release_tag mandate; the page must pass `release-page check` with the project's own headline
    (who_block); the old body is kept on disk first; the new body is read back from GitHub. Never touches files, the
    tag or the draft state; a draft goes through its release procedure instead."""
    import time as _t
    from ..core import sync
    from ..gdocs import releasepage

    if not why.strip():
        return {"ok": False, "state": "bad-input", "tag": tag, "error": "--why is required: the log says why the page changed",
                "next": f"fieldkit ship gh-release {tag} --page FILE --why WORDS"}
    page_path = Path(page_file)
    if not page_path.is_file():
        return {"ok": False, "state": "bad-input", "tag": tag, "error": f"page file {page_file} not found"}
    page = page_path.read_text(encoding="utf-8").replace("\r\n", "\n")
    findings = releasepage.check(page, who=releasepage.who_block(repo))
    if findings:
        return {"ok": False, "state": "page-refused", "tag": tag, "error": "; ".join(findings),
                "next": "fix the page, then run the same command; nothing was changed"}
    try:
        slug = sync._slug(repo)
    except RuntimeError as exc:
        return {"ok": False, "state": "bad-input", "tag": tag, "error": str(exc)}
    verdict, mwhy, mpath = mandate("release_tag", repo_path=repo, tag=tag)
    if verdict != "allow":
        return {"ok": False, "state": "not-mandated", "tag": tag, "error": mwhy,
                "next": "changing a release is the owner's unless a mandate allows it"}

    def gh(*args):
        r = run(["gh", *args, "-R", slug], cwd=str(repo), capture_output=True, text=True, env=ship_env())
        if r.returncode != 0:
            raise RuntimeError(f"gh {' '.join(args[:2])}: {(r.stderr or r.stdout or '').strip()[-300:]}")
        return r.stdout or ""

    try:
        view = json.loads(gh("release", "view", tag, "--json", "body,isDraft,url"))
        if view.get("isDraft"):
            return {"ok": False, "state": "draft", "tag": tag, "error": f"{tag} is a draft, not published",
                    "next": "a draft's page goes through the project's release procedure (fk step)"}
        keep = Path(keep_dir or Path(repo) / "state" / "ship" / "page-before")
        keep.mkdir(parents=True, exist_ok=True)
        before = keep / f"{slug.replace('/', '-')}-{tag}-{_t.strftime('%Y%m%d-%H%M%S')}.md"
        before.write_text(view.get("body") or "", encoding="utf-8", newline="\n")
        gh("release", "edit", tag, "--notes-file", str(page_path))
        after = json.loads(gh("release", "view", tag, "--json", "body")).get("body") or ""
    except (RuntimeError, ValueError, OSError) as e:
        return {"ok": False, "state": "refused", "tag": tag, "error": str(e)[-300:],
                "next": "read the error; run the same command again"}
    if after.replace("\r\n", "\n").strip() != page.strip():         # the artefact, not gh's exit code
        return {"ok": False, "state": "not-changed", "tag": tag, "before": str(before),
                "error": "GitHub's page does not read back as the file given", "next": "run the same command again"}
    _mandate_log(mpath, "release-page", why, tag=tag, before=str(before))
    return {"ok": True, "state": "page-replaced", "tag": tag, "mandate": mwhy, "before": str(before),
            "next": view.get("url") or tag}


def rerun_release_checks(slug, tag, run=fkproc.run):
    """Re-run the failed workflow runs a release event started for TAG (they check the published files, so they must
    see the files just added). -> the run ids re-run; nothing on any error (the files are added either way)."""
    r = run(["gh", "api", f"repos/{slug}/actions/runs?event=release&per_page=50", "--jq",
             f'[.workflow_runs[] | select(.head_branch == "{tag}" and .conclusion == "failure") | .id]'],
            capture_output=True, text=True, env=ship_env())
    if r.returncode or not (r.stdout or "").strip().startswith("["):
        return []
    done = []
    for rid in json.loads(r.stdout):
        if run(["gh", "run", "rerun", str(rid), "--failed", "-R", slug], capture_output=True, text=True,
               env=ship_env()).returncode == 0:
            done.append(rid)
    return done


def request_test_job(repo, commit, call=None):
    """Give the worker the `test` job for `commit` under the mandate in force here, once -> (job id, what happened)."""
    from ..mandate import jobs, proofs
    name, _ = proofs.where(repo)
    mp = jobs.mandate_for(name)
    if mp is None:
        return None, "no mandate in force here names this repository"
    return jobs.send("test", name, commit, mp, call=call)


def merge(repo=".", base="main", mandate=_mandate, run=fkproc.run, verdict_call=None):
    """Merge the current branch into `base` under a project mandate, or refuse with what is missing."""
    branch = git(repo, "branch", "--show-current").stdout.strip()
    if not branch or branch == base:
        return {"ok": False, "state": "no-branch", "next": f"check out the branch to merge into {base}"}
    if git(repo, "status", "--porcelain").stdout.strip():
        return {"ok": False, "state": "dirty", "branch": branch, "next": "commit or set aside the changes first"}
    git(repo, "fetch", "--quiet", "origin", base)
    git(repo, "fetch", "--quiet", "origin", branch)
    commit = _rev(repo, "HEAD")
    rep = {"branch": branch, "base": base, "commit": commit}
    if _rev(repo, f"origin/{branch}") != commit:
        return dict(rep, ok=False, state="unpushed", next=f"push {branch} first (fieldkit ship push): the reviewer "
                                                           "and CI must have seen this exact commit")
    verdict, why, mpath = mandate("merge_main", repo_path=repo, commit=commit)
    if verdict != "allow" and re.search(r"(other_machine_reviewed|tests_on)(:[\w-]+)?: no passing RESULT", why) \
            and "full_tests_pass_here:" not in why:
        # a worker's result is missing: give the worker the test job ONCE (a tool runs it there, no session is asked),
        # then wait in one blocking call, not a loop of questions (plan section 16, 2026-10-23)
        jid, what = request_test_job(repo, commit, call=verdict_call)
        return dict(rep, ok=False, state="waiting-result", error=why, job=jid, job_sent=what,
                    next=f"wait for the worker in one call: fieldkit mandate job wait {jid} --seconds 3600; "
                         f"then fieldkit ship merge again")
    if verdict != "allow":
        return dict(rep, ok=False, state="not-mandated", error=why,
                    next=f"a merge into {base} is the owner's unless a mandate allows it; prove what is missing")
    from ..mandate import mandate as M
    from ..mandate import proofs
    name, _ = proofs.where(repo)
    how = ((M.load(mpath)["repos"][name].get("merge_to_main") or {}).get("how") or "fast-forward")
    if how == "fast-forward":
        base_ref = _rev(repo, f"origin/{base}")
        if base_ref and git(repo, "merge-base", "--is-ancestor", base_ref, commit).returncode != 0:
            return dict(rep, ok=False, state="not-fast-forward", error=f"origin/{base} has commits this branch lacks",
                        next=f"merge origin/{base} into {branch}, push, and have it reviewed again")
        def send():
            return git(repo, "push", "origin", f"{commit}:refs/heads/{base}", env=ship_env())
    elif how == "pull-request":
        missing, err = unrequired(run, repo, base)
        if missing is None or missing:
            return dict(rep, ok=False, state="no-required-checks",
                        error=f"{base} does not require {', '.join(missing or REQUIRED_CONTEXTS)}" + (f" ({err})" if err else ""),
                        next="the owner makes both OS checks required (`fieldkit github plan`); nothing was merged")
        def send():
            return run(["gh", "pr", "merge", branch, "--merge", "--match-head-commit", commit],
                       cwd=str(repo), capture_output=True, text=True, env=ship_env())
    else:
        return dict(rep, ok=False, state="unknown-how", error=f"merge_to_main.how is {how!r}",
                    next="the mandate says fast-forward or pull-request")
    from . import shipjournal as sj                    # G15.42: record before send; after a crash read GitHub first

    def _landed():
        git(repo, "fetch", "--quiet", "origin", base)
        return git(repo, "merge-base", "--is-ancestor", commit, f"origin/{base}").returncode == 0
    got, r = sj.guarded(sj.journal_path(repo), "merge-send", f"{base}@{commit}", _landed, send)
    if got == "adopted":
        r = subprocess.CompletedProcess([], 0, "", "")
    if r.returncode != 0:
        return dict(rep, ok=False, state="refused", error=(r.stderr or r.stdout).strip()[-300:],
                    next="nothing was forced; read the error")
    git(repo, "fetch", "--quiet", "origin", base)
    landed = git(repo, "merge-base", "--is-ancestor", commit, f"origin/{base}").returncode == 0
    if not landed:                                     # the artefact, not the exit code
        return dict(rep, ok=False, state="not-landed", error=f"{commit[:10]} is not on origin/{base} after the merge",
                    next="look at the pull request or the remote")
    _mandate_log(mpath, "merge_main", why, branch=branch, commit=commit, how=how)
    out = dict(rep, ok=True, state="merged", how=how, mandate=why, next=f"{branch} is on {base}")
    try:                                               # the copy `fieldkit` runs follows main (core/installed.py)
        from ..core import installed
        line = installed.after_merge(repo, base) if base == "main" else ""
        if line:
            out["installed_copy"] = line
            print(line, file=sys.stderr)
    except Exception:  # noqa: BLE001 - a courtesy sync never fails a landed merge
        pass
    return out


TRAIN = ("ready", "train", "overlap", "freeze", "unfreeze", "ci-wait")             # train.py
BATCH = ("batch",)                                                                  # batch.py
LOCAL = ("ci-local",)                                                               # cilocal.py
WHO = ("whoami",)                                                                  # shipwho.py
DOCTOR = ("doctor", "numbers")                                                    # shipdoctor.py
PROOF = {"update": "update", "proof": "prove", "ci-record": "ci-record"}  # mergeproof.py
#: every subcommand; tests/test_autopilot_hardlines.py makes each one be classed publishing or not for hard line 1
ACTIONS = ("status", "plan", "sync", "push", "merge", "commit", "audit", "release", "prune", "tags", "gaps", "gh-release",
           "release-ready", "preflight", "watch", "doctor", "numbers", *WHO, *TRAIN, *BATCH, *PROOF, *LOCAL)


def _doctor_later(repo):
    """G11.45: `ship push` looks at the repository's settings in the background, at most once per every_h."""
    try:
        from ..core import sync
        from . import shipdoctor
        slug = sync._slug(repo)
        if shipdoctor.managed(slug):
            shipdoctor.start_if_stale(slug, ["--slug", slug])
    except Exception:  # noqa: BLE001 - no origin, no data file: the push goes on
        pass


def main(argv=None, prog="fieldkit ship"):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] and argv[0] in TRAIN:
        from . import train
        return train.main(argv, prog)
    if argv[:1] and argv[0] in BATCH:
        from . import batch
        return batch.main(argv[1:], f"{prog} batch")
    if argv[:1] and argv[0] == "preflight":
        from . import shippreflight
        return shippreflight.main(argv[1:], f"{prog} preflight")
    if argv[:1] and argv[0] == "watch":
        from . import ciwatch
        return ciwatch.main(argv[1:], f"{prog} watch")
    if argv[:1] and argv[0] in WHO:
        from . import shipwho
        return shipwho.main(argv[1:], f"{prog} whoami")
    if argv[:1] and argv[0] in LOCAL:
        from . import cilocal
        return cilocal.main(argv[1:], f"{prog} {argv[0]}")
    if argv[:1] and argv[0] in PROOF:
        from . import mergeproof
        return mergeproof.main([PROOF[argv[0]], *argv[1:]], f"{prog} {argv[0]}")
    if argv[:1] and argv[0] in DOCTOR:
        from . import shipdoctor
        return shipdoctor.main(argv, prog)
    ap = argparse.ArgumentParser(prog=prog, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=list(ACTIONS))
    ap.add_argument("--only-branch", help="prune only this remote branch, leaving local branches alone")
    ap.add_argument("--expect-head", help="prune only the proven commit of --only-branch")
    ap.add_argument("--paths", nargs="+", default=[], metavar="PATH", help="plan: the files this job changes")
    ap.add_argument("--release", default="", metavar="TAG", help="plan: the job ends published as TAG")
    ap.add_argument("--tag", dest="push_tag", help="push: this NEW tag (never moved) instead of the branch")
    ap.add_argument("--resume", metavar="JOB", default="",
                    help="push --auto: continue a planned job from what Git and GitHub already did")
    ap.add_argument("--auto", action="store_true",
                    help="push: after the push open the PR if none, enable GitHub auto-merge, exit (branches only)")
    ap.add_argument("--job", default="", help="push --auto: this branch belongs to job NAME; the job shares one PR")
    ap.add_argument("--hold", action="store_true", help="push --auto --job: record this branch as ready, push nothing")
    ap.add_argument("--title", default="", help="push --auto: the new PR's title (else --fill)")
    ap.add_argument("--body-file", default="", help="push --auto: the new PR's body file (else --fill)")
    ap.add_argument("--message-file", help="commit: the commit message file")
    ap.add_argument("--message", "-m", default="", help="commit: the commit message itself (own unique file, no shared name)")
    ap.add_argument("tag", nargs="?", help="release: vX.Y.Z; plan and status: the job name")
    ap.add_argument("--offline", action="store_true", help="audit: git only, no network")
    ap.add_argument("--all", action="store_true", dest="all_repos",
                    help="prune, audit, tags: every non-archived repo of the owner (local clone, else a scratch clone), one table")
    ap.add_argument("--fix-local", action="store_true", help="tags: remove local tags that were never pushed (git tag -d)")
    ap.add_argument("--scaffold", action="store_true", help="release: write the missing note files and stop")
    ap.add_argument("--wait", type=int, default=900, help="release: seconds to wait for the published release")
    ap.add_argument("--add", nargs="+", default=[], metavar="FILE",
                    help="gh-release: add these files to the published release (sums and page table updated)")
    ap.add_argument("--page", default="", metavar="FILE",
                    help="gh-release: replace the page of the PUBLISHED release with FILE (checked, old page kept); "
                         "needs --why")
    ap.add_argument("--why", default="", metavar="WORDS", help="gh-release --page: why the page changes (logged)")
    ap.add_argument("--hotfix", default="", metavar="WHY",
                    help="gh-release, push --tag, release: publish inside the one-release-per-batch window "
                         "(security fix or broken release); logged in the room and the ledger, "
                         "up to 10 per repository and operating system in 24 hours")
    ap.add_argument("--base", default=None,
                    help="the base branch; default: the repository's own (origin/HEAD, core/concepts.default_branch): "
                         "gorilla-firefox is master, Fieldkit main (P38 seam 4)")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--json", action="store_true")
    extra = argv[argv.index("--") + 1:] if "--" in argv else []      # gh-release: what gh release create gets
    a = ap.parse_args(argv[:argv.index("--")] if "--" in argv else argv)
    if a.base is None:
        from ..core import concepts
        a.base = concepts.default_branch(a.repo, fallback="main")
    if a.resume:
        if a.action != "push" or not a.auto:
            ap.error("--resume JOB is for `ship push --auto`")
        from . import shipjob
        go, r = shipjob.resume(a.repo, a.resume)
        if not go:
            emit(r, a.json, shipjob.lines)
            return 0 if r["ok"] else 1
    if a.action == "plan" or (a.action == "status" and a.tag):
        from . import shipjob
        if not a.tag:
            ap.error("plan needs a job name: fieldkit ship plan JOB")
        r = (shipjob.plan(a.repo, a.tag, a.base, a.paths, a.release) if a.action == "plan"
             else shipjob.status(a.repo, a.tag))
        emit(r, a.json, shipjob.lines)
        return 0 if r["ok"] else 3
    if a.action == "release-ready":
        from . import tagguard
        if not a.tag:
            ap.error("release-ready needs a tag: fieldkit ship release-ready vX.Y.Z")
        r = tagguard.check(a.repo, a.tag, dry_run=True)
        emit(r, a.json, tagguard.lines)
        return 0 if r["ok"] else 3
    if (a.auto or a.title or a.body_file) and (a.action != "push" or a.push_tag or not a.auto):
        ap.error("--auto (with --title, --body-file) is for `ship push` of a branch, not with --tag or another action")
    if a.action == "gh-release" or (a.action == "push" and a.push_tag):
        if a.action == "gh-release" and not a.tag:
            ap.error("gh-release needs a tag: fieldkit ship gh-release vX.Y.Z -- --title ... --notes-file F FILES")
        if a.add and (a.action != "gh-release" or extra):
            ap.error("--add is for `ship gh-release vX.Y.Z --add FILE...`, without `-- ARGS`")
        if a.page and (a.action != "gh-release" or extra or a.add):
            ap.error("--page is for `ship gh-release vX.Y.Z --page FILE --why WORDS`, alone")
        if a.action != "gh-release":
            r = push_tag(a.repo, a.push_tag, hotfix=a.hotfix)
        else:
            r = (gh_release_page(a.repo, a.tag, a.page, a.why) if a.page else
                 gh_release_add(a.repo, a.tag, a.add) if a.add else gh_release(a.repo, a.tag, extra, hotfix=a.hotfix))
        emit(r, a.json, lambda d: [f"{d.get('tag')}: {d.get('state')}"]
             + ([f"error: {d['error']}"] if d.get("error") else [])
             + ([f"mandate: {d['mandate']}"] if d.get("mandate") else []))
        return 0 if r.get("ok") else 3
    if a.action == "push" and not a.push_tag:
        _doctor_later(a.repo)
    if a.action == "commit":
        from . import shipcommit
        if not a.message_file and not a.message:
            ap.error("commit needs --message TEXT or --message-file F")
        r = shipcommit.commit(a.repo, a.message_file or shipcommit.message_file_for(a.repo, a.message))
        emit(r, a.json, shipcommit.lines)
        return 0 if r["ok"] else 3
    if (a.only_branch or a.expect_head) and (a.all_repos or a.action != "prune"):
        ap.error("targeted prune accepts one repository only")
    if a.action == "gaps":
        from . import shipgaps
        r = shipgaps.gaps()
        emit(r, a.json, shipgaps.lines)
        return 0 if r["ok"] else 3
    if a.all_repos and a.action not in ("audit", "prune", "tags"):
        ap.error("--all is for audit, prune and tags")
    if a.action == "tags" or (a.all_repos and a.action in ("audit", "prune")):
        from . import shiptags as st
        from . import shiprelease as sr
        if a.all_repos:
            r = st.run_all(a.action)
            emit(r, a.json, lambda d: [f"SHIP {a.action.upper()} --ALL {'OK' if d['ok'] else 'NOT OK'}"] + st.all_lines(d))
            st.cleanup(r)
        else:
            r = st.tags(a.repo, fix_local=a.fix_local, base=a.base or "main")
            emit(r, a.json, lambda d: [f"SHIP TAGS {'OK' if d['ok'] else 'NOT OK'}"] + sr.lines(d))
        return 0 if r["ok"] else 3
    if a.action in ("audit", "release", "prune"):
        from . import shiprelease as sr
        if a.action == "audit":
            r = sr.audit(a.repo, a.base, offline=a.offline)
        elif a.action == "prune":
            if bool(a.only_branch) != bool(a.expect_head):
                ap.error("--only-branch and --expect-head are required together")
            r = sr.prune(a.repo, a.base, only=(a.only_branch, a.expect_head)) if a.only_branch else sr.prune(a.repo, a.base)
        elif not a.tag:
            ap.error("release needs a tag: fieldkit ship release vX.Y.Z")
        else:
            r = sr.release(a.tag, a.repo, a.base, scaffold_notes=a.scaffold, wait=a.wait, hotfix=a.hotfix)
        emit(r, a.json, lambda d: [f"SHIP {a.action.upper()} {'OK' if d['ok'] else 'NOT OK'}"] + sr.lines(d))
        return 0 if r["ok"] else 3
    try:
        if (a.job or a.hold) and not (a.action == "push" and a.auto and a.job):
            ap.error("--job goes with `ship push --auto`; --hold needs --job")
        if a.action == "push" and a.auto:
            if a.job:
                from . import batch
                r = batch.job_ship(a.repo, a.job, a.base, hold=a.hold, title=a.title, body_file=a.body_file)
            else:
                r = auto(a.repo, a.base, a.title, a.body_file)
            emit(r, a.json, lambda d: [d["said"] if d.get("auto") or d.get("state") == "held" else f"{d.get('branch', '?')}: {d.get('state')}"]
                 + ([f"error: {d['error']}"] if d.get("error") else []) + _overlap_out(d))
            return 0 if r.get("ok") else 1 if r.get("gh_failed") else 3
        r = {"status": status, "sync": sync, "push": push, "merge": merge}[a.action](a.repo, a.base)
    except RuntimeError as e:
        r = {"ok": False, "error": str(e), "next": "nothing was pushed"}
    emit(r, a.json, lambda d: ([f"{d.get('branch', '?')}: {d['said']}"] if d.get("said") else
                               [f"{d.get('branch', '?')}: {d.get('state', 'error')}"
                                + (" (synced)" if d.get("synced") else "")])
         + ([f"error: {d['error']}"] if d.get("error") else [])
         + ([f"mandate: {d['mandate']}"] if d.get("mandate") else []) + _overlap_out(d))
    return 0 if r.get("ok") else 3
