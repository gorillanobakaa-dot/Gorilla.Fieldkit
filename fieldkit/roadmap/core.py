# Version: 1.0.0 · updated 26-12-21
"""Read the sources, decide each stage's state, write the page. No model; the network only when `gh` is asked for.

A roadmap definition (roadmap.yaml in a project, or one entry of state/roadmaps.yaml `jobs:`):

    name: My project
    language: es            # en, es, it, pt or ro; leave it out for the reader's choice, else English
    out: ROADMAP.md
    stages:                 # plain words; `state` wins, else the first rule that matches
      - {id: A, title: "Login page", words: "people can sign in", done_when: {commit: "login"}}
      - {id: B, title: "Reports", doing_when: {pr_open: "report"}}
      - {id: C, title: "Ship it", state: todo}
    sources:                # all optional; a missing automatic source is one plain line
      git: true             # local log, always works offline
      github: auto          # or {keys: [G17.29]}: PR list, only with a remote and `gh`
      plan_rows: auto       # Fieldkit plan rows (docs/plan/rows), or {ids: [G17.29]}
      parity: {file: rust/x/parity.yaml, ref: origin/main, done_status: rust, kept_status: keep-python, waves: {1: "costs"}}
      jobs: [T-2026...]     # job ids: state/jobs/ID/state.json
      running: true         # the jobs that run on this computer right now, and the ones waiting for a place

Rules in done_when / doing_when (any one matching is enough): pr_merged KEY, pr_open KEY, commit KEY, row ID, file PATH.
A source named in the file (not "auto") that cannot be read puts ONE line at the top of the page:
"NOT REFRESHED since TIME: WHY". The page is never left looking fresh when it is not.
"""
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from ..core import heldfile
from ..core.settings import load_yaml

WORDS = Path(__file__).with_name("words.yaml")
STAMP = re.compile(r"<!-- fk-roadmap ok=(\S+) -->")
STALE_MARK = "<!-- fk-roadmap stale -->"
GIT_LIMIT = 200                          # commits read: a 1,000-commit repo is never walked whole
EVERY_MIN = 15
AUTO = ("auto", True)


class SourceError(Exception):
    """A source the file asked for cannot be read: the page says so on its first line."""


def yaml_module():
    import yaml
    return yaml


def words(lang):
    d = load_yaml(WORDS.read_text(encoding="utf-8"))
    return dict(d["en"], **d.get(lang, {}))


def language(cfg=None, env=None):
    from fieldkit.core import uilang
    return uilang.pick((cfg or {}).get("language"), env)


def _run(args, cwd, timeout=20):
    from fieldkit import proc as fkproc
    r = fkproc.run(args, cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout)
    if r.returncode:
        raise SourceError((r.stderr or r.stdout or f"exit {r.returncode}").strip().splitlines()[-1][:160])
    return r.stdout


# ---- sources: each returns (facts, "") or (None, why-key); a source asked for by name raises SourceError --------

def src_git(cfg, repo):
    if not (Path(repo) / ".git").exists():
        return None, "no_git"
    out = _run(["git", "log", f"-n{GIT_LIMIT}", "--format=%h\t%s\t%ct"], repo, 10)
    commits = [dict(zip(("sha", "subject", "time"), l.split("\t", 2))) for l in out.splitlines() if l.count("\t") >= 2]
    return {"commits": commits}, ""


_FIVE = """query($o:String!,$r:String!,$after:String){repository(owner:$o,name:$r){pullRequests(first:100,after:$after,
orderBy:{field:CREATED_AT,direction:DESC}){pageInfo{hasNextPage endCursor} nodes{number title headRefName url state}}}}"""


def _prs_by_fields(gh, owner, name):
    """-> the newest 200 with the five things a page shows and nothing else, or None when GitHub did not give all of them.
    2026-12-30: the full records of the same 200 added 18 to 26 MB to the peak of a keeper round."""
    got, after = [], ""
    for _ in (1, 2):
        d, _why = gh.json("api", "graphql", "-f", "query=" + _FIVE, "-f", f"o={owner}", "-f", f"r={name}",
                          *(["-f", f"after={after}"] if after else []))
        prs = (((d or {}).get("data") or {}).get("repository") or {}).get("pullRequests")
        if not prs or d.get("errors"):
            return None
        got += prs["nodes"]
        after = prs["pageInfo"]["endCursor"]
        if not prs["pageInfo"]["hasNextPage"]:
            break
    return got


def _origin(repo):
    from fieldkit.core import installed
    return installed.origin_of(repo) or _run(["git", "remote", "get-url", "origin"], repo, 10).strip()


def _has_origin(repo):
    from fieldkit.core import installed
    return bool(installed.origin_of(repo)) or "origin" in _run(["git", "remote"], repo, 10).split()


def _prs_by_api(repo):
    """The list through Fieldkit's cached read-only GitHub reader; it also works where `gh` is not logged in."""
    url = _origin(repo)
    m = re.search(r"github\.com[:/]+([^/]+)/([^/]+?)(?:\.git)?$", url)
    if not m:
        raise SourceError("origin is not a GitHub address")
    from fieldkit.github import ghcore
    gh = ghcore.reader()
    got = _prs_by_fields(gh, *m.groups())
    if got is not None:
        return got
    got = []                                         # no sign-in: the open door gives only whole records
    for page in (1, 2):
        d, why = gh.json("api", f"repos/{m.group(1)}/{m.group(2)}/pulls?state=all&per_page=100&page={page}")
        if d is None:
            raise SourceError(why[:140])
        got += d
        if len(d) < 100:
            break
    return [{"number": p["number"], "title": p["title"], "headRefName": p["head"]["ref"], "url": p["html_url"],
             "state": "MERGED" if p.get("merged_at") else p["state"].upper()} for p in got]


def src_github(cfg, repo):
    try:
        if not _has_origin(repo):
            return None, "no_gh"
    except SourceError:
        return None, "no_gh"                         # not a git repository
    except (OSError, subprocess.TimeoutExpired):
        return None, "gh_unread"
    try:
        prs = _prs_by_api(repo)                      # first: an unchanged list is a free answer, with no `gh` process to start
    except Exception:
        try:
            prs = json.loads(_run(["gh", "pr", "list", "--state", "all", "--limit", "200", "--json",
                                   "number,title,state,headRefName,url"], repo, 25) or "[]")
        except (SourceError, OSError, subprocess.TimeoutExpired, ValueError):
            return None, "gh_unread"                 # there is a GitHub list and it was not read: never the same as "none"
    every = {p["number"]: p["state"] for p in prs}
    keys = [k.lower() for k in (cfg or {}).get("keys") or []]
    if keys:
        prs = [p for p in prs if any(k in (p["title"] + " " + p["headRefName"]).lower() for k in keys)]
    return {"prs": sorted(prs, key=lambda p: -p["number"]), "pr_all": every}, ""


def _git_blobs(repo, ref, paths, keep=lambda path, text: text):
    """{path: keep(path, text)} of files at REF through ONE `git cat-file --batch` process (467 plan rows are one call, not
    467). One text is held at a time: all of them at once was 4 MB of a keeper round for a word of each (2026-12-30)."""
    from fieldkit import proc as fkproc
    got = {}
    if not paths:
        return got
    with tempfile.TemporaryFile() as ask:
        ask.write("".join(f"{ref}:{x}\n" for x in paths).encode())
        ask.seek(0)
        with fkproc.Popen(["git", "cat-file", "--batch"], cwd=str(repo), stdin=ask, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as git:
            for x in paths:
                line = git.stdout.readline()
                if not line:
                    break
                head = line.split()
                if len(head) >= 3 and head[1] == b"blob":
                    got[x] = keep(x, git.stdout.read(int(head[2]) + 1)[:-1].decode("utf-8", "replace"))
    return got


def _row_head(text):
    """A plan row without its text, None when it has no state: the page shows states."""
    from fieldkit import planrows
    try:
        return dict(planrows.parse(text), text="", private=False)
    except planrows.RowError:
        return None


def _of_main(repo, ref, what, read):
    """What git says about origin/main, kept until main moves (lifecycle/mainkept.py); another ref is read each time.
    2026-12-31: every page started four programs for the 317 rows of a main that stood still, 2.7 CPU-seconds of a 2010
    laptop."""
    from fieldkit.lifecycle import mainkept
    return mainkept.ask(repo, what, read) if ref == "origin/main" else read()


def _plan_at(repo, ref):
    """-> [the plan tables that still count, {id: row without its text}] as REF has them; None when it has no row."""
    from fieldkit import masterplan, planclose, planrows
    names = sorted((n for n in _run(["git", "ls-tree", "-r", "--name-only", ref, planrows.DONE_FOLDER + "/",
                                     planrows.FOLDER + "/"], repo, 15).splitlines()
                    if n.endswith(".md") and planrows.ID.match(Path(n).stem)), key=lambda n: n.startswith(planrows.FOLDER + "/"))
    others = {*masterplan.PLAN_FILES, planclose.OPEN_PAGE}
    blobs = _git_blobs(repo, ref, [*names, *others], lambda n, text: text if n in others else _row_head(text))
    rows = {Path(n).stem: blobs[n] for n in names if blobs.get(n)}
    return [planclose.open_tables(blobs), rows] if rows else None


def rows_at(repo, ref="origin/main"):
    """-> ({id: state}, where). The plan as origin/main has it (what the team sees), else the folder: the rows `fk master`
    counts, in the row files and in the plan's own tables, and those kept on this computer only."""
    from fieldkit import masterplan, planrows
    try:                                       # finished rows first: a row file in the open folder wins (G19.166)
        tables, rows = _of_main(repo, ref, "roadmap rows", lambda: _plan_at(repo, ref)) or ({}, {})
        if rows:
            mine = {k: r for k, r in planrows.private_rows(repo).items() if k not in rows}
            return {k: r["state"] for k, r in masterplan.merged(tables, {**mine, **rows}).items()}, ref
    except (SourceError, OSError, subprocess.TimeoutExpired, ValueError):
        pass
    return {k: v["state"] for k, v in masterplan.entries(repo).items()}, "folder"


def row_class(state):
    """done, dropped, parked or open: the first word of a row's state."""
    w = re.match(r"\W*([A-Za-z]+)", str(state or ""))
    w = (w.group(1).upper() if w else "")
    return {"DONE": "done", "DROPPED": "dropped", "PARKED": "parked"}.get(w, "open")


def _closed_today(repo, ref, rows):
    """How many rows became DONE since local midnight: the rows touched today that were not DONE before midnight. None: unread."""
    midnight = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
    return _of_main(repo, ref, f"closed since {int(midnight)}", lambda: _closed_since(repo, ref, rows, midnight))


def _closed_since(repo, ref, rows, midnight):
    try:
        touched = {Path(n).stem: n for n in _run(["git", "log", f"--since={int(midnight)}", "--format=", "--name-only", ref, "--",
                                                  "docs/plan/rows", "docs/plan/done"], repo, 15).split() if n.endswith(".md")}
        touched = {k: v for k, v in touched.items() if row_class(rows.get(k)) == "done"}
        base = _run(["git", "rev-list", "-1", f"--before={int(midnight)}", ref], repo, 10).strip()
        if not touched or not base:
            return len(touched)
        def was_done(_path, text):
            m = re.search(r"^state:\s*(.*)$", text, re.M)
            return bool(m and row_class(m.group(1)) == "done")
        return len(touched) - sum(_git_blobs(repo, base, list(touched.values()), was_done).values())
    except (SourceError, OSError, subprocess.TimeoutExpired, ValueError):
        return None


def plan_summary(repo, ref, rows):
    from fieldkit import masterplan
    m = masterplan.counts(repo)                          # the same reader as `fieldkit plan master left` (G19.152)
    c = {"done": m["done"], "dropped": m["dropped"], "parked": m["parked"], "open": m["left"]}
    total, today = c["done"] + c["open"], _closed_today(repo, ref, rows) if ref != "folder" else 0
    return {"total": total, "done": c["done"], "left": c["open"], "open": c["open"], "parked": c["parked"],
            "today": today or 0, **({"today_unread": True} if today is None else {})}


def src_plan_rows(cfg, repo):
    from fieldkit.lifecycle.slotfill import _once      # one keeper round writes three pages of one plan: it is read once
    rows, where = _once(("plan_at", str(repo)), lambda: rows_at(repo))
    ids = (cfg or {}).get("ids") or []
    whole = _once(("plan_sum", str(repo)), lambda: plan_summary(repo, where, rows)) if rows and not ids else None
    if ids:
        rows = {k: v for k, v in rows.items() if k in ids}
    if not rows:
        return None, "no_rows"
    return {"rows": dict(rows), "plan": whole, "rows_from": where}, ""


# ---- a row that names a pull request or a job as not finished, while GitHub or the ledger says it is -------------------

PR_MENTION = re.compile(r"\bPRs?\s*#?(\d+(?:\s*(?:,|and|/|&)\s*#?\d+)*)|(?<![\w/])#(\d{3,5})\b", re.I)
JOB_MENTION = re.compile(r"\bjob\s+(T-\d{8}-\d{6}-\w+)", re.I)
UNFINISHED = re.compile(r"\b(open|green|red|waits?|waiting|not merged|conflicting|pending|queued|running|in review|in ci)\b", re.I)


STATUS = re.compile(UNFINISHED.pattern.replace("(open|", "(merged|closed|open|", 1), re.I)


def pr_numbers(text, unfinished=False):
    """The pull request numbers a row names. With unfinished: only those its OWN words call unfinished (open, green, red,
    waiting, not merged...) in the same clause, right after the number; "stage 2 open" later in the row is not about them."""
    out = []
    for m in PR_MENTION.finditer(text or ""):
        nums = [int(x) for x in re.findall(r"\d+", m.group(1) or m.group(2))]
        if unfinished:
            before = re.split(r"[;.,]|\bPRs?\b", text[:m.start()])[-1]
            if re.search(r"(?<!not )(?<!n't )\b(merged|closed)\W*$", before, re.I):
                continue                                   # "merged (PR 7, CI green)": the claim is the merge; "green" is the checks
            clause = re.split(r"[;/.]|\bPRs?\b", re.sub(r"\([^)]*\)", "", text[m.end():]), 1)[0][:90]
            first = STATUS.search(clause)                  # the FIRST status word after the number is the claim
            if not first or not UNFINISHED.fullmatch(first.group(0)):
                continue
        out += nums
    return sorted(set(out))


def _listed_states(repo, numbers, got):
    """G19.518 step 7: two or more numbers the page's list lacks cost ONE `gh pr list`, not one `gh pr view` each."""
    missing = [n for n in numbers if n not in got]
    if len(missing) < 2:
        return {}
    try:
        rows = json.loads(_run(["gh", "pr", "list", "--state", "all", "--limit", "100000", "--json", "number,state"], repo, 120))
        return {r["number"]: str(r["state"]).upper() for r in rows if r.get("number") in missing and r.get("state")}
    except (SourceError, OSError, subprocess.TimeoutExpired, ValueError, TypeError):
        return {}                                            # the one-by-one road in pr_read still answers


def pr_read(repo, numbers, facts=None):
    """-> ({number: MERGED|CLOSED|OPEN}, [numbers that could not be read]): the list the page already read, then one
    `gh pr view` each for the rest (old pull requests are past the list's 200). Unread is never the same as "fine"."""
    known = (facts or {}).get("pr_all") or {p["number"]: p["state"] for p in (facts or {}).get("prs", [])}
    got = {n: known[n] for n in numbers if n in known}
    got.update(_listed_states(repo, numbers, got))
    for n in numbers:
        if n in got:
            continue
        try:
            got[n] = str(json.loads(_run(["gh", "pr", "view", str(n), "--json", "state"], repo, 20)).get("state") or "").upper()
        except (SourceError, OSError, subprocess.TimeoutExpired, ValueError):
            try:                                     # `gh` not logged in: the cached read-only reader, the same one the page uses
                from fieldkit.github import ghcore
                o = re.search(r"github\.com[:/]+([^/]+)/([^/]+?)(?:\.git)?$", _origin(repo))
                d, _ = ghcore.reader().json("api", f"repos/{o.group(1)}/{o.group(2)}/pulls/{n}")
                if d:
                    got[n] = "MERGED" if d.get("merged_at") else str(d.get("state") or "").upper()
            except Exception:
                continue
    got = {n: s for n, s in got.items() if s}
    return got, sorted(n for n in numbers if n not in got)

def pr_states(repo, numbers, facts=None):
    """{number: state} for the numbers that could be read (pr_read says which could not)."""
    return pr_read(repo, numbers, facts)[0]

def _in_older_files(tasks, lost):
    """-> {id: job} of the jobs in `lost` that an older month's file holds (an ended job is not carried into the new one).
    Line by line; what the newest file says about any other job stands."""
    old = {}
    for f in tasks.ledger_files() if lost else ():
        with open(f, "rb") as fh:
            tasks._fold(old, (raw for raw in fh if any(j.encode() in raw for j in lost)), ended=True)
    return {j: old[j] for j in lost if j in old}

def job_read(ids):
    """-> ({job id: why it is not running}, [ids the ledger could not say anything about]). Unread is never "still running"."""
    try:
        from fieldkit.lifecycle import tasks
        book, now = tasks.ledger(), time.time()
        lost = [j for j in ids if j not in book]
        book.update(_in_older_files(tasks, lost))
    except Exception:
        return {}, sorted(ids)
    out, unread = {}, []
    for j in ids:
        t = book.get(j)
        if t is None:
            unread.append(j)
            continue
        if t.get("status") != "started" and not tasks.is_live(t, now, None):    # the ledger's own word that it is over; a silent one is not
            out[j] = str(t.get("status") or "ended")
    return out, unread

def job_ends(ids):
    return job_read(ids)[0]

def check_rows(rows, repo, facts=None):
    """-> {rows: [{id, state, true}], unread_prs, unread_jobs, unread_rows}: rows not DONE whose state names a pull request
    or job as unfinished while it is over. Lists only; nothing is ever written DONE here. What could not be read is
    reported apart: "could not check" is never the same answer as "nothing wrong"."""
    cand = {k: v for k, v in rows.items() if row_class(v) in ("open", "parked")}
    claim = {k: pr_numbers(v, True) for k, v in cand.items()}
    prs = sorted({n for v in claim.values() for n in v})
    seen, bad_prs = pr_read(repo, prs, facts) if prs else ({}, [])
    jobs_of = {k: JOB_MENTION.findall(v) if re.search(r"\brunning\b", v, re.I) else [] for k, v in cand.items()}
    ended, bad_jobs = job_read(sorted({j for v in jobs_of.values() for j in v})) if any(jobs_of.values()) else ({}, [])
    out = []
    for k in sorted(cand):
        wrong = [n for n in claim[k] if seen.get(n) in ("MERGED", "CLOSED")]
        jobs = [j for j in jobs_of[k] if j in ended]
        if wrong or jobs:
            true = [f"PR {n} is {seen[n].lower()}" for n in wrong] + [f"job {j} ended ({ended[j]})" for j in jobs]
            out.append({"id": k, "state": str(cand[k])[:160], "true": "; ".join(true)})
    unread_rows = sorted(k for k in cand if any(n in bad_prs for n in claim[k]) or any(j in bad_jobs for j in jobs_of[k]))
    return {"rows": out, "unread_prs": bad_prs, "unread_jobs": bad_jobs, "unread_rows": unread_rows,
            "prs": seen, "jobs": {j: ended.get(j, "") for v in jobs_of.values() for j in v}}

def false_rows(rows, repo, facts=None):
    return check_rows(rows, repo, facts)["rows"]

def src_parity(cfg, repo):
    f, ref = cfg.get("file"), cfg.get("ref")
    try:
        text = _run(["git", "show", f"{ref}:{f}"], repo, 15) if ref else (Path(repo) / f).read_text(encoding="utf-8")
        d = load_yaml(text) or {}
    except (SourceError, OSError, subprocess.TimeoutExpired) as e:
        raise SourceError(f"{f}: {e}")
    per, done, kept, stay = {}, cfg.get("done_status", "done"), cfg.get("kept_status"), 0
    for c in (d.get("commands") or {}).values():
        for e in c.get("entries", []):
            if kept and e.get("status") == kept:         # decided to stay, with its reason: not work that is left
                stay += 1
                continue
            row = per.setdefault(e.get("wave", c.get("wave")), [0, 0])
            row[1] += 1
            row[0] += e.get("status") == done
    return {"parity": per, "parity_kept": stay}, ""


def src_jobs(cfg, repo):
    from fieldkit.core import settings
    base = settings.state_root() / "state" / "jobs"
    got = {}
    for j in cfg or []:
        try:
            got[j] = str(json.loads((base / j / "state.json").read_text(encoding="utf-8")).get("status") or "?")
        except (OSError, ValueError) as e:
            raise SourceError(f"{j}: {e}")
    return {"jobs": got}, ""


def _ledger():
    """The job ledger. tasks.ledger() answers {} for a file it cannot read: here that is an error, not "no jobs"."""
    from fieldkit.lifecycle import tasks
    book = tasks.ledger()
    p = tasks.ledger_path()
    if not book and p.exists() and (not p.is_file() or p.stat().st_size):
        raise SourceError("the job ledger cannot be read")
    return book


def _live_jobs():
    from fieldkit.lifecycle import tasks
    now = time.time()
    return [t for t in _ledger().values() if t.get("status") == "started" and tasks.is_live(t, now, None)]


def live_rows(names):
    """The rows of NAMES that a live job names, whole code only: G17.3 is not G17.34, nor G17.3-some-words. A job names a row
    in its title, its plan field, or the name of the keeper's row brief."""
    live, got = _live_jobs(), set()
    if not live:
        return got
    from fieldkit.lifecycle import slotfill
    for n in names:
        pat = re.compile(rf"(?<![\w.]){re.escape(n)}(?!\w|-[a-z0-9]|\.\w)")
        if any(pat.search(f"{t.get('title') or ''} {t.get('plan') or ''}") or n in slotfill._row_ids_of_brief(t.get("brief"))
               for t in live):
            got.add(n)
    return got


def src_running(cfg, repo):
    """What works right now: the live jobs of the ledger (their own process is there, never the word `started` alone)
    and the ones waiting for a place. Reads only."""
    from fieldkit.lifecycle import waiting
    live = [{"what": _job_title(t), "since": str(t.get("at") or "")[:16]} for t in sorted(_live_jobs(), key=lambda t: str(t.get("at")))]
    idle = {} if live else {"idle_at": time.strftime("%H:%M"), "idle_why": idle_why(), "testing": train_testing(repo)}
    return {"running": live, "waiting": [{"what": _job_title(t)} for t in waiting.items()], **idle}, ""


#: the keeper's own reason for a row it did not start (lifecycle/slotfill.py, st["slot_waits"]) -> the plain line of the page
WHY_PLAIN = (("done: its pull request waits", "why_merge"), ("blocked", "why_first"), ("its last job found nothing", "why_nothing"))


def idle_why():
    """-> {word key: rows}: why no job runs, from the reasons the keeper wrote down at its last look; {} when unreadable.
    2026-12-28 (owner): the page said "Working right now: 0 / none yet" with no reason. A reader with no IT background
    takes a bare zero for a fault and has their AI search the whole code for it, which costs real money."""
    try:
        from fieldkit.lifecycle import keeper
        said = keeper.load_state().get("slot_waits") or {}
    except Exception:  # noqa: BLE001 - the page is written without the reasons, never not written
        return {}
    out = {}
    for v in said.values():
        k = next((key for start, key in WHY_PLAIN if str(v).startswith(start)), "why_other")
        out[k] = out.get(k, 0) + 1
    return out


def train_testing(repo):
    """-> {"n": changes, "since": "HH:MM"} when the merge train's newest batch is in GitHub's tests, else {}."""
    try:
        from fieldkit.method import batch
        rows = batch.read_journal(repo, last=60)
    except Exception:  # noqa: BLE001 - no journal here: the page says nothing about it
        return {}
    sent = [r for r in rows if r.get("kind") == "opened"]
    ended = {str(r.get("pr")) for r in rows if r.get("kind") in ("merged", "ci", "closed-batch")}
    if not sent or str(sent[-1].get("pr")) in ended:
        return {}
    return {"n": len(sent[-1].get("members") or ()), "since": str(sent[-1].get("at") or "")[11:16]}


def idle_lines(w, f, pre):
    """The lines under "Working right now: 0": it is one moment, what GitHub tests meanwhile, why, and what to do."""
    out = [pre + w["idle_moment"].format(at=f.get("idle_at") or "")]
    if f.get("testing"):
        out.append(pre + w["idle_testing"].format(**f["testing"]))
    why = sorted((f.get("idle_why") or {}).items(), key=lambda kv: -kv[1])
    out += [pre + w["idle_why_head"]] * bool(why) + [pre + "  " + w[k].format(n=n) for k, n in why]
    return out + [pre + w["idle_do"]]


def _job_title(t):
    return re.sub(r"^\[[\w-]+\]\s*", "", str(t.get("title") or t.get("brief_name") or t.get("id") or "?"))[:110]


SOURCES = (("git", src_git), ("github", src_github), ("plan_rows", src_plan_rows), ("parity", src_parity),
           ("jobs", src_jobs), ("running", src_running))


KEYED = ("plan_rows", "parity")          # dear to parse: known by a content key; every other source is read at each refresh


def sources_of(cfg, repo):
    src = cfg.get("sources") or {"git": True, "github": "auto", "plan_rows": "auto"}
    if "plan_rows" not in src and (Path(repo) / "docs" / "plan" / "rows").is_dir():
        src = dict(src, plan_rows="auto")            # a repo with plan rows always shows the whole plan: no file edit needed
    return src


def _ask(name, c, repo):
    """-> (facts or None, why-key, the error or None) of one source."""
    try:
        got, why = dict(SOURCES)[name](c if isinstance(c, (dict, list)) else None, repo)
        return got, why, None
    except (SourceError, OSError, subprocess.TimeoutExpired, ValueError) as e:
        return None, "", str(e)[:160] or type(e).__name__


def _sha(repo, what):
    """The object id git gives, '' when there is none. A git that does not answer raises: that is not "none". Where main
    stands is read from git's files, no program."""
    from fieldkit.core import installed
    known = installed.commit_of(repo, "refs/remotes/origin/main") if what == "origin/main" else None
    if known:
        return known
    try:
        return _run(["git", "rev-parse", "--verify", "--quiet", what], repo, 10).strip()
    except SourceError:
        return ""


def _keys(src, cfg, repo):
    """What the keyed sources and the `file` rules rest on, read BEFORE them: a change in between only costs one more build."""
    keys = {}
    if src.get("plan_rows"):
        from fieldkit import masterplan, planrows
        keys["main"] = _sha(repo, "origin/main")
        files = [f for d in (Path(repo) / planrows.FOLDER, Path(repo) / planrows.DONE_FOLDER, planrows.private_dir(repo))
                 if d.is_dir() for f in sorted(d.glob("*.md"))]
        files += [f for f in (Path(repo) / x for x in masterplan.PLAN_FILES) if f.is_file()]
        keys["rows"] = [(str(f), st.st_size, st.st_mtime_ns) for f in files for st in [f.stat()]]
    p = src.get("parity")
    if isinstance(p, dict):
        import hashlib
        keys["parity"] = _sha(repo, f"{p['ref']}:{p.get('file')}") if p.get("ref") else \
            hashlib.sha1((Path(repo) / str(p.get("file"))).read_bytes()).hexdigest()
    keys["files"] = [(Path(repo) / str(r["file"])).exists() for s in cfg.get("stages") or []
                     for r in (s.get("done_when"), s.get("doing_when")) if r and "file" in r]
    return keys


def read_inputs(cfg, repo):
    """Read what is cheap, once: the page is built from these values and the fingerprint is made of the same ones.
    -> {src: {name: (facts, why, error)}, live_rows: rows a live job names (None: ledger unread), keys, ok}. ok is False
    when anything could not be read: then the page is always built again, and gets no fingerprint."""
    src = sources_of(cfg, repo)
    r = {"src": {n: _ask(n, src[n], repo) for n, _ in SOURCES if src.get(n) and n not in KEYED}, "live_rows": set(), "keys": {}}
    r["ok"] = not any(err or why == "gh_unread" for _, why, err in r["src"].values())
    names = {str(x) for s in cfg.get("stages") or [] for x in _list(s.get("row"))}
    if names:
        try:
            r["live_rows"] = live_rows(names)
        except Exception:
            r["live_rows"], r["ok"] = None, False
    try:
        r["keys"] = _keys(src, cfg, repo)
    except (OSError, subprocess.TimeoutExpired):
        r["ok"] = False
    return r


def gather(cfg, repo, reads=None):
    """-> (facts, notes, warns). notes: plain 'not used' lines; warns: sources named in the file that failed."""
    reads = reads or read_inputs(cfg, repo)
    src, facts, notes, warns = sources_of(cfg, repo), {"live_rows": reads["live_rows"]}, [], []
    for name, _ in SOURCES:
        c = src.get(name)
        if not c:
            continue
        got, why, err = reads["src"].get(name) or _ask(name, c, repo)
        if err:
            reads["ok"] = False
            (warns if c not in AUTO or name == "git" else notes).append((name, err))
        elif got is None:
            notes.append((name, why))
        else:
            facts.update(got)
    if reads["keys"].get("main") and facts.get("rows_from") != "origin/main" or (facts.get("plan") or {}).get("today_unread"):
        reads["ok"] = False                          # origin/main is there but its rows or its day were not read: look again next time
    return facts, notes, warns


# ---- stages ----------------------------------------------------------------------------------------------------

def _has(text, key):
    return str(key).lower() in text.lower()


def _match(rule, facts, repo):
    prs, commits, rows = facts.get("prs", []), facts.get("commits", []), facts.get("rows", {})
    for kind, key in (rule or {}).items():
        if kind == "pr_merged" and any(p["state"] == "MERGED" and _has(p["title"] + p["headRefName"], key) for p in prs):
            return True
        if kind == "pr_open" and any(p["state"] == "OPEN" and _has(p["title"] + p["headRefName"], key) for p in prs):
            return True
        if kind == "commit" and any(_has(c["subject"], key) for c in commits):
            return True
        if kind == "row" and str(rows.get(key, "")).upper().startswith("DONE"):
            return True
        if kind == "file" and (Path(repo) / str(key)).exists():
            return True
    return False


def _list(v):
    return [v] if isinstance(v, (str, int)) else list(v or [])


STEP_LINE = re.compile(r"^\s*\d+\.\s*(DONE|OPEN|PARTLY|MISSING)\b", re.M)


def step_counts(text):
    """-> (steps done, all steps) of a row file's text: the numbered lines that start with DONE, OPEN, PARTLY or MISSING."""
    marks = STEP_LINE.findall(text or "")
    return marks.count("DONE"), len(marks)


def part_done(names, steps):
    """True when a row of `names` has some steps DONE and some not (`steps` is {row: (done, all)})."""
    return any(0 < (steps or {}).get(r, (0, 0))[0] < (steps or {}).get(r, (0, 0))[1] for r in names)


def partly_words(stage, facts, w):
    """-> "PARTLY (3 of 6 steps)" for a stage whose rows are part done, else "" (G19.564)."""
    names = list(map(str, _list(stage.get("row"))))
    steps = facts.get("steps") or {}
    if not part_done(names, steps):
        return ""
    d, t = (sum(steps[r][i] for r in names if r in steps) for i in (0, 1))
    return w.get("partly", "PARTLY") + " " + w.get("steps_of", "({d} of {t} steps)").format(d=d, t=t)


def state_label(stage, facts, w):
    """The word a stage shows: PARTLY (3 of 6 steps) for a part-done row, else the word of its state."""
    return (w[stage["_state"]], partly_words(stage, facts, w))[part_done(list(map(str, _list(stage.get("row")))), facts.get("steps"))]


def derived_state(stage, facts):
    """The state the plan row or the pull request(s) of a stage give, or None when the stage names none, or when any
    row or pull request it names could not be read: "done" is never derived from a part of what was named."""
    rows, prs = facts.get("rows", {}), facts.get("pr_seen", {})
    names = list(map(str, _list(stage.get("row"))))
    if names and all(r in rows for r in names):
        got = [row_class(rows[r]) for r in names]
        if all(g in ("done", "dropped") for g in got):
            return "done"
        if any(r in (facts.get("live_rows") or ()) for r, g in zip(names, got) if g not in ("done", "dropped")):
            return "doing"                         # a job works on it now, whatever word the row still has
        first = (str(rows[names[0]]), "PARTLY")[part_done(names, facts.get("steps"))].upper()   # G19.564: part done = PARTLY
        return "doing" if first.startswith(("PARTLY", "DOING")) or "done" in got else "todo"
    nums = [int(n) for n in _list(stage.get("pr")) if str(n).isdigit()]
    if nums and all(n in prs for n in nums):
        sts = [prs[n] for n in nums]
        return "done" if all(x == "MERGED" for x in sts) else "doing" if "OPEN" in sts or "MERGED" in sts else "todo"
    return None

def names_a_source(stage):
    return bool(_list(stage.get("row")) or _list(stage.get("pr")))

def stage_state(stage, facts, repo):
    d = derived_state(stage, facts)
    if d:
        return d                                   # the plan and GitHub win over a hand-typed word
    s = str(stage.get("state") or "").lower()
    if s in ("done", "doing", "todo"):
        return s
    if _match(stage.get("done_when"), facts, repo):
        return "done"
    if _match(stage.get("doing_when"), facts, repo):
        return "doing"
    return "todo"


def row_steps(repo, stages):
    """-> {row id: (steps done, all steps)} for the rows the stages name, read from the row files (G19.564)."""
    ids = {str(r) for s in stages for r in _list(s.get("row"))}
    if not ids:
        return {}
    try:
        from fieldkit import planrows
        return {k: step_counts(r.get("text")) for k, r in planrows.load(repo).items() if k in ids}
    except Exception:  # noqa: BLE001 - no step count is no PARTLY label, never a failed page
        return {}


def model(cfg, repo, reads=None):
    facts, notes, warns = gather(cfg, repo, reads)
    stages = cfg.get("stages") or []
    need = sorted({int(n) for s in stages for n in _list(s.get("pr")) if str(n).isdigit()})
    unread = {"prs": [], "jobs": [], "rows": [], "stages": []}
    if need:
        facts["pr_seen"], unread["prs"] = pr_read(repo, need, facts)
    facts["steps"] = row_steps(repo, stages)
    stages = [dict(s, _state=stage_state(s, facts, repo)) for s in stages]
    for s in stages:                                     # a typed word used because the plan or GitHub could not be read
        d = derived_state(s, facts)                      # or "not started" while the ledger, which may say otherwise, was not read
        if names_a_source(s) and (d is None or d == "todo" and _list(s.get("row")) and facts["live_rows"] is None):
            s["_unconfirmed"] = True
            unread["stages"].append(str(s.get("id") or s.get("title") or "?"))
    clash = []
    for s in stages:
        typed = str(s.get("state") or "").lower()
        if typed in ("done", "doing", "todo") and derived_state(s, facts) and typed != s["_state"]:
            clash.append({"stage": str(s.get("id") or s.get("title") or "?"), "typed": typed, "true": s["_state"]})
    out = {"cfg": cfg, "facts": facts, "notes": notes, "warns": warns, "stages": stages, "clash": clash, "unread": unread,
           "used": {"prs": dict(facts.get("pr_seen", {})), "jobs": {}}}
    if facts.get("rows") and facts.get("plan"):
        try:
            c = check_rows(facts["rows"], repo, facts)
            out["false_rows"] = c["rows"]
            out["used"]["prs"].update(c["prs"])
            out["used"]["jobs"] = c["jobs"]
            unread["prs"] = sorted(set(unread["prs"]) | set(c["unread_prs"]))
            unread["jobs"], unread["rows"] = c["unread_jobs"], c["unread_rows"]
        except Exception as e:
            unread["error"] = f"{type(e).__name__}: {e}"[:120]       # the row check itself failed: no count, no list
    return out

def unread_count(m):
    u = m.get("unread") or {}
    return len(u.get("prs", [])) + len(u.get("jobs", [])) + len(u.get("stages", [])) + (1 if u.get("error") else 0)


# ---- render ----------------------------------------------------------------------------------------------------

def _bar(done, total):
    n = int(20 * done / total) if total else 0
    return "[" + "#" * n + "." * (20 - n) + f"] {done}/{total}"


def _steps_lines(f, w):
    """The steps-done line of the part-done stages (G19.564), or nothing when no stage is part done."""
    part = [v for v in (f.get("steps") or {}).values() if 0 < v[0] < v[1]]
    if not part:
        return []
    return [f"{w.get('steps_progress', 'Steps done in part-done stages')}: {_bar(sum(v[0] for v in part), sum(v[1] for v in part))}", ""]


def render(m, lang, now=None, since=None, text=False):
    """The page as lines: Markdown, or plain text for the terminal (text=True)."""
    cfg, f, w = m["cfg"], m["facts"], words(lang)
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(now or time.time()))
    done = sum(s["_state"] == "done" for s in m["stages"])
    h1, h2 = ("", "") if text else ("# ", "## ")
    out = []
    if m["warns"]:
        why = "; ".join(w["missing"].format(src=n, why=x) for n, x in m["warns"])
        out += [w["stale"].format(since=since or w["never"], why=why) + ("" if text else " " + STALE_MARK), ""]
    every = int(cfg.get("every_min") or EVERY_MIN)
    out += [h1 + w["title"].format(name=cfg.get("name") or "project"), "", w["updated"].format(when=when),
            w["refresh_note"].format(n=every, limit=2 * every), "", h2 + w["here"], ""]
    pl = f.get("plan")
    if pl:
        line = w["plan_line"].format(**pl)
        if m.get("false_rows"):
            line += ". " + w["words_old"].format(n=len(m["false_rows"]))
        if unread_count(m):
            line += ". " + w["unread"].format(n=unread_count(m))
        out += [line, ""]
    elif unread_count(m):
        out += [w["unread"].format(n=unread_count(m)), ""]
    if m["stages"]:
        out += [f"{w['progress']}: {_bar(done, len(m['stages']))}", ""]
        out += _steps_lines(f, w)
    if f.get("parity"):
        d, t = sum(v[0] for v in f["parity"].values()), sum(v[1] for v in f["parity"].values())
        out += [f"{w['parity']}: {_bar(d, t)}", ""]
        names = (cfg.get("sources") or {}).get("parity", {}).get("waves") or {}
        for k in sorted((k for k in f["parity"] if k is not None), key=str):
            v, nm = f["parity"][k], names.get(k, names.get(str(k), ""))
            out.append(f"  {k}  {nm}  {v[0]} / {v[1]}" if text else f"- {k}. {nm}: {v[0]} / {v[1]}")
        if f.get("parity_kept"):
            out.append(("  " if text else "- ") + w["parity_kept"].format(n=f["parity_kept"]))
        out.append("")
    if "running" in f:
        pre = "  " if text else "- "
        out += [h2 + w["running"].format(n=len(f["running"])), ""]
        out += [pre + w["running_since"].format(what=j["what"], since=j["since"]) for j in f["running"]] or idle_lines(w, f, pre)
        out += [pre + w["waits"].format(what=j["what"]) for j in f.get("waiting") or []] + [""]
    out += [h2 + w["stages"], ""]
    if not m["stages"]:
        out += [w["empty_hint"], ""]
    elif not text:
        out += [f"| {w['stage']} | {w['state']} |", "|---|---|"]
    for s in m["stages"]:
        label = f"{s.get('id', '')}. {s.get('title', '')}".strip(". ") + (f" ({s['words']})" if s.get("words") else "")
        st = state_label(s, f, w) + (" " + w["unconfirmed"] if s.get("_unconfirmed") else "")
        out.append(f"  {st:<12} {label}" if text else f"| {label} | {st} |")
    out.append("")
    if f.get("prs"):
        out += [h2 + w["prs"], ""] + ([] if text else [f"| {w['pr']} | {w['state']} | {w['what']} |", "|---|---|---|"])
        for p in f["prs"][:25]:
            out.append(f"  #{p['number']} {p['state']:<7} {p['title'][:80]}" if text
                       else f"| [{p['number']}]({p['url']}) | {w.get('pr_' + p['state'].lower(), p['state'].lower())} | {p['title'][:90]} |")
        out.append("")
    if f.get("rows") and not f.get("plan"):          # the whole-plan line above says it in numbers; no row codes on the page
        out += [h2 + w["rows"], ""] + [f"  {k}: {v}" if text else f"- {k}: {v}" for k, v in list(f["rows"].items())[:25]] + [""]
    if f.get("jobs"):
        out += [h2 + w["jobs"], ""] + [f"  {k}: {v}" if text else f"- {k}: {v}" for k, v in f["jobs"].items()] + [""]
    if f.get("commits") and not f.get("prs"):
        out += [h2 + w["commits"], ""] + [f"  {c['sha']} {c['subject'][:80]}" if text else f"- `{c['sha']}` {c['subject'][:90]}"
                                          for c in f["commits"][:10]] + [""]
    left = [s for s in m["stages"] if s["_state"] != "done"]
    out += [h2 + w["next"], ""]
    out += [f"{i}. {s.get('title', s.get('id', ''))}" for i, s in enumerate(left, 1)] or [w["nothing_left"]]
    out.append("")
    out += [f"({w['unused'].format(src=n, why=w.get(x, x))})" for n, x in m["notes"]]
    return out


# ---- write, refresh --------------------------------------------------------------------------------------------

def last_ok(out_path):
    try:
        m = STAMP.search(Path(out_path).read_text(encoding="utf-8"))
    except OSError:
        return None
    return m.group(1) if m else None


def false_rows_file():
    from fieldkit.core import settings
    return settings.state_root() / "state" / "roadmap" / "false_rows.json"


def build_page(cfg, repo, out_path, now=None, leave=False):
    """-> the page text. Never raises: a failure is ONE line on top of the last good page, never a quiet stale page."""
    lang, now = language(cfg), now or time.time()
    since = last_ok(out_path)
    try:
        reads = read_inputs(cfg, repo)
        same = _same_page(out_path, cfg, repo, reads, lang, now)
        if same:
            return same                                  # every value it shows was read again and is the same: only the time moves
        m = model(cfg, repo, reads)
        if leave:
            leave_false_rows(m)
        body = "\n".join(render(m, lang, now, since)) + "\n"
        stamp = since if m["warns"] else time.strftime("%Y-%m-%d_%H:%M", time.localtime(now))
        prs, jobs = m["used"]["prs"], m["used"]["jobs"]
        fp = "" if m["warns"] or unread_count(m) else fingerprint(cfg, reads, prs, jobs, lang, now)
        mark = f"<!-- fk-roadmap fp={fp} prs={','.join(map(str, sorted(prs)))} jobs={','.join(sorted(jobs))} -->\n" if fp else ""
        return body + (f"<!-- fk-roadmap ok={stamp} -->\n" if stamp else "") + mark
    except Exception as e:
        try:
            old = Path(out_path).read_text(encoding="utf-8")
        except OSError:
            old = ""
        keep = [l for l in old.splitlines() if STALE_MARK not in l]
        while keep and not keep[0].strip():
            keep.pop(0)
        line = words(lang)["stale"].format(since=since or words(lang)["never"], why=f"{type(e).__name__}: {e}"[:160])
        return line + " " + STALE_MARK + "\n\n" + "\n".join(keep) + "\n"


FP = re.compile(r"<!-- fk-roadmap fp=(\w+)(?: prs=([\d,]*) jobs=([\w,-]*))? -->\n?")

def fingerprint(cfg, reads, prs, jobs, lang, now=None):
    """A hash of the VALUES the page shows, never of files that may stand for them: what each source answered just now, the
    state of every pull request and job a stage or row names, the keys of the plan rows and the parity file, the definition,
    the local date ("closed today"), and the words and code that write the page. '' when anything could not be read."""
    import hashlib
    if not reads["ok"]:
        return ""
    shown = {n: [{k: v for k, v in (got or {}).items() if k != "pr_all"}, why] for n, (got, why, _) in reads["src"].items()}
    bits = [cfg, shown, sorted(reads["live_rows"] or ()), reads["keys"], sorted(prs.items()), sorted(jobs.items()), words(lang),
            time.strftime("%Y-%m-%d", time.localtime(now or time.time()))]
    text = json.dumps(bits, sort_keys=True, default=str).encode("utf-8", "replace")
    return hashlib.sha1(text + Path(__file__).read_bytes()).hexdigest()[:16]

def _same_page(out_path, cfg, repo, reads, lang, now):
    """The old page with a new "Updated" time and stamp, when it was built clean and every value it shows is still the same;
    else ''. The page names the pull requests and jobs its rows and stages rest on: they are read again here."""
    if not reads["ok"]:
        return ""
    try:
        old = Path(out_path).read_text(encoding="utf-8")
    except OSError:
        return ""
    f = FP.search(old)
    if STALE_MARK in old or not f or not STAMP.search(old):
        return ""
    nums, ids = [int(n) for n in (f.group(2) or "").split(",") if n], [j for j in (f.group(3) or "").split(",") if j]
    prs, lost = pr_read(repo, nums, (reads["src"].get("github") or [None])[0]) if nums else ({}, [])
    ended, gone = job_read(ids) if ids else ({}, [])
    if lost or gone or f.group(1) != fingerprint(cfg, reads, prs, {j: ended.get(j, "") for j in ids}, lang, now):
        return ""
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(now))
    pat = re.escape(words(lang)["updated"]).replace(re.escape("{when}"), r"\d{4}-\d\d-\d\d \d\d:\d\d")
    new, n = re.subn(pat, lambda _: words(lang)["updated"].format(when=when), old, count=1)
    if not n:
        return ""
    return STAMP.sub(f"<!-- fk-roadmap ok={time.strftime('%Y-%m-%d_%H:%M', time.localtime(now))} -->", new, count=1)

def write(cfg, repo, out_path, now=None, leave=False):
    text = build_page(cfg, repo, out_path, now, leave)
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    heldfile.replace(tmp, p)
    return text


def leave_false_rows(m, ref="origin/main"):
    """The false rows the page just counted, for the keeper's verify jobs (state/roadmap/false_rows.json); nothing is read twice.
    A row whose pull request or job could not be read keeps its last good entry; a failed row check leaves the file alone.
    A failure to write never stops the page."""
    if "false_rows" not in m:
        return
    u = m.get("unread") or {}
    try:
        f = false_rows_file()
        keep = []
        if u.get("rows"):
            try:
                old = json.loads(f.read_text(encoding="utf-8")).get("rows") or []
            except (OSError, ValueError):
                old = []
            have = {r["id"] for r in m["false_rows"]}
            keep = [r for r in old if r.get("id") in u["rows"] and r["id"] not in have]
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"at": time.time(), "from": ref, "rows": m["false_rows"] + keep}, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass

def age_line(out_path, now=None, every_min=EVERY_MIN, lang="en"):
    """"" when the page is fresh; else ONE line: older than two refresh periods, and the reason. Reads the file only."""
    w = words(lang)
    try:
        p = Path(out_path)
        age = ((now or time.time()) - p.stat().st_mtime) / 60
        failed = STALE_MARK in p.read_text(encoding="utf-8")
    except OSError:
        return w["old_missing"]
    if age <= 2 * every_min:
        return ""
    return w["old"].format(age=_age(age), limit=2 * every_min, why=w["old_why_failed"] if failed else w["old_why_idle"])


def _age(minutes):
    return f"{int(minutes)} min" if minutes < 120 else f"{int(minutes // 60)} h" if minutes < 2880 else f"{int(minutes // 1440)} d"


def due(out_path, now=None, every_min=EVERY_MIN):
    try:
        return (now or time.time()) - Path(out_path).stat().st_mtime >= every_min * 60
    except OSError:
        return True
