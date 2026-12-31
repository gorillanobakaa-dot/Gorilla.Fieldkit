# Version: 1.2.1 · updated 26-11-23-18-00
"""The merge train: a PR is merged only when its session declared it final, one at a time, never red (part 2).

    fieldkit ship ready PR [--pending TEXT | --withdraw]
                                    the session declares its PR final: label fieldkit-ready + a marker comment with
                                    the head sha. Refused while this checkout has unpushed or uncommitted work, a merge
                                    in progress, or a commit still inside the pre-commit hook. --pending: "one more
                                    commit is coming" (the train will not merge it); --withdraw: not final any more
    fieldkit ship train [--dry-run] [--only PR ...] [--max-wait MIN]
                                    merge the ready PRs one at a time: dependencies first, each brought up to date with
                                    main (GitHub's update-branch, or here with generated files regenerated and cards
                                    merged entry by entry), CI awaited, merged with gh pr merge --merge
                                    --match-head-commit <the declared head or one the train made>. Resumable: the state
                                    file says where it stopped. --dry-run reads only and shows the order.
    fieldkit ship overlap [--files F ...]   before work starts / at PR open: open PRs and live stations on the same files
    fieldkit ship freeze --reason TEXT [--checkout PATH] | unfreeze
                                    a checkout that must not move (an elevated goal runs from it): the train records
                                    "ff pending"; unfreeze fast-forwards it and runs fieldkit parity baseline --set
    fieldkit ship train --modes     the failure modes this protocol closes, each with its check
    fieldkit ship train --doctor    git 2.38+, gh signed in, the mandate, the hook, the merge driver, generated files
    fieldkit ship ci-wait PR [--merge] [--max-wait MIN]
    fieldkit ship ci-wait --main [--sha S]       one wake when main's run of its head (or S) ends; a run the queue
                                                 replaced is followed to the newer run that contains it (G15.15)
                                    one blocking call that returns when the PR head's CI is green or red (the train's
                                    verdict: every check run AND workflow run of the head, never gh's exit code); red
                                    prints the failed jobs' log tail. Run it in the background: one wake when CI ends,
                                    no sleep loops (O4, 2026-10-28: 103 hand-written CI and sleep loops and 210 gh
                                    status polls in 41 VAIO transcripts in one week). --merge: merge on green with
                                    --match-head-commit, then check the PR reads MERGED

Owner, 2026-10-26: "make sure via deterministic tools and checks that problems like these OR SIMILAR or CLOSELY
RELATED does not happen anymore". That day #126 was merged on green CI at 18:51 while its session still had a commit
in its pre-commit hook, and #124 went CONFLICTING twice as main moved, each time costing a local merge and a full suite.

Never: force-push, rebase, merge red, merge a head nobody declared, push outside the mandate's branches (the pushes
go through fieldkit ship push and the repository's pre-push gate). Every step is logged to the state file in the
clone's git folder (<git common dir>/fieldkit/train.json). Exit 0 done, 3 something refused or left (with why), 2 bad
input.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
from fieldkit import proc as fkproc
import sys
import time
from pathlib import Path

from ..core import ghhidden
from ..github import replaced
from . import emit
from . import mergeproof as mp
from . import planonly, slowpart, strikes

LABEL = "fieldkit-ready"
MARK = re.compile(r"<!-- fieldkit-(ready|not-ready) (\{.*?\}) -->")
HOOK_FRESH_S = 2 * 3600            # a pre-commit marker younger than this is a commit still in the hook
OLD_MARK_S = 3600                  # a marker without its checkout (an older hook) counts only this long
STALE_H = 24
# 2026-11-23: main CI 45229122266 went red twice on "secondary rate limit ... scraping (HTTP 403)" from
# actions/runs?head_sha= (three e2e jobs at once, one call per open PR). That is GitHub saying "slow down", not
# an answer: wait and ask again, at most len(RATE_WAITS) times; every other error still fails at once.
RATE_LIMITED = re.compile(r"secondary rate limit|API rate limit exceeded|abuse detection|scraping GitHub|HTTP 429",
                          re.I)
RATE_WAITS = (30, 90)
# G19.517 (28 Dec 2026): one dropped connection ("wsarecv: An existing connection was forcibly closed by the remote
# host") ended a background wait on a pull request with exit 3; nobody was woken at the merge. The network's own words:
NET_DOWN = re.compile(r"forcibly closed|connection reset|wsarecv|wsasend|i/o timeout|TLS handshake timeout|"
                      r"no such host|unexpected EOF|connection refused|HTTP 50[234]|connectex|connection attempt failed|"
                      r"failed to respond|dial tcp|network is unreachable", re.I)
TIMED_OUT = re.compile(r"ran out of its \d+ s time limit")
READS = {("pr", "view"), ("pr", "list"), ("pr", "checks"), ("run", "view"), ("run", "list")}
WRITES = ("-X", "--method", "-f", "-F", "--field", "--raw-field", "--input")


def is_read(args):
    """A gh call that changes nothing at GitHub: asking it twice does no harm. A write is never asked again blind."""
    a = [str(x) for x in args]
    return tuple(a[:2]) in READS or (a[:1] == ["api"] and not any(x in WRITES for x in a))


def again_why(args, err):
    """-> why this failed gh call is asked again after a pause ("" = it is not): GitHub's rate limit, or a dropped
    connection on a call that only reads."""
    if RATE_LIMITED.search(err):
        return "rate limit"
    if TIMED_OUT.search(err):
        return "read ran out of its time" if is_read(args) else ""
    return "dropped connection" if NET_DOWN.search(err) and is_read(args) else ""


def read_pr(gh, n):
    """A wait's look at PR `n`: {} when GitHub could not be reached, so the wait looks again at its next interval and
    only its own time limit ends it. Every other error is raised as before."""
    try:
        return gh.pr(n) or {}
    except RuntimeError as e:
        if not NET_DOWN.search(str(e)):
            raise
        print(f"GitHub could not be reached, the wait goes on and looks again: {str(e)[-120:]}", file=sys.stderr)
        return {}

FAILURE_MODES = [
    {"name": "merged-before-final", "happened": "#126 merged on green CI at 18:51 while its session still had a commit "
     "in the pre-commit hook; that commit needed a PR of its own",
     "check": "ready(): refused while a commit is in the hook or anything is unpushed; the train merges only with "
              "--match-head-commit of the declared head (or a head the train made), and re-reads the declaration "
              "just before merging", "tool": "fieldkit ship ready / ship train"},
    {"name": "head-moved-after-ready", "happened": "a push after the declaration would ride along unreviewed",
     "check": "readiness(): head != declared and not made by the train -> not ready; gh refuses a head mismatch too",
     "tool": "fieldkit ship train"},
    {"name": "generated-conflict-on-github", "happened": "#124 CONFLICTING twice, only in tools.yaml and the generated "
     "platform_index.json; GitHub cannot run the local merge driver",
     "check": "predict(): conflicts only in generated/card files -> the train merges main here, regenerates "
              "(generated.yaml, fieldkit drift) and pushes before merging", "tool": "fieldkit ship train / ship update"},
    {"name": "suite-per-merge", "happened": "each merge of main ran the full pre-commit suite again (30-40 min)",
     "check": "mergeproof.hook_decide(): a proven merge of CI-green main into a tested tree runs only the affected "
              "tests (testcost records why); anything else the full suite", "tool": "hooks/pre-commit"},
    {"name": "stale-pr", "happened": "PRs open for days with no session behind them",
     "check": "survey(): not ready and no update for 24 h -> stale", "tool": "fieldkit ship train --dry-run"},
    {"name": "orphaned-by-rotation", "happened": "a session past its rotation line and gone leaves a PR nobody "
     "declared final", "check": "survey(): not ready and no live station (fieldkit zero lease) names its branch -> "
                                "orphan: never merged, a new owner declares it", "tool": "fieldkit ship train --dry-run"},
    {"name": "parallel-edit", "happened": "two PRs editing the same card or file in parallel conflict later",
     "check": "overlap(): open PRs' files and live stations' shared ground against this branch's files, before work "
              "and at PR open", "tool": "fieldkit ship overlap"},
    {"name": "merged-while-frozen", "happened": "main merged while the main checkout is frozen (elevated goal): "
     "it silently falls behind and its parity baseline is stale",
     "check": "after every merge, a frozen checkout gets an ff-pending row; unfreeze fast-forwards it and runs "
              "fieldkit parity baseline --set", "tool": "fieldkit ship freeze / unfreeze"},
    {"name": "stacked-pr-order", "happened": "zero-command set 2 (branched from feat/zero-net) had to wait for #126 "
     "and merge main again", "check": "order(): a PR whose base or history is another PR goes after it, and is "
                                      "retargeted to main once that one merged", "tool": "fieldkit ship train"},
    {"name": "merged-red", "happened": "(never yet) a merge whose CI failed or never ran",
     "check": "wait_green(): only check runs all completed green on the exact head (artefact, not exit code)",
     "tool": "fieldkit ship train"},
    {"name": "merged-while-rerunning", "happened": "#124 (07a5791) was merged by `gh run rerun --failed` then "
     "`gh pr checks --watch --fail-fast && gh pr merge` while the windows re-run was still running",
     "check": "ci_verdict(): every workflow run of the head sha completed, not only its check runs, before green; "
              "never an exit code of gh pr checks", "tool": "fieldkit ship train"},
]


def _git(repo, *a, check=False):
    return mp._git(repo, *a, check=check)


def _ancestor(repo, a, b):
    return bool(a and b) and _git(repo, "merge-base", "--is-ancestor", a, b).returncode == 0


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


# -- GitHub, through gh (a fake in the tests) --------------------------------------------------------------------------
FILES_PAGE = 100                        # files GitHub sends per PR in a list
SNAPSHOT_ENV = "FIELDKIT_GH_SNAPSHOT"   # a folder: read-only gh answers kept once per CI run, shared between jobs


def _snapshot_file(args):
    """The snapshot file of a read-only gh call, or None (no folder set, or the call can change something)."""
    folder = os.environ.get(SNAPSHOT_ENV)
    if not folder or not args:
        return None
    reads = (args[0] == "pr" and len(args) > 1 and args[1] in ("list", "view")) or (
        args[0] == "api" and not {"-X", "--method", "-f", "-F", "--field", "--raw-field", "--input"} & set(args))
    if not reads:
        return None
    import hashlib
    return Path(folder) / (hashlib.sha256("\x00".join(args).encode("utf-8")).hexdigest()[:32] + ".json")


def _snapshot_read(args):
    f = _snapshot_file(args)
    try:
        return f.read_text(encoding="utf-8") if f and f.is_file() else None
    except OSError:
        return None


def _snapshot_write(args, out):
    f = _snapshot_file(args)
    if f:
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(out, encoding="utf-8")
        except OSError:
            pass                                      # a snapshot that cannot be written only costs the next call


# pytest's own line for what a failed test said: `E` and three spaces, four more when the assert has a message or a
# value (`E       AssertionError: ...`). Not its `+  where` lines, and not an `E   ` inside the name of a test.
REASON = re.compile(r"(?:^|\s)E {3,}(?!\+ +(?:where|and) )(\S.*)")
REASONS = 120


def reasons(log_lines, most=REASONS):
    """-> the distinct `E   ...` lines of a failed log, each once, at most `most`, each cut at 300 characters: what the
    failed tests SAID. The tail of a log holds the names of the failed tests; the file a test blames is in these lines
    (2026-12-23, batch PR 2731: the reason named the one bad file of 35 members; `batch.named_members` reads it).
    2026-12-24, batch PR 3123: only three spaces were read, the reason that named the file had seven, and the group
    was split in halves for what its log said."""
    seen = {}
    for x in log_lines or ():
        m = REASON.search(str(x))
        if m:
            seen.setdefault(m.group(1).strip()[:300], None)
    return [f"E   {t}" for t in list(seen)[:most]]


JOB_HEAD, TWO_SYSTEMS = "-- job ", "RED ON TWO SYSTEMS "
JOB_SYSTEM = re.compile(r"^(?:-- job )?[^\t(]*\((?:[^)\t]*[ ,])?(ubuntu|windows|macos)-")


def _job_rows(out):
    """-> [[job id, job name]] of the pages `gh api --paginate --jq` printed; a bare id has no name."""
    rows = [i for page in (out or "").splitlines() if page.strip() for i in json.loads(page)]
    return [i if isinstance(i, list) else [i, ""] for i in rows]


def on_two_systems(log_lines):
    """-> the tests that failed on more than one system in ONE run. That is no accident of a runner: a re-run gives the
    same answer (2026-12-23, batch PR 2922: 27 members waited 12 minutes for a second red the first log had proven)."""
    seen, system = {}, ""
    for x in map(str, log_lines or ()):
        at = JOB_SYSTEM.match(x)
        system = at.group(1) if at else "" if x.startswith(JOB_HEAD) else system
        for t in strikes.failed_tests([x]) if system else ():
            seen.setdefault(t.replace("\\", "/"), set()).add(system)
    return sorted(t for t, on in seen.items() if len(on) > 1)


class GH:
    FIELDS = "number,title,headRefName,baseRefName,headRefOid,labels,isDraft,updatedAt,state,mergeable"

    def __init__(self, repo, run=fkproc.run):
        self.repo, self.run = str(repo), run
        from ..core import sync
        self.slug = sync._slug(repo)

    sleep = staticmethod(time.sleep)

    def _gh(self, *args, timeout=120):
        cached = _snapshot_read(args)
        if cached is not None:
            return 0, cached, ""
        # 2026-12-14: main red (e2e-ship-batch-collect): the CI token was drained (remaining=0) and every call of one
        # run waited out the back-off again (30 + 90 s each), so the command outran its 300 s limit. Once a call has
        # waited the whole back-off and GitHub still says no, the rest of this run asks once and fails at once.
        for wait in ((None,) if getattr(self, "rate_spent", False) else (*RATE_WAITS, None)):
            r = self._call(args, timeout)
            rc, out, err = r.returncode, (r.stdout or ""), (r.stderr or "")
            if rc == 0:
                _snapshot_write(args, out)
            if not rc or wait is None or not again_why(args, err):
                if rc and wait is None and RATE_LIMITED.search(err):
                    self.rate_spent = True
                return rc, out, err
            print(f"gh {again_why(args, err)}: backing off {wait} s before asking again (RATE_WAITS)", file=sys.stderr)   # G19.299: seen, not silent
            self.sleep(wait)                          # GitHub asked us to slow down: back off, then ask again

    def _call(self, args, timeout):
        """One gh run. G19.517 step 4: a run that ran out of its time comes back as a failed call, so again_why asks a
        read again and a write is never asked blind."""
        from ..github import inproc
        known = inproc.answer(args) if self.run is fkproc.run else None      # a round asks by itself, no program (2026-12-31)
        if known is not None:
            return subprocess.CompletedProcess(args, 0, json.dumps(known), "")
        from .ship import ship_env                    # the same credential as every gh call of ship
        try:
            return self.run(["gh", *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                            cwd=self.repo, timeout=timeout, env=ship_env())
        except subprocess.TimeoutExpired:
            return subprocess.CompletedProcess(args, 1, "", f"gh ran out of its {timeout} s time limit")

    def _json(self, *args):
        rc, out, err = self._gh(*args)
        if rc:
            raise RuntimeError(f"gh {' '.join(args[:3])}: {err.strip()[-200:]}")
        return json.loads(out or "null")

    def prs(self):
        return self.keep_files(self._json("pr", "list", "-R", self.slug, "--state", "open", "--limit", "100", "--json",
                                          self.FIELDS + ",files"))

    def keep_files(self, rows):
        """Remember the files of every listed PR: the list call brings them, so files(n) starts no program. 2026-12-23:
        `ship overlap` asked `gh pr view N` once per open PR, 46 calls and 28 s of every push, against 1.1 s for one
        list. A list of 100 files may be cut short by GitHub: that PR is asked alone."""
        self.listed = {p["number"]: [f["path"] for f in p["files"] or []] for p in rows or []
                       if "files" in p and len(p["files"] or []) < FILES_PAGE}
        return rows

    def pr(self, n):
        return self._json("pr", "view", str(n), "-R", self.slug, "--json", self.FIELDS)

    def markers(self, n):
        bodies = self._json("api", "--paginate", f"repos/{self.slug}/issues/{n}/comments", "--jq", "[.[].body]")
        return parse_markers(bodies if isinstance(bodies, list) else [])

    def comment(self, n, body):
        rc, _, err = self._gh("pr", "comment", str(n), "-R", self.slug, "--body", body)
        return rc == 0, err.strip()[-200:]

    def label(self, n, add=True, name=None):
        flag = "--add-label" if add else "--remove-label"
        if name:                                    # the train's own label: it exists, a batch took it off this PR
            rc, _, err = self._gh("pr", "edit", str(n), "-R", self.slug, flag, name)
            return rc == 0, err.strip()[-200:]
        rc, _, err = self._gh("pr", "edit", str(n), "-R", self.slug, flag, LABEL)
        if add and rc != 0:                         # label missing: make it once, then add
            self._gh("label", "create", LABEL, "-R", self.slug, "--color", "0E8A16",
                     "--description", "fieldkit ship ready: the session declared this PR final")
            rc, _, err = self._gh("pr", "edit", str(n), "-R", self.slug, flag, LABEL)
        return rc == 0, err.strip()[-200:]

    def leave(self, n):
        """Not final any more: neither the train's batch nor GitHub's own auto-merge may take it. Only the fieldkit-ready
        label went before, and the next batch merged the PR all the same (2026-12-22: 2474 and 2479, both withdrawn).
        -> (ok, why not). A refused call is judged by what the PR still carries: taking off a label or an auto-merge that
        is not there is no failure (G19.156)."""
        from . import batch
        labels, bad = (LABEL, batch.train_label()), []
        for call in [("edit", "--remove-label", x) for x in labels] + [("merge", "--disable-auto")]:
            rc, _, err = self._gh("pr", call[0], str(n), "-R", self.slug, *call[1:])
            if rc:
                bad.append(err.strip()[-120:] or f"gh pr {call[0]} ended with {rc}")
        if not bad:
            return True, ""
        try:
            now = self._json("pr", "view", str(n), "-R", self.slug, "--json", "labels,autoMergeRequest")
        except (RuntimeError, ValueError) as exc:
            return False, "; ".join([*bad, str(exc)])[:400]
        still = [x["name"] for x in now["labels"] if x["name"] in labels] + ["auto-merge"] * bool(now["autoMergeRequest"])
        return not still, f"still on: {', '.join(still)} ({'; '.join(bad)})"[:400] if still else ""

    def undraft(self, n):
        """A PR declared final is no draft: GitHub refuses to merge one. Nothing changes when it is none."""
        rc, _, err = self._gh("pr", "ready", str(n), "-R", self.slug)
        return rc == 0, err.strip()[-200:]

    def update_branch(self, n, head):
        rc, out, err = self._gh("api", "-X", "PUT", f"repos/{self.slug}/pulls/{n}/update-branch",
                                "-f", f"expected_head_sha={head}")
        return rc == 0, (out + err).strip()[-300:]

    def ci_state(self, sha):
        """-> ("green" | "pending" | "red" | "none", why) from GitHub's check runs for exactly `sha`."""
        try:
            checks = self._ci_pages(f"commits/{sha}/check-runs?per_page=100", "check_runs")
            # A rerun can be in progress while the previous attempt's check runs still read as finished.
            workflows = self._ci_pages(f"actions/runs?head_sha={sha}&per_page=100", "workflow_runs")
        except (RuntimeError, ValueError) as exc:
            return "none", f"CI unreadable (gh): {str(exc)[:160]}"
        return ci_verdict(checks, sha, workflows=workflows, slug=self.slug)

    def finished_checks(self, sha):
        """G19.278: how many check runs of `sha` have finished: the progress of a queued run. None = unreadable."""
        try:
            return sum(1 for c in self._ci_pages(f"commits/{sha}/check-runs?per_page=100", "check_runs")
                       if c.get("completed_at"))
        except (RuntimeError, ValueError):
            return None

    def slow_parts(self, sha, now_ts):
        """G19.484: the unfinished parts of `sha` that run past 3 x the middle of their finished sisters. Unreadable -> []."""
        from fieldkit.method import slowpart
        try:
            return slowpart.slow_parts(self._check_times(sha), now_ts)
        except (RuntimeError, ValueError):
            return []

    def start_copy(self, branch, spec):
        """G19.484 step 2: a run of tests.yml for the one part `spec` ('windows:2') on a fresh machine. The first copy is
        never cancelled. -> True when GitHub took it."""
        rc, _, _ = self._gh("workflow", "run", "tests.yml", "--ref", branch, "-f", f"only_part={spec}")
        return rc == 0

    def _check_times(self, sha):
        rc, out, err = self._gh("api", "--paginate", f"repos/{self.slug}/commits/{sha}/check-runs?per_page=100", "--jq",
                                ".check_runs[] | {name,started_at,completed_at}")
        if rc:
            raise RuntimeError(err.strip())
        return [json.loads(line) for line in out.splitlines() if line]

    def ci_started_after(self, sha, since):
        """True when a CI run for exactly `sha` started after ISO time `since` (main's head commit date): that run
        merged the then-current main, so it tested this combination. Unreadable -> False (fail closed)."""
        try:
            rc, out, _ = self._gh("api", f"repos/{self.slug}/actions/runs?head_sha={sha}&per_page=100", "--jq",
                                  "[.workflow_runs[].created_at] | max")
        except Exception:  # noqa: BLE001
            return False
        out = out.strip().strip('"')
        return not rc and bool(out) and out != "null" and out > since

    def _ci_pages(self, endpoint, key):
        # Emit a JSON object per item. With --paginate, selecting an array would emit a separate array per page.
        rc, out, err = self._gh("api", "--paginate", f"repos/{self.slug}/{endpoint}", "--jq",
                                f".{key}[] | {{name,status,conclusion,completed_at}}")
        if rc:
            raise RuntimeError(err.strip())
        return [json.loads(line) for line in out.splitlines() if line]

    def board(self):
        """G11.23 c: the shared CI board (one poll per computer for every waiter); never raises."""
        from . import ciwatch
        return ciwatch.board(self.slug, run=self.run)

    def wait_checks(self, n, timeout):
        try:
            self._gh("pr", "checks", str(n), "-R", self.slug, "--watch", "--fail-fast", "--interval", "30",
                     timeout=timeout)
        except subprocess.TimeoutExpired:
            pass

    #: how many failed jobs of one run are read one by one when the whole-run log cannot be fetched
    FAILED_JOBS = 12

    def failed_job_logs(self, rid):
        """-> the logs of the failed jobs of run `rid`, each read by itself ("" when none can be read).
        Why (2026-12-22, run 51051233796, 318 jobs): `gh run view RUN --log-failed` fetches the log of the WHOLE run
        and ended twice with "failed to get run log: stream error ... CANCEL", also with --job; the red was then
        "unproven" and no culprit could be named. One job's log is small and is read through the API; gh prints
        nothing for a log with colour codes unless --allow-escape-sequences is given."""
        rc, out, _ = self._gh("api", "--paginate", f"repos/{self.slug}/actions/runs/{rid}/jobs?per_page=30&filter=latest",
                              "--jq", "[.jobs[] | select(.conclusion == \"failure\") | [.id, .name]]")
        ids = _job_rows(out if rc == 0 else "")
        parts, unread = [], [str(i) for i, _ in ids[self.FAILED_JOBS:]]
        for job_id, name in ids[:self.FAILED_JOBS]:
            rc2, log, _ = self._gh("api", "--allow-escape-sequences", f"repos/{self.slug}/actions/jobs/{job_id}/logs")
            if rc2 == 0 and log.strip():
                # colour codes would hide the names from \b matches; the job's name says which system spoke (on_two_systems)
                parts.append(f"{JOB_HEAD}{name}\n" + re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", log))
            else:
                unread.append(str(job_id))
        if parts and unread:              # a slow link or the limit of FAILED_JOBS: say which, never drop them silently
            parts.append(f"({len(unread)} more failed job(s) of run {rid} not read: {', '.join(unread)}; read one with "
                         f"gh api --allow-escape-sequences repos/{self.slug}/actions/jobs/ID/logs)")
        return "\n".join(parts)

    RED_RUN = ("failure", "timed_out", "cancelled")

    def red_runs(self, sha):
        """-> (rc, error, [(run id, conclusion)]): the newest run of each workflow of `sha` that ended red, three at most.
        Why (2026-12-23, run 51398499851, a batch of 31): one job reached its own time limit, GitHub called the whole run
        "cancelled", and the two readers below asked only for "failure": no log ("no failed test id could be read"), no
        re-run ("no failed run to re-run"), 31 pull requests not merged. Only the newest run of a workflow counts: one
        that a later run replaced is cancelled too, and is nobody's red."""
        rc, out, err = self._gh("api", f"repos/{self.slug}/actions/runs?head_sha={sha}&per_page=100", "--jq",
                                "[.workflow_runs[] | {id, workflow_id, run_number, conclusion}]")
        newest = {}
        for run in (json.loads(out or "[]") if rc == 0 else []):
            if run["run_number"] >= newest.get(run["workflow_id"], run)["run_number"]:
                newest[run["workflow_id"]] = run
        return rc, err, [(r["id"], r["conclusion"]) for r in newest.values() if r["conclusion"] in self.RED_RUN][:3]

    def failed_log(self, sha, lines=30):
        """Keep failing pytest IDs alongside the tail, even when aggregate jobs log last."""
        out_lines = []
        for rid, how in self.red_runs(sha)[2]:
            rc2, log, _ = self._gh("run", "view", str(rid), "-R", self.slug, "--log-failed", timeout=300)
            out_lines.append(f"-- run {rid}" + ("" if how == "failure" else
                                                f" (GitHub says {how}: a job stopped by its time limit ends a run so)"))
            if rc2 or not log.strip():
                log = self.failed_job_logs(rid)
            if not log.strip():
                out_lines.append("(log unreadable)")
                continue
            log_lines = log.splitlines()
            tail = log_lines[-lines:]
            omitted = strikes.failed_tests(log_lines) - strikes.failed_tests(tail)
            out_lines.extend(f"FAILED {test_id}" for test_id in sorted(omitted))
            packed = strikes.failed_e2e(log_lines) - strikes.failed_e2e(tail)      # a red script of an e2e pack, by name
            out_lines.extend(f"FAILED-E2E [{check}]" for check in sorted(packed))
            out_lines.extend(TWO_SYSTEMS + t for t in on_two_systems(log_lines))
            out_lines.extend(reasons(log_lines[:-lines]))                          # what the failed tests said, cut away with the rest
            out_lines.extend(tail)
        return out_lines

    def rerun_failed(self, sha):
        """Plan P9: re-run the failed jobs of each failed workflow run of `sha` (gh run rerun ID --failed).
        -> (ok, [run ids], message)."""
        rc, err, runs = self.red_runs(sha)
        if rc:
            return False, [], f"failed runs unreadable (gh): {err.strip()[:160]}"
        ids, bad = [rid for rid, _ in runs], []
        for rid in ids:
            rc2, _, err2 = self._gh("run", "rerun", str(rid), "-R", self.slug, "--failed")
            if rc2:
                bad.append(f"{rid}: {err2.strip()[:120]}")
        return bool(ids) and not bad, ids, "; ".join(bad) or ("no failed run to re-run" if not ids else "")

    def failed_checks(self, sha):
        """-> the names of the check runs of `sha` that failed (empty when unreadable)."""
        return {check["name"] for check in self.check_runs(sha) if check["conclusion"] == "failure"}

    def base_head(self, base="main"):
        """-> the head commit of `base` on GitHub, or ""."""
        from ..github import inproc
        sha = inproc.main_sha(self.slug) if base == "main" and self.run is fkproc.run else ""
        if sha:
            return sha
        rc, out, _ = self._gh("api", f"repos/{self.slug}/commits/{base}", "--jq", ".sha")
        return out.strip() if rc == 0 else ""

    def merge_base(self, base, head):
        """-> the merge base of `head` with `base` on GitHub (main at the same time as the PR), or ""."""
        rc, out, _ = self._gh("api", f"repos/{self.slug}/compare/{base}...{head}", "--jq", ".merge_base_commit.sha")
        return out.strip() if rc == 0 else ""

    def changed_between(self, a, b):
        """-> the files that differ between commits `a` and `b` on GitHub (up to 300), [] when unreadable."""
        rc, out, _ = self._gh("api", f"repos/{self.slug}/compare/{a}...{b}", "--jq", "[.files[].filename]")
        try:
            return json.loads(out) if rc == 0 else []
        except ValueError:
            return []

    def required_checks(self, base="main"):
        """-> the check names the base branch requires, from its rulesets and its branch protection (R17)."""
        from .ship import required_contexts
        got = []
        for path in (f"rules/branches/{base}", f"branches/{base}/protection/required_status_checks"):
            rc, out, _ = self._gh("api", f"repos/{self.slug}/{path}")
            got.append(json.loads(out or "null") if rc == 0 else None)
        return set(required_contexts(*got))

    def check_runs(self, sha):
        """-> [{name, status, conclusion, completed_at}] of the check runs GitHub has registered for exactly `sha`.
        `completed_at` is what `train_takes` counts the wait from: without it the waiter never gave up (G18.100)."""
        try:
            return self._ci_pages(f"commits/{sha}/check-runs?per_page=100", "check_runs")
        except (RuntimeError, ValueError):
            return []

    def behind(self, n):
        """True when GitHub reads the PR as BEHIND its base (the rule wants it up to date before the merge)."""
        return (self._json("pr", "view", str(n), "-R", self.slug, "--json", "mergeStateStatus") or {}
                ).get("mergeStateStatus") == "BEHIND"

    def merge(self, n, head):
        rc, out, err = self._gh("pr", "merge", str(n), "-R", self.slug, "--merge", "--match-head-commit", head)
        return rc == 0, (out + err).strip()[-300:]

    def queue_on(self, base="main"):
        """True when the base branch has a merge-queue rule (rulesets reaching it, G12.2)."""
        rc, out, _ = self._gh("api", f"repos/{self.slug}/rules/branches/{base}")
        try:
            return rc == 0 and any(r.get("type") == "merge_queue" for r in json.loads(out or "[]"))
        except (ValueError, AttributeError):
            return False

    def enqueue(self, n, head):
        """Put the PR into the merge queue (auto-merge on a queued base joins the queue). -> (ok, message)."""
        rc, out, err = self._gh("pr", "merge", str(n), "-R", self.slug, "--merge", "--auto", "--match-head-commit", head)
        return rc == 0, (out + err).strip()[-300:]

    def files(self, n):
        if n in getattr(self, "listed", {}):
            return list(self.listed[n])
        return [f["path"] for f in (self._json("pr", "view", str(n), "-R", self.slug, "--json", "files")
                                    or {}).get("files") or []]

    def messages(self, n):
        """Every commit message of PR `n` as one text: where an owner's yes is cited (`Owner-approved: inbox N`)."""
        rows = (self._json("pr", "view", str(n), "-R", self.slug, "--json", "commits") or {}).get("commits") or []
        return "\n".join(f"{c.get('messageHeadline') or ''}\n{c.get('messageBody') or ''}" for c in rows)

    def retarget(self, n, base):
        rc, _, err = self._gh("pr", "edit", str(n), "-R", self.slug, "--base", base)
        return rc == 0, err.strip()[-200:]


NEED_OS = ("windows", "ubuntu")


#: The start of the reason of a red that proves no fault: jobs were cancelled and none failed.
CUT = "CI was cancelled for"


def red_word(runs):
    """CUT when a job was cancelled and no job failed by itself. The summary check of a system, "test (ubuntu-latest)",
    fails whenever a job below it did not pass, so it says nothing here. 2026-12-24: a run stopped by hand read as red,
    and a paid repair job was started for a pull request with no fault."""
    ends = [x["conclusion"] for x in runs if x["status"] == "completed" and not x["name"].startswith("test (")]
    cut = "cancelled" in ends and all(c in ("success", "skipped", "neutral", "cancelled") for c in ends)
    return CUT if cut else "CI failed for"


def ci_verdict(runs, sha, need=NEED_OS, workflows=(), slug=""):
    if not runs:
        return "none", f"no CI run for {sha[:10]} yet"
    runs, workflows = slowpart.settle(runs, workflows)
    rerun = [w["name"] for w in workflows or () if w.get("status") != "completed"]
    if rerun:
        return "pending", f"workflow run(s) not finished for {sha[:10]} (a re-run?): {', '.join(rerun[:3])}"
    red = [x["name"] for x in runs if x["status"] == "completed" and x["conclusion"] not in ("success", "skipped",
                                                                                              "neutral")]
    if red:
        return "red", f"{red_word(runs)} {sha[:10]}: {', '.join(red[:4])}"
    if any(x["status"] != "completed" for x in runs):
        return "pending", f"CI running for {sha[:10]}"
    from ..core import sync                          # P14 (I-11): a repository's own job names, as data
    missing = sync.missing_os(runs, need, slug)
    if missing:
        return "pending", f"CI for {sha[:10]} has no {', '.join(missing)} job yet"
    return "green", f"CI green for {sha[:10]} ({len(runs)} check runs)"


def parse_markers(bodies):
    out = []
    for b in bodies:
        for kind, data in MARK.findall(b or ""):
            try:
                out.append(dict(json.loads(data), kind=kind))
            except ValueError:
                continue
    return out


def marker(kind, **data):
    data = dict(data, at=_now())
    head = f"fieldkit ship ready: {data['sha']}" if kind == "ready" else \
        f"fieldkit ship ready: NOT final ({data.get('why', 'withdrawn')})"
    return f"{head}\n\n<!-- fieldkit-{kind} {json.dumps(data, sort_keys=True)} -->"


# -- the session's declaration -----------------------------------------------------------------------------------------
def hook_running(repo, now=None):
    """Commits still inside the pre-commit hook in this clone (hooks/pre-commit writes the marker)."""
    now = now or time.time()
    top = _git(repo, "rev-parse", "--show-toplevel").stdout.strip()
    out = []
    for p in mp.common_dir(repo).glob("pre-commit.running.*"):
        age = now - p.stat().st_mtime
        parts = p.read_text(encoding="utf-8", errors="replace").strip().split(" ", 2)
        if len(parts) == 3:                              # date time checkout: only this checkout's hook counts
            if parts[2] == top and age < HOOK_FRESH_S:
                out.append(p.name)
        elif age < OLD_MARK_S:                          # an older hook wrote no checkout: any clone-wide, while young
            out.append(p.name)
    return out


def _pushed_file(repo):
    return mp.state_dir(repo) / "pushed-heads.json"


def record_pushed(repo, branch, sha):
    f = _pushed_file(repo)
    try:
        d = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    except ValueError:
        d = {}
    d[branch] = sha
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d), encoding="utf-8")


def pushed_head(repo, branch):
    try:
        return json.loads(_pushed_file(repo).read_text(encoding="utf-8")).get(branch)
    except (OSError, ValueError):
        return None


def _was_on_train(gh, n):
    """-> True / False from the last "not final" comment, None when the comments could not be read (G19.185)."""
    try:
        back = [m for m in gh.markers(n) if m["kind"] == "not-ready"]
    except Exception:  # noqa: BLE001 - a failed read never blocks a declaration; _final says it instead
        return None
    return bool(back and back[-1].get("train"))


def _final(n, gh, rep, next_, on_train=False):
    """The label and the end of the draft state, together: a declared draft waited for ever (2026-12-22, PR 2368).
    `on_train`: the caller just put it on the merge train (ship push --auto), so nothing is read back."""
    gh.label(n, add=True)
    was = False if on_train else _was_on_train(gh, n)
    if was:                                         # "one more commit" took it off the train: final again puts it back
        from . import batch
        ok, err = gh.label(n, add=True, name=batch.train_label())
        if not ok:
            return dict(rep, ok=False, state="not-on-train", error=err or "the train label was refused",
                        next=f"it would wait for ever: fieldkit ship ready {n} again, or fieldkit ship push --auto")
    if was is None:
        next_ += "; its comments could not be read: if it was on the merge train, fieldkit ship push --auto puts it back"
    ok, err = gh.undraft(n)
    if not ok:
        return dict(rep, ok=False, state="still-draft", error=err or "gh pr ready failed",
                    next=f"GitHub merges no draft: gh pr ready {n}, then fieldkit ship ready {n}")
    return dict(rep, ok=True, state="declared", next=next_)


def declare(repo, n, gh, sha, rep, on_train=False):
    """Write the final declaration for exactly sha (comment + label)."""
    ok, err = gh.comment(n, marker("ready", sha=sha, by=_who()))
    if not ok:
        return dict(rep, ok=False, state="refused", error=err, next="the declaration was not written")
    return _final(n, gh, rep, f"the train merges exactly {sha[:10]}; any later push withdraws it until you declare again",
                  on_train=on_train)


def _not_final(n, gh, rep, why, train=False):
    """The comment and the labels, both tried; a refusal of either is carried up, never read as done (G19.156).
    `train`: the PR was on the merge train; the comment keeps that, so the next declaration puts it back (G19.185)."""
    note = marker("not-ready", sha=rep["head"], why=why, by=_who(), **({"train": True} if train else {}))
    said, left = gh.comment(n, note), gh.leave(n)
    bad = [err or "refused" for ok, err in (said, left) if not ok]
    if bad:
        return dict(rep, ok=False, state="refused", error="; ".join(bad), next="it may still be merged: run it again")
    return dict(rep, ok=True, state="not-final", why=why, next=f"declare it again when it is final: fieldkit ship ready {n}")


def _set_aside(n, gh, rep, pr, pending):
    """--pending TEXT (one more commit: it goes back on the train later) or --withdraw (pending None: it does not)."""
    from . import batch
    return _not_final(n, gh, rep, pending or "withdrawn", train=pending is not None and batch.in_train(pr))


def ready(repo, n, gh, pending=None, withdraw=False, remote=False):
    pr = gh.pr(n)
    rep = {"pr": n, "branch": pr["headRefName"], "head": pr["headRefOid"]}
    if pr.get("state", "OPEN") != "OPEN":
        return dict(rep, ok=False, state="not-open", next="only an open PR can be declared")
    if pending is not None or withdraw:
        return _set_aside(n, gh, rep, pr, pending)
    if remote:                    # G15.46 item 6: the keeper declares a PR whose job ended done, from any checkout
        ok, err = gh.comment(n, marker("ready", sha=pr["headRefOid"], by=_who()))
        if not ok:
            return dict(rep, ok=False, state="refused", error=err, next="the declaration was not written")
        return _final(n, gh, rep, f"the train merges exactly {pr['headRefOid'][:10]}")
    branch = _git(repo, "branch", "--show-current").stdout.strip()
    if branch != pr["headRefName"] and pushed_head(repo, pr["headRefName"]) == pr["headRefOid"]:
        # a finished job has no checkout any more: the SHA that `ship push` recorded is the proof
        return declare(repo, n, gh, pr["headRefOid"], rep)
    if branch != pr["headRefName"]:
        return dict(rep, ok=False, state="wrong-checkout",
                    next=f"declare it from the session's own checkout of {pr['headRefName']} (here: {branch or '-'})")
    head = mp.rev(repo, "HEAD")
    gitdir = Path(_git(repo, "rev-parse", "--absolute-git-dir").stdout.strip())
    problems = []
    if head != pr["headRefOid"]:
        problems.append(f"HEAD {head[:10]} is not the PR head {pr['headRefOid'][:10]}: push first (fieldkit ship push)")
    if _git(repo, "status", "--porcelain", "--untracked-files=no").stdout.strip():
        problems.append("uncommitted changes")
    if (gitdir / "MERGE_HEAD").exists():
        problems.append("a merge is in progress")
    busy = hook_running(repo)
    if busy:
        problems.append(f"a commit is still in the pre-commit hook ({', '.join(busy)}): wait for it "
                        "(hooks/wait-for-hook.sh), push it, then declare")
    if problems:
        return dict(rep, ok=False, state="not-final", error="; ".join(problems), next="nothing was declared")
    return declare(repo, n, gh, head, rep)


def ready_known(n, gh, pr):
    """G19.508: the keeper's declaration from the round's list row of PR n: no `gh pr view` per pull request.
    The comment names the head of that row, so a head that moved since is never declared."""
    rep = {"pr": n, "branch": pr["headRefName"], "head": pr["headRefOid"]}
    ok, err = gh.comment(n, marker("ready", sha=pr["headRefOid"], by=_who()))
    if not ok:
        return dict(rep, ok=False, state="refused", error=err, next="the declaration was not written")
    return _final(n, gh, rep, f"the train merges exactly {pr['headRefOid'][:10]}")


def _who():
    """Goes into a PUBLIC comment: never the computer's name (121 pull requests carried it by 2026-12-24)."""
    who = os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("FIELDKIT_STATION") or "a command line"
    return who.split("@")[0]


UPDATE_POLLS, UPDATE_POLL_S = 36, 5                 # GitHub's update-branch is asynchronous: up to 3 min


def readiness(pr, marks, made=()):
    """-> (ready, declared sha or None, why). `made`: heads the train itself produced from the declared head."""
    labels = [x.get("name") for x in pr.get("labels") or []]
    last = marks[-1] if marks else None
    if pr.get("isDraft"):
        return False, None, "draft"
    if last and last["kind"] != "ready":
        return False, None, f"pending: {last.get('why', '')}"
    if not last or LABEL not in labels:
        return False, None, "not declared final (fieldkit ship ready)"
    declared, head = last.get("sha"), pr["headRefOid"]
    if head == declared:
        return True, declared, f"declared {declared[:10]}"
    if head in made:
        return True, declared, f"declared {declared[:10]}; brought up to date by the train ({head[:10]})"
    return False, declared, (f"head moved after the declaration ({declared[:10]} -> {head[:10]}): the session "
                             "declares again")


# -- order and what each PR needs --------------------------------------------------------------------------------------
def order(repo, prs, base="main"):
    """Dependencies first, then by number: B after A when B's base is A's branch, or A's head (not on main) is in B's
    history. -> (ordered list, {number: [numbers it waits for]})."""
    base_ref = mp.rev(repo, f"refs/remotes/origin/{base}")
    by = {p["number"]: p for p in prs}
    deps = {n: set() for n in by}
    for a in by.values():
        for b in by.values():
            if a is b:
                continue
            if b.get("baseRefName") == a["headRefName"] or (
                    a["headRefOid"] != b["headRefOid"] and _ancestor(repo, a["headRefOid"], b["headRefOid"])
                    and not _ancestor(repo, a["headRefOid"], base_ref)):
                deps[b["number"]].add(a["number"])
    out, left = [], dict(deps)
    while left:
        free = sorted(n for n, d in left.items() if not (d & set(left)))
        if not free:                                    # a cycle: equal heads; keep the number order, said in `why`
            free = [min(left)]
        out.append(by[free[0]])
        left.pop(free[0])
    return out, {n: sorted(d) for n, d in deps.items()}


def predict(repo, head, base="main", gens=None):
    """-> (need, paths): up-to-date | update-api (GitHub merges it) | update-local (generated/card files: merged here)
    | conflict (a real one: the session resolves it)."""
    base_ref = mp.rev(repo, f"refs/remotes/origin/{base}")
    if _ancestor(repo, base_ref, head):
        return "up-to-date", []
    gens = mp.generators(repo) if gens is None else gens
    r = _git(repo, "merge-tree", "--write-tree", "--name-only", "--no-messages", base_ref, head)
    if r.returncode not in (0, 1):
        return "conflict", [f"git merge-tree failed: {r.stderr.strip()[:200]}"]
    paths = [x for x in r.stdout.splitlines()[1:] if x.strip()]
    if r.returncode == 1:
        return ("update-local" if all(p in gens or mp.driven(p) for p in paths) else "conflict"), paths
    mb = _git(repo, "merge-base", base_ref, head).stdout.strip()
    both = set(_git(repo, "diff", "--name-only", mb, base_ref).stdout.split()) & \
        set(_git(repo, "diff", "--name-only", mb, head).stdout.split())
    if both & set(gens):                     # a text merge of a generated file can be clean and still wrong
        return "update-local", sorted(both & set(gens))
    return "update-api", []


# -- the other failure modes -------------------------------------------------------------------------------------------
def live_stations(now=None):
    """[(station, sitrep)] whose fieldkit zero lease is alive; None when no net file exists (liveness unknown)."""
    try:
        from ..zero import net
        p = net.coord() / "net-stations.json"
        if not p.is_file():
            return None
        st = net.load_stations()["stations"]
    except Exception:  # noqa: BLE001
        return None
    now = now or time.time()
    return [(s, r.get("sitrep") or {}) for s, r in st.items() if not r.get("off") and r.get("lease_until", 0) > now]


def _age_h(iso, now=None):
    try:
        t = time.mktime(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone
    except (TypeError, ValueError):
        return None
    return ((now or time.time()) - t) / 3600


def survey_flags(pr, is_ready, stations, now=None):
    """stale / orphan for a PR nobody declared final."""
    if is_ready:
        return []
    flags = []
    age = _age_h(pr.get("updatedAt"), now)
    if age is not None and age > STALE_H:
        flags.append(f"stale: no update for {age:.0f} h")
    if stations is not None and not any(pr["headRefName"] in json.dumps(s, ensure_ascii=False) for _, s in stations):
        flags.append("orphan: no live station names its branch (fieldkit zero): a new owner declares it")
    return flags


def overlap(repo, gh, base="main", files=None, prs=None, stations=None):
    """Open PRs and live stations' shared ground touching the same files as this work -> [{who, files}]."""
    if files is None:
        _git(repo, "fetch", "--quiet", "origin", base)
        files = _git(repo, "diff", "--name-only", f"refs/remotes/origin/{base}...HEAD").stdout.split()
    gens = mp.generators(repo)
    mine = {f for f in files if f not in gens and f not in mp.DRIVER_FILES}
    me = _git(repo, "branch", "--show-current").stdout.strip()
    out, told = [], {}                      # told: {branch: files its pull request already reported}
    for pr in (gh.prs() if prs is None else prs):
        if pr["headRefName"] == me:
            continue
        hit = sorted(mine & set(gh.files(pr["number"])))
        if hit:
            told.setdefault(pr["headRefName"], set()).update(hit)
            out.append({"who": f"PR #{pr['number']} ({pr['headRefName']})", "files": hit})
    for s, rep in (live_stations() if stations is None else stations) or []:
        text = str(rep.get("shared") or "")
        hit = sorted(f for f in mine if f in text or Path(f).name in text.split())
        if hit and me not in str(rep.get("branch") or ""):
            out.append({"who": f"station {s}", "files": hit})
    out.extend(folder_overlap(repo, base, mine, told))
    return out


RECENT_S = 24 * 3600                       # ~380 work folders on old hardware: only recently touched ones are read
ARGS_MAX = 20000                           # Windows refuses a command line over 32,767 characters
_NOT_READ = {"n": 0}                       # how many older folders the last call did not read


def _work_folders(repo):
    """Every work folder of this repository: [(path, branch, commit)]."""
    r = _git(repo, "worktree", "list", "--porcelain")
    out, cur = [], {}
    for line in (r.stdout or "").splitlines() + [""]:
        if not line.strip():
            if cur.get("worktree"):
                out.append((cur["worktree"], cur.get("branch", "").replace("refs/heads/", ""), cur.get("HEAD", "")))
            cur = {}
        elif " " in line:
            k, v = line.split(" ", 1)
            cur[k] = v
    return out


def _index_mtime(folder):
    """File time of the folder's git index (one stat); 0 when unreadable."""
    g = Path(folder) / ".git"
    try:
        if g.is_file():                    # a linked work folder: .git holds `gitdir: PATH`
            d = g.read_text(encoding="utf-8").split(":", 1)[1].strip()
            g = Path(d) if os.path.isabs(d) else Path(folder) / d
        return (g / "index").stat().st_mtime
    except (OSError, IndexError, ValueError):
        return 0


def _run(path, *args):
    try:
        r = fkproc.run(["git", "-C", path, *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    except OSError:
        return None
    return r.stdout if r.returncode == 0 else None


def not_read_line():
    """What the last call left out, in one line; [] when every folder was read."""
    n = _NOT_READ["n"]
    return [f"{n} older work folders (git index unchanged for {RECENT_S // 3600} h) were not read"] if n else []


def _maybe_edited(repo, folders, mine):
    """The folders whose copy of a `mine` file is not what their commit holds, with ONE git call for all of them (one
    `git status` per folder took 14 to 23 s for 100 folders, all of it process starts). A copy that differs only by
    line ends is the same. It may name too many (git status then decides); None = git refused: ask every folder."""
    asked = [(path, f, f"{head}:{f}") for _, path, _, head in folders for f in sorted(mine)]
    r = fkproc.run(["git", "-C", str(repo), "cat-file", "--batch-check=%(objectname)"], capture_output=True,
                   input="".join(name + "\n" for *_, name in asked).encode("utf-8"))
    said = r.stdout.decode("utf-8", "replace").splitlines()
    if r.returncode or len(said) != len(asked):
        return None
    out = set()
    for (path, f, _), line in zip(asked, said):
        try:
            data = (Path(path) / f).read_bytes()
        except OSError:
            data = None
        if data is None:
            same = line.endswith(" missing")
        else:
            same = any(hashlib.sha1(b"blob %d\0" % len(d) + d, usedforsecurity=False).hexdigest() == line
                       for d in (data, data.replace(b"\r\n", b"\n")))
        if not same:
            out.add(path)
    return out


def _heads_touching(repo, base, heads, only):
    """The commits of `heads` that carry a change of these files origin/BASE lacks, in two git calls for all folders
    (with or without a branch). It may name too many (git diff then decides); None = not known: ask every folder."""
    heads = sorted({h for h in heads if h.strip("0")})
    if not heads:
        return set()
    if sum(len(h) + 1 for h in heads) > ARGS_MAX // 2:
        return None
    ask = ("--literal-pathspecs", "rev-list", "--ignore-missing")
    touching = _run(repo, *ask, "--full-history", *heads, "--not", f"origin/{base}", *only)
    tree = _run(repo, *ask, "--parents", *heads, "--not", f"origin/{base}") if touching else touching
    if touching is None or tree is None:
        return None
    touching = set(touching.split())
    parents = {c: rest for c, *rest in (line.split() for line in tree.splitlines())}
    out = set()
    for head in heads:
        todo, met = [head], set()
        while todo:
            c = todo.pop()
            if c in touching:
                out.add(head)
                break
            if c not in met:
                met.add(c)
                todo.extend(parents.get(c, ()))
    return out


def folder_overlap(repo, base, mine, told=None, now=None):
    """Other work folders of this repository whose uncommitted or unpushed changes touch `mine` -> [{who, files}].
    `told` = {branch: files its pull request already reported}: only those files are left out, so an edit made after
    the push is still seen. git is asked about `mine` alone, and only in a folder whose copy differs.
    A folder git cannot read is skipped. G17.90: work that is not pushed is invisible to the pull-request list."""
    _NOT_READ["n"] = 0
    if not mine:
        return []
    now = now or time.time()
    try:
        here = os.path.normcase(os.path.realpath(_git(repo, "rev-parse", "--show-toplevel").stdout.strip() or str(repo)))
        folders = _work_folders(repo)
    except Exception:  # noqa: BLE001
        return []
    cands = []
    for path, branch, head in folders:
        if os.path.normcase(os.path.realpath(path)) == here:
            continue
        cands.append((_index_mtime(path), path, branch, head))
    fresh = sorted((c for c in cands if c[0] and now - c[0] < RECENT_S), reverse=True)
    broken = [c for c in cands if not c[0]]          # no readable index: still try once (cheap), it may be a bare state
    _NOT_READ["n"] = len(cands) - len(fresh) - len(broken)
    only = ["--", *sorted(mine)] if sum(len(f) + 3 for f in mine) < ARGS_MAX else []
    ahead = _heads_touching(repo, base, [c[3] for c in fresh + broken], only) if only else None
    edited = _maybe_edited(repo, fresh + broken, mine) if only else None
    out = []
    for _, path, branch, head in fresh + broken:
        st = ""
        if edited is None or path in edited:
            # --no-optional-locks: never take the other session's index lock or change the file time read above
            st = _run(path, "--no-optional-locks", "--literal-pathspecs", "status", "--porcelain",
                      "--untracked-files=all", "--no-renames", "-z", *only)
        if st is None:
            continue
        files = {e[3:] for e in st.split("\0") if len(e) > 3}
        if ahead is None or head in ahead:
            files.update((_run(path, "--literal-pathspecs", "diff", "--name-only", "--no-renames", "-z",
                               f"origin/{base}...HEAD", *only) or "").split("\0"))
        hit = sorted((mine & files) - set((told or {}).get(branch, ())))
        if hit:
            out.append({"who": f"work folder {path} (branch {branch or 'detached'})", "files": hit})
    return out


# -- frozen checkouts --------------------------------------------------------------------------------------------------
def _frozen_file(repo):
    return mp.state_dir(repo) / "frozen.json"


def main_checkout(repo):
    line = _git(repo, "worktree", "list", "--porcelain").stdout.splitlines()
    return line[0].split(" ", 1)[1] if line and line[0].startswith("worktree ") else str(repo)


def freeze(repo, reason, checkout=None):
    f = _frozen_file(repo)
    rows = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else []
    co = str(Path(checkout or main_checkout(repo)))
    rows = [r for r in rows if r["checkout"] != co] + [{"checkout": co, "reason": reason, "since": _now(),
                                                         "head": mp.rev(co, "HEAD")}]
    f.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return {"ok": True, "state": "frozen", "checkout": co, "next": "the train records ff-pending for it; "
                                                                   "fieldkit ship unfreeze when the goal ended"}


def frozen(repo):
    f = _frozen_file(repo)
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else []


def unfreeze(repo, base="main", checkout=None, run=fkproc.run):
    rows = frozen(repo)
    co = str(Path(checkout or main_checkout(repo)))
    if not any(r["checkout"] == co for r in rows):
        return {"ok": False, "state": "not-frozen", "checkout": co, "next": "nothing to do"}
    _git(co, "fetch", "--quiet", "origin", base)
    rep = {"checkout": co}
    if _git(co, "branch", "--show-current").stdout.strip() != base or \
            _git(co, "status", "--porcelain", "--untracked-files=no").stdout.strip():
        return dict(rep, ok=False, state="not-on-clean-base", next=f"the checkout is not a clean {base}: look first")
    from ..core import checkout_hold        # P29: a running build holds this checkout
    held = checkout_hold.busy(co)
    if held:
        return dict(rep, ok=False, state="held-by-build", why=held, next="unfreeze again when the build ends")
    m = _git(co, "merge", "--ff-only", f"refs/remotes/origin/{base}")
    if m.returncode:
        return dict(rep, ok=False, state="not-fast-forward", error=m.stderr.strip()[-200:], next="nothing moved")
    p = run([sys.executable, "-m", "fieldkit", "parity", "baseline", "--set"], cwd=co, capture_output=True, text=True)
    _frozen_file(repo).write_text(json.dumps([r for r in rows if r["checkout"] != co], indent=1), encoding="utf-8")
    st = load_state(repo)
    st["ff_pending"] = [x for x in st.get("ff_pending", []) if x["checkout"] != co]
    save_state(repo, st)
    return dict(rep, ok=p.returncode == 0, state="unfrozen", head=mp.rev(co, "HEAD"),
                parity=(p.stdout or p.stderr or "").strip()[-200:],
                next="" if p.returncode == 0 else "fieldkit parity baseline --set failed: run it by hand")


# -- state -------------------------------------------------------------------------------------------------------------
def _state_file(repo):
    return mp.state_dir(repo) / "train.json"


def load_state(repo):
    f = _state_file(repo)
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    except ValueError:
        return {}


def save_state(repo, st):
    f = _state_file(repo)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, f)


def _log(repo, st, n, what, **kw):
    row = dict({"t": _now(), "pr": n, "what": what}, **kw)
    if what in ("refused", "not-ready"):
        from .. import refusals                  # a refusal repeated becomes a defect row (plan R14)
        refusals.record("train", f"{what}: {kw.get('why', '')}")
    st.setdefault("log", []).append(row)
    save_state(repo, st)
    return row


# -- the train ---------------------------------------------------------------------------------------------------------
def _may_update(repo, branch):
    """Pushing to `branch` (an update of the PR from main) is inside the mandate's push patterns -> (ok, why)."""
    try:
        from ..mandate import gate, mandate as M, proofs
        name, _ = proofs.where(repo)
        p, m, cfg = gate._mandate_for(name)
        if p is None:
            return False, f"no mandate: {cfg}"
        return M.branch_ok(cfg, branch)
    except Exception as e:  # noqa: BLE001 - a broken mandate never opens anything
        return False, f"the mandate could not be read ({e})"


def _mandate(action, **kw):
    from .ship import _mandate as m
    return m(action, **kw)


def clone_for(repo, purpose="train-clone"):
    """The train's own clone (in the clone's git folder): there a PR branch can be checked out even while the
    session's worktree has it. Pushes go through its hooks (core.hooksPath hooks) and fieldkit ship push."""
    work = mp.state_dir(repo) / purpose
    url = _git(repo, "remote", "get-url", "origin").stdout.strip()
    if not (work / ".git").is_dir():
        r = fkproc.run(["git", "clone", "--quiet", "--no-checkout", str(mp.common_dir(repo)), str(work)],
                           capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"git clone: {r.stderr.strip()[-200:]}")
    _git(work, "remote", "set-url", "origin", url, check=True)
    hooks = _git(repo, "config", "--get", "core.hooksPath").stdout.strip()
    if hooks:
        _git(work, "config", "core.hooksPath", hooks)
    for t in _git(repo, "config", "--get-all", "fieldkit.trailer").stdout.splitlines():
        _git(work, "config", "--add", "fieldkit.trailer", t)
    _git(work, "fetch", "--quiet", "origin", check=True)
    return work


def _local_update(repo, branch, base, gens, ci, push):
    work = clone_for(repo)
    if _git(work, "status", "--porcelain").stdout.strip() or (Path(work) / ".git" / "MERGE_HEAD").exists():
        _git(work, "merge", "--abort")
        _git(work, "reset", "--hard", "--quiet")       # the train's own clone: a crash left it half-merged
    _git(work, "checkout", "--quiet", "-B", branch, f"refs/remotes/origin/{branch}", check=True)
    r = mp.update(work, base, gens=gens, ci=ci, fetch=False)
    if not r.get("ok") or r["state"] == "up-to-date":
        return r
    pr_ = push(work, base)
    if not pr_.get("ok") or not pr_.get("pushed"):
        return dict(r, ok=False, state="push-refused", error=pr_.get("error") or pr_.get("state"),
                    next=pr_.get("next", "nothing was forced"))
    return dict(r, head=mp.rev(work, "HEAD"))


# 2026-11-22: 60 s chunks re-spawned ci_state (2 gh) + pr (1 gh) + checks (1 gh) every ~90 s per waiting PR; with
# several sessions waiting that was ~40 console hosts per 2 min. `gh pr checks --watch` polls inside ONE process and
# exits as soon as the checks finish, so a long chunk costs nothing in latency and cuts the starts ~4x.
WATCH_CHUNK_S = 300


#: how long a PR head may show no CI run at all before the wait stops and says so (GitHub queues a run in seconds)
NO_CI_GRACE_S = 600


HELD_LOOK_S = 300           # a wait looks for a held job at most this often (two reads of GitHub)


def _held_look(say, look_at, live, clock):
    """-> when to look next; at most every HELD_LOOK_S, and only on the real gh once the wait has begun."""
    if not live or clock() < look_at:
        return look_at
    say()
    return clock() + HELD_LOOK_S


def _say_held(gh, said, head="", run_id=None):
    """G19.230: print the line of each job that turned HELD, once (fieldkit gh why), for a commit or for one run; a
    look never ends the wait."""
    try:
        from ..github import ghcore, why
        ask, what = (why.held_in_run, run_id) if run_id else (why.held_lines, head)
        for line in ask(ghcore.reader(), gh.slug, what, said, root=gh.repo):
            print(line, file=sys.stderr)
    except Exception:  # noqa: BLE001
        pass


def _stuck(pr, n, state, head, since, clock):
    """The verdict of a wait that can never go green: 'conflict' (GitHub starts no CI on it) or 'no-ci' (no run after
    the grace). None while the wait may still go on."""
    if pr.get("mergeable") == "CONFLICTING":
        return "conflict", f"PR #{n} conflicts with its base: GitHub starts no CI on it"
    if state == "none" and clock() - since >= NO_CI_GRACE_S:
        return "no-ci", f"no CI run for {head[:10]} after {NO_CI_GRACE_S // 60} minutes"
    return None


def _pr_now(gh, n):
    """A read of PR n for a wait: the look that asks again on a dropped connection, else the plain read."""
    return read_pr(gh, n) or gh.pr(n)


def _look(gh, n, end, clock, sleep):
    """The wait's read of PR n: looked at again each pause while GitHub is not reached; None at the wait's own limit."""
    while True:
        pr = read_pr(gh, n)
        if pr:
            return pr
        if end - clock() <= 0:
            return None
        sleep(max(0, min(30, end - clock())))


def wait_green(gh, n, head, max_wait_s, sleep=time.sleep, clock=time.monotonic):
    """-> (state, why). Besides green/red/pending/pr-changed it stops AT ONCE with "conflict" when GitHub reads the PR
    as CONFLICTING (no CI ever starts on it), and with "no-ci" when no run exists for the head after NO_CI_GRACE_S.
    Mistake zero.stuck-command-as-watcher (2026-12-20): a wait sat 40 minutes on a conflicting PR with zero checks."""
    start = clock()
    end = start + max_wait_s
    waited = False
    # G11.23 c: the shared board says "still running" for free; only the real gh (a fake run keeps the old path)
    shared = gh.board if hasattr(gh, "board") and getattr(gh, "run", None) is fkproc.run else None
    said, look_at = set(), start + HELD_LOOK_S
    while True:
        if shared is not None and waited:
            look_at = _held_look(lambda: _say_held(gh, said, head=head), look_at, True, clock)     # G19.230
            from . import ciwatch
            if ciwatch.pr_hint(shared(), n, head) == "pending":
                if end - clock() <= 0:
                    return "pending", "the board still reads the checks as running"
                sleep(max(0, min(ciwatch.TTL_S, end - clock())))
                continue
        state, why = gh.ci_state(head)
        pr = _look(gh, n, end, clock, sleep)            # G19.517: GitHub not reached: looked at again, until the limit
        if pr is None:
            return "pending", "GitHub could not be reached until the wait's time limit"
        if pr.get("state", "OPEN") != "OPEN" or pr["headRefOid"] != head:
            return "pr-changed", f"PR now reads {pr.get('state')} at {pr['headRefOid'][:10]}"
        state, why = _shared_or(gh, head, pr, state, why)
        if state in ("green", "red", "main-red"):
            return state, why
        stuck = _stuck(pr, n, state, head, start, clock)
        if stuck:
            return stuck
        if waited:
            sleep(max(0, min(30, end - clock())))
        remaining = end - clock()
        if remaining <= 0:
            return state, why
        if shared is None:                              # no board (a fake gh): gh pr checks --watch, as before
            gh.wait_checks(n, timeout=min(WATCH_CHUNK_S, remaining))
        else:
            sleep(max(0, min(30, remaining)))
        waited = True


def _shared_or(gh, head, pr, state, why):
    """G19.530 step 3: a pending wait that main's own failing check already decides -> ("main-red", why), else unchanged."""
    if state != "pending":
        return state, why
    shared = _shared_main_red(gh, head, pr.get("baseRefName") or "main")
    return ("main-red", shared) if shared else (state, why)


def _shared_main_red(gh, head, base):
    """G19.530 step 3: the required checks that fail on BOTH the change's head and main's head, as a why-line, else "".
    A check that cannot be read is no proof: "" (the wait goes on as before)."""
    if not all(hasattr(gh, x) for x in ("required_checks", "failed_checks", "base_head")):
        return ""
    try:
        base_sha = gh.base_head(base)
        if not base_sha or base_sha == head:
            return ""
        both = sorted(set(gh.required_checks(base)) & set(gh.failed_checks(head)) & set(gh.failed_checks(base_sha)))
    except Exception:  # noqa: BLE001 - an unreadable answer is no proof of main's fault
        return ""
    if not both:
        return ""
    return f"{base} fails the same check ({', '.join(both)}) as this change: ended at once, not after the whole run"


def _mains_failure(gh, head, log, base):
    """-> the evidence that the red of `head` is main's own (strikes.mains_failure), "" when it is the branch's or
    main's head cannot be read (fail closed: an unreadable main counts the strike)."""
    try:
        base_sha = gh.base_head(base)
        if not base_sha or base_sha == head:
            return ""
        main_state, _ = gh.ci_state(base_sha)
        if main_state != "red":
            return ""
        return strikes.mains_failure(log, gh.failed_log(base_sha), gh.failed_checks(head), gh.failed_checks(base_sha))
    except Exception:  # noqa: BLE001 - a fake or partial GH: the strike counts
        return ""


def red_stays(gh, head, base):
    """-> why no branch update is bought for `head`, "" when it may be updated. G17.110, read from train.json on
    2026-12-23: of 8 branch updates in one run (a whole PR run each, 36 to 39 machine-minutes), 5 went to PRs whose
    head was red before the update and read red after it, and each moved the head under that PR's repair job.
    A red head is its repair's: a fix pushed to the branch starts CI by itself. The one red an update does repair is
    main's own, since fixed: every failure of the head is also a failure of main at the merge base and main's head
    is green now. Anything unread leaves the PR as it is (nothing is closed, stopped or lost: it only waits)."""
    state, why = gh.ci_state(head)
    if state != "red":
        return ""
    try:
        mb, now = gh.merge_base(base, head), gh.base_head(base)
        if mb and now and mb != head and gh.ci_state(now)[0] == "green" and strikes.mains_failure(
                gh.failed_log(head), gh.failed_log(mb), gh.failed_checks(head), gh.failed_checks(mb)):
            return ""
    except Exception:  # noqa: BLE001 - a fake or partial GH, or GitHub unread: the red stays the repair's
        pass
    return (f"its CI is red at {head[:10]} ({why}): no branch update, a new run of a red head repairs nothing; "
            "the fix is pushed to the branch and starts CI by itself")


def _plan_only_red(gh, n, head):
    """W8: True when every changed path is plan bookkeeping and only test/shard/e2e checks are red (never `coverage`)."""
    try:
        return planonly.is_plan_only(gh.files(n)) and planonly.red_is_skippable(gh.failed_checks(head))
    except Exception:  # noqa: BLE001 - a fake or partial GH: fail closed, the normal rules apply
        return False


def _base_and_job(gh, head, base):
    """-> (the merge base of `head` with `base`, the failed check names joined) for strikes.whose_red; "" when unread."""
    try:
        base_sha = gh.merge_base(base, head)
    except Exception:  # noqa: BLE001 - a fake or partial GH: the base is unread, the red is unproven
        base_sha = ""
    try:
        job = " ".join(sorted(gh.failed_checks(head)))
    except Exception:  # noqa: BLE001
        job = ""
    return base_sha, job


REQUIRED_POLL_S = 15
RERUN_SETTLE_S = 300                                   # longest wait for a re-run to leave red (a time, never a count)
RERUN_POLL_S = 15                                      # first look after a re-run; doubles to 120 s, then until the deadline


def rerun_started(gh, head, sleep, clock, deadline, n=None):
    """G19.299 W120: wait until the re-run has put the head's run back to queued (red left), with a growing pause
    and no typed count: only the caller's deadline ends the wait. -> False when the PR changed (n given)."""
    pause = RERUN_POLL_S
    while True:
        if n is not None:
            cur = gh.pr(n)
            if cur.get("state") != "OPEN" or cur["headRefOid"] != head:
                return False
        if gh.ci_state(head)[0] != "red" or clock() >= deadline:
            return True
        sleep(pause)
        pause = min(120, pause * 2)
NOT_REGISTERED = re.compile(r"required status check|are expected|expected\b.*\bcheck", re.I)


def required_state(required, runs):
    """-> ("ok" | "missing" | "pending" | "red", names): is there a check run named each required name, completed and
    passed? Registration lags a push by seconds to minutes (#295, #315: "2 of 2 required status checks are expected")."""
    by = {}
    for r in runs:
        by.setdefault(r.get("name"), []).append(r)
    missing = sorted(n for n in required if n not in by)
    if missing:
        return "missing", missing
    red = sorted(n for n in required if any(r.get("status") == "completed" and r.get("conclusion") not in
                                            ("success", "neutral", "skipped") for r in by[n]))
    if red:
        return "red", red
    open_ = sorted(n for n in required if not any(r.get("status") == "completed" for r in by[n])
                   or any(r.get("status") != "completed" for r in by[n]))
    return ("pending", open_) if open_ else ("ok", [])


def wait_required(gh, head, base, max_wait_s, sleep=time.sleep, clock=time.monotonic):
    """Wait until a check run exists AND passed on the exact head for every name the base branch requires.
    -> (state, why); state "ok" also when nothing is required or the rules cannot be read (GitHub then decides and a
    refusal is retried by merge_when_registered)."""
    if not hasattr(gh, "required_checks"):
        return "ok", "no rules reader"
    try:
        required = set(gh.required_checks(base))
    except Exception:  # noqa: BLE001 - unreadable rules: the merge itself is the check
        return "ok", "required checks unreadable"
    if not required:
        return "ok", "no required checks"
    end = clock() + max_wait_s
    while True:
        state, names = required_state(required, gh.check_runs(head))
        if state in ("ok", "red") or clock() >= end:
            return state, f"required checks {state}: {', '.join(names) or ', '.join(sorted(required))}"
        sleep(REQUIRED_POLL_S)


def _record_refusal(repo, n, msg):
    """R14: a repeated refusal becomes a defect row. `fieldkit refusals record` when it exists; the train log always."""
    try:
        fkproc.run([sys.executable, "-m", "fieldkit", "refusals", "record", "train", f"PR #{n}: {msg[:200]}"],
                       capture_output=True, text=True, timeout=30)
    except Exception:  # noqa: BLE001 - recording must never block the train
        pass


def catch_up(gh, n, head, max_wait_s, sleep=time.sleep, clock=time.monotonic):
    """The PR is BEHIND its base: update first (GitHub's update-branch), never a merge attempt. -> (new head, "") or
    (head, why) when the update was refused or the new head did not turn up."""
    ok, msg = gh.update_branch(n, head)
    if not ok:
        return head, f"update-branch refused: {msg}"
    for _ in range(UPDATE_POLLS):
        new = gh.pr(n)["headRefOid"]
        if new != head:
            return new, ""
        sleep(UPDATE_POLL_S)
    return head, "update-branch accepted but the head never moved"


BASE_MODIFIED = re.compile(r"base branch was modified", re.I)


class merge_lock:
    """G15.46 item 8 (2026-12-16 06:27: ten `ship ci-wait N --merge` at once, eight failed "Base branch was modified").
    One merge at a time per repository, across processes: an OS file lock (msvcrt / fcntl) that dies with its process,
    so no run ever leaves a stale lock. It WAITS, with no limit (a waiter never fails because others are slow)."""
    POLL_S = 0.5

    def __init__(self, slug, sleep=time.sleep, root=None):
        self.slug, self.sleep, self.root = slug, sleep, root

    def _path(self):
        from pathlib import Path as _P
        if self.root is None:
            from ..core import settings
            self.root = settings.state_root() / "state" / "locks"
        _P(self.root).mkdir(parents=True, exist_ok=True)
        return _P(self.root) / ("merge-" + re.sub(r"[^\w.-]", "_", self.slug) + ".lock")

    def __enter__(self):
        self.f = open(self._path(), "a+b")
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    self.f.seek(0)
                    msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self.f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except OSError:
                self.sleep(self.POLL_S)

    def __exit__(self, *a):
        try:
            if os.name == "nt":
                import msvcrt
                self.f.seek(0)
                msvcrt.locking(self.f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.f.fileno(), fcntl.LOCK_UN)
        finally:
            self.f.close()


def set_aside(gh, n):
    """-> why this PR was set aside (`ship ready N --pending TEXT`, or --withdraw), "" when it was not. The newest
    declaration decides; a PR nobody declared was never set aside. 2026-12-26: Zero set PR 3444 aside until a repair was
    on main; 33 minutes later the keeper's `ci-wait --merge` merged it, because only the train read the note (G19.190)."""
    marks = gh.markers(n) if hasattr(gh, "markers") else []
    return (marks[-1].get("why") or "withdrawn") if marks and marks[-1]["kind"] != "ready" else ""


def merge_door(gh, n, head, base, max_wait_s, record=None, sleep=time.sleep, clock=time.monotonic):
    """The door of every direct merge: a PR that was set aside is not merged; any other goes to `merge_when_registered`."""
    aside = set_aside(gh, n)
    if aside:
        return False, f"set aside, so not merged: {aside}. Put it back on the list to merge: fieldkit ship ready {n}"
    return merge_when_registered(gh, n, head, base, max_wait_s, record, sleep, clock)


def merge_when_registered(gh, n, head, base, max_wait_s, record=None, sleep=time.sleep, clock=time.monotonic, tries=3):
    """gh.merge, but only after the required checks exist and passed on `head`; a "required status checks are
    expected" refusal is recorded and retried after the wait. -> (ok, msg)."""
    ok, msg = False, ""
    for _ in range(tries):
        state, why = wait_required(gh, head, base, max_wait_s, sleep, clock)
        if state != "ok":
            return False, why
        with merge_lock(getattr(gh, "slug", "") or "repo", sleep=sleep):
            ok, msg = gh.merge(n, head)
        if BASE_MODIFIED.search(msg or ""):               # G15.46 item 8: another merge moved base a moment ago: once more
            sleep(2)
            continue
        if ok or not NOT_REGISTERED.search(msg or ""):
            return ok, msg
        if record:
            record(n, msg)
        sleep(REQUIRED_POLL_S)
    return ok, msg


def kept_hint(head):
    """G19.535 step 5: the line that sends a reader of a red PR to the kept output of the failed jobs before the run log."""
    return (f"read the kept output FIRST, the run log second: fk gh runs (the run of {head[:9]}), then gh run download RUN "
            "--pattern 'output-*' --pattern 'fieldkit-pytest-*' -D FOLDER; ")


PLAN_GREEN = "plan-only PR: test shards and a red main do not block plan text"


def _plan_only_state(gh, head, pr):
    """G19.547 -> {state, why[, log]} for a plan-only change whose only red is a test check. "green" as W8 says, but
    not when the base branch REQUIRES one of the red checks: GitHub then refuses the merge whatever this tool calls
    it. 2026-12-29 10:51: batch PR 4381 (three plan rows) was called green on a red `test (ubuntu-latest)`, GitHub
    refused the merge, the batch was closed and built again: 17 minutes of tests thrown away. Text cannot break a
    test, so that red is nobody's ("unproven"): the train re-runs the failed jobs once and merges on their green."""
    try:
        need = sorted(set(gh.failed_checks(head)) & set(gh.required_checks(pr.get("baseRefName") or "main")))
    except Exception:  # noqa: BLE001 - a fake or partial GH, or GitHub unread: W8 as before, GitHub still guards the merge
        need = []
    if not need:
        return {"state": "green", "why": PLAN_GREEN}
    return {"state": "unproven", "log": gh.failed_log(head),
            "why": f"plan text cannot break a test, but GitHub requires the red check {', '.join(need)} before a merge: "
                   "not green, and nobody's red"}


NOT_GREEN_NEXT = {
    "unproven": "re-run the failed jobs once (the merge train does it by itself), then ci-wait {n} again",   # what the next step is, by the state a wait ended in (G19.530 step 3: main-red is not this change's fault)
    "main-red": "main is red on the same check: fix main first (fieldkit ci mainred), then ci-wait {n} again",
    "timeout": "CI did not finish in time; run ci-wait again in the background",
}


def ci_wait(gh, n, max_wait_s=3600, merge=False, sleep=time.sleep, clock=time.monotonic, inbox=None, runner=None):
    """O4: wait once for the PR head's CI verdict; on red the failed log tail, on green (with merge) the merge proven by
    the PR's state, not gh's exit code. STRIKES (limit 3, 2026-11-16): only the branch's OWN red is a round; LIMIT rounds
    on one model hand the repair to the next stronger one ("escalate_to"); the branch is parked (state "parked") only past
    the strongest allowed model. An unproven red is never a round. A parked branch is not waited on at all."""
    pr = gh.pr(n)
    head = pr["headRefOid"]
    r = {"pr": n, "branch": pr["headRefName"], "head": head}
    if pr.get("state") != "OPEN":
        return dict(r, ok=pr.get("state") == "MERGED", state=pr.get("state", "?").lower(), why="the PR is not open")
    if strikes.parked_for(r["branch"]):
        return dict(r, ok=False, state="parked", why=strikes.refusal([r["branch"]]),
                    next="parked, go on with the plan")
    deadline = clock() + max_wait_s
    while True:
        state, why = wait_green(gh, n, head, max(0, deadline - clock()), sleep, clock)
        if state != "pr-changed":
            break
        pr = _pr_now(gh, n)
        head = pr["headRefOid"]
        r.update(head=head, branch=pr["headRefName"])
        if pr.get("state") != "OPEN":
            return dict(r, ok=pr.get("state") == "MERGED", state=pr.get("state", "?").lower(), why=why)
        if clock() >= deadline:
            return dict(r, ok=False, state="timeout", why=why, next="the PR changed before the wait budget expired")
    log, reruns = None, []
    while state == "red":                               # P9: the runner's own outage is re-run, never a strike
        log = gh.failed_log(head)
        inf = strikes.infra(log)
        if not inf or not hasattr(gh, "rerun_failed"):
            break
        k = strikes.infra_reruns(r["branch"], head) + 1
        if clock() + strikes.infra_backoff(k) >= deadline:   # G19.299 W126: only the budget ends the re-runs, never a count
            strikes.record_infra(r["branch"], head, f"gave up: {inf}", pr=n, gave_up=True)
            return dict(r, ok=False, state="infra", log=log, reruns=reruns,
                        why=f"runner infrastructure, not counted: {inf} ({k - 1} automatic re-runs used; the wait "
                            f"budget ends before the next one)",
                        next=f"the runner is still down: the same CI locally counts (owner 2026-11-11): "
                             f"fieldkit ship ci-local {n}")
        sleep(strikes.infra_backoff(k))
        current = _pr_now(gh, n)
        if current.get("state") != "OPEN" or current["headRefOid"] != head:
            return dict(r, ok=False, state="pr-changed", why="the PR changed before the failed jobs could be retried")
        ok, runs, msg = gh.rerun_failed(head)
        strikes.record_infra(r["branch"], head, inf, pr=n, runs=runs)
        reruns.append({"rerun": k, "runs": runs, "why": inf, "ok": ok})
        if not ok:
            return dict(r, ok=False, state="infra", log=log, reruns=reruns,
                        why=f"runner infrastructure, not counted: {inf}; the re-run was refused: {msg}",
                        next=f"re-run the failed jobs by hand, then ci-wait {n} again")
        if not rerun_started(gh, head, sleep, clock, min(deadline, clock() + RERUN_SETTLE_S), n=n):
            return dict(r, ok=False, state="pr-changed", why="the PR changed during the runner retry")
        state, why = wait_green(gh, n, head, max(0, deadline - clock()), sleep, clock)   # G19.299: the rest, not the whole
    r.update(state=state, why=why)
    if reruns:
        r["reruns"] = reruns
    if state == "red" and _plan_only_red(gh, n, head):   # W8: text cannot break a test; main's red does not block it
        r.update(_plan_only_state(gh, head, pr))
        state, why = r["state"], r["why"]
    if state == "red":
        log = log if log is not None else gh.failed_log(head)
        base = pr.get("baseRefName") or "main"
        mains = "" if strikes.failed_tests(log) else _mains_failure(gh, head, log, base)   # no test ids: by check name
        if mains:                                       # B2: not this branch's strike; main is fixed first
            return dict(r, ok=False, state="main-red", log=log, why=f"main's failure, not counted: {mains}",
                        next="fix main first (its own PR), then update this branch and run ci-wait again")
        fl = strikes.flake(log)
        if fl and not strikes.record_flake(r["branch"], head, fl, pr=n)["counted"]:   # owner 2026-10-31: not a strike
            return dict(r, ok=False, state="flake", log=log, why=f"a timing flake, not counted: {fl}",
                        next=f"re-run the failed jobs once (gh run rerun RUN_ID --failed), then ci-wait {n} again")
        base_sha, job = _base_and_job(gh, head, base)
        s = strikes.count_red(r["branch"], head, log, base_sha, " ".join(log[-2:]) or why, pr=n, job=job,
                              runner=runner, inbox=inbox)
        if s["kind"] == "main":                         # F4: every failed test also fails on the merge base
            return dict(r, ok=False, state="main-red", log=log, why=f"main's failure, not counted: {s['evidence']}",
                        next="fix main first (its own PR), then update this branch and run ci-wait again")
        if not s["counted"]:                            # unproven: never a strike, never a park (2026-11-16)
            up = s.get("escalate_to")
            return dict(r, ok=False, state="unproven", log=log, escalate_to=up,
                        why=f"red not proven this branch's, so NOT counted as a strike: {s['evidence']}",
                        next=(f"ESCALATE: {up} judges whose red this is (a re-run of the failed jobs first), then "
                              if up else "no stronger model is allowed now: the owner decides (inbox); re-run the "
                                         "failed jobs once, then ") + f"ci-wait {n} again")
        if s["parked"]:
            return dict(r, ok=False, state="parked", log=log,
                        why=f"parked: {(strikes.parked_for(r['branch']) or {}).get('why') or str(s['rounds']) + ' own failed CI rounds'}; "
                            f"own failure: {s['evidence']}",
                        next="parked, go on with the plan")
        if s.get("escalate_to"):                        # P9: the ladder climbs before anything is parked
            return dict(r, ok=False, log=log, escalate_to=s["escalate_to"],
                        why=f"own failure ({s['rounds']} own rounds): {s['evidence']}",
                        next=f"ESCALATE (ladder on): fix it with {s['escalate_to']}, push it, then run ci-wait again")
        return dict(r, ok=False, log=log, why=f"own failure ({s['rounds']} own round(s) of {strikes.LIMIT} on this model): "
                                              f"{s['evidence']}",
                    next=kept_hint(head) + f"fix it on the branch, push it, then run ci-wait again "
                         f"({max(0, strikes.LIMIT - s['rounds'])} own strike(s) left on this model)")
    if state == "conflict":
        return dict(r, ok=False, state="conflict", why=why,
                    next=f"merge origin/{pr.get('baseRefName') or 'main'} into {r['branch']}, push, then ci-wait {n} again")
    if state == "no-ci":
        return dict(r, ok=False, state="no-ci", why=why,
                    next=f"read why no workflow started (fk gh pr {n}); waiting longer will not start one")
    if state != "green":
        return dict(r, ok=False, state="timeout" if state == "pending" else state, why=why,
                    next=NOT_GREEN_NEXT.get(state, NOT_GREEN_NEXT["timeout"]).format(n=n))
    if not merge:
        return dict(r, ok=True, next=f"merge: fieldkit ship ci-wait {n} --merge")
    base = pr.get("baseRefName") or "main"
    if getattr(gh, "behind", None) and gh.behind(n):    # R17: BEHIND means update first, never a merge attempt
        head, why = catch_up(gh, n, head, max_wait_s, sleep, clock)
        if why:
            return dict(r, ok=False, state="behind", why=why, next="update the branch, then run ci-wait again")
        r["head"] = head
        state, why = wait_green(gh, n, head, max_wait_s, sleep, clock)
        if state != "green":
            return dict(r, ok=False, state="timeout" if state == "pending" else state, why=why,
                        next="the updated head's CI did not turn green; run ci-wait again in the background")
    _ok, msg = merge_door(gh, n, head, base, max_wait_s, lambda k, m: _record_refusal(None, k, m), sleep, clock)
    after = gh.pr(n)
    if after.get("state") != "MERGED":                   # the artefact, not the exit code
        return dict(r, ok=False, state="not-merged", why=msg or f"the PR reads {after.get('state')}",
                    next="read the PR; nothing was forced")
    merged_head = after["headRefOid"]
    from ..lifecycle import keeper
    keeper.merge_done()                                  # G19.556 step 4: a lone merge fills the free places at once
    return dict(r, ok=True, state="merged", head=merged_head, next=f"#{n} is merged at {merged_head[:10]}")


#: a workflow run id is ten digits or more; no repository has that many pull requests
RUN_ID_FROM = 10 ** 9


MAIN_WORKFLOW = "tests.yml"
MAIN_WORKFLOWS = ("tests.yml", "ci.yml")       # Fieldkit names it tests.yml; Gorilla.Opencode and others ci.yml


def main_workflow(root="."):
    """-> the push-test workflow of the repository at `root`: the first of MAIN_WORKFLOWS it has, else tests.yml.
    Owner 2026-12-17: ci-wait --main in Gorilla.Opencode asked GitHub for tests.yml, got 404 and the release waited."""
    import os
    for name in MAIN_WORKFLOWS:
        if os.path.isfile(os.path.join(root, ".github", "workflows", name)):
            return name
    return MAIN_WORKFLOW
MAIN_POLL_S = 60          # one `gh run list` a minute inside ONE process; a main run takes 10-20 minutes


def _same_commit(head, sha):
    """A full head and a sha as a person types it: equal, or a short sha of 7+ characters that starts it."""
    head, sha = str(head or "").lower(), (sha or "").strip().lower()
    return bool(sha) and (head == sha or (len(sha) >= 7 and head.startswith(sha)))


def main_cover(runs, sha):
    """Pure. `runs`: the tests.yml push runs on main, newest first. -> (state, run), state green|red|pending.
    G15.15 (2026-12-14): main pushes share one concurrency group (tests-main), so GitHub replaces a waiting run with the
    newest one and ends it `cancelled` with no job. That commit is then tested by the next newer run, which contains it:
    a cancelled run is followed forward, never read as a result. The newest run of `sha` wins (a re-run)."""
    sha = (sha or "").strip().lower()                # a short sha (d4c6a0c0) matches its full head, as git does
    i = next((k for k, r in enumerate(runs) if _same_commit(r.get("headSha"), sha)), None)
    if i is None:
        return "pending", None                       # GitHub has not listed the push yet
    while True:
        r = runs[i]
        if r.get("status") != "completed":
            return "pending", r
        if r.get("conclusion") == "success":
            return "green", r
        if r.get("conclusion") != "cancelled":
            return "red", r                          # failure, timed_out, startup_failure, action_required ...
        if i == 0:
            return "pending", r                      # replaced, and the newer run is not listed yet
        i -= 1


def main_cover_all(runs, sha):
    """Pure. Every workflow of the repository that ran on main's push: `runs` carry `workflowName`. -> (state, run).
    Red if any workflow's run of `sha` is red, pending if any is pending or none is listed, green only when all are.
    Release lesson 1 (0.1.175): the repository's own workflows are read, never a guessed `tests.yml`."""
    groups = {}
    for r in runs:
        groups.setdefault(r.get("workflowName") or "", []).append(r)
    seen = [main_cover(g, sha) for g in groups.values()]
    seen = [x for x in seen if x[1] is not None]
    if not seen:
        return "pending", None
    for want in ("red", "pending"):
        hit = next((x for x in seen if x[0] == want), None)
        if hit:
            return hit
    return max(seen, key=lambda x: x[1].get("databaseId") or 0)       # the newest one decided; any other was only quick


def covering_run(order, runs):
    """Pure (G19.304 W132). `order`: main's first-parent commit shas, oldest first; `runs`: finished tests runs as
    main_cover_all reads them. -> {sha: run id of the first finished, non-cancelled run at or after it, or None}.
    A merge replaced in the queue has no run of its own; the newer run holds it. None = nothing covers it yet."""
    done = [r for r in runs if r.get("status") == "completed" and r.get("conclusion") not in (None, "cancelled")]
    out = {}
    for i, sha in enumerate(order):
        later = {x for x in order[i:]}
        hit = [r for r in done if any(_same_commit(r.get("headSha"), x) for x in later)]
        out[sha] = max((r.get("databaseId") or 0 for r in hit), default=None) if hit else None
    return out


def covered_merges(gh, run_head, sha):
    """-> the merge shas between `sha` and the run that holds it (oldest first), [] when GitHub cannot say."""
    try:
        d = gh._json("api", f"repos/{gh.slug}/compare/{sha}...{run_head}") or {}
    except (AttributeError, OSError, RuntimeError, ValueError):
        return []
    return [sha] + [c.get("sha", "") for c in d.get("commits") or [] if c.get("sha")]


def main_answer(gh, sha=None, **kw):
    """wait_main plus what the run covers (G19.304 W132): `covered` and `uncovered` merge shas when its own run was replaced."""
    out = wait_main(gh, sha, **kw)
    head = out.get("run_head")
    if head and out.get("head") and not _same_commit(head, out["head"]):
        order = covered_merges(gh, head, out["head"])
        got = covering_run(order, [{"status": "completed", "conclusion": "success", "headSha": head, "databaseId": out.get("run") or 1}])
        out["covered"] = [c for c, r in got.items() if r]
        out["uncovered"] = [c for c, r in got.items() if not r]
    return out


def wait_main(gh, sha=None, max_wait_s=3600, base="main", sleep=time.sleep, clock=time.monotonic):
    """`ship ci-wait --main [SHA]`: one wake when the main run that tested SHA (default: main's head now) has ended.
    Long horizon: only the waiter gives up (max_wait_s, state pending); no run is cancelled or re-run."""
    sha = sha or gh.base_head(base)
    if not sha:
        return {"ok": False, "state": "unreadable", "pr": base, "branch": base, "head": "", "log": [],
                "why": f"the head of {base} could not be read from GitHub", "next": "check `gh auth status`, then again"}
    end = clock() + max_wait_s
    while True:
        runs = gh._json("run", "list", "-R", gh.slug, "--branch", base, "--event", "push",
                        "--limit", "100", "--json", "databaseId,status,conclusion,headSha,url,workflowName") or []
        # G19.235: a replaced run is followed forward like a cancelled one
        runs = replaced.mark(runs, replaced.view_jobs(gh), label="cancelled")
        state, run = main_cover_all(runs, sha)
        if state != "pending" or clock() >= end:
            break
        sleep(max(0, min(MAIN_POLL_S, end - clock())))
    run = run or {}
    via = "" if run.get("headSha") is None or _same_commit(run["headSha"], sha) else f" (its own run was replaced in the queue; {str(run['headSha'])[:10]} contains it)"
    out = {"ok": state == "green", "state": state, "pr": base, "branch": base, "head": sha, "run": run.get("databaseId"),
           "run_head": run.get("headSha"), "url": run.get("url", ""), "log": []}
    if state == "green":
        return dict(out, why=f"run {run.get('databaseId')} green{via}", next=f"fieldkit sync --apply takes {base} up to it")
    if state == "red":
        return dict(out, why=f"run {run.get('databaseId')} ended {run.get('conclusion')}{via}",
                    log=gh.failed_log(run["headSha"]), next="fieldkit ci mainred names the merges; fix main on fix/main-*")
    return dict(out, why=f"no finished run covers {sha[:10]} yet" + (f": run {run.get('databaseId')} is {run.get('status')}"
                                                                       if run else ""),
                next="run ci-wait --main again in the background")


RUN_POLL_S = 30           # one read of the run per interval, through the same gh layer as every other wait


def newest_pr_number(gh):
    """-> the highest pull request number of the repository (any state), 0 when unreadable."""
    try:
        rows = gh._json("pr", "list", "-R", gh.slug, "--state", "all", "--limit", "1", "--json", "number") or []
    except (AttributeError, OSError, RuntimeError, ValueError):     # a reader without the list: unreadable, 0
        return 0
    return max([int(r.get("number") or 0) for r in rows] or [0])


def latest_run_id(gh, workflow):
    """-> the id of the newest run of `workflow` (a file name), else RuntimeError."""
    rows = gh._json("run", "list", "-R", gh.slug, "--workflow", workflow, "--limit", "1", "--json", "databaseId") or []
    if not rows:
        raise RuntimeError(f"workflow {workflow} has no run yet")
    return int(rows[0]["databaseId"])


def wait_run(gh, run_id, max_wait_s=3600, sleep=time.sleep, clock=time.monotonic):
    """`ship ci-wait --run ID`: wait until the workflow run has completed (any ref, dispatched or pushed). ok only on
    conclusion success; on failure the failed job is named. Long horizon: only the waiter gives up (max_wait_s,
    state pending); the run is never cancelled or re-run. A job that turns HELD is said once (G19.230)."""
    end = clock() + max_wait_s
    said, look_at, live = set(), clock() + HELD_LOOK_S, getattr(gh, "run", None) is fkproc.run
    while True:
        d = gh._json("run", "view", str(run_id), "-R", gh.slug, "--json", "status,conclusion,url,workflowName,headSha,jobs") or {}
        if d.get("status") == "completed" or clock() >= end:
            break
        look_at = _held_look(lambda: _say_held(gh, said, run_id=run_id), look_at, live, clock)
        sleep(max(0, min(RUN_POLL_S, end - clock())))
    out = {"ok": False, "state": "pending", "pr": f"run {run_id}", "branch": d.get("workflowName", ""),
           "head": d.get("headSha", ""), "run": run_id, "url": d.get("url", ""), "log": []}
    if d.get("status") != "completed":
        return dict(out, why=f"run {run_id} is {d.get('status', 'unreadable')}", next=f"run ci-wait --run {run_id} again in the background")
    if d.get("conclusion") == "success":
        return dict(out, ok=True, state="green", why=f"run {run_id} ({d.get('workflowName', '')}) succeeded", next="go on to the next step")
    bad = [j.get("name", "?") for j in d.get("jobs") or [] if j.get("conclusion") not in (None, "success", "skipped", "neutral")]
    return dict(out, state="red", why=f"run {run_id} ended {d.get('conclusion')}" + (f"; failed job: {', '.join(bad)}" if bad else ""),
                next=f"read it: gh run view {run_id} --log-failed")


def wait_merged(gh, n, max_wait_s=3600, sleep=time.sleep, clock=time.monotonic):
    """G19.223 `ship ci-wait N --merged`: wait until PR `n` reads MERGED or CLOSED, whatever its checks do (the merge
    train merges it, nobody else wakes the session). ok only on MERGED. Only the waiter gives up (state pending)."""
    end = clock() + max_wait_s
    while True:
        pr = read_pr(gh, n)
        state = str(pr.get("state") or "")
        if state in ("MERGED", "CLOSED") or clock() >= end:
            break
        sleep(max(0, min(RUN_POLL_S, end - clock())))
    out = {"pr": n, "branch": pr.get("headRefName", ""), "head": pr.get("headRefOid", ""), "log": []}
    if state in ("MERGED", "CLOSED"):
        return dict(out, ok=state == "MERGED", state=state.lower(), why=f"#{n} is {state}", next="go on to the next step")
    return dict(out, ok=False, state="pending", why=f"#{n} is still {state or 'unreadable'}",
                next=f"run ci-wait {n} --merged again in the background")


def _waiter(a):
    """The wait ci-wait runs: --merged (G19.223) wakes at the merge, --merge --direct merges here, else wait and merge."""
    if a.merged:
        return lambda gh, a: wait_merged(gh, a.pr, a.max_wait * 60)
    return _direct_merge if a.merge and a.direct else _wait_and_merge


def run_on_main(gh, run_id, base="main"):
    """-> the head commit a workflow run tested when it is a push run on `base`, else ""."""
    d = gh._json("api", f"repos/{gh.slug}/actions/runs/{run_id}") or {}
    return d.get("head_sha", "") if d.get("event") == "push" and d.get("head_branch") == base else ""


def pr_of_run(gh, run_id):
    """G8.11: -> the number of the pull request whose head the workflow run tested (an open one first), else RuntimeError."""
    sha = (gh._json("api", f"repos/{gh.slug}/actions/runs/{run_id}") or {}).get("head_sha")
    pulls = gh._json("api", f"repos/{gh.slug}/commits/{sha}/pulls") if sha else []
    pulls = sorted(pulls or [], key=lambda p: (p.get("state") != "open", -int(p.get("number") or 0)))
    if not pulls:
        raise RuntimeError(f"workflow run {run_id} belongs to no pull request; ci-wait takes a PR number or the run of one")
    return int(pulls[0]["number"])


def _reuse_line(gh, r):
    """G12.4: the CI reuse sentence of this PR's head (method/cireuse.py); '' when it cannot be read, never an error."""
    try:
        from . import cireuse
        slug = getattr(gh, "slug", "")
        summary, _run = cireuse.for_pr(slug, r.get("head", "")) if slug else ({}, "")
        return cireuse.line(summary) if slug else ""
    except Exception:  # noqa: BLE001 - a missing number never blocks a verdict
        return ""


def green_minutes(runs, now=None):
    """Minutes since the last check of a head ended; 0 while one still runs (nothing has waited yet)."""
    ends = [str(c.get("completed_at") or "") for c in runs]
    if not ends or not all(ends):
        return 0.0
    try:
        last = max(datetime.datetime.strptime(e, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc) for e in ends)
    except ValueError:
        return 0.0
    return max(0.0, ((time.time() if now is None else now) - last.timestamp()) / 60)


def owner_door(gh, n):
    """-> None when PR `n` changes no file only the owner changes, else the line that says why it merges nowhere
    ("" when an approved inbox item names every such file and a commit cites it: the push gate's own rule).
    G19.176, 2026-12-26: the merge train never takes such a change (batch._refused_here). `ci-wait --merge` still
    answered "the merge train merges it", and merged it itself only after 45 green minutes with no batch in its tests.
    Batches followed each other, so the owner's approved change stood green and unmerged, and no line said why. With
    1,000 changes queued it would never merge."""
    from . import batch, ownerfiles
    files = gh.files(n)
    if not batch.owner_files(files):
        return None
    return ownerfiles.finding(files, gh.messages(n)) or ""


def _nowhere(n, why, limit):
    """What `train_takes` answers for a change of an owner's file: None (merge it here) with the owner's yes."""
    return {"waited_min": 0, "limit_min": limit, "next": f"#{n} merges nowhere: {why}"} if why else None


def _rides(gh, n, pol):
    """-> (the PR, the limit in minutes) when PR `n` is the merge train's by its label and repository, else (None, None):
    merged here as before."""
    if os.environ.get("FIELDKIT_TRAIN") == "off":        # asked before batch loads: it builds a class on train.GH then
        return None, None
    from . import batch
    if not batch.train_on(getattr(gh, "slug", ""), pol):
        return None, None
    limit = batch.train_cfg(pol).get("direct_after_min")
    pr = gh.pr(n) or {}
    if (isinstance(limit, bool) or not isinstance(limit, (int, float)) or not batch.in_train(pr, pol)
            or str(pr.get("headRefName") or "").startswith("fix/main-")):
        return None, None
    return pr, limit


def train_takes(gh, n, now=None, pol=None):
    """-> {"waited_min", "limit_min", "next"} when the merge train merges PR `n`, else None: merge it here.
    G18.83, measured 2026-12-23 (every job of the day's runs): 101 of 112 merges went in one at a time through
    `ci-wait --merge`. Each moved main under the batch in flight and asked main for the whole suite again: main took
    7,931 of about 16,700 machine minutes, 148 per merge, a ceiling near 330 merges a day on 34 machines.
    The train takes a PR that carries the train label in a train repository (batch.yaml train). Merged here as before:
    another repository, no label, a `fix/main-` branch (main's repair never waits), no `train.direct_after_min`, and
    a PR whose checks all ended `direct_after_min` minutes ago or more: the WAITER gives up on a train that did not
    come, nothing is stopped."""
    pr, limit = _rides(gh, n, pol)
    if pr is None:
        return None
    if (why := owner_door(gh, n)) is not None:           # the train never takes it: it merges here, or nowhere
        return _nowhere(n, why, limit)
    runs = gh.check_runs(pr.get("headRefOid") or "")
    waited = green_minutes(runs, now)
    from . import batchwatch
    if waited >= limit and not batchwatch.inflight([]):  # a batch in its tests is a train that came: no merge under it
        return None
    return {"waited_min": int(waited), "limit_min": limit,
            "next": f"the merge train merges #{n} with the other green PRs; nothing more to do (asked again after "
                    f"{limit} min green, ci-wait merges it here)"}


def batch_under(gh, n, any_file=False):
    if any_file:
        return _batch_in_tests(gh, n)
    """-> {"next", "batch", "files"} when an open batch of the merge train changes a file PR `n` changes too, else None.
    2026-12-24: a pull request went in by `--direct` while a batch of four was in its tests. Both had an entry in
    dont.yaml: our merge driver joins such a file, GitHub does not, so the green batch was refused and its 15 minutes
    of tests on three systems were lost. `gh` is a batch.BatchGH. main's repair never waits."""
    from . import batch
    prs = gh.batch_prs() if batch.train_on(gh.slug) else []
    mine = next((p for p in prs if p["number"] == n), {})
    if mine.get("headRefName", "").startswith("fix/main-"):
        return None
    for p in prs:
        busy = p is not mine and batch.is_batch_pr(p) and p.get("mergeable") != "CONFLICTING"
        if shared := sorted(set(gh.files(n)) & set(gh.files(p["number"]))) if busy else []:
            return {"batch": p["number"], "files": shared,
                    "next": f"#{n} is green and stays open: batch #{p['number']} is in its tests with the same file "
                            f"({shared[0]}); a merge now would make GitHub refuse that batch. The merge train takes #{n} next"}
    return None


def _batch_in_tests(gh, n):
    """G19.178: main moving under ANY batch in its tests makes it CONFLICTING (batch 3409), files apart or not."""
    from . import batch
    if not batch.train_on(gh.slug):
        return None
    prs = gh.batch_prs()
    if any(p["number"] == n and p["headRefName"].startswith("fix/main-") for p in prs):
        return None
    for p in prs:
        if p["number"] != n and p["mergeable"] != "CONFLICTING" and batch.is_batch_pr(p):
            return {"batch": p["number"], "files": [],
                    "next": f"#{n} is green and stays open: batch #{p['number']} is in its tests; a merge now would "
                            f"move main under it. The merge train takes #{n} next"}
    return None


def _direct_merge(gh, a, sleep=time.sleep, clock=time.monotonic):
    """`ci-wait N --merge --direct`: the batches are looked at after the wait, for one may have started meanwhile."""
    from . import batch
    r = ci_wait(gh, a.pr, a.max_wait * 60)
    if not r.get("ok") or r.get("state") == "merged":
        return r
    bgh = batch.BatchGH(a.repo)
    end = clock() + a.max_wait * 60               # G19.178: a batch in its tests ends first; nothing is cancelled
    while (takes := batch_under(bgh, a.pr, any_file=True)) and clock() < end:
        sleep(60)
    if takes:                                      # the waiter gives up; the batch is left alone
        return dict(r, train=takes, next=takes["next"])
    return ci_wait(gh, a.pr, a.max_wait * 60, merge=True)


def _wait_and_merge(gh, a):
    """`ci-wait N [--merge]`: what the merge train takes is waited for and not merged here."""
    takes = train_takes(gh, a.pr) if a.merge else None   # G18.83
    r = ci_wait(gh, a.pr, a.max_wait * 60, merge=a.merge and takes is None)
    if takes is not None and r.get("ok") and r.get("state") != "merged":
        r = dict(r, train=takes, next=takes["next"])
    return r


def _ci_wait_lines(d):
    out = [f"#{d['pr']} {d['branch']} {d['head'][:10]}: {d['state'].upper()} - {d.get('why', '')}"]
    return out + d.get("log", []) + ([d["reuse"]] if d.get("reuse") else [])


def plan(repo, gh, base="main", only=None, gens=None, stations=None, made=None):
    _git(repo, "fetch", "--quiet", "origin")
    prs = [p for p in gh.prs() if not only or p["number"] in only]
    for p in prs:                                       # the heads may be on forks or not fetched yet
        if not mp.rev(repo, p["headRefOid"]):
            _git(repo, "fetch", "--quiet", "origin", f"pull/{p['number']}/head")
    ordered, deps = order(repo, prs, base)
    stations = live_stations() if stations is None else stations
    rows = []
    for p in ordered:
        marks = gh.markers(p["number"])
        ok, declared, why = readiness(p, marks, (made or {}).get(str(p["number"]), ()))
        need, paths = predict(repo, p["headRefOid"], base, gens)
        rows.append({"pr": p["number"], "branch": p["headRefName"], "base": p.get("baseRefName"), "ready": ok,
                     "declared": declared, "head": p["headRefOid"], "why": why, "after": deps[p["number"]],
                     "need": need, "paths": paths, "flags": survey_flags(p, ok, stations)})
    return rows


# -- the run lock and the independence skip (G12.2) ---------------------------------------------------------------------
def _lock_file(repo):
    return mp.state_dir(repo) / "queue.lock"

def _started(pid):
    """The start time of a process (0 when unknown): a reused pid has a different one."""
    try:
        import psutil
        return int(psutil.Process(int(pid)).create_time())
    except Exception:  # noqa: BLE001 - no psutil or no such process: unknown
        return 0

def holder(repo, alive=None):
    """-> {"pid", "at", "who"} of the live run that holds the merge queue on this repo, {} when none. G19.145: `ship train`
    and `ship batch run` share ONE lock. Alive only on proof: the pid exists and still has the start time written in the
    lock. A lock whose process is gone is stale; a live one is never touched, however old."""
    try:
        w = _lock_file(repo).read_text(encoding="utf-8").split(None, 2)
        pid, at, who = int(w[0]), int(w[1]), (w[2] if len(w) > 2 else "train")
    except (OSError, ValueError, IndexError):
        return {}
    from . import ci_wake
    if not (alive or ci_wake.pid_alive)(pid):
        return {}
    now = _started(pid)
    if now and abs(now - at) > 2:                          # same number, another process: the holder is gone (G19.499 step 5)
        return {}
    return {"pid": pid, "at": at, "who": who}

def running(repo, alive=None):
    """-> the pid of a live queue run on this repo, 0 when none."""
    return holder(repo, alive).get("pid", 0)

def _take_lock(repo, alive=None, who="train"):
    """-> True when this process now holds the queue lock; False while another live run holds it. The look and the write
    are ONE step under an OS file lock: two starts in the same moment both saw "free" and both wrote (6 of 6 tries,
    G19.145). The waiter gives up after two seconds; it never touches the other run."""
    from ..core import oslock
    f = _lock_file(repo)
    f.parent.mkdir(parents=True, exist_ok=True)
    gate = oslock.FileLock(f.with_name(f.name + ".take"))
    for _ in range(40):
        if gate.take():
            break
        time.sleep(0.05)
    else:
        return False
    try:
        if running(repo, alive) not in (0, os.getpid()):
            return False
        f.write_text(f"{os.getpid()} {_started(os.getpid()) or int(time.time())} {who}", encoding="utf-8")
        return True
    finally:
        gate.release()

def held_line(h):
    """One plain line: who holds the queue and since when. No holder to read (it ended in this moment): said so."""
    if not h:
        return "another run took the merge queue in this same moment: this run ends; it never stops that one"
    return (f"the merge queue is held by `fieldkit ship {h['who']}` (pid {h['pid']}) since "
            f"{time.strftime('%H:%M', time.localtime(h['at']))}: this run ends; it never stops that one")

def _drop_lock(repo):
    try:
        if running(repo) == os.getpid():
            _lock_file(repo).unlink()
    except OSError:
        pass

def independent(repo, head, base="main", depth=2):
    """True when main changed nothing the PR touches (same files or same top `depth` folders) since the PR forked: its
    green CI already tested the real combination, so bringing it up to date would only repeat a full CI run for nothing
    (2026-12-20: 5 merges in 2 h). "Require up to date" is off on purpose (lifecycle/combo.py). Unreadable -> False."""
    from ..lifecycle import combo
    try:
        base_ref = mp.rev(repo, f"refs/remotes/origin/{base}")
        mb = _git(repo, "merge-base", base_ref, head).stdout.strip()
        if not mb:
            return False
        mine = _git(repo, "diff", "--name-only", mb, head).stdout.split()
        main = _git(repo, "diff", "--name-only", mb, base_ref).stdout.split()
        return bool(mine) and not combo.clash(mine, main, depth)
    except Exception:  # noqa: BLE001 - fail closed: update as before
        return False


def _ci_on_current_main(repo, gh, head, base):
    """Proof, not overlap guessing: the PR's green CI started after main's current head commit existed."""
    f = getattr(gh, "ci_started_after", None)
    if not f:
        return False
    try:
        import datetime as _d
        since = _git(repo, "log", "-1", "--format=%cI", mp.rev(repo, f"refs/remotes/origin/{base}")).stdout.strip()
        since = _d.datetime.fromisoformat(since).astimezone(_d.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return bool(f(head, since))
    except Exception:  # noqa: BLE001
        return False


def train(repo=".", gh=None, base="main", dry_run=False, only=None, max_wait_s=3600, gens=None, ci=None,
          mandate=None, may_update=None, push=None, sleep=time.sleep, stations=None):
    gh = gh or GH(repo)
    mandate = mandate or _mandate
    may_update = may_update or _may_update
    if push is None:
        from .ship import queue_push as push
    st = load_state(repo)
    made = st.setdefault("made", {})
    rows = plan(repo, gh, base, only, gens, stations, made)
    if dry_run:
        return {"ok": True, "state": "dry-run", "order": rows, "frozen": frozen(repo),
                "ff_pending": st.get("ff_pending", []),
                "next": "nothing was changed; fieldkit ship train merges the ready ones in this order"}
    if not _take_lock(repo):
        h = holder(repo)
        return {"ok": True, "state": "already-running", "pid": h.get("pid", 0), "holder": h, "order": rows,
                "next": held_line(h)}
    try:
        return _train_run(repo, gh, base, rows, st, max_wait_s, gens, ci, mandate, may_update, push, sleep)
    finally:
        _drop_lock(repo)


def _train_run(repo, gh, base, rows, st, max_wait_s, gens, ci, mandate, may_update, push, sleep):
    st["run"] = {"started": _now(), "order": [r["pr"] for r in rows]}
    save_state(repo, st)
    done, left = [], []
    merged = set(st.get("merged", []))
    if getattr(gh, "queue_on", None) and gh.queue_on(base):
        return _enqueue_run(repo, gh, base, rows, st, mandate, merged, max_wait_s, gens, ci, may_update, push, sleep)
    for row in rows:
        n = row["pr"]
        if not row["ready"]:
            left.append({"pr": n, "why": row["why"]})
            continue
        if takes := train_takes(gh, n):
            # G18.83 (train.json, 2026-12-23): this one-at-a-time run, started by the keeper beside the merge train,
            # merged 32 PRs after 70 branch updates (a whole PR run each), members of the batch in flight among them
            left.append({"pr": n, "why": takes["next"]})
            continue
        waits = [d for d in row["after"] if d not in merged]
        if waits:
            left.append({"pr": n, "why": f"waits for #{', #'.join(map(str, waits))}"})
            _log(repo, st, n, "waits", on=waits)
            continue
        r = _one(repo, gh, row, base, st, max_wait_s, gens, ci, mandate, may_update, push, sleep)
        (done if r.get("merged") else left).append(r)
        if r.get("merged"):
            merged.add(n)
            st["merged"] = sorted(merged)
            save_state(repo, st)
    seen = st.setdefault("left_passes", {})
    long_left = []
    for r in left:
        k = str(r.get("pr"))
        seen[k] = seen.get(k, 0) + 1
        if seen[k] == 2:                                  # named once: still left on its second pass
            long_left.append(r.get("pr"))
    for k in [k for k in seen if int(k) in merged]:
        seen.pop(k)
    save_state(repo, st)
    return {"ok": not left, "state": "done" if not left else "left", "merged": done, "left": left,
            "left_long": long_left,
            "ff_pending": st.get("ff_pending", []),
            "next": "" if not left else "each left PR says why; nothing was forced"}


def _enqueue_run(repo, gh, base, rows, st, mandate, merged, max_wait_s=3600, gens=None, ci=None, may_update=None, push=None,
                 sleep=time.sleep):
    """G12.2: the base has a merge queue. Every declared-ready PR with green CI on its own head goes into the queue AT ONCE, in
    dependency order; GitHub then tests merged groups in parallel and moves the base, so nothing updates and waits one PR at a
    time. The same refusals as the serial path: not declared ready, red or pending CI, a real conflict, a head that moved, a
    mandate that does not allow the merge. A queue entry GitHub later ejects shows as an open PR again and is handled next pass."""
    queued, left, serial = [], [], []
    inq = set(st.setdefault("queued", {}))
    for row in rows:
        n = row["pr"]
        if not row["ready"]:
            left.append({"pr": n, "why": row["why"]})
            continue
        waits = [d for d in row["after"] if d not in merged and str(d) not in inq]
        if waits:
            left.append({"pr": n, "why": f"waits for #{', #'.join(map(str, waits))}"})
            _log(repo, st, n, "waits", on=waits)
            continue
        pr = gh.pr(n)
        head = pr["headRefOid"]
        ok, declared, why = readiness(pr, gh.markers(n), st.setdefault("made", {}).setdefault(str(n), []))
        if not ok:
            left.append({"pr": n, "why": f"not queued: {why}"})
            continue
        state, cwhy = gh.ci_state(head)
        if state != "green":
            left.append({"pr": n, "why": f"not queued: CI is {state} on its own head ({cwhy})"})
            continue
        need, paths = predict(repo, head, base)
        if need == "conflict":
            _log(repo, st, n, "conflict", paths=paths)
            left.append({"pr": n, "why": "a real conflict with main: the session resolves it (" + ", ".join(paths[:5]) + ")"})
            continue
        if need == "update-local":       # generated files differ: the queue would eject it; the serial path updates it first
            r = _one(repo, gh, row, base, st, max_wait_s, gens, ci, mandate, may_update, push, sleep)
            if r.get("merged"):
                merged.add(n)
                st["merged"] = sorted(merged)
                serial.append(r)
            else:
                left.append(r)
            continue
        verdict, mwhy, mpath = mandate("merge_main", repo_path=repo, commit=head)
        if verdict != "allow":
            _log(repo, st, n, "refused", why=mwhy)
            left.append({"pr": n, "why": f"the mandate does not allow the merge: {mwhy}"})
            continue
        okq, msg = gh.enqueue(n, head)
        _log(repo, st, n, "enqueue", ok=okq, msg=msg, head=head)
        if not okq:
            left.append({"pr": n, "why": f"the merge queue refused it: {msg}"})
            continue
        if mpath is not None:
            from .ship import _mandate_log
            _mandate_log(mpath, "merge_main", mwhy, branch=row["branch"], commit=head, how="pull-request (merge queue)")
        st["queued"][str(n)] = _now()
        inq.add(str(n))
        queued.append({"pr": n, "queued": True, "head": head})
    save_state(repo, st)
    return {"ok": not left, "state": "queued" if queued and not left else ("left" if left else "done"), "queued": queued,
            "merged": serial, "left": left, "left_long": [], "ff_pending": st.get("ff_pending", []),
            "next": "GitHub merges each queued PR when its group is green; a refused or ejected one shows here next pass"}


def _one(repo, gh, row, base, st, max_wait_s, gens, ci, mandate, may_update, push, sleep, _depth=0):
    n, branch = row["pr"], row["branch"]
    made = st.setdefault("made", {}).setdefault(str(n), [])
    _log(repo, st, n, "start", head=row["head"], declared=row["declared"])
    if row.get("base") and row["base"] != base:
        ok, err = gh.retarget(n, base)
        _log(repo, st, n, "retarget", ok=ok, error=err)
        if not ok:
            return {"pr": n, "why": f"retarget to {base} refused: {err}"}
    pr = gh.pr(n)
    _git(repo, "fetch", "--quiet", "origin")
    need, paths = predict(repo, pr["headRefOid"], base, gens)
    head = pr["headRefOid"]
    if need == "conflict":
        _log(repo, st, n, "conflict", paths=paths)
        return {"pr": n, "why": "a real conflict with main: the session resolves it (" + ", ".join(paths[:5]) + ")"}
    skip = need in ("update-api", "update-local") and str(n) not in st.get("noskip", {}) and independent(repo, head, base) \
        and gh.ci_state(head)[0] == "green" and _ci_on_current_main(repo, gh, head, base)
    if skip:                                           # nothing it touches changed on main and its CI is green: no new run
        _log(repo, st, n, "skip-update", head=head[:10], why="main changed nothing this PR touches")
        need = "up-to-date"
    if need in ("update-api", "update-local"):
        if stays := red_stays(gh, head, base):
            _log(repo, st, n, "red-left", head=head[:10])
            return {"pr": n, "why": stays}
        ok, why = may_update(repo, branch)
        if not ok:
            _log(repo, st, n, "refused", why=why)
            return {"pr": n, "why": f"bringing {branch} up to date is outside the mandate: {why}"}
        if need == "update-api":
            ok, msg = gh.update_branch(n, head)
            _log(repo, st, n, "update-api", ok=ok, msg=msg)
            if not ok:
                need = "update-local"                   # GitHub saw a conflict merge-tree did not: try here
            else:                                       # 202 Accepted: the merge commit lands later (2026-11-02:
                for _ in range(UPDATE_POLLS):           # #295 #300 refused as "head moved" by the train's own update)
                    if gh.pr(n)["headRefOid"] != head:
                        break
                    sleep(UPDATE_POLL_S)
        if need == "update-local":
            r = _local_update(repo, branch, base, gens, ci, push)
            _log(repo, st, n, "update-local", state=r.get("state"), proof=r.get("proof"), error=r.get("error"))
            if not r.get("ok"):
                return {"pr": n, "why": f"update here: {r.get('state')}: {r.get('error') or r.get('paths') or ''}"}
        pr = gh.pr(n)                                  # the head is read again after the update (F2.5)
        if pr["headRefOid"] != head:
            made.append(pr["headRefOid"])
            head = pr["headRefOid"]
            save_state(repo, st)
        elif need == "update-api":                     # accepted, but the merge commit did not land within the
            _log(repo, st, n, "update-lag", head=head[:10], polls=UPDATE_POLLS)    # poll budget: CI on the old head
            return {"pr": n, "why": "update-branch was accepted but the head did not move within "      # proves
                    f"{UPDATE_POLLS * UPDATE_POLL_S}s: refusing to test the old head; next pass retries"}   # nothing
    state, why = wait_green(gh, n, head, max_wait_s, sleep)
    _log(repo, st, n, "ci", state=state, why=why)
    if state != "green":
        return {"pr": n, "why": f"never merged {state}: {why}"}
    pr = gh.pr(n)                                      # the declaration is read again just before the merge
    ok, declared, why = readiness(pr, gh.markers(n), made)
    if not ok or pr["headRefOid"] != head:
        _log(repo, st, n, "not-ready", why=why)
        return {"pr": n, "why": f"not merged: {why}"}
    if _depth < 3 and getattr(gh, "behind", None) and gh.behind(n) and not (
            str(n) not in st.get("noskip", {}) and independent(repo, head, base)
            and _ci_on_current_main(repo, gh, head, base)):    # main moved during CI: update first, never merge
        new, why = catch_up(gh, n, head, max_wait_s, sleep)
        _log(repo, st, n, "update-behind", ok=not why, error=why)
        if why:
            return {"pr": n, "why": f"behind {base} and the update failed: {why}"}
        made.append(new)
        save_state(repo, st)
        return _one(repo, gh, dict(row, head=new), base, st, max_wait_s, gens, ci, mandate, may_update, push, sleep,
                    _depth + 1)
    verdict, mwhy, mpath = mandate("merge_main", repo_path=repo, commit=head)
    if verdict != "allow":
        _log(repo, st, n, "refused", why=mwhy)
        return {"pr": n, "why": f"the mandate does not allow the merge: {mwhy}"}
    ok, msg = merge_door(gh, n, head, base, max_wait_s, lambda k, m: _record_refusal(repo, k, m), sleep)
    _log(repo, st, n, "merge", ok=ok, msg=msg, head=head)
    if not ok:
        if str(n) not in st.get("noskip", {}):
            st.setdefault("noskip", {})[str(n)] = _now()     # refused (maybe while behind): the next pass updates it as before
            save_state(repo, st)
        return {"pr": n, "why": f"gh refused the merge: {msg}"}
    _git(repo, "fetch", "--quiet", "origin", base)
    if not _ancestor(repo, head, mp.rev(repo, f"refs/remotes/origin/{base}")):
        return {"pr": n, "why": f"{head[:10]} is not on origin/{base} after the merge"}
    if mpath is not None:
        from .ship import _mandate_log
        _mandate_log(mpath, "merge_main", mwhy, branch=branch, commit=head, how="pull-request (merge train)")
    to = mp.rev(repo, f"refs/remotes/origin/{base}")
    for fr in frozen(repo):
        st.setdefault("ff_pending", []).append({"checkout": fr["checkout"], "to": to, "pr": n, "t": _now()})
        _log(repo, st, n, "ff-pending", checkout=fr["checkout"])
    return {"pr": n, "merged": True, "head": head, "main": to}


# -- doctor ------------------------------------------------------------------------------------------------------------
def doctor(repo=".", run=fkproc.run):
    """Everything the train needs here -> [(ok, what, why)]."""
    rows = []
    v = _git(repo, "version").stdout.strip()
    nums = [int(x) for x in re.findall(r"\d+", v)[:2]] or [0, 0]
    rows.append((nums >= [2, 38], "git merge-tree --write-tree (2.38+)", v))
    try:
        r = run(["gh", "auth", "status"], capture_output=True, text=True, timeout=30)
        said = (r.stdout + r.stderr).strip().splitlines()[0:1] or ["-"]
        rows.append((r.returncode == 0, "gh signed in", said if r.returncode == 0 else [ghhidden.explain(" ".join(said))]))
    except (OSError, subprocess.TimeoutExpired) as e:
        rows.append((False, "gh signed in", str(e)))
    ok, why = _may_update(repo, "feat/x")
    rows.append((ok, "mandate lets the train update feat/ branches", why))
    hp = _git(repo, "config", "--get", "core.hooksPath").stdout.strip()
    rows.append((bool(hp), "the pre-commit hook is on (core.hooksPath)", hp or "not set: git config core.hooksPath hooks"))
    drv = Path(repo) / mp.DRIVER
    if drv.is_file():
        r = run([sys.executable, str(drv), "check"], capture_output=True, text=True, cwd=str(repo))
        rows.append((r.returncode == 0, "card merge driver installed", (r.stdout or r.stderr).strip()[:160]))
    for path, argv in mp.generators(repo).items():
        ok, why = mp.gen_matches(repo, path, argv)
        rows.append((ok, f"{path} equals its generator", why))
    for f in frozen(repo):
        rows.append((True, f"frozen: {f['checkout']}", f"{f['reason']} since {f['since']}"))
    for f in load_state(repo).get("ff_pending", []):
        rows.append((False, f"ff pending: {f['checkout']}", f"to {f['to'][:10]}: fieldkit ship unfreeze when it may move"))
    return [(o, w, " ".join(y) if isinstance(y, list) else y) for o, w, y in rows]


# -- the command line --------------------------------------------------------------------------------------------------
def _plan_lines(d):
    out = [f"MERGE TRAIN ({d['state']}): {sum(r['ready'] for r in d.get('order', []))} of "
           f"{len(d.get('order', []))} open PR(s) declared final; the order it merges in:"]
    for i, r in enumerate(d.get("order", []), 1):
        out.append(f"  {i}. #{r['pr']} {r['branch']}  {'READY' if r['ready'] else 'not ready'}: {r['why']}")
        out.append(f"       main: {r['need']}" + (f" ({', '.join(r['paths'][:6])})" if r["paths"] else "")
                   + (f"; after #{', #'.join(map(str, r['after']))}" if r["after"] else ""))
        out += [f"       FLAG {f}" for f in r["flags"]]
    out += [f"  FROZEN {f['checkout']} since {f['since']}: {f['reason']}" for f in d.get("frozen", [])]
    out += [f"  STILL LEFT after more than one pass: #{n}" for n in d.get("left_long", [])]
    out += [f"  FF PENDING {f['checkout']} -> {f['to'][:10]} (after #{f['pr']})" for f in d.get("ff_pending", [])]
    return out


def _run_lines(d):
    merged, left, queued = d.get("merged") or [], d.get("left") or [], d.get("queued") or []
    out = [f"MERGE TRAIN {d['state'].upper()}: {len(merged)} merged, {len(queued)} queued, {len(left)} left"]
    out += [f"  MERGED #{r['pr']} {r['head'][:10]} -> main {r['main'][:10]}" for r in merged]
    out += [f"  QUEUED #{r['pr']} {(r.get('head') or '')[:10]}: GitHub's merge queue merges it when its group is green"
            for r in queued]
    out += [f"  LEFT   #{r['pr']}: {r['why']}" for r in left]
    out += [f"  FF PENDING {f['checkout']} -> {f['to'][:10]}" for f in d.get("ff_pending", [])]
    return out


PR_LINK = re.compile(r"https?://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)\S*")


def pr_arg(text, slug):
    """-> the number of a pull request named as 166, #166 or its web address (a job's report names the address, and its
    next command is typed as it is: P160). An address of another repository than `slug` is an error, never a guess."""
    link = PR_LINK.fullmatch(text or "")
    if link and link[1].lower() != slug.lower():
        raise ValueError(f"that pull request is in {link[1]}, and this folder is {slug or 'no GitHub repository'}: "
                         f"add --repo with a folder of {link[1]}")
    number = link[2] if link else (text or "").removeprefix("#")
    if not number.isdigit():
        raise ValueError(f"{text!r} names no pull request: give its number (166) or its web address")
    return int(number)


def repo_folder_problem(repo):
    """G19.226: `--repo` takes a folder; a missing one (an OWNER/NAME slug) ends as bad usage, exit 2, never 0."""
    import os
    if os.path.isdir(repo):
        return ""
    hint = (f" ({repo!r} looks like a GitHub name: run the command inside the clone, or give the clone's path)"
            if re.fullmatch(r"[\w.-]+/[\w.-]+", str(repo)) else "")
    return f"--repo takes a folder, and {repo!r} is none{hint}"


def _named_pr(ap, a):
    """-> the options with `pr` as a number; a name that is no pull request of this folder ends as bad usage."""
    bad = repo_folder_problem(a.repo)
    if bad:
        ap.error(bad)
    try:
        a.pr = pr_arg(a.pr, GH(a.repo).slug if "/" in a.pr else "") if a.pr else None
    except ValueError as e:
        ap.error(str(e))
    return a


def main(argv=None, prog="fieldkit ship"):
    ap = argparse.ArgumentParser(prog=prog, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["ready", "train", "overlap", "freeze", "unfreeze", "ci-wait"])
    ap.add_argument("pr", nargs="?", help="ready, ci-wait: the PR's number or web address (ci-wait: or a run id of that PR)")
    ap.add_argument("--merge", action="store_true", help="ci-wait: merge on green (--match-head-commit)")
    ap.add_argument("--merged", action="store_true", help="ci-wait: wake when the PR is MERGED or CLOSED (a train PR)")
    ap.add_argument("--direct", action="store_true", help="ci-wait --merge: merge here now, even where the merge train "
                                                           "would take the PR; never under a batch in its tests that "
                                                           "changes the same file")
    ap.add_argument("--main", action="store_true", help="ci-wait: wait for main's own run of its head (or --sha), "
                                                         "following a run the queue replaced to the newer one")
    ap.add_argument("--run", help="ci-wait: wait for this workflow run id (or `latest` with --workflow); 0 ok, 1 failed")
    ap.add_argument("--workflow", help="ci-wait --run latest: the workflow file (release-inputs.yml)")
    ap.add_argument("--sha", help="ci-wait --main: the main commit to wait for (default: main's head now)")
    ap.add_argument("--pending", help="ready: one more commit is coming (the train will not merge it)")
    ap.add_argument("--withdraw", action="store_true", help="ready: not final any more")
    ap.add_argument("--dry-run", action="store_true", help="train: read only, show the order")
    ap.add_argument("--modes", action="store_true", help="train: the failure modes and their checks")
    ap.add_argument("--doctor", action="store_true", help="train: what the train needs on this machine")
    ap.add_argument("--only", type=int, nargs="*", help="train: only these PR numbers")
    ap.add_argument("--max-wait", type=int, default=60, help="train, ci-wait: minutes to wait for CI per PR (60)")
    ap.add_argument("--files", nargs="*", help="overlap: these files instead of the branch's diff against the base")
    ap.add_argument("--reason", help="freeze: why the checkout must not move")
    ap.add_argument("--checkout", help="freeze/unfreeze: the checkout (default: the clone's main worktree)")
    ap.add_argument("--base", default="main")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--json", action="store_true")
    a = _named_pr(ap, ap.parse_args(argv))
    try:
        if a.action == "train" and a.doctor:
            rows = doctor(a.repo)
            bad = [r for r in rows if not r[0]]
            emit({"ok": not bad, "rows": [{"ok": o, "what": w, "why": y} for o, w, y in rows]}, a.json,
                 lambda d: [f"{'ok   ' if r['ok'] else 'NEEDS'} {r['what']}: {r['why']}" for r in d["rows"]])
            return 0 if not bad else 3
        if a.action == "train" and a.modes:
            emit({"modes": FAILURE_MODES}, a.json, lambda d: [x for m in d["modes"] for x in (
                f"{m['name']}: {m['happened']}", f"    check: {m['check']} [{m['tool']}]")])
            return 0
        if a.action == "ready":
            if not a.pr:
                ap.error("ready needs the PR number: fieldkit ship ready 129")
            r = ready(a.repo, a.pr, GH(a.repo), pending=a.pending, withdraw=a.withdraw)
            emit(r, a.json, lambda d: [f"#{d['pr']} {d['branch']}: {d['state']}"]
                 + ([f"error: {d['error']}"] if d.get("error") else []))
            return 0 if r["ok"] else 3
        if a.action == "ci-wait":
            if not a.pr and not a.main and not a.run:
                ap.error("ci-wait needs the PR number: fieldkit ship ci-wait 166 [--merge] (main: ci-wait --main [--sha S]; "
                         "a workflow run: ci-wait --run ID)")
            from . import ci_wake                     # the marker the end-of-turn guard reads; the wake for the session
            gh_ = GH(a.repo)
            if a.run:                                 # G12.2: a dispatched workflow run, read as a run, never as a PR
                rid = latest_run_id(gh_, a.workflow) if a.run == "latest" else a.run
                if not str(rid).isdigit():
                    ap.error("--run takes a run id (digits) or `latest` with --workflow FILE")
                r = wait_run(gh_, int(rid), a.max_wait * 60)
                emit(r, a.json, lambda d: [f"{d['pr']} {d['branch']}: {d['state'].upper()} - {d.get('why', '')}"])
                return 0 if r["ok"] else 1
            if a.pr and a.pr < RUN_ID_FROM and not a.sha and a.pr > newest_pr_number(gh_) > 0:
                print(f"{a.pr} is above this repository's newest pull request: it looks like a workflow run id.\n"
                      f"NEXT: fieldkit ship ci-wait --run {a.pr}", file=sys.stderr if not a.json else sys.stdout)
                return 2
            on_main = a.sha or ("" if not a.pr or a.pr < RUN_ID_FROM else run_on_main(gh_, a.pr, a.base))
            if a.main or on_main:                     # G15.15: a main run belongs to a merged PR; wait on main itself
                r = main_answer(gh_, on_main or None, max_wait_s=a.max_wait * 60, base=a.base)
                emit(r, a.json, _ci_wait_lines)
                return 0 if r["ok"] else 3
            if a.pr >= RUN_ID_FROM:
                a.pr = pr_of_run(gh_, a.pr)
            ci_wake.begin(a.pr, _who())
            r = _waiter(a)(gh_, a)
            r["reuse"] = _reuse_line(gh_, r)          # G12.4: ran / reused / minutes saved, said on every verdict
            ci_wake.end(a.pr, _who(), r)
            emit(r, a.json, _ci_wait_lines)
            return 0 if r["ok"] else strikes.PARKED_EXIT if r["state"] == "parked" else 3
        if a.action == "train":
            r = train(a.repo, base=a.base, dry_run=a.dry_run, only=a.only, max_wait_s=a.max_wait * 60)
            emit(r, a.json, _plan_lines if a.dry_run else _run_lines)
            return 0 if r["ok"] else 3
        if a.action == "overlap":
            hits = overlap(a.repo, GH(a.repo), a.base, a.files)
            r = {"ok": not hits, "overlap": hits, "older_folders_not_read": _NOT_READ["n"],
                 "next": "agree who goes first (the later branch merges main after the first lands)" if hits else ""}
            emit(r, a.json, lambda d: ([f"OVERLAP {h['who']}: {', '.join(h['files'])}" for h in d["overlap"]]
                 or ["no open PR, live station or work folder touches these files"]) + not_read_line())
            return 0 if r["ok"] else 3
        if a.action == "freeze":
            if not a.reason:
                ap.error("freeze needs --reason")
            r = freeze(a.repo, a.reason, a.checkout)
        else:
            r = unfreeze(a.repo, a.base, a.checkout)
        emit(r, a.json, lambda d: [f"{d['checkout']}: {d['state']}"] + ([f"error: {d['error']}"]
                                                                          if d.get("error") else []))
        return 0 if r["ok"] else 3
    except RuntimeError as e:
        emit({"ok": False, "error": str(e), "next": "nothing was forced"}, a.json, lambda d: [f"error: {d['error']}"])
        return 3


if __name__ == "__main__":
    sys.exit(main())


def rollup_runs(rollup):
    """GitHub's statusCheckRollup of a pull request head (one `gh pr list` answer) in the shape of check runs."""
    out = []
    for x in rollup or ():
        if x.get("__typename") == "StatusContext":
            st = str(x.get("state") or "").upper()
            done = st not in ("PENDING", "EXPECTED")
            out.append({"name": x.get("context") or "status", "status": "completed" if done else "in_progress",
                        "conclusion": "success" if st == "SUCCESS" else ("failure" if done else None)})
        else:
            out.append({"name": x.get("name") or x.get("workflowName") or "check", "status": str(x.get("status") or "").lower(),
                        "conclusion": str(x.get("conclusion") or "").lower() or None})
    return out


def rollup_verdict(rollup, sha, slug=""):
    """The verdict the list answer proves alone, or None when only the two per-commit questions can say. Only 'pending'
    and 'red' are taken from here: 'green' decides a merge and a re-run in progress is seen only by the workflow runs."""
    runs = rollup_runs(rollup)
    if not runs:
        return None
    state, why = ci_verdict(runs, sha, slug=slug)
    return (state, why) if state in ("pending", "red") else None
