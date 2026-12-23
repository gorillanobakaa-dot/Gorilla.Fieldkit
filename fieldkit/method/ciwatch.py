"""One shared CI watcher per computer, and a red main that stops the line (lessons-loop G11.23 c and d).

    fieldkit ship watch [--repo .] [--json]    the board: main's CI and every open PR's checks, from ONE poll
    fk ci-board                                 the same, short

What happened (2026-12-10): up to 16 sessions each ran `ship ci-wait`; each waiter called GitHub for its own PR every
30 s (check runs, the PR, `gh pr checks --watch`). The GitHub API limit was hit, e2e-ship-batch-collect was refused,
and logs were lost. Now one poll per computer and TTL_S answers every waiter: `gh pr list` with every open PR's check
rollup plus `gh run list` of main = 2 calls, whatever the number of waiters. The poller is whoever finds the board old
and wins the lock file; everyone else reads the file. The board only says when to look: the exact verdict of a head
is still read from its own check runs (train.ci_state, the artefact, not a rollup).

A red main WARNS (main_red_gate, a gate of `fieldkit ship preflight`; owner, inbox 433, 2026-12-11): while main's newest
CI is red, `ship push` names the red run and the fix of main (a branch named fix/main-* or hotfix/main-*) and goes on;
Zero is told once per red main commit. It used to refuse every other branch, so one flaky test on main (the whole suite
runs there after each merge, G11.44) stopped every push until the fix landed. It is a workflow gate
(fieldkit/autopilot/gates.yaml: main-red). Unknown (no gh, no network) says nothing.
"""
import json
import os
import sys
import time
from pathlib import Path

from fieldkit import proc as fkproc

TTL_S = 45                     # one poll per 45 s per computer answers every waiter
LOCK_STALE_S = 120             # only for a lock with no PID in it (a crash before the write): left behind after this
FIX_PREFIXES = ("fix/main-", "hotfix/main-", "fix-main-")
RED = {"FAILURE", "CANCELLED", "TIMED_OUT", "ERROR", "ACTION_REQUIRED", "STARTUP_FAILURE"}
GREEN = {"SUCCESS", "NEUTRAL", "SKIPPED"}
#: G18.52: on main a CANCELLED run is no verdict. Every newer merge replaces the waiting main run (measured 2026-12-23:
#: 79 of main's last 100 runs were cancelled, 14 failed), and the board called the replaced commit red and told Zero to
#: assign a fix. It is red only when one of its jobs really failed before the cancel (fetch asks the jobs).
MAIN_RED = RED - {"CANCELLED"}


def _dir():
    return Path(os.environ.get("FIELDKIT_CIWATCH_DIR") or Path.home() / ".fieldkit" / "ci" / "watch")


def _file(slug):
    return _dir() / (slug.replace("/", "__") + ".json")


def head_states(runs):
    """-> {head commit: pending | red | green | open (not known)} from rows of `gh run list`. Only "pending" is trusted without a
    second look (pr_hint); a head with no run in the list has no entry."""
    by = {}
    for r in runs or []:
        by.setdefault(r.get("headSha"), []).append(r)
    out = {}
    for sha, rows in by.items():
        ends = {(r.get("conclusion") or "").upper() for r in rows}
        if any(r.get("status") != "completed" for r in rows):
            out[sha] = "pending"
        elif ends & MAIN_RED:
            out[sha] = "red"
        else:
            out[sha] = "green" if ends <= GREEN else "open"
    return out


def main_state(runs):
    """-> {"sha", "state", "failed": [workflow names]} of main's newest commit from `gh run list --branch main` rows."""
    rows = [r for r in runs or [] if isinstance(r, dict) and r.get("event") in (None, "push", "merge_group")]
    if not rows:
        return {"sha": "", "state": "unknown", "failed": []}
    sha = rows[0].get("headSha") or ""
    mine = [r for r in rows if r.get("headSha") == sha]
    failed = sorted({r.get("workflowName") or "?" for r in mine if (r.get("conclusion") or "").upper() in MAIN_RED})
    replaced = [r for r in mine if (r.get("conclusion") or "").upper() == "CANCELLED"]
    if failed:
        state = "red"
    elif replaced:
        state = "replaced"                               # no verdict yet: fetch reads its jobs
    elif all((r.get("status") or "").lower() == "completed" for r in mine):
        state = "green"
    else:
        state = "pending"
    ids = sorted({r.get("databaseId") for r in mine if (r.get("conclusion") or "").upper() in MAIN_RED and r.get("databaseId")})
    out = {"sha": sha, "state": state, "failed": failed, "run_ids": ids}
    if state == "replaced":
        out["replaced"] = sorted({r.get("workflowName") or "?" for r in replaced})
        out["replaced_ids"] = sorted({r.get("databaseId") for r in replaced if r.get("databaseId")})
    return out


def main_only_jobs(path=None):
    """Jobs whose red never reaches a branch (preflight.yaml main_red.advisory_jobs), e.g. `durations`: it runs only
    on a push to main and records timings; its 403 from the hourly GitHub limit made main 'red' on 2026-12-10."""
    from ..core import settings
    from .shippreflight import SPEC
    data = settings.read_file(path or SPEC) or {}
    return set((data.get("main_red") or {}).get("advisory_jobs") or [])


def main_runs_cached(slug, reader=None, query="branch=main&per_page=20"):
    """main's newest 20 runs (or another `query`) through the one cached door (fieldkit/github/ghcore.py, W3): an unchanged list answers 304,
    which GitHub does not count. -> rows shaped like `gh run list --json`, or None (then the caller asks gh as before:
    a test's fake, no token, an autopilot run whose credential only ship's own gh call may use)."""
    if os.environ.get("FIELDKIT_GH"):
        return None
    try:
        from ..github import ghcore
        d, _ = (reader or ghcore.ApiReader()).json("api", f"repos/{slug}/actions/runs?{query}")
    except Exception:  # noqa: BLE001 - the gh path below still answers
        return None
    if not isinstance(d, dict) or "workflow_runs" not in d:
        return None
    return [{"headSha": r.get("head_sha"), "status": r.get("status"), "conclusion": r.get("conclusion"),
             "workflowName": r.get("name"), "event": r.get("event"), "databaseId": r.get("id")}
            for r in d["workflow_runs"]]


def _gh_json(run):
    from .ship import ship_env

    def gh(*args):
        r = run(["gh", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90,
                env=ship_env())
        if r.returncode:
            raise RuntimeError((r.stderr or r.stdout or "").strip()[-200:])
        return json.loads(r.stdout or "null")
    return gh


def _failed_jobs(gh, slug, ids, *conclusions):
    """The names of the jobs of these runs that ended so. Raises when gh cannot answer."""
    test = " or ".join(f'.conclusion == "{c}"' for c in conclusions)
    return sorted({j for rid in ids[:3] for j in gh("api", f"repos/{slug}/actions/runs/{rid}/jobs?per_page=100", "--jq",
                                                    f"[.jobs[] | select({test}) | .name]") or []})


def fetch_main(slug, gh, runs=None):
    """main's state alone: one read (a 304 is free), and one more per red or replaced run for the failed job names."""
    if runs is None:
        runs = gh("run", "list", "-R", slug, "--branch", "main", "--limit", "20", "--json",
                  "headSha,status,conclusion,workflowName,event,databaseId")
    m = main_state(runs)
    if m["state"] == "replaced":                         # G18.52: red only on a job GitHub says failed; else it waits
        names, ids = m.pop("replaced", []), m.pop("replaced_ids", [])
        try:
            bad = _failed_jobs(gh, slug, ids, "failure", "timed_out")
        except (RuntimeError, ValueError, OSError):
            bad = []                                     # unknown jobs: no verdict, the newer run decides
        if bad:
            m.update(state="red", failed=names, run_ids=ids, failed_jobs=bad)
        else:
            m["state"] = "pending"
    elif m["state"] == "red":
        try:
            m["failed_jobs"] = _failed_jobs(gh, slug, m["run_ids"], "failure", "timed_out", "cancelled")
        except (RuntimeError, ValueError, OSError):
            pass                                         # unknown jobs: the red stands as red
    return m


def fetch(slug, run=fkproc.run):
    """The ONE poll: the open pull requests, their newest runs, main's runs. -> board dict, or {"error"}.
    The checks of every pull request are not asked for in one question: with 93 open (2026-12-23) GitHub answered
    "Resource limits for this query exceeded" every time, so no board was ever kept and each push and each waiter asked
    again."""
    gh, own = _gh_json(run), run is fkproc.run
    try:
        prs = gh("pr", "list", "-R", slug, "--state", "open", "--limit", "100", "--json",
                 "number,headRefName,headRefOid,mergeStateStatus,autoMergeRequest,isDraft")
        runs = main_runs_cached(slug, query="event=pull_request&per_page=100") if own else None
        if runs is None:
            runs = gh("run", "list", "-R", slug, "--event", "pull_request", "--limit", "100", "--json", "headSha,status,conclusion")
        states = head_states(runs)
        board = {"slug": slug, "prs": {}, "main": fetch_main(slug, gh, main_runs_cached(slug) if own else None)}
    except (RuntimeError, ValueError, OSError) as e:
        return {"error": str(e)[:200]}
    for p in prs or []:
        board["prs"][str(p["number"])] = {"head": p.get("headRefOid"), "branch": p.get("headRefName"),
                                          "merge": p.get("mergeStateStatus"), "auto": bool(p.get("autoMergeRequest")),
                                          "draft": bool(p.get("isDraft")),
                                          "state": states.get(p.get("headRefOid"), "open")}
    return board


def main_now(slug, now=time.time, ttl=TTL_S, ask=None):
    """-> {"main": ...} for a caller that needs no pull request: the board while it is fresh, else main alone. Asking for
    every open pull request took 11.5 s of a push (2026-12-23) for a gate that only warns; main alone takes 0.8 s."""
    cur = _read(_file(slug))
    if cur and now() - cur.get("at", 0) < ttl:
        return cur
    return {"main": (ask or (lambda: fetch_main(slug, _gh_json(fkproc.run), main_runs_cached(slug))))()}


def _read(f):
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _take_lock(lock):
    """A lock is taken over only when its owner's process is gone; a slow live poller keeps it."""
    try:
        fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        return True
    except FileExistsError:
        try:
            from ..lifecycle.jobpid import lock_left
            if lock_left(lock, LOCK_STALE_S):
                lock.unlink()
                return _take_lock(lock)
        except OSError:
            pass
        return False
    except OSError:
        return False


def board(slug, run=fkproc.run, now=time.time, ttl=TTL_S, fetcher=None):
    """-> the board for `slug` with "age" (s) and "fresh"; polls GitHub only when the file is older than ttl and this
    caller wins the lock. Never raises."""
    f = _file(slug)
    t = now()
    cur = _read(f)
    if cur and t - cur.get("at", 0) < ttl:
        return dict(cur, age=round(t - cur["at"], 1), fresh=True)
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        return dict(cur or {}, fresh=False, age=None)
    lock = f.with_suffix(".lock")
    if not _take_lock(lock):                             # someone else polls: their answer, or the old one
        return dict(cur or {}, fresh=False, age=round(t - cur["at"], 1) if cur else None)
    try:
        new = (fetcher or (lambda s: fetch(s, run)))(slug)
        if not new or new.get("error"):
            return dict(cur or {}, fresh=False, error=(new or {}).get("error", "no answer"),
                        age=round(t - cur["at"], 1) if cur else None)
        new["at"] = t
        tmp = f.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(new, indent=1), encoding="utf-8")
        os.replace(tmp, f)
        return dict(new, age=0.0, fresh=True)
    except OSError:
        return dict(cur or {}, fresh=False, age=None)
    finally:
        try:
            lock.unlink()
        except OSError:
            pass


def pr_hint(b, n, head):
    """-> 'pending' when the board says PR n at `head` still runs (no need to ask GitHub), else '' (look exactly)."""
    row = (b or {}).get("prs", {}).get(str(n))
    return "pending" if b and b.get("fresh") and row and row.get("head") == head and row.get("state") == "pending" else ""


def _branch(root):
    r = fkproc.run(["git", "-C", str(root), "branch", "--show-current"], capture_output=True, text=True)
    return (r.stdout or "").strip()


def _slug(root):
    from ..core import sync
    return sync._slug(root)


def _tell_zero(sha, failed, root):
    """Once per red main commit: one line to Zero (best effort; the refusal stands either way)."""
    mark = _dir() / f"told-{sha[:12]}"
    if not sha or mark.exists():
        return False
    try:
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.write_text(str(time.time()), encoding="utf-8")
        fkproc.run([sys.executable, "-m", "fieldkit", "zero", "send", "--no-ack",
                    f"MAIN RED at {sha[:12]} ({', '.join(failed) or 'CI'}): pushes go on with a warning; "
                    f"assign the fix of main (a branch named fix/main-*)"], capture_output=True, text=True, cwd=str(root), timeout=30)
        return True
    except Exception:  # noqa: BLE001 - telling is best effort
        return False


def main_red_warning(root, board_fn=None, branch_fn=None, tell=None, advisory=None):
    """-> the warning text while main is red (Zero told once per red commit), else None."""
    branch = (branch_fn or _branch)(root)
    if branch.startswith(FIX_PREFIXES):
        return None
    try:
        b = (board_fn or (lambda: main_now(_slug(root))))()
    except Exception:  # noqa: BLE001 - unknown never blocks
        return None
    m = (b or {}).get("main") or {}
    if m.get("state") != "red":
        return None
    jobs = set(m.get("failed_jobs") or [])
    if jobs and jobs <= (advisory or main_only_jobs)():  # only a main-only job failed (durations): no branch inherits it
        return None
    (tell or _tell_zero)(m.get("sha", ""), m.get("failed") or [], root)
    return (f"WARNING: main is RED at {m.get('sha', '')[:12]} ({', '.join(m.get('failed') or []) or 'CI'}): this branch's "
            f"CI may turn red with it. The fix of main goes on a branch named fix/main-* (`fk mainred` shows why); "
            f"Zero was told. The push goes on.")


def main_red_gate(root, board_fn=None, branch_fn=None, tell=None, advisory=None, say=None):
    """Preflight gate: -> None always (a red main warns, never refuses: owner, inbox 433). The warning goes to stderr."""
    warning = main_red_warning(root, board_fn, branch_fn, tell, advisory)
    if warning:
        (say or (lambda text: print(text, file=sys.stderr)))(warning)
    return None


def lines(b):
    m = b.get("main") or {}
    out = [f"CI BOARD {b.get('slug', '?')}: main {m.get('state', 'unknown')} at {m.get('sha', '')[:12]}"
           + (f" (failed: {', '.join(m['failed'])})" if m.get("failed") else "")
           + (f"; board {b.get('age')} s old" if b.get("age") is not None else "")]
    for n, p in sorted((b.get("prs") or {}).items(), key=lambda kv: int(kv[0])):
        out.append(f"  PR {n:>5}  {p.get('state', '?'):<8} {p.get('merge') or '':<9} {p.get('branch', '')}")
    if b.get("error"):
        out.append(f"  (GitHub did not answer: {b['error']})")
    return out


def main(argv=None, prog="fieldkit ship watch"):
    import argparse
    ap = argparse.ArgumentParser(prog=prog, description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    b = board(_slug(a.repo))
    if a.json:
        print(json.dumps(b, indent=1))
    else:
        print("\n".join(lines(b)))
        m = (b.get("main") or {}).get("state")
        print("NEXT: " + ("main is red: fix main first (a branch named fix/main-*)" if m == "red" else "none"))
    return 3 if (b.get("main") or {}).get("state") == "red" else 0
