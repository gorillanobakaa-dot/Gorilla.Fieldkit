# Version: 1.0.0 · updated 26-11-12-06-00
"""fieldkit ship batch: many PRs -> one branch -> one CI -> one merge; on red, the culprit is found, not guessed.

    fieldkit ship batch collect [--max N]      the PRs a batch may take: open, not draft, auto-merge on, green on every
                                               required check at their CURRENT head, not parked (strikes); oldest
                                               first. A red PR is sent back to its own fix, never batched.
    fieldkit ship batch build [--only N ...]   a fresh branch night/batch-YYYYMMDD-HHMM from origin/main, each member's
                                               head merged in order. A conflict only in generated files (batch.yaml) is
                                               regenerated; any other conflict leaves that PR out (journaled with the
                                               files). Pushed through ship push (the mandate door).
    fieldkit ship batch run [--max N]          collect + build + one PR (body lists every member) + auto-merge on +
                                               wait for its CI. GREEN: merged, the member PRs close as merged. RED: the
                                               culprit is found from the failing test names (an infrastructure red
                                               re-runs, never bisects), dropped with its log and a brief, the batch is
                                               rebuilt without it and run again. No name owns the failure: the batch
                                               is split in halves, each half runs on CI, until the bad one is alone.

THE TRAIN (owner, 2026-12-14): in a repository listed in batch.yaml `train.repos`, `ship push --auto` does not switch
auto-merge on; it puts the `train` label on the PR. The keeper runs `batch run` as soon as such a PR is green: one PR
ready goes alone (auto-merge on), several go together. PRs that arrive while a batch is tested wait for the next one.
    fieldkit ship batch status                 the last batch's journal (JSON with --json), and LOST for each pull request
                                               closed since yesterday whose head is not in main; what could not be read
                                               is NOT CHECKED (exit 3)
    fieldkit ship batch before-pr --branches BRANCH ...
                                               combine named local branches before they open PRs. One PR for the
                                               resulting tree, with ordinary CI. Conflicting branches are reported.
    fieldkit ship batch select [--only N ...]  the tests the batch's CI runs: what no member's own green head proved,
                                               plus what two members both cover (the integration risk)

Owner, 2026-11-12: "if for each of every one of them we have to wait 30 to 40 minutes, that's bullshit. We need a
standard operating procedure that joins all these PRs in one thing ... a deterministic tool ... if it fails the harness
will find which one has failed." The hand-made batch of that day (7 PRs, PR 477): the only conflict was a generated
file. Same day, owner: "check the GitHub before running thousands of tests: some of them already passed" - 5 of those 7
PRs were RED on windows-latest; collect takes only PRs green at their own head.

Never: force-push, hand-resolve a conflict, batch a red or parked PR, bisect an infrastructure red. Data is
batch.yaml. Exit 0 done, 3 refused or left something out (with why), 2 bad usage.
"""
import argparse
import calendar
import hashlib
import json
import math
import os
import re
import subprocess
from fieldkit import proc as fkproc
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import emit
from . import mergeproof as mp
from . import slowpart
from . import strikes
from . import train
from fieldkit.core.settings import load_yaml

POLICY = Path(__file__).with_name("batch.yaml")
JOURNAL = "batch.jsonl"
MARK = re.compile(r"<!-- fieldkit-batch (\{.*?\}) -->", re.S)


def policy(path=None):
    return (load_yaml(Path(path or POLICY).read_text(encoding="utf-8")) or {}).get("batch") or {}


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def stamp(now=None):
    return time.strftime("%Y%m%d-%H%M", time.gmtime(now))


def train_cfg(pol=None):
    return (pol or policy()).get("train") or {}


def train_on(slug, pol=None):
    """True when `slug` merges by the train (batch.yaml train.repos; "*" = every repository)."""
    if os.environ.get("FIELDKIT_TRAIN") == "off":         # one switch: this process merges each PR alone
        return False
    repos = [str(r).lower() for r in train_cfg(pol).get("repos") or []]
    return "*" in repos or str(slug or "").lower() in repos


def keeper_runs_train(slug, root=None):
    """True when the copy the keeper timer runs from has the train for `slug`. A session on newer code must not label a
    PR nobody will pick up: until that copy is updated, the PR takes auto-merge as before."""
    from ..core import settings
    path = Path(root or settings.state_root()) / "fieldkit" / "method" / "batch.yaml"
    return path.is_file() and train_on(slug, policy(path))


def train_label(pol=None):
    return train_cfg(pol).get("label") or "train"


def in_train(pr, pol=None):
    """True when the PR waits for the train (its label), whatever its auto-merge says."""
    return any((x or {}).get("name") == train_label(pol) for x in pr.get("labels") or [])


def tested_batch_pr(pr):
    """G19.569: a train batch that is in its tests and may merge. A DRAFT batch pull request is the next bundle, tested
    beside it and never merged before the first one did (`_open_prepared`)."""
    return is_batch_pr(pr) and not pr.get("isDraft")


def is_batch_pr(pr):
    """A PR `batch run` opened (never a `before-pr` or job PR, which belongs to its own session)."""
    return str(pr.get("headRefName") or "").startswith("night/batch-") and str(pr.get("title") or "").startswith("batch ")


def journal(repo, kind, **kw):
    """One row of the batch journal (the clone's git folder; both machines' sessions read it with `batch status`)."""
    row = dict(kw, kind=kind, at=_now())
    with (mp.state_dir(repo) / JOURNAL).open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row, sort_keys=True) + "\n")
    if kind == "merged":                    # the rows this merge finishes and the places they held: looked at now
        from ..lifecycle import keeper
        keeper.merge_done()
    return row


def _of_kinds(lines, kinds):
    """The rows of these kinds; a line without the words of one is passed by, never parsed."""
    marks = [f'"kind": "{k}"' for k in kinds]
    for line in lines:
        if any(m in line for m in marks):
            row = json.loads(line)
            if row.get("kind") in kinds:      # the words can stand inside another value too
                yield row


def journal_rows(repo, last=0, kinds=()):
    """The rows of the journal one at a time, oldest first: `last` = only that many from its end, `kinds` = only rows of
    these kinds. A line of another kind is never parsed, so a reader pays for the rows it asked for. Measured
    2026-12-30: 22,215 rows took 23 MB at each whole read, and 19,271 of them were of three kinds the merge run skips."""
    from ..core import filecache
    p = mp.state_dir(repo) / JOURNAL
    if not p.is_file():
        return
    lines = filecache.tail_lines(p, last) if last else filecache.iter_lines(p)
    yield from _of_kinds(lines, kinds) if kinds else (json.loads(x) for x in lines if x.strip())


def read_journal(repo, last=0, kinds=()):
    """-> `journal_rows` as a list. A reader of the whole journal names its `kinds`: the file grows without a limit
    (16,000 rows in 13 days)."""
    return list(journal_rows(repo, last, kinds))


# -- GitHub, through gh (a fake in the tests) --------------------------------------------------------------------------
class BatchGH(train.GH):
    BFIELDS = ("number,title,headRefName,baseRefName,headRefOid,isDraft,createdAt,state,autoMergeRequest,"
               "labels,mergeable,updatedAt")

    def batch_prs(self):
        # G19.251: 1000 = batch.yaml batch.max, one number; a full list means PRs past it wait for the next batch
        return self.keep_files(self._json("pr", "list", "-R", self.slug, "--state", "open", "--limit", "1000", "--json",
                                          self.BFIELDS + ",files"))

    def create_pr(self, branch, base, title, body, draft=False):
        rc, out, err = self._gh("pr", "create", "-R", self.slug, "--head", branch, "--base", base, "--title", title,
                                "--body", body, *(["--draft"] if draft else []))
        m = re.search(r"/pull/(\d+)", out or "")
        return (int(m.group(1)) if m else None), (err or out).strip()[-300:]

    def ready(self, n):
        """A bundle opened as a draft (G19.569) becomes a real pull request: only now can GitHub merge it."""
        return self._gh("pr", "ready", str(n), "-R", self.slug)[0] == 0

    def auto_merge(self, n, head, base="main"):
        from .ship import derived_wanted, expected_contexts
        have = self.required_checks(base)
        if not set(derived_wanted(self.slug, have, None, expected_contexts(self.slug))) <= set(have):      # --auto would merge without them
            return False, "auto-merge not enabled: the base does not require both OS checks"
        rc, out, err = self._gh("pr", "merge", str(n), "-R", self.slug, "--auto", "--merge", "--match-head-commit", head)
        return rc == 0, (out + err).strip()[-300:]

    def main_moved(self, head, base="main"):
        """-> (commits main has that `head` lacks, [files main changed since the merge base]); None when unreadable."""
        d = self._json("api", f"repos/{self.slug}/compare/{head}...{base}") or {}
        if "ahead_by" not in d:
            return None
        return int(d["ahead_by"]), [f.get("filename", "") for f in d.get("files") or []]

    NOW_PAGE = 50                                      # pull requests in one question

    def prs_now(self, numbers):
        """{number: {"state", "headRefOid"}} of exactly these pull requests, as GitHub has them at this moment: one
        question for NOW_PAGE of them (G19.132: 19 to 33 `gh pr view` in every run of the queue). One GitHub leaves out is
        missing here, and the caller asks for it alone."""
        owner, name = self.slug.split("/", 1)
        out, numbers = {}, sorted({int(n) for n in numbers})
        for i in range(0, len(numbers), self.NOW_PAGE):
            asks = " ".join(f"p{n}: pullRequest(number: {n}) {{ number state headRefOid }}" for n in numbers[i:i + self.NOW_PAGE])
            d = self._json("api", "graphql", "-f", f'query=query {{ repository(owner: "{owner}", name: "{name}") {{ {asks} }} }}')
            repo = ((d or {}).get("data") or {}).get("repository") or {}
            out.update({r["number"]: r for r in repo.values() if r and r.get("state") and r.get("headRefOid")})
        return out

    CLOSED_PAGE = 200                                  # a full answer is a cut one: `lost_heads` says so

    def closed_unmerged(self, day=None):
        """Pull requests closed since `day` (ISO date; default yesterday) that GitHub did not merge: [{number, headRefOid}]."""
        since = day or time.strftime("%Y-%m-%d", time.gmtime(time.time() - 86400))
        return self._json("pr", "list", "-R", self.slug, "--state", "closed", "--limit", str(self.CLOSED_PAGE), "--search",
                          f"closed:>={since} is:unmerged", "--json", "number,headRefOid,headRefName,title") or []

    def close(self, n, comment):
        rc, _, err = self._gh("pr", "close", str(n), "-R", self.slug, "--comment", comment)
        return rc == 0, err.strip()[-200:]

    def required_ok(self, head, need):
        return train.ci_verdict(self.check_runs(head), head, need=tuple(need), slug=self.slug,
                                workflows=self._json("api", f"repos/{self.slug}/actions/runs?head_sha={head}", "--jq",
                                                     "[.workflow_runs[] | {name, status, conclusion}]") or [])


# -- fresh run: a green CI that ran on an older main is not proof (G12.5, owner 2026-12-21) -------------------------------
# Measured on the last 300 merges of main (git merge-base of each PR against main's head):
#   always  300 of 300 PRs get a second run;  behind 175 (58%);  files meet 35 (12%);  behind + main changed code or docs
#   171 (57%).  "files meet" is cheap but would have caught NEITHER 2026-12-21 red (METHODS.md vs the parser in another
#   file; README.md vs tests/test_readme_langs.py: the files differ, the meaning meets). "matters" catches both and
#   skips the 43% where main only moved plan/state files. At 1,000 merges a day the second run is shared by a joined
#   group, so the cost is runs per group, not per PR.
FRESH_AREAS = ("fieldkit/", "tests/", "docs/", "README", "rules/", ".github/")

def needs_fresh_run(moved, pol=None):
    """Pure. `moved` = (commits main is ahead, files main changed) or None (unreadable: test again, fail closed).
    Rule from batch.yaml `train.fresh_rule`: always | behind | meet | matters (default)."""
    rule = ((pol or {}).get("fresh_rule") or "matters")
    if moved is None or rule == "always":
        return True
    ahead, files = moved
    if ahead <= 0:
        return False
    if rule == "behind":
        return True
    return any(str(f).startswith(FRESH_AREAS) for f in files)

TAIL_ROWS = 2000    # the journal rows a reader of "what happened lately" takes: it grows without a limit


def company_wait(repo, pr, pol=None, now=None):
    """Item 2: a lone PR that needs a fresh run waits `company_min` minutes (default 0: none, G19.297) for others. -> minutes left (0 =
    go now). The first sight is journaled; a slow CI is never cancelled, only this waiter gives up."""
    import time as _t
    now = now or _t.time()
    need = float((pol or {}).get("company_min", 0)) * 60
    # "seen", not "at": journal() writes its own `at`, a date in words, and the sum below stopped the whole train (G12.1)
    if need <= 0:
        return 0
    def seen_in(rows):
        return [x["seen"] for x in rows if x.get("kind") == "company-wait" and x.get("pr") == pr and "seen" in x]
    tail = read_journal(repo, last=TAIL_ROWS)            # G19.301: the tail first; the whole journal only when it is cut
    first = seen_in(tail) or (seen_in(read_journal(repo, kinds=("company-wait",))) if len(tail) >= TAIL_ROWS else [])
    if not first:
        journal(repo, "company-wait", pr=pr, seen=now)
        return math.ceil(need / 60)
    return max(0, math.ceil((need - (now - min(first))) / 60))

def company_left(repo, pol=None, now=None):
    """G19.450: {pr: minutes left} for each pull request the journal saw waiting for company, worked out from its first
    sight now; reads only, writes no row. A pull request with a later merged/dropped row is not waiting."""
    import time as _t
    now = now or _t.time()
    need, first, done = float((pol or {}).get("company_min", 10)) * 60, {}, set()
    for x in read_journal(repo, last=2000):
        if x.get("kind") == "company-wait" and "seen" in x:
            first.setdefault(x.get("pr"), x["seen"])
        elif x.get("kind") in ("merged", "dropped") and x.get("pr") is not None:
            done.add(x["pr"])
    return {pr: max(0, math.ceil((need - (now - t)) / 60)) for pr, t in first.items() if pr not in done and now - t < 86400}

# -- 1. collect --------------------------------------------------------------------------------------------------------
READERS = 8        # CI answers read side by side (2026-12-23: 66 requests one after another took 5 minutes, 143 calls)


def _not_wanted(pr, pol, parked, back=None):
    """Why this request is not for a batch, from the list alone; "" when its CI decides."""
    if pr.get("isDraft"):
        return "draft"
    if pr["headRefName"].startswith("night/batch-"):
        return "a batch branch itself"
    if not (pr.get("autoMergeRequest") or in_train(pr, pol)):
        return "not declared final (no auto-merge, no train label)"
    if pr["number"] in (back or {}):
        return f"its job was sent back by the reviewer: {back[pr['number']]}"
    return "parked: its own CI failures beat every model allowed now" if parked(pr["headRefName"]) else ""


def sent_back_prs(slug, heads=None):
    """G19.156: {pull request number: why} for every pull request of `slug` whose newest verdict sends it back, whatever its
    label says (the job's own next push sets the label again). A second round is a new job on the same pull request, so
    the verdict reported last decides over all its jobs; a job with no verdict decides nothing. One read of the ledger.
    G19.161, the way out: with `heads` ({number: head now}), a request whose head is not the commit the verdict judged
    is free (a repair came after it). A verdict whose commit was not read holds until a new verdict."""
    from fieldkit.lifecycle import tasks
    newest = {}
    for t in tasks.ledger().values():
        at, held = tasks.pr_address(t.get("pr")), tasks.stands_sent_back(t)
        if at and at[0] == slug.lower() and held is not None:
            why = " ".join(str(t.get("verdict_why") or "its job was sent back").split())[:120]
            newest[at[1]] = max(newest.get(at[1], ("",)), (str(t.get("reported") or ""), held, why,
                                                           str(t.get("verdict_head") or "")))   # same second: held
    return {n: why for n, (_, held, why, head) in newest.items() if held and not _repaired(heads, n, head)}


def _heads(prs):
    return {p["number"]: p["headRefOid"] for p in prs}


def _repaired(heads, n, judged):
    """G19.161: True when the pull request's head now is another commit than the one its verdict judged."""
    return bool(heads and judged and heads.get(n) not in (None, judged))


def collect(gh, pol=None, max_n=None, parked=strikes.parked_for, only=None, sent_back=sent_back_prs):
    """-> {"take": [rows], "left": [{pr, why}]}: oldest first. Each PR is judged at its CURRENT head, from GitHub.
    `only` (--only N ...) is applied before any CI read: 2026-12-09 main went red because `build --only 0` still read
    the CI of every open PR and GitHub answered "slow down" (secondary rate limit) to the e2e jobs."""
    pol = pol or policy()
    limit = max_n or pol.get("max") or 50
    # 2026-12-10: e2e-ship-batch-collect read the CI of every open PR (2 calls each) on two runners and drained the
    # CI token. A full batch reads no more CI, and the reads stop at a budget: the rest wait for the next batch.
    budget = max(2 * limit, 4)
    reads, take, left, rest = 0, [], [], []

    def leave(pr, why):
        left.append({"pr": pr["number"], "branch": pr["headRefName"], "why": why})
    prs = gh.batch_prs()
    back = sent_back(gh.slug, _heads(prs))
    for pr in sorted(prs, key=lambda p: (p.get("createdAt") or "", p["number"])):
        if only and pr["number"] not in only:         # an empty --only means every PR, as before
            continue                                  # not asked for: no CI read, not listed
        why = _not_wanted(pr, pol, parked, back)
        leave(pr, why) if why else rest.append(pr)
    need = pol.get("need_checks") or train.NEED_OS
    with ThreadPoolExecutor(READERS) as pool:
        # never more reads at once than places left, so a full batch still reads no more CI
        while room := max(0, min(READERS, limit - len(take), budget - reads, len(rest))):
            now, rest = rest[:room], rest[room:]
            reads += room
            for pr, (state, detail) in zip(now, pool.map(lambda x: gh.required_ok(x["headRefOid"], need), now)):
                if state == "green":
                    take.append({"pr": pr["number"], "branch": pr["headRefName"], "head": pr["headRefOid"],
                                 "title": pr.get("title") or "", "auto": bool(pr.get("autoMergeRequest"))})
                else:
                    what = "send it back to its own fix first" if state == "red" else "wait for it"
                    leave(pr, f"its own CI is {state} ({detail}): {what}, never batched")
    full = f"over --max {limit}" if len(take) >= limit else f"CI read budget ({budget}) spent"
    for pr in rest:
        leave(pr, f"{full}: the next batch (its CI not read)")
    return {"take": take, "left": left, "reads": reads, "unread": len(rest)}   # G19.288 W22: reads left, said


# -- 2. build ----------------------------------------------------------------------------------------------------------
def _argv(a):
    return [str(x).replace("{python}", sys.executable) for x in a]


def _regenerate(work, pol, paths):
    """Run the generator of each path in `paths` that batch.yaml names -> the paths written. Raises RuntimeError."""
    done = []
    for g in pol.get("generated") or []:
        if g["path"] in paths and g.get("regenerate"):
            r = fkproc.run(_argv(g["regenerate"]), cwd=str(work), capture_output=True, text=True,
                               encoding="utf-8", errors="replace", env=mp._gen_env(), timeout=600)
            if r.returncode not in (g.get("ok_exit") or [0]):
                raise RuntimeError(f"the generator of {g['path']} failed (exit {r.returncode}): "
                                   f"{(r.stderr or r.stdout).strip()[-200:]}")
            done.append(g["path"])
    return done


def _strangers(work, rng):
    """The commits of the range the identity guard refuses (R9); [] outside a GitHub clone: nothing is credited there."""
    from . import identity
    if "github.com" not in mp._git(work, "remote", "get-url", "origin", check=False).stdout:
        return []
    return identity.check_range(work, rng)


def _as_owner(work, before, member, label, who):
    """A member whose commits carry a placeholder identity joins as ONE commit of the same tree under the owner's: the
    guard refuses such a commit for ever, and the branch is never rewritten (2026-12-20: 89 of 104 open PRs had one, so no
    batch holding them could be pushed). -> "" or why not."""
    tree = mp.rev(work, "HEAD^{tree}")
    if tree == mp.rev(work, f"{before}^{{tree}}"):
        mp._git(work, "reset", "--hard", "--quiet", before)
        return "changes nothing: the batch already has this tree"
    mp._git(work, "reset", "--soft", before)
    c = mp._git(work, *who, "commit", "-m", f"{member.get('title') or label}\n\nCarries {label} at {member['head'][:10]}: the "
                "same change as one commit, because its own commits have a placeholder identity.", check=False)
    if c.returncode:
        mp._git(work, "reset", "--hard", "--quiet", before)
        return f"commit refused: {(c.stdout + c.stderr).strip()[-300:]}"
    return ""


def _no_hooks(work):
    """git arguments under which a command runs NO hook. --no-verify skips only the checks before a commit: the hook
    after it (bytecode and generated files rebuilt) still ran once per member. G18.93, measured 2026-12-23 on the
    laptop: that commit took 3 to 10 s idle and 40 to 90 s under load, against 0.2 s without (12 members = 12 minutes
    before the batch's CI started). hook_once runs every hook once on the joined tree."""
    d = mp.common_dir(work) / "fieldkit-no-hooks"
    d.mkdir(exist_ok=True)
    return ("-c", f"core.hooksPath={d.as_posix()}")


def _ref(member):
    return member.get("frozen_ref") or f"refs/remotes/origin/{member['branch']}"


def owner_files(paths):
    """The files of a member that no model may change, by the one list the guard itself uses. 2026-12-23: a job's change of
    hardlines.py passed its own CI and stood in batch PR 2851; a person saw it, no check did."""
    from ..autopilot import hardlines
    return [p for p in paths if hardlines.ENFORCING.search(p)]


def owner_yes(owners, messages, text_of=None):
    """True when a commit cites an approved inbox item (`Owner-approved: inbox N`) whose text names EVERY one of these
    files: the push gate's own rule (method/ownerfiles.py). Such a change rides the train like any other.
    G19.528, 2026-12-28: pull requests 4107 and 4125 carried the owner's yes, were green, and were left out of six
    batches in 35 minutes; the line said which command merges them and nobody ran it. A yes the owner gave must not
    need a second person to carry it; a change with no yes is left out as before (PR 2851, 2026-12-23)."""
    from . import ownerfiles
    text = (text_of or ownerfiles.approved_text)({int(n) for n in ownerfiles.CITED.findall(messages or "")})
    return bool(owners) and all(f in text for f in owners)


def merge_member(work, member, pol, who, verify=True):
    """Merge one PR head into the checked-out batch branch. -> {"ok": True, "regenerated": [...]} or
    {"ok": False, "why", "files"}; on a refusal the tree is back as it was (merge --abort). verify=False: the commit
    hooks do not run for this member, because build runs them ONCE for all of them (hook_once)."""
    who = who if verify else (*who, *_no_hooks(work))
    g = {x["path"]: x for x in pol.get("generated") or []}
    ref = _ref(member)
    before = mp.rev(work, "HEAD")
    r = mp._git(work, *who, "merge", "--no-ff", "--no-commit", ref, check=False)
    conflicted = mp._git(work, "diff", "--name-only", "--diff-filter=U").split()
    left = []
    for path in conflicted:
        if path in g and g[path].get("driver"):
            if not mp._resolve_with_driver(work, path):
                left.append(path)
        elif path in g:
            mp._git(work, "checkout", "--theirs", "--", path, check=False)   # replaced by its generator below
        else:
            left.append(path)
    if left or (r.returncode and not conflicted):
        mp._git(work, "merge", "--abort", check=False)
        return {"ok": False, "files": left or [], "why": ("a real conflict in " + ", ".join(left)) if left else
                f"merge failed: {(r.stderr or r.stdout).strip()[-200:]}"}
    regen = []
    try:
        regen = _regenerate(work, pol, set(conflicted))
    except RuntimeError as e:
        mp._git(work, "merge", "--abort", check=False)
        return {"ok": False, "files": [], "why": str(e)}
    for p in regen + [c for c in conflicted if c in g]:
        mp.add_path(work, p)
    label = f"PR #{member['pr']} ({member['branch']})" if "pr" in member else member["branch"]
    c = mp._git(work, *who, "commit", "-m", f"Merge {label} into the batch", check=False)
    if c.returncode:
        mp._git(work, "merge", "--abort", check=False)
        return {"ok": False, "files": [], "why": f"commit refused: {(c.stdout + c.stderr).strip()[-300:]}"}
    if _strangers(work, f"{before}..HEAD"):
        why = _as_owner(work, before, member, label, who)
        if why:
            return {"ok": False, "files": [], "why": why}
    return {"ok": True, "regenerated": sorted(set(regen) | {x for x in conflicted if x in g})}


def integration_gaps(work, base):
    """The refusal `ship push` would make on this tree, as lines: asked after every member, so the member that brings a
    gap is known and left out (B and E, 2026-12-11: one PR with gaps blocked the whole queue)."""
    from ..integration import gate
    return gate.guard(work, base)["lines"]


def hook_once(work, start, branch, who, n):
    """The commit hook ONCE for the whole batch instead of once per member (2026-12-23, measured on the laptop: 53 of the
    57 s a member took to join were its hook; 12 members = 11 min before the batch's CI even started). Every member's
    change is staged together on the base, committed WITH the hook, and that commit is thrown away. -> "" when the hook
    passed and wrote nothing itself, else why: build then joins the members again one by one with the hook, so the one
    it refuses is named and left out exactly as before."""
    head = mp.rev(work, "HEAD")
    mp._git(work, "checkout", "--quiet", "--detach", start)
    try:
        mp._git(work, "merge", "--squash", "--quiet", head)
        c = mp._git(work, *who, "commit", "-m", f"batch: the commit hook once for {n} members", check=False)
        if c.returncode:
            return f"the hook refused the joined tree: {(c.stdout + c.stderr).strip()[-300:]}"
        if mp.rev(work, "HEAD^{tree}") != mp.rev(work, f"{head}^{{tree}}"):
            return "the hook changed a file itself"
        return ""
    except RuntimeError as e:
        return str(e)
    finally:
        mp._git(work, "reset", "--hard", "--quiet", check=False)
        mp._git(work, "checkout", "--quiet", "-B", branch, head, check=False)


def _gate(work, base):
    """The static gates a push runs, asked without pushing. -> (passes, the gates' words)."""
    from . import shippreflight
    pf = shippreflight.preflight(work, base, at="batch")     # G19.162: never a gate that is only for a session's push
    return bool(pf.get("ok")), "" if pf.get("ok") else shippreflight.refusal(pf)


def _out_of_time(p):
    """True when every gate that refused this push only ran out of its own time: it judged nothing."""
    failed = (p.get("preflight") or {}).get("failed") or []
    return not p.get("ok") and bool(failed) and all("TimeoutExpired" in (f.get("said") or "") for f in failed)


def refused_alone(work, start, branch, joined, pol, who, base, said):
    """The push gates refused the joined tree: which member do they refuse ALONE on the base? Only the members whose
    files the refusal names are asked; when it names none, every member. -> [(member, the gates' words)].
    G18.94, 2026-12-23 14:26: a batch of 13 was refused for the proof rows of two members. The refusal stopped the
    whole batch and named nobody, and the next run built the same 13 again: 25 minutes a round, nothing merged."""
    named = named_by(work, start, joined, said)
    asked = [(m, _alone(work, start, branch, m, pol, who, base)) for m in named or joined]
    bad = [(m, why) for m, why in asked if why and "TimeoutExpired" not in why]   # a busy machine is not the member's fault
    return bad or only_together(named, joined, asked, said)


def named_by(work, start, joined, said):
    """The members that change a file the refusal's words name."""
    files = {m["pr"]: mp._git(work, "diff", "--name-only", f"{start}...{_ref(m)}").split() for m in joined}
    return [m for m in joined if any(f in said for f in files[m["pr"]])]


def _alone(work, start, branch, m, pol, who, base):
    """The gates' words for one member alone on the base; '' when they pass it or it could not be joined."""
    mp._git(work, *_no_hooks(work), "checkout", "--quiet", "-B", branch, start)
    if not merge_member(work, m, pol, who, verify=False)["ok"]:
        return ""
    ok, why = _gate(work, base)
    return "" if ok else why


GATE_ALONE = "alone on today's main the gates a push runs refuse it"
GATE_TOGETHER = ("alone on today's main the gates pass it; joined with the other changes of the batch they refuse the "
                 "batch and name a file this change changes, so it waits for the next batch and the rest merges")


def only_together(named, joined, asked, said):
    """Nobody is refused alone, yet the joined batch is: the members whose files the refusal names leave, the rest
    merges. Never when the refusal names every member or an ask got no clean answer (nobody is put out on a guess).
    G19.510, 2026-12-28 12:11-12:34: one change moved a plan row a rule on main named as proof; each of 16 changes was
    green alone, the batch was refused three times in 23 minutes and merged nothing."""
    if not named or len(named) == len(joined) or any(why for _, why in asked):
        return []
    return [(dict(m, what=GATE_TOGETHER), said) for m in named]


def _refused_here(work, before, seen, gaps, base):
    """Why a member that merged cleanly still may not ride: {} when it may."""
    owners = owner_files(mp._git(work, "diff", "--name-only", before, "HEAD").splitlines())
    if owners and not owner_yes(owners, mp._git(work, "log", f"{before}..HEAD", "--format=%B")):
        return {"why": f"changes {', '.join(owners)}: the train never takes a file only the owner changes; "
                       "`fieldkit ship ci-wait PR --merge` merges it when an approved inbox item names the file"}
    new = [x for x in gaps(work, base) if x not in seen]
    return {"gaps": new, "why": f"not built in (docs/INTEGRATION.md): {len(new)} gap(s), first: {new[0]}"} if new else {}


def _newest_head(work, m):
    """G19.160: a pull request is merged at the head of this moment, not the one collect read; both heads are kept."""
    if "pr" not in m:
        return m
    built = mp._git(work, "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{m['branch']}", check=False).stdout.strip()
    return dict(m, frozen_ref=built, collected_head=m.get("head"), head=built) if built else m


def _join(repo, work, members, base, branch, pol, who, gaps, verify):
    """Each member merged into the batch branch in turn. -> (joined, left); every one is a journal row."""
    joined, left = [], []
    seen = set(gaps(work, base))
    for m in members:
        before = mp.rev(work, "HEAD")
        m = _newest_head(work, m)
        got = merge_member(work, m, pol, who, verify)
        if got["ok"] and (no := _refused_here(work, before, seen, gaps, base)):
            mp._git(work, "reset", "--hard", "--quiet", before)
            got = {"ok": False, "files": [], **no}
        if got["ok"]:
            joined.append(dict(m, regenerated=got["regenerated"]))
            journal(repo, "joined", pr=m.get("pr"), source=m["branch"], branch=branch, regenerated=got["regenerated"],
                    head=m.get("head"), collected_head=m.get("collected_head"))
        else:
            identity = {"pr": m["pr"]} if "pr" in m else {"source": m["branch"]}
            extra = {"gaps": got["gaps"]} if got.get("gaps") else {}
            if got["files"] and not joined:              # nothing joined yet: it conflicts with the base itself
                extra["alone"] = True
            left.append(dict(identity, why=got["why"], files=got["files"], **extra))
            journal(repo, "left-out", pr=m.get("pr"), source=m["branch"], branch=branch,
                    why=got["why"], files=got["files"])
    return joined, left


def build(repo, members, base="main", pol=None, name=None, push=None, work=None, *, publish=True, gaps=None):
    """-> {"ok", "branch", "members": [...], "left": [{pr, why, files}], "head"}. `push(work, base)` is ship.push."""
    pol = pol or policy()
    branch = name or pol.get("branch", "night/batch-{stamp}").format(stamp=stamp())
    # its own clone: the merge train checks branches out in train-clone while a batch is joining (2026-12-20: 31 of 31
    # PRs left out with "Merge with strategy ort failed" because the train switched the branch under the batch)
    work = work or train.clone_for(repo, "batch-clone")
    mp._git(work, "fetch", "--quiet", "origin", check=False)
    if mp._git(work, "status", "--porcelain").strip() or (Path(work) / ".git" / "MERGE_HEAD").exists():
        mp._git(work, "merge", "--abort", check=False)
        mp._git(work, "reset", "--hard", "--quiet")       # the train's own clone: a crash left it half-merged
    mp._git(work, "checkout", "--quiet", "-B", branch, f"refs/remotes/origin/{base}")
    who, start = mp.identity(work), mp.rev(work, "HEAD")
    gaps = gaps or integration_gaps
    once = len(members) > 1                              # one member: its own hook is the one run
    t0 = time.monotonic()
    joined, left = _join(repo, work, members, base, branch, pol, who, gaps, verify=not once)
    parts = {"join": round(time.monotonic() - t0, 1)}   # G19.571 step 1: seconds of each part, written on the built row
    if once and joined:
        t0 = time.monotonic()
        why = hook_once(work, start, branch, who, len(joined))
        parts["hook"] = round(time.monotonic() - t0, 1)
        journal(repo, "hook-once", branch=branch, members=len(joined), ok=not why, why=why)
        if why:                                          # the hook has an objection: one by one, so it names whose
            mp._git(work, "reset", "--hard", "--quiet", start)
            joined, left = _join(repo, work, members, base, branch, pol, who, gaps, verify=True)
    rep = {"branch": branch, "members": joined, "left": left, "work": str(work)}
    if not joined:
        return dict(rep, ok=False, state="empty", next="no PR could be joined; nothing was pushed")
    fixed = []
    t0 = time.monotonic()
    try:
        fixed = _regenerate(work, pol, set(pol.get("after_merge") or []))
    except RuntimeError as e:
        return dict(rep, ok=False, state="generator-failed", error=str(e), next="fix the generator; nothing was pushed")
    changed = [p for p in fixed if mp._git(work, "status", "--porcelain", "--", p).strip()]
    if changed:
        for p in changed:
            mp.add_path(work, p)
        c = mp._git(work, *who, "commit", "-m", "batch: generated files regenerated after the last merge", check=False)
        if c.returncode:
            return dict(rep, ok=False, state="commit-refused", error=(c.stdout + c.stderr).strip()[-300:],
                        next="the hook refused the regeneration commit; read why")
    if publish:                                          # tests a batch proved flaky travel with the next batch
        from . import flaky
        flaky.carry(work, who=who)
    parts["generate"] = round(time.monotonic() - t0, 1)
    head = mp.rev(work, "HEAD")
    if not publish:
        return dict(rep, ok=True, state="prepared", head=head)
    if push is None:
        from .ship import queue_push as push
    t0 = time.monotonic()
    p = push(work, base)
    if _out_of_time(p):                                  # G18.130: asked once more, never member by member (6 minutes)
        p = push(work, base)
    if not p.get("ok") and p.get("state") == "preflight" and not _out_of_time(p):
        said = " ".join([str(p.get("error") or "")] + [f.get("said") or "" for f in p.get("preflight", {}).get("failed", [])])
        bad = refused_alone(work, start, branch, joined, pol, who, base, said)
        if bad:                                          # they leave at their heads; the rest is built again and pushed
            for m, why in bad:
                journal(repo, "gate-refused", pr=m["pr"], head=m["head"], branch=branch, why=why[:600])
            out = {m["pr"] for m, _ in bad}
            b = build(repo, [m for m in members if m["pr"] not in out], base, pol, branch, push, work, gaps=gaps)
            return dict(b, refused=[dict(m, why=why) for m, why in bad] + b.get("refused", []))
    if not p.get("ok"):
        return dict(rep, ok=False, state="push-refused", head=head, gate=p.get("state"), error=p.get("error") or p.get("state"),
                    reasons=_reasons(p), next=p.get("next", "nothing was forced"))
    parts["push"] = round(time.monotonic() - t0, 1)
    refusals_over(repo)
    journal(repo, "built", branch=branch, head=head, members=[m["pr"] for m in joined], left=[x["pr"] for x in left],
            parts_s=parts, preparer_busy=preparer_busy(repo))
    return dict(rep, ok=True, state="built", head=head, next=f"fieldkit ship batch run (opens one PR from {branch})")


def before_pr(repo, branches, base="main", *, clone=train.clone_for, shipper=None, pol=None, gh=None, job=""):
    """Freeze local branch heads, then ship one combined tree using the normal protected PR path."""
    from .. import admission
    from . import ship

    branches = list(dict.fromkeys(branches))
    if len(branches) < 2 or base in branches:
        raise RuntimeError("name at least two distinct local change branches, excluding the base")
    members = []
    for branch in branches:
        ref = f"refs/heads/{branch}"
        valid = mp._git(repo, "check-ref-format", ref, check=False).returncode == 0
        head = mp.rev(repo, f"{ref}^{{commit}}") if valid else None
        if not head or not re.fullmatch(r"[a-f0-9]{40}", head):
            raise RuntimeError(f"no local branch {branch!r}")
        members.append({"branch": branch, "head": head, "frozen_ref": head})
    if len({m["head"] for m in members}) != len(members):
        raise RuntimeError("each local change branch must contribute a distinct head")
    open_sources = {pr["headRefName"] for pr in (gh or BatchGH(repo)).batch_prs()} & set(branches)
    if open_sources:
        raise RuntimeError("these changes already have PRs: " + ", ".join(sorted(open_sources)))

    state = mp.state_dir(repo)
    slot = admission.try_take(1, kind="ship", label="batch before PR", root=state / "batch-before-pr-lock")
    if slot is None:
        raise RuntimeError("another pre-PR batch owns its checkout; retry after it finishes")
    try:
        work = clone(repo, "batch-before-pr-clone")
        base_head = mp.rev(work, f"refs/remotes/origin/{base}^{{commit}}")
        if not base_head:
            raise RuntimeError(f"cannot resolve origin/{base}")
        fingerprints = [base_head, *(m["head"] for m in members)]
        key = hashlib.sha256("\n".join(fingerprints).encode()).hexdigest()[:20]
        branch = f"night/batch-local-{key}"
        if job:                                        # a retry keeps the job's batch PR, even after the base moved
            heads = [m["head"] for m in members]
            for rec in reversed(read_journal(repo, kinds=("prepared-before-pr",))):
                if (rec["kind"] == "prepared-before-pr" and rec.get("job") == job and rec.get("heads") == heads
                        and mp.rev(work, f"refs/remotes/origin/{rec['branch']}^{{commit}}") == rec["head"]):
                    branch = rec["branch"]
                    break
        remote_head = mp.rev(work, f"refs/remotes/origin/{branch}^{{commit}}")
        if remote_head:
            if not any(r["kind"] == "prepared-before-pr" and r.get("branch") == branch and r.get("head") == remote_head
                       for r in read_journal(repo, kinds=("prepared-before-pr",))):
                raise RuntimeError("the remote batch head does not match a locally recorded preparation")
            checked = mp._git(work, "checkout", "--quiet", "-B", branch, f"refs/remotes/origin/{branch}", check=False)
            if checked.returncode:
                raise RuntimeError("could not resume the previously pushed batch")
            return (shipper or ship.auto)(work, base=base)

        source = str(mp.common_dir(repo))
        for member in members:
            mp._git(work, "fetch", "--quiet", "--no-tags", source, member["head"])
        result = build(repo, members, base, pol=pol, name=branch, work=work, publish=False)
        if not result["ok"]:
            return result
        if len(result["members"]) < 2:
            return dict(result, ok=False, state="too-few-compatible", next="fewer than two changes joined; nothing was pushed")
        body = state / f"batch-local-{key}.md"
        rows = ["Combined local changes. CI checks the complete batch tree.", ""]
        rows += [f"- `{m['branch']}` at `{m['head']}`" for m in result["members"]]
        rows += [f"- Left out `{m['source']}` ({m['why']})" for m in result["left"]]
        body.write_text("\n".join(rows) + "\n", encoding="utf-8")
        journal(repo, "prepared-before-pr", branch=branch, head=result["head"], sources=branches, job=job,
                heads=[m["head"] for m in members])
        shipped = (shipper or ship.auto)(work, base=base, title=f"Fieldkit batch of {len(result['members'])} changes",
                                         body_file=str(body))
        journal(repo, "before-pr", branch=branch, head=result["head"], sources=branches, ok=shipped.get("ok", False))
        return {**result, **shipped}
    finally:
        slot.release()


def job_ship(repo, job, base="main", *, hold=False, title="", body_file="", normal=None, **kw):
    """`ship push --auto --job NAME`: the branches the caller assigned to one job go out as ONE PR (fix plan for
    extra CI runs, step 1). --hold records this branch as ready and pushes nothing; the same command without --hold
    adds the current branch and ships them all. One branch alone takes the normal path."""
    from . import ship, strikes

    branch = mp._git(repo, "rev-parse", "--abbrev-ref", "HEAD", check=False).stdout.strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", job) or branch in ("", "HEAD", base):
        raise RuntimeError("--job needs a plain name and a change branch checked out")
    if hold:
        journal(repo, "job-held", job=job, branch=branch)
        return {"ok": True, "state": "held", "branch": branch, "said": f"{branch}: held for job {job}; nothing pushed",
                "next": f"ready the job's other branches, then `fieldkit ship push --auto --job {job}` on the last one"}
    held = [r["branch"] for r in read_journal(repo, kinds=("job-held",)) if r["kind"] == "job-held" and r.get("job") == job]
    names = [b for b in dict.fromkeys([*held, branch]) if mp.rev(repo, f"refs/heads/{b}^{{commit}}")]
    parked = [b for b in names if strikes.parked_for(b)]
    if parked:                                         # a batch is never a way round TWO STRIKES
        raise RuntimeError(strikes.refusal(parked))
    alone = normal or (lambda: ship.auto(repo, base, title, body_file))
    if len(names) < 2:
        return alone()
    result = before_pr(repo, names, base, job=job, **kw)
    if result.get("state") == "too-few-compatible":    # the held branches conflict: nothing was pushed yet
        return dict(alone(), job=job, job_left_out=[b for b in names if b != branch])
    left = [m["source"] for m in result.get("left", [])]
    if left:
        result["said"] = f"{result.get('said', '')}; left out of job {job}: {', '.join(left)} (ship each on its own)"
    return result


# -- selection: what the batch's CI runs -------------------------------------------------------------------------------
class Unmapped(ValueError):
    """A changed file no test covers. One rule with .github/ci_tests.py: fail closed and name the file (F2.6)."""


def tests_of(repo, paths, base=None):
    from .. import testcost
    pl = testcost.plan(repo, base=base, paths=list(paths))
    if pl.get("unmapped"):                             # a file no test covers: fail closed, name it (never the full suite)
        raise Unmapped(f"no test covers {', '.join(pl['unmapped'][:5])}: map each in tests/testmap.yaml or give it a test")
    return set(pl["tests"])


def select(repo, member_files, regenerated=(), pol=None):
    """Item 8 (2026-11-12): a test a single member's green head already ran is not run again; a test two members both
    cover (a file they both touched, or a test covering both's files) is the integration risk and runs; so do the tests
    of the files the batch itself wrote (regenerated). -> {"tests": sorted, "proven": sorted, "owners": {test: [PR]}}.
    `member_files`: {pr: [changed paths]}."""
    pol = pol or policy()
    sel = pol.get("select") or {}
    owners = {}
    for pr, files in member_files.items():
        for t in tests_of(repo, files):
            owners.setdefault(t, []).append(pr)
    run, proven = set(), set()
    for t, who in owners.items():
        if len(who) >= 2 and sel.get("overlap_risk", True):
            run.add(t)
        elif sel.get("skip_proven", True):
            proven.add(t)
        else:
            run.add(t)
    if regenerated:
        run |= tests_of(repo, regenerated)
    proven -= run
    return {"tests": sorted(run), "proven": sorted(proven), "owners": {t: sorted(w) for t, w in sorted(owners.items())}}


# -- red: the culprit --------------------------------------------------------------------------------------------------
def failing_files(log):
    """-> the test FILES a failed log names (`FAILED tests/x.py::test_y`), and the ids."""
    ids = strikes.failed_tests(log)
    return {i.split("::")[0].replace("\\", "/") for i in ids}, ids


def failed_names(res):
    """The failed tests a finished run names, for the journal: at most ten."""
    return sorted(failing_files(res.get("log") or [])[1])[:10]


def owners_of(failed_files, member_tests):
    """-> {file: [PRs whose changed files that test file covers]}; `member_tests`: {pr: set(test files)}."""
    return {f: sorted(pr for pr, ts in member_tests.items() if f in {t.replace("\\", "/") for t in ts})
            for f in sorted(failed_files)}


def attribute(failed_files, member_tests):
    """The deterministic part: -> ("culprit", PR) when exactly one member owns every failing test file that has an
    owner; ("candidates", [PRs]) to bisect among (the members that own any failing file; all members when none does).
    A failed file no member owns blames nobody and clears nobody: 2026-12-23, batch PR 2777, the name `tests/t.py` was
    read from a source line a traceback printed, had no owner and emptied the common owners of the real failing test:
    22 members went into halves for what one member's change broke."""
    own = {f: prs for f, prs in owners_of(failed_files, member_tests).items() if prs}
    if own:
        common = set.intersection(*[set(v) for v in own.values()])
        if len(common) == 1:
            return "culprit", next(iter(common))
        pool = sorted(common or {pr for v in own.values() for pr in v})
        if pool:
            return "candidates", pool
    return "candidates", sorted(member_tests)


SAID = re.compile(r"\bFAILED\s|\bE {3,}\S")      # the lines where a failed test speaks
PATHISH = re.compile(r"[\w./\\-]+")


def named_members(log, member_files, skip=()):
    """-> {pr: [files]}: the files only ONE member changes that the failed tests name in what they said. A test that
    reads the whole tree (every row file loads, every card has its page) is green in each member's own CI and red on
    the joined tree for the file one member brought, and it says which: that member is dropped, with no re-run and no
    halves. `skip`: the failed test files themselves (who owns a test is `attribute`'s question). A bare file name
    counts only with its extension; two members named = nobody is named here.
    2026-12-23, batch PR 2731: 35 members, the reason named the proof file of PR 2711; the batch was re-run (12 min)
    and split in halves (two more builds): 50 minutes for what the first log said."""
    who = {}
    for pr, files in member_files.items():
        for f in files:
            who.setdefault(str(f).replace("\\", "/"), set()).add(pr)
    by_name = {}
    for f, prs in who.items():
        if len(prs) == 1 and f not in skip:
            by_name.setdefault(f.rsplit("/", 1)[-1], []).append(f)
    out = {}
    for line in log or ():
        if not SAID.search(str(line)):
            continue
        for tok in PATHISH.findall(str(line)):
            tok = tok.replace("\\", "/").rstrip(".")
            if "." not in tok.rsplit("/", 1)[-1]:
                continue
            for f in by_name.get(tok.rsplit("/", 1)[-1], ()):
                if tok == f or f.endswith("/" + tok) or tok.endswith("/" + f):
                    out.setdefault(next(iter(who[f])), set()).add(f)
    return {pr: sorted(fs) for pr, fs in out.items()}


def bisect(members, is_green):
    """Halves: -> (culprit PR, runs). `is_green(subset)` builds that subset and runs the failing tests. The culprit is in
    the first half when the first half is red, else in the second; ceil(log2 n) runs. One culprit per call: a second
    one is found by the next round's red."""
    pool, runs = list(members), 0
    while len(pool) > 1:
        half = pool[:len(pool) // 2]
        runs += 1
        pool = pool[len(pool) // 2:] if is_green(half) else half
    return (pool[0] if pool else None), runs


def runs_allowed(n, pol=None):
    return math.ceil(math.log2(max(n, 2))) + int((pol or policy()).get("culprit", {}).get("max_rounds_extra", 1))


def find_culprit(log, member_files, repo=".", is_green=None, pol=None, tests_of_=None):
    """Red batch -> {"state": "infra" | "culprit" | "unexplained", ...}. Order: a runner-infrastructure signature
    re-runs (never bisects); failing test names -> members that own them; one owner = the culprit; else bisect."""
    pol = pol or policy()
    inf = strikes.infra(log) if (pol.get("culprit") or {}).get("infra_reruns", True) else ""
    if inf:
        return {"state": "infra", "why": inf, "next": "re-run the failed jobs (ci-wait does, 3 times per head)"}
    files, ids = failing_files(log)
    if not files:
        return {"state": "unexplained", "why": "no failing test name in the log and no infrastructure signature",
                "next": "a model explains this log: the cheapest capable rung (fieldkit counsel, haiku first); its "
                        "finding becomes a signature"}
    named = named_members(log, member_files, files)
    if len(named) == 1:
        pr, said = next(iter(named.items()))
        return {"state": "culprit", "pr": pr, "runs": 0, "failed": sorted(ids), "named": said,
                "how": f"the failed test names {said[0]}, a file only this pull request changes"}
    tmap = {pr: (tests_of_(pr) if tests_of_ else tests_of(repo, fs)) for pr, fs in member_files.items()}
    kind, val = attribute(files, tmap)
    rep = {"failed": sorted(ids), "owners": owners_of(files, tmap)}
    if kind == "culprit":
        return dict(rep, state="culprit", pr=val, runs=0, how="one member owns every failing test")
    if is_green is None:
        return dict(rep, state="candidates", candidates=val, why="several members own the failures; bisect needed")
    pr, runs = bisect(val, is_green)
    return dict(rep, state="culprit" if pr else "unexplained", pr=pr, runs=runs, candidates=val, how="bisect")



def brief_for(pr, branch, culprit, log):
    return (f"# PR #{pr} ({branch}) left the batch\n\nIts own CI was green at its head; "
            f"{culprit.get('what') or 'joined with the other members of the batch it fails'}.\nHow it was found: {culprit.get('how', '?')} "
            f"({culprit.get('runs', 0)} bisect run(s)).\nFailing tests: {', '.join(culprit.get('failed') or ['?'])}\n\n"
            f"Fix it on the PR's own branch (merge origin/main first, run the tests above), push with `fieldkit ship "
            f"push --auto`; it joins the next batch.\n\n## Log tail\n\n```\n" + "\n".join((log or [])[-40:]) + "\n```\n")


# -- 3/4. run ----------------------------------------------------------------------------------------------------------
def full_suite(pol=None):
    """W8: the batch's CI runs the WHOLE suite (default on); PR checks stay selected."""
    return bool(((pol or policy()).get("select") or {}).get("full_suite", True))


def body_of(members, left, tests=None, full=False):
    lines = [f"fieldkit ship batch: {len(members)} PRs, one branch, one CI, one merge.", "", "Members (merged in this order):"]
    lines += [f"- #{m['pr']} `{m['branch']}` at `{m['head'][:10]}`" for m in members]
    if left:
        lines += ["", "Left out of this batch:"] + [f"- #{x['pr']}: {x['why']}" for x in left]
    meta = {"members": [m["pr"] for m in members], "tests": tests}
    if full:
        meta["full"] = True
    return "\n".join(lines) + f"\n\n<!-- fieldkit-batch {json.dumps(meta, sort_keys=True)} -->\n"


def _selection(gh, members, repo, pol):
    """The test files the batch CI runs (item 8), or None = the normal selection (testcost could not answer).
    An unmapped file raises Unmapped: the batch is refused, same as ci_tests (F2.6)."""
    try:
        files = {m["pr"]: gh.files(m["pr"]) for m in members}
        regen = sorted({f for m in members for f in (m.get("regenerated") or [])})
        if full_suite(pol):
            # the whole suite runs, so the list is not read by CI: one question is left (is a file covered by no test?) and
            # it is asked ONCE for every member's files together (2026-12-23: one ask per member, 6 to 11 s each)
            every = sorted({f for fs in files.values() for f in fs} | set(regen))
            if every:
                tests_of(repo, every)
            return None
        return select(repo, files, regen, pol)["tests"]
    except Unmapped:
        raise
    except Exception:
        return None


def _unmapped_members(gh, members, work):
    """The members whose own changed files no test covers, each with the reason: they alone are left out."""
    out = []
    for m in members:
        try:
            tests_of(work, gh.files(m["pr"]))
        except Unmapped as e:
            out.append((m, str(e)))
        except Exception:  # noqa: BLE001 - not proven to be this member's: never blamed
            continue
    return out


GATES = ("preflight", "integration-gap", "stale-proofs")    # push refusals that say the same on the same heads


REPEAT = 3        # the same refusal this many times in a row is said once to Zero (G19.172)
REFUSALS = "batch-refusals.json"                            # {state: {reason: {"times": n, "told": bool}}}, streaks only
AFTER_SEND = ("unmapped", "pr-failed", "not-merged")        # refusals that come after a push that worked


def _refusals(repo):
    try:
        got = json.loads((mp.state_dir(repo) / REFUSALS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def _keep_refusals(repo, streaks):
    p = mp.state_dir(repo) / REFUSALS
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(streaks, sort_keys=True), encoding="utf-8")
    from ..core import heldfile
    heldfile.replace(tmp, p, reopen=False)


def refusals_over(repo, merged=False):
    """A push that worked ends the streaks of the build and the push; a merge ends every streak."""
    if old := _refusals(repo):
        _keep_refusals(repo, {} if merged else {k: v for k, v in old.items() if k in AFTER_SEND})


def _tell_zero(repo, text):
    """-> True when the note was sent. A test never writes to the real net."""
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return False
    try:
        r = fkproc.run([sys.executable, "-m", "fieldkit", "zero", "send", "--no-ack", text], capture_output=True,
                       text=True, cwd=str(repo), timeout=30)   # waiter: a best-effort note
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _reasons(p):
    from . import shippreflight
    return shippreflight.reasons(p.get("preflight") or {})


def open_refusals(repo, now=None):
    """G19.270: the refusals that still stand, each with its count and its age, read on every status call (the note to
    Zero is said once per streak; the status says it for every reader, every time). -> [line]."""
    now = time.time() if now is None else now
    return [f"REFUSED ({state}) {v['times']} times since {time.strftime('%Y-%m-%d %H:%M', time.localtime(v.get('since') or now))}"
            f" ({int((now - (v.get('since') or now)) / 60)} min): {k}"
            for state, rows in sorted(_refusals(repo).items()) for k, v in sorted(rows.items())]


def _due(now):
    return [k for k, v in now.items() if v["times"] >= REPEAT and not v["told"]]


def told_zero_once(repo, state, reasons, tell=None):
    """-> the reasons this call said to Zero: each stood in the last REPEAT refusals of this STATE and was not said yet.
    The count has its own small file: 4 to 39 journal rows lie between two refusals, so no window of the journal can
    hold a streak (G19.172). Each reason counts alone, in full: a second gate that refuses too, or a new reason after
    a told one, hides nothing. A note that could not be sent is tried again at the next refusal."""
    if state == "empty":                                    # nothing was ready: no refusal, and no end of a streak
        return []
    streaks = _refusals(repo)
    old = streaks.get(state, {})
    now = {k: {"times": old.get(k, {}).get("times", 0) + 1, "told": old.get(k, {}).get("told", False),
               "since": old.get(k, {}).get("since", time.time())} for k in reasons}
    streaks[state] = now
    _keep_refusals(repo, streaks)
    due = _due(now)
    if not due:
        return []
    text = f"MERGE QUEUE: refused {REPEAT} times in a row or more for the same reason ({state}): " + "; ".join(k[:600] for k in due)
    if not (tell(text) if tell else _tell_zero(repo, text)):
        return []
    for k in due:
        now[k]["told"] = True
    _keep_refusals(repo, streaks)
    journal(repo, "told-zero", state=state, why="; ".join(due), times=max(now[k]["times"] for k in due))
    _refusal_repair_row(state, due)
    return due


def _refusal_repair_row(state, due):
    """G19.270 (W34): a refused merge queue is a repair job, not only a note to one Zero session. One gap row per
    state, never a second one of the same name (the keeper starts it like any other open row)."""
    from ..lifecycle import keeper
    name = "G19.270-queue-refused-" + "".join(c if c.isalnum() else "-" for c in state)[:40]
    text = "The merge queue refused the same change again and again: " + "; ".join(k[:300] for k in due) + \
        "\n\nFind which gate refuses it, repair the cause in its own pull request. Done when the queue builds again."
    return keeper.write_gap_row(name, "OPEN (a refused merge queue, NOT started)", text)


def _stopped(repo, rep, state, error, next_, branch=None, heads=None, reasons=None):
    """A batch that opens no PR says why in the journal: it runs detached and nobody reads its output (2026-12-17 to
    2026-12-19: batches were pushed, none opened a PR, and no file said why)."""
    journal(repo, "stopped", branch=branch, state=state, why=error or next_ or state, **({"heads": heads} if heads else {}))
    told_zero_once(repo, state, reasons or [str(error or next_ or state)])
    return dict(rep, ok=False, state=state, error=error, next=next_)


def now_of(gh, numbers):
    """-> {number: row} for the numbers one question answered; {} when it failed or this `gh` has none: ask each alone.
    The answer is of this moment and is not kept: the next reader asks again."""
    ask = getattr(gh, "prs_now", None)
    numbers = list(dict.fromkeys(numbers))
    if not ask or len(numbers) < 2:
        return {}
    try:
        return ask(numbers)
    except (RuntimeError, ValueError, TypeError, AttributeError):
        return {}


def _all_merged(repo, gh, p):
    """True when every PR this batch was built from (the journal knows) is in main already: it has nothing to bring."""
    built = [x for x in read_journal(repo, kinds=("built",)) if x.get("kind") == "built" and x.get("branch") == p["headRefName"]]
    members = built[-1].get("members") if built else None
    now = now_of(gh, members or ())
    return bool(members) and all((now.get(n) or gh.pr(n)).get("state") == "MERGED" for n in members)


UNSETTLED_KINDS = ("built", "ci", "merged", "closed-batch", "stopped")      # what `_unsettled` reads


def _unsettled(rows):
    """-> [(batch PR, its built row)] for built batches with no merged, closed or stopped row after the run."""
    done = {x.get("pr") for x in rows if x.get("kind") in ("merged", "closed-batch")}
    ended = {x.get("branch") for x in rows if x.get("kind") in ("stopped", "closed-batch")}
    pr_of = {x["branch"]: x["pr"] for x in rows if x.get("kind") == "ci" and x.get("pr") and x.get("branch")}
    return [(pr_of[x["branch"]], x) for x in rows if x.get("kind") == "built" and x.get("branch") in pr_of
            and pr_of[x["branch"]] not in done and x["branch"] not in ended]


def _reads_merged(gh, n):
    try:
        return gh.pr(n).get("state") == "MERGED"
    except Exception:                       # could not look: nothing is written, the next run asks again
        return False


def note_merged(repo, gh, rows=None, limit=20):
    """G19.294: a batch GitHub (auto-merge) or another command merged after its run ended got no `merged` row, so
    `batch status` showed it built for ever and a reader waiting for the row never ended. Ask GitHub about the newest
    `built` rows that have no later outcome and write the row when it reads MERGED. -> the PR numbers written."""
    todo = _unsettled(read_journal(repo, kinds=UNSETTLED_KINDS) if rows is None else rows)[-limit:]
    wrote, now = [], now_of(gh, [n for n, _ in todo])
    for n, x in todo:
        if now[n]["state"] == "MERGED" if n in now else _reads_merged(gh, n):
            journal(repo, "merged", pr=n, members=x.get("members") or [], dropped=[], by="github")
            wrote.append(n)
    return wrote


def _open_batch(repo, gh, pol):
    """A train batch PR still open: "" when there is none, it failed or its members are in main by another way (closed
    here, on that proof), else why to wait. Never on age: a queued batch is slow, not dead (long horizon)."""
    for p in gh.batch_prs():
        if not tested_batch_pr(p):
            continue
        if _all_merged(repo, gh, p):                       # 2026-12-24: batch 3148 held the train and woke Zero for a merged PR
            gh.close(p["number"], "Closed by the merge train: every pull request in it is in main already.")
            journal(repo, "closed-batch", pr=p["number"], why="its members are merged")
            continue
        state, detail = gh.required_ok(p["headRefOid"], pol.get("need_checks") or train.NEED_OS)
        if state != "red" and p.get("mergeable") != "CONFLICTING":
            return f"batch PR #{p['number']} is still open ({state}): GitHub merges it when its checks are green"
        why = f"its CI is red ({detail})" if state == "red" else "it conflicts with main"
        gh.close(p["number"], f"Closed by the merge train: {why}. Its members go into a new batch.")
        drop_prepared(repo, f"the tested batch is out: {why}", gh)
        journal(repo, "closed-batch", pr=p["number"], why=why)
    return ""


def note_opened(repo, n, branch, members):
    """The batch pull request the train just made, noted before it waits: a process that ends still leaves the number."""
    return journal(repo, "opened", pr=n, branch=branch, members=[m["pr"] for m in members])


def settle_merged(repo, gh):
    """Every batch the train opened gets its end in the journal, whoever ended it. -> the rows written now.
    The train wrote "merged" only when its own wait saw green. A wait that gave up ("stays open with auto-merge on") or a
    process that ended left GitHub to merge the batch later, and no line said so (2026-12-27, batch 3527: merged with no
    line; a wait on that line ran 90 minutes). One question per batch that has no end yet; never on age."""
    rows = read_journal(repo, kinds=("opened", "merged", "closed-batch"))
    ended = {x.get("pr") for x in rows if x["kind"] in ("merged", "closed-batch")}
    waiting = {x["pr"]: x for x in rows if x["kind"] == "opened" and x.get("pr") not in ended}
    wrote = []
    for n, x in waiting.items():
        p = gh.pr(n) or {}
        if p.get("state") == "MERGED":
            wrote.append(journal(repo, "merged", pr=n, members=x.get("members") or [], dropped=[], late=True,
                                 merged_at=p.get("mergedAt") or ""))
        elif p.get("state") == "CLOSED":
            wrote.append(journal(repo, "closed-batch", pr=n, why="closed on GitHub", late=True))
    return wrote


def in_open_batch(repo, n):
    """G19.468: -> the number of the open batch that carries pull request `n`, else 0. Read from the journal (opened,
    no merged/closed-batch line yet); a journal that cannot be read says 0 (the caller then acts as before)."""
    try:
        rows = read_journal(repo)
    except (OSError, ValueError):
        return 0
    ended = {x.get("pr") for x in rows if x["kind"] != "opened"}
    return next((x["pr"] for x in reversed(rows) if x["kind"] == "opened" and x.get("pr") not in ended
                 and int(n) in (x.get("members") or [])), 0)


NOBODYS = ("unproven", "flake")      # ci-wait's words for a red no member is blamed for


FLAKES = "batch-flakes.json"                                # {test: {"bundles": [pr], "day": "Y-M-D", "told": bool}}


def _flakes_read(repo, today):
    try:
        seen = json.loads((mp.state_dir(repo) / FLAKES).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    day = lambda d: time.mktime(time.strptime(d, "%Y-%m-%d"))
    return {k: v for k, v in (seen if isinstance(seen, dict) else {}).items() if day(v.get("day", today)) > day(today) - 7 * 86400}


def _flake_entry(seen, t, n, today):
    """-> the day's entry of test T with bundle N added; a new day starts it again."""
    e = seen.get(t)
    if not e or e.get("day") != today:
        e = seen[t] = {"bundles": [], "day": today, "told": False}
    e["bundles"] += [n] * (n not in e["bundles"])
    return e


def flake_seen(repo, n, first, second, tell=None, today=None):
    """G19.566 step 3: a test that failed on the first run of a bundle and passed on its re-run is a flake; the journal
    wrote "flake" and nobody was told. A test that does it in two bundles of one day is said to Zero once, by name,
    with the bundles. -> the tests told now. Entries older than a week leave."""
    today = today or time.strftime("%Y-%m-%d")
    seen, told = _flakes_read(repo, today), []
    for t in sorted(set(failing_files(first or [])[1]) - set(failing_files(second or [])[1])):
        e = _flake_entry(seen, t, n, today)
        text = (f"MERGE QUEUE FLAKE: {t} failed and then passed in bundles {', '.join('#' + str(b) for b in e['bundles'])} today. "
                "A timing test that flakes is a measurement to read, not a run to repeat.")
        if len(e["bundles"]) > 1 and not e["told"] and (tell(text) if tell else _tell_zero(repo, text)):
            e["told"] = True
            told.append(t)
            journal(repo, "flake-told", test=t, bundles=e["bundles"])
    p = mp.state_dir(repo) / FLAKES
    p.with_suffix(".tmp").write_text(json.dumps(seen, sort_keys=True), encoding="utf-8")
    from ..core import heldfile
    heldfile.replace(p.with_suffix(".tmp"), p, reopen=False)
    return told


def rerun_nobodys(repo, gh, n, b, was, waiter, sleep=time.sleep, first=None):
    """-> (result, state) after ONE re-run of the failed jobs of a batch whose red is nobody's, or (None, was) when
    GitHub refused the re-run. Why (2026-12-23): 12 batches in nine hours, 0 merged. Each ran the whole suite on three
    systems, one test no member touched failed (twice a STOP file another test left behind, once a 100 ms limit missed
    by 4 ms), ci-wait answered "re-run the failed jobs once" to nobody, and the next pass closed the batch and built
    the same one again. A re-run costs the failed shards; a rebuild costs the whole suite again.
    The head is read from the PR now: on 2026-12-24 batch PR 3085 was repaired by a push after it was built, and the
    re-run went to the run of the old head, 7 minutes of waiting for an answer that could merge nothing."""
    b["head"] = gh.pr(n).get("headRefOid") or b["head"]
    ok, runs, msg = gh.rerun_failed(b["head"])
    journal(repo, "rerun", pr=n, branch=b["branch"], was=was, ok=ok, runs=runs, why=msg)
    if not ok:
        return None, was
    now = time.monotonic()
    train.rerun_started(gh, b["head"], sleep, time.monotonic, now + 300)   # G19.299: one deadline, no typed count
    res = waiter(n)
    state = res.get("state") or ("green" if res.get("ok") else "red")
    journal(repo, "ci", pr=n, branch=b["branch"], state=state, rerun=True, tests=failed_names(res))
    if res.get("ok") and first:
        flake_seen(repo, n, first, res.get("log"))
    return res, state


def nobodys_tests(repo):
    """The tests the last search left with nobody: red twice in every group of one batch, and nothing merged since.
    A red on one of them is main's or the test's own, so the train does not split for it again (a search costs a
    whole-suite run per group; without this line every pass would pay it for the same answer)."""
    out = set()
    for x in read_journal(repo, kinds=("merged", "nobodys-test")):
        if x["kind"] == "merged":
            out = set()
        elif x["kind"] == "nobodys-test":
            out |= set(x.get("tests") or [])
    return out


def red_twice(repo, first, second):
    """-> the tests that failed on BOTH runs of one batch head and are not already known as nobody's. Not empty = the
    red is no accident of the runner: the group is searched like any red. Empty = two different accidents, or a test
    already searched for: the batch stays open as before."""
    same = set(failing_files(first or [])[1]) & set(failing_files(second or [])[1])
    return sorted(same - nobodys_tests(repo))


def proven_red(repo, log):
    """-> the tests one log shows red on two systems (train.on_two_systems), without those already known as nobody's:
    the batch is searched at once, with no re-run."""
    said = {str(x)[len(train.TWO_SYSTEMS):].split("::")[0] for x in log or () if str(x).startswith(train.TWO_SYSTEMS)}
    return sorted(t for t in failing_files(log or [])[1] - nobodys_tests(repo) if t.split("::")[0] in said)


def first_verdict(repo, gh, n, b, state, log, members):
    """-> (state, tests): "red" when the first log alone says it is somebody's, so nothing is re-run: a failed test names
    a member's file, or one test is red on two systems (`tests` holds those)."""
    if state not in NOBODYS:
        return state, []
    if named_members(log, {m["pr"]: gh.files(m["pr"]) for m in members}, failing_files(log or [])[0]):
        return "red", []
    twice = proven_red(repo, log)
    if twice:
        journal(repo, "red-twice", pr=n, branch=b["branch"], was=state, tests=twice, systems=2)
    return ("red" if twice else state), twice


def drop_member(repo, gh, rep, bad, n, found, log):
    """One member leaves the train at this head: brief, comment on its PR, journal. It joins again after a new commit."""
    brief = mp.state_dir(repo) / f"batch-brief-{bad['pr']}.md"
    brief.write_text(brief_for(bad["pr"], bad["branch"], found, log), encoding="utf-8", newline="\n")
    row = _drop_repair_row(bad, found)
    gh.comment(bad["pr"], f"Dropped from {f'batch PR #{n}' if n else 'the batch being built'}: "
                          f"{found.get('what') or 'it fails joined with the others'} ({found.get('how')}). "
                          f"{train.kept_hint(bad.get('head') or bad['branch'])}"
                          f"The keeper starts a repair job for it (row {row}); its new commit joins a later batch. Brief: {brief.name} in the clone's git folder (fieldkit/)"   # never a local path
                          "\n\n```\n" + "\n".join(log[-25:]) + "\n```")
    rep["dropped"].append({"pr": bad["pr"], "how": found.get("how"), "runs": found.get("runs", 0), "brief": str(brief)})
    journal(repo, "dropped", pr=bad["pr"], head=bad["head"], batch=n, how=found.get("how"), runs=found.get("runs", 0),
            gates=gates_sig(repo))


def _drop_repair_row(bad, found):
    """G19.270 (W36): a pull request dropped at its head gets a repair row, so a job (not nobody) makes the new commit.
    -> the row's name; one row per pull request, never a second."""
    from ..lifecycle import keeper
    name = f"G19.270-dropped-pr-{bad['pr']}"
    keeper.write_gap_row(name, "OPEN (a pull request dropped from the merge batch, NOT started)",
                         f"Pull request {bad['pr']} ({bad['branch']}) was dropped from the merge batch: "
                         f"{found.get('what') or 'it fails joined with the others'} ({found.get('how')}).\n\n"
                         "Repair the cause on its branch and push; it joins the next batch. Done when it merges.")
    return name


def journal_left(repo, rows, left):
    """G19.301: a `not-collected` row is written when a pull request's reason is new, not at every pass (62 percent of the
    journal was the same line again). -> the rows written now."""
    last_why = {x.get("pr"): x.get("why") for x in rows if x.get("kind") == "not-collected"}
    return [journal(repo, "not-collected", pr=x["pr"], why=x["why"]) for x in left if last_why.get(x["pr"]) != x["why"]]


def release_members(repo, gh, members, n, why):
    """G19.298: a batch closed for the runner's outage lets its members go: each gets a journal row and a comment, and
    none is "dropped" (it did nothing wrong), so the next pass takes it again at the same head."""
    for m in members:
        journal(repo, "released", pr=m["pr"], head=m.get("head"), batch=n, why=why)
        gh.comment(m["pr"], f"Batch PR #{n} was closed because the runner failed ({why}); this pull request joins the next batch.")


def _close_members(gh, n, members):
    """Close what the merged batch PR `n` brought; a member pushed again after the build stays open."""
    ended = now_of(gh, [m["pr"] for m in members])
    for m in members:                                  # GitHub closes them as merged; a still-open one is closed with a note
        if (ended.get(m["pr"]) or {}).get("state") in ("MERGED", "CLOSED"):
            continue
        now = gh.pr(m["pr"])                           # still open a moment ago: read again right before it is closed
        if now.get("state") != "OPEN":
            continue
        new = now.get("headRefOid")
        if new and m.get("head") and new != m["head"]:   # G19.160: a commit came after the build: it is not in main
            gh.comment(m["pr"], f"Batch PR #{n} merged this request at {m['head'][:9]}, but its head is now {new[:9]}: "
                                "the commits after the first are not in main. This request stays open for the next batch.")
            continue
        gh.close(m["pr"], f"Merged through batch PR #{n} (its commits are in main).")


def _land(gh, n, head, members):
    """Merge the green batch PR and close its members. -> "" or GitHub's refusal: then nobody is closed, for their
    commits are not in main (2026-12-23: a refusal was ignored and every member would have been closed as merged)."""
    if gh.pr(n).get("state") != "MERGED":
        done, said = gh.merge(n, head)
        if not done and gh.pr(n).get("state") != "MERGED":
            return said or "no reason given"
    _close_members(gh, n, members)
    return ""


GATE_DROP = "each member asked alone"      # the `how` of a member the push gates refused alone


def gates_sig(repo):
    """A short hash of the push gate list (fieldkit/method/preflight.yaml); "" when it cannot be read."""
    try:
        return hashlib.sha256((Path(repo) / "fieldkit/method/preflight.yaml").read_bytes()).hexdigest()[:12]
    except OSError:
        return ""


def _dropped_heads(rows, gates=None):
    """{(pr, head)} that wait for a new commit. G19.162: a member dropped by the push gates is asked again when the gate
    list is not the one that dropped it (`gates` given; a drop with no signature is an old one, asked again once)."""
    return {(x.get("pr"), x.get("head")) for x in rows if x["kind"] == "dropped" and x.get("head")
            and not (gates and x.get("how") == GATE_DROP and x.get("gates") != gates)}


def _searching_heads(rows):
    """{(pr, head)} of members of a red batch whose culprit is not known: they stay out of every new batch until that
    search ends (G19.520 step 4). The search ends when a batch with the member merged (`merged`), or the member is
    dropped (`dropped`). 2026-12-28, batch PR 4077: the red was called unproven, and the next batch (PR 4079) was built
    at 17:13 with the same head of PR 4008 that the red had named no culprit for."""
    out = {}
    for x in rows:
        if x["kind"] == "searching":
            out.update({pr: head for pr, head in x.get("heads") or []})
        elif x["kind"] == "merged":
            for pr in x.get("members") or []:
                out.pop(pr, None)
        elif x["kind"] == "dropped":
            out.pop(x.get("pr"), None)
    return {(pr, head) for pr, head in out.items()}


def note_search(repo, n, members, found):
    """G19.520 step 4: a red whose culprit is not known opens a search for its members (no branch in the caller)."""
    if found["state"] != "culprit":
        journal(repo, "searching", pr=n, members=[m["pr"] for m in members],
                heads=[[m["pr"], m["head"]] for m in members], state=found["state"])


HELD_KINDS = ("dropped", "searching", "merged")      # what `_held_heads` reads


def _held_heads(rows, repo):
    """Heads no new batch takes: dropped at this gate list, or still in an unfinished search (G19.520 step 4)."""
    return _dropped_heads(rows, gates_sig(repo)) | _searching_heads(rows)


def newly_green(repo, gh, pol, max_n, only, rep, group):
    """The PRs that turned green while the red batch was on CI: the rebuilt batch pays a whole CI run anyway, so it
    takes them too. A PR this run has already seen never comes in again, so the run still ends.
    2026-12-24: a batch was rebuilt with 2 members while 18 green PRs waited for the run after it."""
    room = (max_n or pol.get("max") or 50) - len(group)
    bad = _held_heads(read_journal(repo, kinds=HELD_KINDS), repo)
    new = [m for m in collect(gh, pol, max_n, only=only)["take"]
           if m["pr"] not in rep["collected"] and (m["pr"], m["head"]) not in bad][:max(0, room)]
    rep["collected"] += [m["pr"] for m in new]
    rep["left"] = [x for x in rep["left"] if x["pr"] not in {m["pr"] for m in new}]
    if new:
        journal(repo, "newly-green", members=[m["pr"] for m in new])
    return new


def _key(group):
    return tuple(m["pr"] for m in group)


def _half_built(repo, gh, mk, group, pol):
    """-> (the batch of the waiting half with its tests, "") or (None, why it goes in turn instead)."""
    b = mk(group)
    if not b.get("ok") or b.get("refused") or _key(b.get("members") or []) != _key(group):
        return None, str(b.get("error") or b.get("state") or "") + ": its build left a member out or stopped"
    try:
        return dict(b, tests=_selection(gh, group, b.get("work") or repo, pol)), ""
    except Unmapped as e:
        return None, str(e)


def open_half(repo, gh, ahead, queue, splits, mk, base, pol, rep):
    """G19.507: the half of a split group that waits gets its batch and its pull request NOW, so GitHub tests both halves
    at the same time. 2026-12-28: a red batch of 12 was searched in four rounds of 20 minutes, one after the other, on
    14 of 40 machines, while 17 green changes and every job place waited. A half that cannot be built ahead is asked
    once and goes in turn, as before. -> the pull request number, else 0."""
    if not (queue and queue[0][1]) or _key(queue[0][0]) in ahead:     # its OWN level: a search group, never a level-0 rebuild
        return 0
    group = queue[0][0]
    b, why = _half_built(repo, gh, mk, group, pol)
    n = pr_of(gh, b, base, body_of(group, rep["left"], b["tests"], full=full_suite(pol)))[0] if b else 0
    ahead[_key(group)] = dict(b, ahead_pr=n, base_was=_base_head(gh, base)) if n else None
    if not n:
        journal(repo, "half-in-turn", members=list(_key(group)), why=why or "its pull request could not be opened")
        return 0
    note_opened(repo, n, b["branch"], group)
    gh.auto_merge(n, b["head"], base)                  # GitHub merges it even if this process dies
    journal(repo, "half-ahead", pr=n, branch=b["branch"], members=list(_key(group)))
    return n


def open_halves(repo, gh, ahead, queue, splits, mk, base, pol, rep):
    """G19.568: every waiting group of a search (the halves and the bundle of green changes that are not in the search) is
    built and opened now, whatever its level: after a second split the groups wait at different levels, and the outsiders
    must not wait behind the other half. open_half skips a group already ahead and a group at level 0."""
    for i in range(len(queue)):
        open_half(repo, gh, ahead, queue[i:], queue[i][1], mk, base, pol, rep)


def _apart(repo, gh, pol, max_n, only, rep, groups, level):
    """G19.568: while a red bundle is searched, the green changes that are NOT its members go into ONE new bundle of their
    own, at the SAME level as the groups queued beside it (so open_halves builds them together), never behind them.
    With 1 or 2 members left in the search they join the first group instead of leaving a row of one-member bundles.
    2026-12-29 14:01-14:45: a red bundle was searched one member at a time while 17 to 18 green changes waited.
    groups: [(members, level)] -> the same list with the outsiders added."""
    if not level:                                      # the first level already took them (newly_green in the rebuilt rest)
        return groups
    few = sum(len(g) for g, _ in groups) <= 2
    new = newly_green(repo, gh, pol, max_n, only, rep, [m for g, _ in groups for m in g] if few else [])
    if not new:
        return groups
    if not few:
        return [(new, level)] + groups
    k = len(groups)                                    # 1 or 2 left: no one-member bundle, each group takes a share
    return [(g + new[i::k], level) for i, (g, _) in enumerate(groups)]


def _rest_groups(repo, gh, pol, max_n, only, rep, rest, splits):
    """G19.568: the members left after a culprit was dropped, as the groups to queue at their level: at level 0 they take the
    newly green changes themselves, deeper they get the outsiders beside them (_apart)."""
    mine = [(rest + ([] if splits else newly_green(repo, gh, pol, max_n, only, rep, rest)), splits)]
    return _apart(repo, gh, pol, max_n, only, rep, mine, splits)


def _base_head(gh, base):
    return gh.base_head(base) if hasattr(gh, "base_head") else None


def after_ahead(ahead, queue):
    """-> 1 when the first waiting group has its pull request open ahead (new groups go behind it), else 0."""
    return int(bool(queue and ahead.get(_key(queue[0][0]))))


def _red_ahead(gh, hit):
    return bool(hit and hit.get("head") and hasattr(gh, "ci_state") and gh.ci_state(hit["head"])[0] == "red")


def _unless_pushed(gh, hit):
    """-> the batch built ahead, or None (closed) when a member has another head on GitHub now than the batch holds."""
    held = [m for m in (hit or {}).get("members") or [] if m.get("head")]
    now = now_of(gh, [m["pr"] for m in held])
    moved = [m for m in held if (now.get(m["pr"]) or gh.pr(m["pr"]) or {}).get("headRefOid") not in (None, m["head"])]
    if moved:
        gh.close(hit["ahead_pr"], "Closed by the merge train: a member was pushed again since this batch was built "
                                  "ahead. Its members go into a new batch at their new heads.")
    return None if moved else hit


def built_ahead(gh, ahead, group, mk, base="main"):
    """-> the batch of this group: the one opened ahead when its members are the same and main stands where it stood,
    else a new build. Main moved: the batch built ahead may conflict with it and was tested without it, so it is
    closed and built again (a head that cannot be read counts as moved). One that holds some of these members with
    others is closed too."""
    hit = _unless_pushed(gh, ahead.pop(_key(group), None))     # G19.507 step 5: a pushed member: build at its new head
    now = _base_head(gh, base)
    if hit and now and hit["base_was"] == now:
        return hit
    if _red_ahead(gh, hit):
        return hit             # G19.507 step 3: its red run is the verdict (main moving cannot turn it green): no second run
    mine = set(_key(group))
    for b in [hit] + [ahead.pop(k) for k in [k for k, b in ahead.items() if b and mine & set(k)]]:
        if b:
            gh.close(b["ahead_pr"], "Closed by the merge train: main moved or its members changed since this batch "
                                    "was built ahead. Its members go into a new batch.")
    return mk(group)


def pr_of(gh, b, base, body, draft=False):
    """-> (number, error) of the batch's pull request: the one opened ahead, else a new one. A draft opened ahead
    (G19.569) is made ready here: the first bundle merged and main is its tree."""
    if b.get("ahead_pr"):
        if b.get("draft"):
            gh.ready(b["ahead_pr"])
        return b["ahead_pr"], ""
    return gh.create_pr(b["branch"], base, f"batch {b['branch'].split('/')[-1]}: {len(b['members'])} PRs", body,
                        **({"draft": True} if draft else {}))


def settle_ahead(repo, gh, rep, ahead):
    """A batch opened ahead that GitHub merged before its turn came: its members left the queue as merged, so its line
    is written here. One left open keeps auto-merge on; the next run looks at it (`_open_batch`)."""
    for k, b in ahead.items():
        if b and (gh.pr(b["ahead_pr"]) or {}).get("state") == "MERGED":
            rep["merged"] += list(k)
            journal(repo, "merged", pr=b["ahead_pr"], members=list(k), dropped=rep["dropped"], ahead=True)


def still_open(gh, queue, rnd):
    """The groups that wait, without the PRs somebody else merged or closed during the last round, which took a whole CI
    run. 2026-12-24: 23 PRs merged in another batch at 06:52; at 07:03 the train began to build one of them again."""
    if rnd:
        now = now_of(gh, [m["pr"] for group, _ in queue for m in group])
        queue = [([m for m in group if (now.get(m["pr"]) or gh.pr(m["pr"])).get("state") not in ("MERGED", "CLOSED")], n)
                 for group, n in queue]
    return [x for x in queue if x[0]]


def _say_slow(gh, n, res, said):
    """G19.484 steps 2-3: name each slow part once and start one second copy of it (the first copy is never cancelled)."""
    for part in getattr(gh, "slow_parts", lambda *a: [])(res.get("head"), time.time()):
        if part["name"] in said:
            continue
        said.add(part["name"])
        print(slowpart.wait_line(part), file=sys.stderr)
        spec = slowpart.part_spec(part["name"])
        branch = (gh.pr(n) or {}).get("headRefName") if spec and getattr(gh, "start_copy", None) else None
        if branch:
            ok = gh.start_copy(branch, spec)
            print(f"second copy of {spec}: {'started' if ok else 'GitHub refused; the first copy goes on'}", file=sys.stderr)


def progress_wait(gh, n, chunk_s=3600, ci_wait=None):
    """G19.278: wait for a batch PR's CI in chunks. A chunk that ends 'timeout' or 'pending' with more checks finished
    than at the last look goes on; only a chunk with no progress gives up (and only the waiter: the PR stays open)."""
    ci_wait = ci_wait or (lambda: train.ci_wait(gh, n, chunk_s))
    count = getattr(gh, "finished_checks", None)
    seen = None
    said = set()
    while True:
        res = ci_wait()
        if res.get("state") not in ("timeout", "pending") or count is None:
            return res
        _say_slow(gh, n, res, said)
        now = count(res.get("head"))
        if now is None or (seen is not None and now <= seen):
            return res
        seen = now


PREPARE_CLONE = "batch-prepare-clone"


# -- the next batch is built while the last one is tested (G19.476) ------------------------------------------------------
def prepared_row(repo):
    """The newest `prepared` journal row nothing ended yet (not dropped, not opened as a pull request), or None."""
    live = None
    for x in read_journal(repo, last=TAIL_ROWS):
        if x["kind"] == "prepared":
            live = x
        elif x["kind"] in ("prepared-dropped", "prepared-used") and live and x.get("branch") == live["branch"]:
            live = None
        elif x["kind"] == "prepared-open" and live and x.get("branch") == live["branch"]:
            live = dict(live, pr=x["pr"])                 # G19.569: its draft pull request
    return live


def drop_prepared(repo, why, gh=None):
    """The prepared batch is thrown away (its branch stays on GitHub). Its draft pull request (G19.569) is closed, so it
    can never merge: its members go into a new bundle without the dropped one. -> True when there was one."""
    x = prepared_row(repo)
    if x and why.startswith("the tested batch") and x.get("a_head") == mp.rev(repo, "refs/remotes/origin/main"):
        return False                                     # G19.507 step 4: built on main, a red batch does not take it
    if x:
        journal(repo, "prepared-dropped", branch=x["branch"], why=why, pr=x.get("pr"))
        _close_draft(gh, x, why)
    return bool(x)


def _close_draft(gh, x, why):
    if gh and x.get("pr"):
        gh.close(x["pr"], f"Closed by the merge train: the bundle it was built beside changed ({why}). "
                          "Its members go into a new bundle, never merged untested.")


def _members_of(repo, n):
    """The pull requests of batch PR `n`, from the row written when it opened."""
    return {p for x in read_journal(repo, last=TAIL_ROWS) if x["kind"] == "opened" and x.get("pr") == n
            for p in x.get("members") or []}


def _prepare_take(repo, green, inside):
    """The green pull requests outside batch A that `run` would take too: a head dropped from a batch is never prepared."""
    rows = read_journal(repo, kinds=("dropped",))
    return [m for m in green if m["pr"] not in inside and (m["pr"], m["head"]) not in _dropped_heads(rows, gates_sig(repo))]


def turned_green_since(have, take):
    """-> the (pr, head) pairs of `take` the prepared batch `have` never tried. 2026-12-28: the next batch was built once,
    minutes after the tested one opened; a change green a minute later waited two rounds. From 06:14 to 07:25 the batches
    held 4, 9 and 4 changes while 11 to 18 green ones stood outside, and one plan change kept 15 rows waiting 48 minutes.
    A member left out for a conflict was tried too: it never makes the batch be built again by itself."""
    tried = have.get("tried") or [[m["pr"], m["head"]] for m in have.get("members") or []]
    return sorted({(m["pr"], m["head"]) for m in take} - {(p, h) for p, h in tried})


def _prepared_holds(have, a, take, full=lambda: False):
    """The prepared batch is kept: it stands on the tested batch `a` and no green pull request is new to it. One in
    tests already (it has its draft pull request) is kept for the changes of others too: they go into the next batch.
    Only a member's own new head ends it. 2026-12-30 03:48 to 05:09: 6 of 10 drafts were closed for one more green
    change, 35 minutes of tests thrown away, so the second batch never finished beside the first. The same while every
    test place is taken (`full`): it could not open now, and `_join_late` adds the late changes when it does. The same
    day until 09:51: 24 of 54 were thrown away, each about 2 minutes of work on the laptop."""
    if not have or have.get("a_head") != a["headRefOid"]:
        return False
    new = turned_green_since(have, take)
    if new and (have.get("pr") or full()):
        new = [x for x in new if x[0] in {m["pr"] for m in have["members"]}]
    return not new


def prepare_next(repo, gh, pol=None, base="main", max_n=None, only=None, builder=None, push=None, work=None):
    """While batch A is tested: join the green pull requests that are not in A on top of A's branch, push that branch,
    open nothing, write one `prepared` row. -> {"state", ...}. Nothing is merged that A's test did not cover: `prepared_for`
    uses the row only when main's tree is A's tree."""
    pol = pol or policy()
    a, red = _tested_or_main(repo, gh, pol, base)
    if not a:
        return {"state": "no-open-batch"}
    have = prepared_row(repo)
    take = _prepare_take(repo, collect_unmerged(repo, gh, pol, max_n, only, base)["take"], _members_of(repo, a["number"]))
    if red:
        take = [m for m in take if (m["pr"], m["head"]) not in _held_heads(read_journal(repo, kinds=HELD_KINDS), repo)]
    if _prepared_holds(have, a, take, lambda: not red and _in_tests(gh) >= BUNDLES_IN_TESTS):
        return {"state": "already-prepared", "branch": have["branch"]}
    drop_prepared(repo, "the tested batch changed, or more pull requests are green now", gh)
    work = work or train.clone_for(repo, PREPARE_CLONE)            # never the holder's `batch-clone`: two programs, one clone
    return _prepared_and_open(repo, gh, a, take, red, (pol, base, builder, push, work))


BUNDLES_IN_TESTS = 2   # G19.569. `fieldkit gh limits`: 40 machines seen, WORKING 34 (2026-12-29). One bundle's tests
#                        use about half of them (17): two bundles = 34, the working level. A third would queue on GitHub.


def _in_tests(gh):
    """How many bundles are in their tests and may merge (a draft is not one of them)."""
    return sum(1 for p in gh.batch_prs() if tested_batch_pr(p))


def _prepared_and_open(repo, gh, a, take, red, how):
    """Build the next bundle on tested bundle `a` and, unless `a` is red, open its draft pull request at once."""
    pol, base, builder, push, work = how
    if not take:
        return {"state": "nothing-to-prepare"}
    res = _build_prepared(repo, a, take, pol, builder, push, work)
    if res["state"] == "prepared" and not red:
        res["pr"] = _open_prepared(repo, gh, pol, base, _in_tests(gh))
    return res


def _open_prepared(repo, gh, pol, base, in_tests):
    """G19.569: the prepared bundle B, built on tested bundle A's branch, gets its pull request NOW, as a DRAFT: GitHub
    tests it beside A, and a draft can merge nowhere (no auto-merge). `run` marks it ready only after A merged and main
    is A's tree; A red closes it (drop_prepared). 2026-12-29: one bundle about every 20 minutes (430 merges a day)
    while GitHub had 34 machines and a bundle used 17. -> the pull request number, else 0."""
    x = prepared_row(repo)
    if not x or in_tests >= BUNDLES_IN_TESTS or not hasattr(gh, "ready"):
        return 0
    try:
        tests = _selection(gh, x["members"], x["work"], pol)
    except Unmapped:
        return 0                                          # no pull request: it is sent in turn, as before
    n = pr_of(gh, x, base, body_of(x["members"], [], tests, full=full_suite(pol)), draft=True)[0]
    if n:
        note_opened(repo, n, x["branch"], x["members"])
        journal(repo, "prepared-open", pr=n, branch=x["branch"])
    return n or 0


def _tested_or_main(repo, gh, pol, base):
    """-> (the open batch, False), or for a red one (main as its stand-in, True); (None, False) with no open batch."""
    a = next((p for p in gh.batch_prs() if tested_batch_pr(p)), None)
    if a and gh.required_ok(a["headRefOid"], pol.get("need_checks") or train.NEED_OS)[0] == "red":
        return _main_as_tested(repo, a, base), True       # G19.507 step 4: a red batch's search tests the next one too
    return a, False


def _main_as_tested(repo, a, base):
    """A red batch `a` never merges, so the next batch stands on main: -> `a` with main's name and head, or None."""
    mp._git(repo, "fetch", "--quiet", "origin", base, check=False)
    head = mp.rev(repo, f"refs/remotes/origin/{base}")
    return dict(a, headRefName=base, headRefOid=head) if head else None


def next_name(repo, a):
    """The end of a prepared branch's name: `-next`, then `-next2`, `-next3` for the same tested batch. A batch built
    again within the minute would carry the first one's name, and a push never moves a branch back."""
    n = sum(1 for x in read_journal(repo, last=TAIL_ROWS) if x["kind"] == "prepared" and x.get("a_head") == a["headRefOid"])
    return "-next" + (str(n + 1) if n else "")


def _build_prepared(repo, a, take, pol, builder, push, work):
    """Join `take` on top of tested batch `a`'s branch, push it, write the `prepared` row. -> prepare_next's answer."""
    b = (builder or build)(repo, take, base=a["headRefName"], pol=pol, push=push, work=work,
                           name=pol.get("branch", "night/batch-{stamp}").format(stamp=stamp()) + next_name(repo, a))
    w, ref = b.get("work") or repo, f"refs/remotes/origin/{a['headRefName']}"
    if not (b["ok"] and b["members"]):
        return {"state": "prepare-failed", "why": b.get("error") or b.get("state")}
    if mp.rev(w, ref) != a["headRefOid"]:
        return {"state": "tested-batch-moved"}
    journal(repo, "prepared", branch=b["branch"], head=b["head"], members=b["members"], work=str(w), a_pr=a["number"],
            a_head=a["headRefOid"], a_tree=mp.rev(w, ref + "^{tree}"), tried=[[m["pr"], m["head"]] for m in take])
    return {"state": "prepared", "branch": b["branch"], "members": [m["pr"] for m in b["members"]]}


PREPARE_LOCK = "batch-prepare.lock"


def preparer_ended(repo, sleep=time.sleep, lock=None):
    """A run that starts while another process still builds the next batch waits for that process, and builds nothing
    twice. 2026-12-28: the tested batch merged at 04:34, its successor was still being prepared (ready 04:40); the new
    run saw no prepared batch, built its own for 16 minutes and GitHub tested nothing from 04:34 to 04:51. No time
    limit: the system lets go of the lock when the preparer ends, in any way. -> how many times it waited."""
    from ..core import oslock
    mp.state_dir(repo).mkdir(parents=True, exist_ok=True)
    lock, waits = lock or oslock.FileLock(mp.state_dir(repo) / PREPARE_LOCK), 0
    while not lock.take():
        waits += 1
        sleep(2)
    lock.release()                                       # only looked: the preparer's lock is never kept
    return waits


def preparer_busy(repo, lock=None):
    """G19.571 step 3: is another process preparing a batch right now? Written on each `built` row, so a night with
    `built` after `merged` says whether a preparer was running. True = the lock is held; None = could not look."""
    from ..core import oslock
    try:
        lock = lock or oslock.FileLock(mp.state_dir(repo) / PREPARE_LOCK)
        if lock.take():
            lock.release()
            return False
        return True
    except OSError:
        return None


def _waited_prepared(repo, gh, take, base, sleep, pol=None, push=None):
    """-> the prepared batch `run` sends at once, after the preparer that is still building it has ended."""
    if waits := preparer_ended(repo, sleep):
        journal(repo, "waited-for-preparer", waits=waits)
    return prepared_for(repo, gh, take, base, pol, push)


def prepare_alone(repo, gh):
    """The second `batch run`, while the queue is held: prepare under a lock of its own (one preparer at a time)."""
    from ..core import oslock
    lock = oslock.FileLock(mp.state_dir(repo) / PREPARE_LOCK)
    if not lock.take():
        return {"state": "preparing-elsewhere"}
    try:
        return prepare_next(repo, gh)
    except (RuntimeError, AttributeError, OSError) as e:    # the held answer is still given; the cause is shown
        return {"state": "prepare-error", "why": str(e)[:200]}
    finally:
        lock.release()


def _late_of(x, take, pol):
    """The green changes the prepared batch `x` never tried, as many as the size limit leaves room for."""
    tried = {(p, h) for p, h in x.get("tried") or []}
    have = {m["pr"] for m in x["members"]}
    room = (pol.get("max") or 50) - len(x["members"])
    return [m for m in take if (m["pr"], m["head"]) not in tried and m["pr"] not in have][:max(room, 0)]


def _join_late(repo, x, take, base, pol, push):
    """G19.569 step 4: the prepared batch is about to open. The changes green now that it never tried are joined on its
    branch (up to the size limit); one that conflicts is left out and named (`joined` / `left-out` rows).
    -> (members, head) of the batch to open."""
    same = (x["members"], x["head"])
    if not (late := _late_of(x, take, pol)):
        return same
    work = x["work"]
    mp._git(work, "fetch", "--quiet", "origin", check=False)       # the members' newest heads
    joined, _ = _join(repo, work, late, base, x["branch"], pol, mp.identity(work), integration_gaps, True)
    if joined and (push or _queue_push())(work, base).get("ok"):
        return x["members"] + joined, mp.rev(work, "HEAD")
    if joined:                                           # not sent: the prepared head stays as it was tested
        mp._git(work, "reset", "--hard", "--quiet", x["head"])
    return same


def _queue_push():
    from .ship import queue_push
    return queue_push


def _pr_state(gh, n):
    """-> the state of pull request `n`, or None when it cannot be read (an unread state proves nothing)."""
    try:
        return (gh.pr(n) or {}).get("state")
    except (RuntimeError, OSError, subprocess.SubprocessError):
        return None


def _checked_out(repo, x, gh=None):
    """The prepared branch is fetched and checked out at the head that was prepared; else it is dropped. -> bool"""
    ref = f"refs/remotes/origin/{x['branch']}"
    if x.get("pr") and _pr_state(gh, x["pr"]) not in ("OPEN", None):
        drop_prepared(repo, "its draft pull request is not open any more", gh)
        return False
    try:
        mp._git(x["work"], "fetch", "--quiet", "origin", x["branch"])
        if mp.rev(x["work"], ref) != x["head"]:
            raise RuntimeError("the prepared branch is not at the head that was prepared")
        mp._git(x["work"], "checkout", "--quiet", "-B", x["branch"], ref)
    except (RuntimeError, OSError, subprocess.SubprocessError) as e:
        drop_prepared(repo, f"the prepared branch cannot be used: {str(e)[:120]}", gh)
        return False
    return True


def _used(repo, gh, x, take, base, pol, push):
    """The build answer of the prepared batch `x`. One with a draft pull request keeps the head GitHub tested: nothing
    is joined late (a head that changed was not tested, G19.569 step 2); it is sent as that pull request."""
    if x.get("pr"):
        journal(repo, "prepared-used", branch=x["branch"], late=[])
        return {"ok": True, "state": "prepared", "branch": x["branch"], "head": x["head"], "members": x["members"],
                "left": [], "work": x["work"], "ahead_pr": x["pr"], "draft": True, "base_was": _base_head(gh, base)}
    members, head = _join_late(repo, x, take, base, pol or policy(), push)
    journal(repo, "prepared-used", branch=x["branch"], late=[m["pr"] for m in members[len(x["members"]):]])
    return {"ok": True, "state": "prepared", "branch": x["branch"], "head": head, "members": members,
            "left": [], "work": x["work"]}


def prepared_for(repo, gh, take, base="main", pol=None, push=None):
    """-> the build answer of the prepared batch when it still holds: main's tree is the tested batch's tree and every
    member of it is in `take` at the same head. Anything else throws the row away (the batch is built as before)."""
    x = prepared_row(repo)
    if not x:
        return None
    mp._git(repo, "fetch", "--quiet", "origin", base, check=False)
    tree = mp._git(repo, "rev-parse", f"refs/remotes/origin/{base}^{{tree}}", check=False)
    tree = (getattr(tree, "stdout", tree) or "").strip()
    heads = {(m["pr"], m["head"]) for m in take}
    if tree == x["a_tree"] and {(m["pr"], m["head"]) for m in x["members"]} <= heads:
        return _used(repo, gh, x, take, base, pol, push) if _checked_out(repo, x, gh) else None
    drop_prepared(repo, "main is not the tested batch, or a member's head changed", gh)
    return None


def _first_prepared(pre, builder):
    """A builder that answers with the prepared batch once, then builds as usual (a red group is split and rebuilt)."""
    once = [pre] if pre else []
    return lambda *a, **k: once.pop() if once else (builder or build)(*a, **k)


def _lone_wait(repo, gh, rep, take, pol, base):
    """-> (fresh, answer): a lone PR whose CI ran before main moved waits for company (answer), or runs fresh."""
    fresh = False
    if len(take) == 1:
        moved = gh.main_moved(take[0]["head"], base) if hasattr(gh, "main_moved") else (0, [])
        fresh = needs_fresh_run(moved, pol)
        if fresh and (left := company_wait(repo, take[0]["pr"], pol)):
            return fresh, dict(rep, ok=True, state="company-wait", next=f"#{take[0]['pr']} waits {left} min for company: main "
                               "moved since its CI ran, one joined run on the newest main is cheaper than one each")
    return fresh, None


def _solo(gh, rep, take, base):
    ok, said = gh.auto_merge(take[0]["pr"], take[0]["head"], base)
    return dict(rep, ok=ok, state="solo" if ok else "solo-refused", error="" if ok else said,
                next=f"#{take[0]['pr']} goes alone: GitHub merges it" if ok else said)


def _last_refusal(last):
    """G19.270 (W87): the same-heads line names what was refused last, whole, on one line."""
    return f" (last refusal: {' '.join(str(last.get('why') or last.get('state') or '').split())})"


MAIN_FIX = "fix/main-"                   # the branch name of a repair of a red main (gate main-fix-lesson)


def main_red_stop(gh, rep, take, base="main"):
    """-> the run's answer when `base` fails a check every batch must pass and no member repairs it, else None.
    2026-12-28 19:53 to 21:04: main was red on one check; the train built three batches of 11 to 30 finished changes
    on it, each ran 20 to 30 minutes and failed on main's own fault ("main's failure, not counted"). An hour of
    machines, nothing merged. A batch that holds a repair of main (branch fix/main-*) is built: it can be green."""
    if not all(hasattr(gh, x) for x in ("required_checks", "failed_checks", "base_head")):
        return None
    red = sorted(set(gh.required_checks(base)) & set(gh.failed_checks(gh.base_head(base))))
    if not red or any(str(m.get("branch", "")).startswith(MAIN_FIX) for m in take):
        return None
    if _main_outage(gh, base):
        return None
    why = f"waits for a green {base}: {base} is red on {', '.join(red)}"
    return dict(rep, ok=False, state="main-red", left=rep["left"] + [{"pr": m["pr"], "why": why} for m in take],
                next=f"{base} is red on {', '.join(red)}: no batch is built on it (it would fail on {base}'s own fault); "
                     f"a repair of {base} (branch {MAIN_FIX}*) is taken at once: fieldkit ci mainred")


def _main_outage(gh, base):
    """G19.530 step 4: main's red is only the runner's own outage (strikes.infra on its failed log): the failed jobs are
    re-run at once and the red is not read as main's fault. -> True when the red is an outage, else False (a log that
    cannot be read is no proof: False, the batch is stopped as before)."""
    if not (hasattr(gh, "failed_log") and hasattr(gh, "rerun_failed")):
        return False
    head = gh.base_head(base)
    try:
        log = gh.failed_log(head)
    except Exception:  # noqa: BLE001 - an unreadable log is no outage proof
        return False
    lines = log.splitlines() if isinstance(log, str) else list(log or ())
    if not strikes.infra(lines):
        return False
    gh.rerun_failed(head)
    return True


def _early_stop(repo, gh, rep, take, rows, pol, base, sig):
    """The answers that end a run before anything is built: the same refusal again, a lone PR (company wait, solo),
    fewer than two PRs. -> the run's answer, or None when the group is built."""
    last = next((x for x in reversed(rows) if x["kind"] in ("stopped", "built")), {})
    if take and last.get("heads") == sig:              # G18.94: the same heads on the same main get the same refusal
        return dict(rep, ok=False, state="refused-unchanged", next="the push gates refused these same PR heads on this same "
                    "main and no PR is refused alone: nothing is built until one of them or main changes "
                    + _last_refusal(last))
    fresh, early = _lone_wait(repo, gh, rep, take, pol, base)
    if early:
        return early
    if len(take) == 1 and not fresh and not take[0].get("auto", True):   # alone, main unchanged where it matters: goes now
        return _solo(gh, rep, take, base)
    if len(take) < 2 and not fresh:
        return dict(rep, ok=False, state="nothing-to-batch",
                    next="fewer than 2 PRs are ready: push each with --auto and ci-wait one by one is the way")
    return None


def _first_stop(repo, gh, rep, take, rows, pol, base, sig):
    """Main's state is asked before every other early answer (G19.530): -> the run's answer, or None to build."""
    return main_red_stop(gh, rep, take, base) or _early_stop(repo, gh, rep, take, rows, pol, base, sig)


def run(repo=".", gh=None, base="main", pol=None, max_n=None, only=None, push=None, builder=None, waiter=None,
        finder=None, work=None, sleep=time.sleep):
    """collect -> build -> PR -> CI -> merge. Red: the PR the failing tests name is dropped; when they name none or
    several, the group is split in halves and each half runs on CI. Every red either drops a PR or makes a smaller
    group, so it ends without a round limit, and one bad PR never blocks the others. A red nobody is blamed for is
    re-run once; red again on the SAME test, it is searched like any red (G18.84)."""
    from ..lifecycle import brevity
    if held := brevity.hold_text():                      # fk hold: the keeper and every agent stop merging too
        return {"ok": False, "state": "held", "collected": [], "left": [], "rounds": [], "next": held}
    pol = pol or policy()
    gh = gh or BatchGH(repo)
    rep = {"collected": [], "left": [], "rounds": [], "merged": [], "dropped": []}
    if only and not any(p["number"] in only for p in gh.batch_prs()):
        # G15.15 (2026-12-14): the e2e `batch run --only 0` read the live open batch PR, answered "waiting" (main red)
        # and could close a red one. A selection that names no open PR stops here: it reads and closes nothing.
        return dict(rep, ok=False, state="nothing-to-batch",
                    next=f"no open PR among --only {' '.join(map(str, only))}: nothing to batch")
    settle_merged(repo, gh)                              # a batch GitHub merged after the last run gave up waiting
    note_merged(repo, gh)                                # the same for a built batch whose PR number the opened row lacks
    if busy := _open_batch(repo, gh, pol):
        return dict(rep, ok=True, state="waiting", next=busy)
    c = collect_unmerged(repo, gh, pol, max_n, only, base)
    # a PR dropped at this head waits for a new commit: the same head would only fail again
    rows = read_journal(repo, kinds=HELD_KINDS + ("stopped", "built"))      # `_early_stop` reads the last two
    bad_heads = _held_heads(rows, repo)
    take = [m for m in c["take"] if (m["pr"], m["head"]) not in bad_heads]
    rep["left"] = list(c["left"]) + [{"pr": m["pr"], "why": "dropped from a batch at this head: it needs a new commit"}
                                     for m in c["take"] if (m["pr"], m["head"]) in bad_heads]
    rep["collected"] = [m["pr"] for m in take]
    journal_left(repo, journal_rows(repo, kinds=("not-collected",)), rep["left"])
    pre = _waited_prepared(repo, gh, take, base, sleep, pol, push) if take else None   # G19.476: built while the last was tested
    builder = _first_prepared(pre, builder)
    sig = sorted(m["head"] for m in take) + [gh.base_head(base) if hasattr(gh, "base_head") else ""]
    if not pre and (early := _first_stop(repo, gh, rep, take, rows, pol, base, sig)):
        return early
    waiter = waiter or (lambda n: progress_wait(gh, n))
    queue, rnd, made, stopped, ahead = [(take, 0)], 0, stamp(), [], {}
    while queue := still_open(gh, queue, rnd):
        group, splits = queue.pop(0)
        rnd += 1
        mk = lambda g, tag="": (builder or build)(repo, g, base=base, pol=pol, push=push, work=work,     # noqa: E731
                                                  name=pol.get("branch", "night/batch-{stamp}").format(stamp=made) + (f"-r{rnd}" if rnd > 1 else "") + tag)
        b = built_ahead(gh, ahead, group, mk, base)
        for x in b.get("refused", []):                 # G18.94: out at this head, told on its own PR with the gate's words
            drop_member(repo, gh, rep, x, None, {"how": GATE_DROP, "runs": 0, "failed": ["none: a gate of the push"],
                                                 "what": x.get("what", GATE_ALONE)}, x["why"].split("; "))
        rep["left"] += [x for x in b.get("left", []) if x not in rep["left"]]
        r = {"round": rnd, "branch": b.get("branch"), "state": b.get("state")}
        rep["rounds"].append(r)
        if not b["ok"]:
            return _stopped(repo, rep, b["state"], b.get("error"), b.get("next"), b.get("branch"),
                            heads=sig if b.get("gate") in GATES else None, reasons=b.get("reasons"))
        members = b["members"]
        if not members:                                # everything left in this group conflicts with main now
            continue
        try:
            # judged on the joined tree: a file and its test that a member adds do not exist in this checkout yet
            tests = b["tests"] if "tests" in b else _selection(gh, members, b.get("work") or repo, pol)   # ahead: judged when built
        except Unmapped as e:
            bad = _unmapped_members(gh, members, b.get("work") or repo)
            rest = [m for m in members if m["pr"] not in {x["pr"] for x, _ in bad}]
            if not bad or not rest:
                return _stopped(repo, rep, "unmapped", str(e), f"{e}; nothing was opened", b.get("branch"))
            for m, why in bad:                         # still refused and named, but it no longer stops the others
                rep["left"].append({"pr": m["pr"], "why": why})
                journal(repo, "left-out", pr=m["pr"], source=m["branch"], branch=b["branch"], why=why, files=[])
            queue.insert(0, (rest, splits))
            continue
        n, err = pr_of(gh, b, base, body_of(members, rep["left"], tests, full=full_suite(pol)))
        if not n:
            return _stopped(repo, rep, "pr-failed", err, "the branch is pushed; open the PR by hand", b["branch"])
        note_opened(repo, n, b["branch"], members)
        gh.auto_merge(n, b["head"], base)              # GitHub merges it even if this process dies
        r["pr"] = n
        open_halves(repo, gh, ahead, queue, splits, lambda g: mk(g, "-ahead"), base, pol, rep)   # G19.507: tested at the same time
        res = waiter(n)
        r["ci"] = res.get("state") or ("green" if res.get("ok") else "red")
        journal(repo, "ci", pr=n, branch=b["branch"], state=r["ci"], tests=failed_names(res))
        r["ci"], twice = first_verdict(repo, gh, n, b, r["ci"], res.get("log"), members)
        if r["ci"] in NOBODYS and hasattr(gh, "rerun_failed"):      # once per batch: a second such red goes on as before
            first = res.get("log")
            again, r["ci"] = rerun_nobodys(repo, gh, n, b, r["ci"], waiter, sleep, first)
            res = again or res
            if again is not None and r["ci"] in NOBODYS and (twice := red_twice(repo, first, res.get("log"))):
                # G18.84 (2026-12-23, batch PR 2662): one test red on both runs. The batch stayed open, the next pass
                # closed it and built the same members again: 13 of 15 batches of the day ended that way.
                journal(repo, "red-twice", pr=n, branch=b["branch"], was=r["ci"], tests=twice)
                r["ci"] = "red"
        if res.get("ok"):
            if said := _land(gh, n, b["head"], members):
                return _stopped(repo, rep, "not-merged", f"GitHub refused the merge of #{n}: {said}",
                                f"#{n} is green and stays open; its members stay open too", b["branch"],
                                reasons=[str(said)])         # without the number: it is another one each time
            rep["merged"] += [m["pr"] for m in members]
            refusals_over(repo, merged=True)
            journal(repo, "merged", pr=n, members=[m["pr"] for m in members], dropped=rep["dropped"])
            r["batch_pr"] = rep["batch_pr"] = n
            continue
        if r["ci"] not in ("red", "infra"):            # still running, or a red that is main's or a flake: nobody is blamed
            return dict(rep, ok=r["ci"] in ("timeout", "pr-changed"), state=r["ci"], error=res.get("why"),
                        next=f"#{n} stays open with auto-merge on; the next run looks at it again")
        log = res.get("log") or []
        files = {m["pr"]: gh.files(m["pr"]) for m in members}
        found = (finder or find_culprit)(log, files, repo)
        r["culprit"] = {k: v for k, v in found.items() if k != "owners"}
        if found["state"] == "infra":                  # ci-wait already re-ran it: nothing to split
            drop_prepared(repo, "the tested batch was red by the runner", gh)
            gh.close(n, "Batch CI red by the runner: " + found.get("why", ""))
            release_members(repo, gh, members, n, found.get("why", ""))
            return dict(rep, ok=False, state="infra", error=found.get("why"), next=found.get("next"), log=log[-30:])
        drop_prepared(repo, "the tested batch was red: its members change", gh)
        note_search(repo, n, members, found)
        if found["state"] != "culprit":
            gh.close(n, "Batch CI red: " + (f"split in halves to find the PR ({found.get('why', '')})"
                                            if len(members) > 1 else found.get("why", found["state"])))
            if len(members) > 1:
                # G18.117: the members that own a failed test go apart; the others, most of the batch, merge in one run.
                # Halves put some of both in each half: 2026-12-23, 3 owners among 22 members made both halves suspect.
                own = set(found.get("candidates") or ()) if found["state"] == "candidates" else set()
                named = [m for m in members if m["pr"] in own]
                half = len(members) // 2
                parts = ([m for m in members if m["pr"] not in own], named) if 0 < len(named) < len(members) else (members[:half], members[half:])
                # only the part that owns no failed test takes new members: halves stay as they are for the search
                new = newly_green(repo, gh, pol, max_n, only, rep, parts[0]) if parts[1] is named else []
                at = after_ahead(ahead, queue)      # a half already tested goes first: green, it merges at once
                queue[at:at] = _apart(repo, gh, pol, max_n, only, rep, [(parts[0] + new, splits + 1), (parts[1], splits + 1)], splits + 1)
            else:                                      # alone, and no failing test is its own: main's red or a flake
                stopped.append({"pr": members[0]["pr"], "why": found.get("why") or "no failing test is its own",
                                "log": log[-30:], "twice": twice, "member": members[0], "batch": n})
                journal(repo, "unattributed", pr=members[0]["pr"], why=found.get("why", found["state"]))
            continue
        bad = next(m for m in members if m["pr"] == found["pr"])
        how, runs = ("bisect", splits) if splits else (found.get("how"), found.get("runs", 0))
        found = dict(found, how=how, runs=runs)
        drop_member(repo, gh, rep, bad, n, found, log)
        gh.close(n, f"Batch CI red; culprit PR #{bad['pr']} dropped, the batch is rebuilt without it.")
        rest = [m for m in members if m["pr"] != bad["pr"]]
        if rest:
            at = after_ahead(ahead, queue)
            queue[at:at] = _rest_groups(repo, gh, pol, max_n, only, rep, rest, splits)
    settle_ahead(repo, gh, rep, ahead)
    for s in [s for s in stopped if s.get("twice")]:
        if rep["merged"]:           # the others passed that test on the same main: alone with it, red twice, it is this PR's
            stopped.remove(s)
            drop_member(repo, gh, rep, s["member"], s["batch"], {
                "failed": s["twice"], "runs": 0, "how": "alone on main, the same test red on two runs"}, s["log"])
    if left_twice := sorted({t for s in stopped for t in s.get("twice") or []}):
        journal(repo, "nobodys-test", tests=left_twice)     # red in every group, nothing merged: not searched for again
    stopped = [{k: v for k, v in s.items() if k not in ("twice", "member", "batch")} for s in stopped]
    ok = bool(rep["merged"]) and not stopped
    nxt = f"{len(rep['merged'])} PR(s) merged, {len(rep['dropped'])} dropped"
    if stopped:
        nxt += f"; {len(stopped)} red with no failing test of its own: check main's last run"
    return dict(rep, ok=ok, state="merged" if ok else "unexplained" if stopped else "none-merged",
                unattributed=stopped, log=stopped[0]["log"] if stopped else [], next=nxt)


def revert_merge(repo, gh, sha, pr, line, push=None, work=None):
    """Item 3 (G12.5): a revert PR of ONE merge that turned main red. Never a force push, never a tag; main moves by this
    PR. The reverted PR goes back to its author with the log line. -> {ok, branch, pr, state, next}."""
    branch = f"revert/pr-{pr}-{sha[:8]}"
    work = work or train.clone_for(repo, "revert-clone")
    mp._git(work, "fetch", "--quiet", "origin", check=False)
    mp._git(work, "reset", "--hard", "--quiet")
    mp._git(work, "checkout", "--quiet", "-B", branch, "refs/remotes/origin/main")
    parents = mp._git(work, "rev-list", "--parents", "-n1", sha).split()
    flag = ["-m", "1"] if len(parents) > 2 else []
    r = mp._git(work, *mp.identity(work), "revert", "--no-edit", *flag, sha, check=False)
    if r.returncode:
        mp._git(work, "revert", "--abort", check=False)
        return {"ok": False, "state": "revert-conflict", "next": f"the revert of #{pr} conflicts: the fix job reads main's log"}
    if push is None:
        from .ship import queue_push as push
    p = push(work, "main")
    if not p.get("ok"):
        return {"ok": False, "state": "push-refused", "next": p.get("error") or p.get("state") or "read the refusal"}
    n, err = gh.create_pr(branch, "main", f"Revert #{pr}: it turned main red",
                          f"Revert of the merge of #{pr} ({sha[:8]}). Main's failing test names it:\n\n```\n{line}\n```\n")
    if not n:
        return {"ok": False, "state": "pr-failed", "next": err}
    gh.comment(pr, f"Reverted by PR #{n}: main went red at its merge. Log line: `{line}`. Fix it, push, and it joins a later train.")
    journal(repo, "reverted", pr=pr, revert_pr=n, sha=sha)
    return {"ok": True, "state": "revert-opened", "branch": branch, "pr": n, "next": f"revert PR #{n} is open; the train merges it on green"}

def _heads_here(repo, prs):
    """The heads of `prs` this clone holds; the missing ones are fetched first, all in one question."""
    heads = [p["headRefOid"] for p in prs]

    def known():
        return set(mp._git(repo, "rev-list", "--no-walk", "--ignore-missing", *heads).split())
    here = known()
    gone = [f"refs/pull/{p['number']}/head" for p in prs if p["headRefOid"] not in here]
    if not gone:
        return here
    mp._git(repo, "fetch", "--quiet", "--no-tags", "origin", *gone, check=False)   # what did not come is NOT CHECKED
    return known()


def emptied(repo, gh, members, base="main"):
    """G19.468: close each member whose own commits are all in main (a merge of main on its branch does not count): it
    merged inside a batch and a later update put a red head on it; it would wake Zero for nothing. One git call for all.
    -> [pr numbers closed]; a git that cannot answer closes nobody."""
    heads = [m["head"] for m in members]
    ref = f"refs/remotes/origin/{base}"
    if not heads or mp._git(repo, "rev-parse", "--verify", "--quiet", ref, check=False).returncode:
        return []
    out = mp._git(repo, "rev-list", "--no-walk", "--ignore-missing", *heads).split()
    here = set(out)
    mine = mp._git(repo, "rev-list", "--no-merges", "--format=%H", *sorted(here), "--not", ref)
    lacking = {x for x in mine.split() if len(x) == 40}
    # a head whose line holds no non-merge commit main lacks: walk each present head alone only when it is a candidate
    closed = []
    for m in members:
        if m["head"] not in here:
            continue
        if not lacking:
            own = ""
        else:
            own = mp._git(repo, "rev-list", "--no-merges", "--max-count=1", m["head"], "--not", ref).strip()
        if own:
            continue
        gh.close(m["pr"], "Every commit of this request is already in main (merged inside a batch): closed, nothing is lost.")
        closed.append(m["pr"])
    return closed


def collect_unmerged(repo, gh, pol, max_n, only, base="main"):
    """`collect`, without the members `emptied` closed."""
    c = collect(gh, pol, max_n, only=only)
    if gone := emptied(repo, gh, c["take"], base):
        c["take"] = [m for m in c["take"] if m["pr"] not in gone]
        journal(repo, "emptied", members=gone)
    return c


def _lacking(repo, heads, ref):
    """-> {head: how many of its commits `ref` lacks}, from one git call for all heads."""
    if not heads:
        return {}
    rows = [x.split() for x in mp._git(repo, "rev-list", "--parents", *heads, "--not", ref).splitlines()]
    parents = {sha: up for sha, *up in rows}              # only the commits `ref` lacks
    out = {}
    for head in heads:
        seen, todo = set(), [head]
        while todo:
            sha = todo.pop()
            if sha in parents and sha not in seen:
                seen.add(sha)
                todo += parents[sha]
        out[head] = len(seen)
    return out


BATCH_BRANCH = re.compile(r"(night/)?batch-")


def _members(repo, heads, ref):
    """-> {head: [the pull request number of each commit on its own line, None for one that is no member]}; one git call."""
    if not heads:
        return {}
    said = mp._git(repo, "log", "--format=%H%x00%P%x00%s", *heads, "--not", ref).split("\n")
    rows = {sha: (up.split(), re.match(r"Merge PR #(\d+)\b", s)) for sha, up, s in (x.split("\0", 2) for x in said if x)}
    out = {}
    for head in heads:
        line, sha = [], head
        while sha in rows:
            up, member = rows[sha]
            line.append(int(member[1]) if member else None)
            sha = up[0] if up else ""
        out[head] = line
    return out


def _carried_elsewhere(gh, repo, heads, ref):
    """-> the `heads` that are no loss, with GitHub asked once for all their members (2026-12-31: 68 `gh pr view` and 30
    `git log` for 30 closed batches, 17 seconds of a 2010 laptop).
    G19.224: a closed batch branch holds only `Merge PR #N` commits; it is no loss when each N is merged or open.
    Read on the branch's own line (--first-parent): a real batch commit is a merge, and the plain log also named every
    commit of every member, so each closed batch was called lost (2026-12-27 18:36: #3648 "lacks 39 commits", #3579)."""
    whole = {head: line for head, line in _members(repo, heads, ref).items() if line and None not in line}
    asked = {n for line in whole.values() for n in line}
    now = gh.prs_now(asked) if asked else {}
    safe = {n for n in asked if (now.get(n) or gh.pr(n)).get("state") in ("MERGED", "OPEN")}
    return {head for head, line in whole.items() if safe.issuperset(line)}


def _content_on_main(repo, head, ref):
    """G19.467: no loss when every file the pull request changed is byte-equal on `ref` (the work came in another way)."""
    try:
        files = mp._git(repo, "diff", "--name-only", f"{ref}...{head}").splitlines()
    except (RuntimeError, OSError, subprocess.SubprocessError):
        return False                                     # could not read: keep the LOST line
    if not files:
        return False
    try:
        return not mp._git(repo, "diff", "--name-only", head, ref, "--", *files).strip()
    except (RuntimeError, OSError, subprocess.SubprocessError):
        return False


def _not_lost(repo, p, ref, carried):
    """G19.467: a revert closed unmerged, a batch carried elsewhere, or content already equal on main is no loss."""
    if re.match(r"Revert\b", p.get("title") or ""):
        return True
    return p["headRefOid"] in carried or _content_on_main(repo, p["headRefOid"], ref)


def lost_heads(gh, repo, base="main", day=None):
    """G19.160: the pull requests closed since `day` without a GitHub merge, whose head has commits `base` lacks.
    -> {"lost": [{pr, head, ahead}], "not_checked": [{pr, why}]}; `pr` is None when the reason is about the whole list.
    One list from GitHub and at most five git calls, however long the list is: one compare call for each closed pull
    request took about 160 s for 200 of them (2026-12-25)."""
    prs = gh.closed_unmerged(day)
    if not prs:
        return {"lost": [], "not_checked": []}
    ref = f"refs/remotes/origin/{base}"
    mp._git(repo, "fetch", "--quiet", "--no-tags", "origin", f"+refs/heads/{base}:{ref}")   # an old main would name false losses
    here = _heads_here(repo, prs)
    ahead = _lacking(repo, sorted(here), ref)
    unread = [{"pr": p["number"], "why": f"its head {p['headRefOid'][:9]} is not in this clone and could not be fetched"}
              for p in prs if p["headRefOid"] not in here]
    if len(prs) >= gh.CLOSED_PAGE:
        unread.append({"pr": None, "why": f"the list was cut at {len(prs)} closed pull requests; the rest were not looked at"})
    lost = [p for p in prs if ahead.get(p["headRefOid"])]
    batches = sorted({p["headRefOid"] for p in lost if BATCH_BRANCH.match(p.get("headRefName") or "")})
    carried = _carried_elsewhere(gh, repo, batches, ref)
    lost = [p for p in lost if not _not_lost(repo, p, ref, carried)]
    return {"lost": [{"pr": p["number"], "head": p["headRefOid"], "ahead": ahead[p["headRefOid"]]} for p in lost],
            "not_checked": unread}


def _lost_or_why(gh, repo):
    """`lost_heads`, or the reason it could not answer: the journal on this computer is shown all the same."""
    try:
        return lost_heads(gh, repo)
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as e:
        return {"lost": [], "not_checked": [{"pr": None, "why": " ".join(str(e).split()) or type(e).__name__}]}


CONFLICT_ALARM_MIN = 60


def conflicting(gh, now=None):
    """G19.480 step 5: {count, oldest_min} of open finished changes GitHub calls CONFLICTING (age since GitHub last
    touched the head); None when the list could not be read, which is not 'none conflict'."""
    try:
        prs = gh.batch_prs()
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError):
        return None
    now = time.time() if now is None else now
    ages = []
    for p in prs or []:
        if p.get("mergeable") != "CONFLICTING" or is_batch_pr(p):
            continue
        try:
            ages.append(max(0, int((now - calendar.timegm(time.strptime(p["updatedAt"], "%Y-%m-%dT%H:%M:%SZ"))) / 60)))
        except (KeyError, ValueError, TypeError):
            ages.append(0)
    return {"count": len(ages), "oldest_min": max(ages) if ages else 0}


def conflict_lines(c):
    if not c or not c["count"]:
        return []
    alarm = "ALARM: " if c["oldest_min"] > CONFLICT_ALARM_MIN else ""
    return [f"{alarm}{c['count']} finished change(s) conflict with main; the oldest for {c['oldest_min']} min "
            f"(over {CONFLICT_ALARM_MIN} min is an alarm; the keeper joins them first: fieldkit/lifecycle/conflictjoin.py)"]


def status(repo=".", gh=None):
    rows = read_journal(repo)
    last = [r for r in rows if r["kind"] in ("built", "ci", "merged", "dropped", "stopped", "gate-refused")][-8:]
    from . import batchwatch
    tell_shared_files(repo, rows)
    found = _lost_or_why(gh, repo) if gh else {"lost": [], "not_checked": []}
    return {"ok": not found["not_checked"], "rows": len(rows), "last": last,
            "left_out": [r for r in rows if r["kind"] == "left-out"][-10:], "run": batchwatch.last_run(),
            "left_per_file": left_per_file(rows), "refusals": open_refusals(repo), "conflicting": conflicting(gh) if gh else None, "company_left": company_left(repo), **found}


def left_per_file(rows, day=None):
    """G19.569 step 5: how many changes were left out today, per file named in the `left-out` rows. -> {file: count}"""
    day = day or time.strftime("%Y-%m-%d")
    out = {}
    for r in rows:
        if r["kind"] == "left-out" and str(r.get("at") or "").startswith(day):
            for f in set(r.get("files") or []):
                out[f] = out.get(f, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


left_out_by_file = left_per_file

FILE_TOLD_AT = 5


def tell_shared_files(repo, rows, tell=None):
    """G19.569 step 5: -> the files named FILE_TOLD_AT times today and not yet said to Zero; each is said once a day."""
    day = time.strftime("%Y-%m-%d")
    said = {r.get("file") for r in rows if r.get("kind") == "file-told" and str(r.get("at", "")).startswith(day)}
    counts = left_per_file(rows, day)
    due = [f for f, c in counts.items() if c >= FILE_TOLD_AT and f not in said]
    for f in due:
        say = tell or (lambda t: _tell_zero(repo, t))
        if say(f"MERGE QUEUE: {f} left {counts[f]} changes out of a bundle today: a shared file; "
               "give it a merge rule (fieldkit/method/mergedriver.py FILES)"):
            journal(repo, "file-told", file=f)
    return due


def _status_gh(repo):
    """None for a repository without a remote: it has no pull requests to ask about."""
    return BatchGH(repo) if "origin" in mp._git(repo, "remote").split() else None


def _lost_lines(d):
    """G19.160: closed, but the head is not in main. Not read is not clean, and it is no loss either."""
    return [f"LOST #{x['pr']}: closed, head {x['head'][:9]} has {x['ahead']} commit(s) main lacks "
            f"(see them: fieldkit ship batch status --lost {x['pr']})"
            for x in d.get("lost") or []] + [
            f"NOT CHECKED{'' if x['pr'] is None else ' #' + str(x['pr'])}: {x['why']}" for x in d.get("not_checked") or []]


def _run_lines(run):
    """G18.90: what the newest started run said, also when it left no row; G19.450: how old those words are."""
    if not run:
        return []
    out = [f"newest started run: pid {run['pid']}, {'running' if run['alive'] else 'ended'}; its output: {run['log']}"]
    if run.get("wrote"):
        out.append(f"  its log was last written {max(0, int((time.time() - run['wrote']) / 60))} min ago (the lines below are that old)")
    return out + ["  " + x for x in run["tail"]]


def status_lines(d):
    out = [f"{x['kind']} {json.dumps({k: v for k, v in x.items() if k != 'kind'})}" for x in d["last"]] or ["no batch yet"]
    out += _lost_lines(d) + list(d.get("refusals") or []) + conflict_lines(d.get("conflicting")) + _run_lines(d.get("run"))
    out += [f"left out today: {n}x {f}" for f, n in (d.get("left_per_file") or {}).items()]
    out += [f"#{pr} waits {m} min more for company (counted now from its first sight)" for pr, m in (d.get("company_left") or {}).items()]
    return out


def follow(repo, r, only=None, start=None):
    """A run that merged a batch starts the next run itself: a new process, so it loads the code as it is then.
    G18.93, measured 2026-12-23: the batch built at 13:21 merged at 13:37 and the next run started at 14:01, when the
    keeper's pass came round; five green PRs waited those 23 minutes. It ends by itself: a run that merged nothing
    starts nothing, and the keeper starts the next one as before. --only is one asked batch, never a chain.
    -> the starter's answer, None when nothing was started."""
    if only is not None or not r.get("merged"):
        return None
    from . import batchwatch
    return (start or batchwatch.start)(os.path.abspath(repo))


# -- command line ------------------------------------------------------------------------------------------------------
def lines(d):
    out = []
    for x in d.get("take", []):
        out.append(f"TAKE #{x['pr']} {x['branch']}")
    for x in d.get("left", []):
        name = f"#{x['pr']}" if x.get("pr") is not None else x["source"]
        out.append(f"LEFT {name}: {x['why']}")
    for k in ("state", "batch_pr", "merged", "dropped", "said", "error", "next"):
        if d.get(k):
            out.append(f"{k}: {d[k]}")
    return out or ["nothing"]


LOOP = "merge queue"       # its name in state/hog/loops.jsonl


def _run_alone(a, gh):
    """G19.145: one queue run at a time (the lock `ship train` shares); a second says who holds it and ends with 0.
    What the run cost, every program below it included, is written under its own name (G19.157): the keeper that starts
    it does not pay for it, so nobody else would say it."""
    from ..analytics.ghclient import one_sign_in
    from ..hog import registry
    if not train._take_lock(a.repo, who="batch run"):
        h = train.holder(a.repo)
        prep = prepare_alone(a.repo, gh)                 # G19.476: the held queue's second run builds the next batch
        emit({"ok": True, "state": "already-running", "holder": h, "prepare": prep, "next": train.held_line(h)}, a.json,
             lambda d: [d["next"], f"next batch: {prep['state']}"])
        return 0
    registry.count_children()
    try:
        with one_sign_in():
            r = run(a.repo, gh, a.base, max_n=a.max_n, only=a.only)
            emit(r, a.json, lines)
            follow(a.repo, r, a.only)
    finally:
        registry.note_loop(LOOP)
        train._drop_lock(a.repo)
    return 0 if r["ok"] else 3


def _show_lost(repo, n):
    """`status --lost N`: the commits of closed pull request N that main lacks (it is fetched under GitHub's own name)."""
    mp._git(repo, "fetch", "--quiet", "--no-tags", "origin", "+refs/heads/main:refs/remotes/origin/main",
            f"refs/pull/{n}/head", check=False)
    out = mp._git(repo, "log", "--oneline", "FETCH_HEAD", "--not", "refs/remotes/origin/main", check=False)
    print(out.stdout if hasattr(out, "stdout") else out)
    return 0


def _minutes(a):
    """`batch minutes`: G19.507 step 2, one line from the journal (red_to_merge_minutes)."""
    got = red_to_merge_minutes(read_journal(a.repo, kinds=("opened", "ci", "merged")))
    mins = sorted(m for _, m in got)
    mid = mins[len(mins) // 2] if mins else None
    r = {"ok": True, "members": len(got), "median_min": mid, "minutes": got}
    emit(r, a.json, lambda d: [f"{d['members']} members merged after a red batch, median {d['median_min']} min"])
    return 0


def _status(a):
    if a.verb == "minutes":
        return _minutes(a)
    if a.lost:
        return _show_lost(a.repo, a.lost)
    r = status(a.repo, _status_gh(a.repo))
    emit(r, a.json, status_lines)
    return 0 if r["ok"] else 3


def main(argv=None, prog="fieldkit ship batch"):
    ap = argparse.ArgumentParser(prog=prog, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("verb", choices=["collect", "build", "run", "status", "select", "before-pr", "minutes"])
    ap.add_argument("--branches", nargs="+", help="local source branches for before-pr")
    ap.add_argument("--max", type=int, dest="max_n", help="at most N PRs in the batch")
    ap.add_argument("--only", type=int, nargs="*", help="only these PR numbers")
    ap.add_argument("--lost", type=int, help="status: show the commits of this closed pull request that main lacks")
    ap.add_argument("--base", default="main")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.verb == "before-pr":
            r = before_pr(a.repo, a.branches or [], a.base)
            emit(r, a.json, lines)
            return 0 if r["ok"] else 3
        if a.verb in ("status", "minutes"):
            return _status(a)
        gh = BatchGH(a.repo)
        if a.verb == "collect":
            r = dict(collect(gh, None, a.max_n), ok=True)
            emit(r, a.json, lines)
            return 0
        if a.verb == "select":
            c = collect(gh, only=a.only)
            files = {m["pr"]: gh.files(m["pr"]) for m in c["take"]}
            r = dict(select(a.repo, files), ok=True)
            emit(r, a.json, lambda d: [f"RUN {t}" for t in d["tests"]] + [f"proven (not run): {len(d['proven'])}"])
            return 0
        if a.verb == "build":
            c = collect(gh, None, a.max_n, only=a.only)
            r = build(a.repo, c["take"], a.base)
            emit(r, a.json, lines)
            return 0 if r["ok"] else 3
        return _run_alone(a, gh)
    except RuntimeError as e:
        emit({"ok": False, "error": str(e), "next": "nothing was forced"}, a.json, lambda d: [f"error: {d['error']}"])
        return 3


if __name__ == "__main__":
    sys.exit(main())


def red_to_merge_minutes(rows):
    """G19.507 step 2: from the journal, the minutes from a batch's red verdict to the merge of each member that was
    green: [(member, minutes)]. A member counts when a later `merged` row of ANOTHER batch holds it. Rows come oldest
    first (`read_journal`); a batch with no `opened` row has no members to follow and is left out."""
    members, red_at, out = {}, {}, []
    for r in rows:
        k = r.get("kind")
        if k == "opened":
            members[r.get("pr")] = list(r.get("members") or [])
        elif k == "ci" and r.get("state") == "red" and r.get("pr") in members:
            red_at.setdefault(r["pr"], r["at"])
        elif k == "merged" and r.get("pr") not in red_at:
            out += _after_red(r, members, red_at)
    return out


def _after_red(merged, members, red_at):
    """The (member, minutes) pairs one `merged` row gives: its members that sat in a red batch."""
    return [(m, _minutes_between(at, merged["at"])) for red_pr, at in red_at.items()
            for m in set(merged.get("members") or []) & set(members[red_pr])]


def _minutes_between(a, b):
    fmt = "%Y-%m-%d %H:%M:%S"
    return round((time.mktime(time.strptime(b, fmt)) - time.mktime(time.strptime(a, fmt))) / 60, 1)
