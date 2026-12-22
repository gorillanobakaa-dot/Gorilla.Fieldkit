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
import time
from pathlib import Path

from ..core import heldfile

WORDS = Path(__file__).with_name("words.yaml")
STAMP = re.compile(r"<!-- fk-roadmap ok=(\S+) -->")
STALE_MARK = "<!-- fk-roadmap stale -->"
GIT_LIMIT = 200                          # commits read: a 1,000-commit repo is never walked whole
EVERY_MIN = 15
AUTO = ("auto", True)


class SourceError(Exception):
    """A source the file asked for cannot be read: the page says so on its first line."""


def _yaml():
    import yaml
    return yaml


def words(lang):
    d = _yaml().safe_load(WORDS.read_text(encoding="utf-8"))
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


def _prs_by_api(repo):
    """The same list through Fieldkit's cached read-only GitHub reader, for a computer where `gh` is not logged in."""
    url = _run(["git", "remote", "get-url", "origin"], repo, 10).strip()
    m = re.search(r"github\.com[:/]+([^/]+)/([^/]+?)(?:\.git)?$", url)
    if not m:
        raise SourceError("origin is not a GitHub address")
    from fieldkit.github import ghcore
    got = []
    for page in (1, 2):
        d, why = ghcore.reader().json("api", f"repos/{m.group(1)}/{m.group(2)}/pulls?state=all&per_page=100&page={page}")
        if d is None:
            raise SourceError(why[:140])
        got += d
        if len(d) < 100:
            break
    return [{"number": p["number"], "title": p["title"], "headRefName": p["head"]["ref"], "url": p["html_url"],
             "state": "MERGED" if p.get("merged_at") else p["state"].upper()} for p in got]


def src_github(cfg, repo):
    try:
        if "origin" not in _run(["git", "remote"], repo, 10).split():
            return None, "no_gh"
    except (SourceError, OSError, subprocess.TimeoutExpired):
        return None, "no_gh"
    try:
        prs = json.loads(_run(["gh", "pr", "list", "--state", "all", "--limit", "200", "--json",
                               "number,title,state,headRefName,url"], repo, 25) or "[]")
    except (SourceError, OSError, subprocess.TimeoutExpired, ValueError):
        try:
            prs = _prs_by_api(repo)
        except Exception:
            return None, "no_gh"
    keys = [k.lower() for k in (cfg or {}).get("keys") or []]
    if keys:
        prs = [p for p in prs if any(k in (p["title"] + " " + p["headRefName"]).lower() for k in keys)]
    return {"prs": sorted(prs, key=lambda p: -p["number"])}, ""


def _git_blobs(repo, ref, paths):
    """{path: text} of files at REF through ONE `git cat-file --batch` process (467 plan rows are one call, not 467)."""
    from fieldkit import proc as fkproc
    if not paths:
        return {}
    r = fkproc.run(["git", "cat-file", "--batch"], cwd=str(repo), input="".join(f"{ref}:{x}\n" for x in paths).encode(),
                   capture_output=True)
    data, i, got = r.stdout, 0, {}
    for x in paths:
        nl = data.find(b"\n", i)
        if nl < 0:
            break
        head = data[i:nl].split()
        if len(head) < 3 or head[1] != b"blob":
            i = nl + 1
            continue
        size = int(head[2])
        got[x] = data[nl + 1:nl + 1 + size].decode("utf-8", "replace")
        i = nl + 1 + size + 1
    return got


def rows_at(repo, ref="origin/main"):
    """-> ({id: state}, where). The plan as origin/main has it (what the team sees), else the folder: the rows `fk master`
    counts, in the row files and in the plan's own tables, and those kept on this computer only."""
    from fieldkit import masterplan, planrows
    folder = planrows.FOLDER.replace("\\", "/")
    try:
        names = [n for n in _run(["git", "ls-tree", "-r", "--name-only", ref, folder + "/"], repo, 15).splitlines()
                 if n.endswith(".md") and planrows.ID.match(Path(n).stem)]
        rows, blobs = {}, _git_blobs(repo, ref, [*names, *masterplan.PLAN_FILES])
        for n in names:
            try:
                rows[Path(n).stem] = dict(planrows.parse(blobs.get(n, "")), private=False)
            except planrows.RowError:
                continue
        if rows:
            mine = {k: r for k, r in planrows.load(repo).items() if r["private"] and k not in rows}
            return {k: r["state"] for k, r in masterplan.merged(blobs, {**mine, **rows}).items()}, ref
    except (SourceError, OSError, subprocess.TimeoutExpired, ValueError):
        pass
    return {k: v["state"] for k, v in masterplan.entries(repo).items()}, "folder"


def row_class(state):
    """done, dropped, parked or open: the first word of a row's state."""
    w = re.match(r"\W*([A-Za-z]+)", str(state or ""))
    w = (w.group(1).upper() if w else "")
    return {"DONE": "done", "DROPPED": "dropped", "PARKED": "parked"}.get(w, "open")


def _closed_today(repo, ref, rows):
    """How many rows became DONE since local midnight: the rows touched today that were not DONE before midnight."""
    try:
        midnight = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
        touched = {Path(n).stem: n for n in _run(["git", "log", f"--since={int(midnight)}", "--format=", "--name-only", ref, "--",
                                                  "docs/plan/rows"], repo, 15).split() if n.endswith(".md")}
        touched = {k: v for k, v in touched.items() if row_class(rows.get(k)) == "done"}
        base = _run(["git", "rev-list", "-1", f"--before={int(midnight)}", ref], repo, 10).strip()
        if not touched or not base:
            return len(touched)
        before = _git_blobs(repo, base, list(touched.values()))
        n = 0
        for k, path in touched.items():
            m = re.search(r"^state:\s*(.*)$", before.get(path, ""), re.M)
            n += not (m and row_class(m.group(1)) == "done")
        return n
    except (SourceError, OSError, subprocess.TimeoutExpired, ValueError):
        return 0


def plan_summary(repo, ref, rows):
    c = {"done": 0, "dropped": 0, "parked": 0, "open": 0}
    for v in rows.values():
        c[row_class(v)] += 1
    total = len(rows) - c["dropped"]
    return {"total": total, "done": c["done"], "left": c["open"] + c["parked"], "open": c["open"], "parked": c["parked"],
            "today": _closed_today(repo, ref, rows) if ref != "folder" else 0}


def src_plan_rows(cfg, repo):
    rows, where = rows_at(repo)
    ids = (cfg or {}).get("ids") or []
    whole = plan_summary(repo, where, rows) if rows and not ids else None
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


def pr_read(repo, numbers, facts=None):
    """-> ({number: MERGED|CLOSED|OPEN}, [numbers that could not be read]): the list the page already read, then one
    `gh pr view` each for the rest (old pull requests are past the list's 200). Unread is never the same as "fine"."""
    known = {p["number"]: p["state"] for p in (facts or {}).get("prs", [])}
    got = {n: known[n] for n in numbers if n in known}
    for n in numbers:
        if n in got:
            continue
        try:
            got[n] = str(json.loads(_run(["gh", "pr", "view", str(n), "--json", "state"], repo, 20)).get("state") or "").upper()
        except (SourceError, OSError, subprocess.TimeoutExpired, ValueError):
            try:                                     # `gh` not logged in: the cached read-only reader, the same one the page uses
                from fieldkit.github import ghcore
                o = re.search(r"github\.com[:/]+([^/]+)/([^/]+?)(?:\.git)?$", _run(["git", "remote", "get-url", "origin"], repo, 10).strip())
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

def job_read(ids):
    """-> ({job id: why it is not running}, [ids the ledger could not say anything about]). Unread is never "still running"."""
    try:
        from fieldkit.lifecycle import tasks
        book, now = tasks.ledger(), time.time()
        lost = [j for j in ids if j not in book]
        for f in (tasks.ledger_files() if lost else []):       # an ended job is not carried into a new month's file: read the old ones
            raw = f.read_bytes()
            if any(j.encode() in raw for j in lost):
                tasks._fold(book, raw.decode("utf-8", "replace"))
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
    return {"rows": out, "unread_prs": bad_prs, "unread_jobs": bad_jobs, "unread_rows": unread_rows}

def false_rows(rows, repo, facts=None):
    return check_rows(rows, repo, facts)["rows"]

def src_parity(cfg, repo):
    f, ref = cfg.get("file"), cfg.get("ref")
    try:
        text = _run(["git", "show", f"{ref}:{f}"], repo, 15) if ref else (Path(repo) / f).read_text(encoding="utf-8")
        d = _yaml().safe_load(text) or {}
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


def src_running(cfg, repo):
    """What works right now: the live jobs of the ledger (their own process is there, never the word `started` alone)
    and the ones waiting for a place. Reads only."""
    from fieldkit.lifecycle import tasks, waiting
    now, book = time.time(), tasks.ledger()
    live = [t for t in book.values() if t.get("status") == "started" and tasks.is_live(t, now, None)]
    live = [{"what": _job_title(t), "since": str(t.get("at") or "")[:16]} for t in sorted(live, key=lambda t: str(t.get("at")))]
    return {"running": live, "waiting": [{"what": _job_title(t)} for t in waiting.items()]}, ""


def _job_title(t):
    return re.sub(r"^\[[\w-]+\]\s*", "", str(t.get("title") or t.get("brief_name") or t.get("id") or "?"))[:110]


SOURCES = (("git", src_git), ("github", src_github), ("plan_rows", src_plan_rows), ("parity", src_parity),
           ("jobs", src_jobs), ("running", src_running))


def gather(cfg, repo):
    """-> (facts, notes, warns). notes: plain 'not used' lines; warns: sources named in the file that failed."""
    src = cfg.get("sources") or {"git": True, "github": "auto", "plan_rows": "auto"}
    facts, notes, warns = {}, [], []
    if "plan_rows" not in src and (Path(repo) / "docs" / "plan" / "rows").is_dir():
        src = dict(src, plan_rows="auto")            # a repo with plan rows always shows the whole plan: no file edit needed
    for name, fn in SOURCES:
        c = src.get(name)
        if not c:
            continue
        named = c not in AUTO and name != "git"
        try:
            got, why = fn(c if isinstance(c, (dict, list)) else None, repo)
        except (SourceError, OSError, subprocess.TimeoutExpired, ValueError) as e:
            (warns if named or name == "git" else notes).append((name, str(e)[:160]))
            continue
        if got is None:
            notes.append((name, why))
        else:
            facts.update(got)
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


def derived_state(stage, facts):
    """The state the plan row or the pull request(s) of a stage give, or None when the stage names none, or when any
    row or pull request it names could not be read: "done" is never derived from a part of what was named."""
    rows, prs = facts.get("rows", {}), facts.get("pr_seen", {})
    names = list(map(str, _list(stage.get("row"))))
    if names and all(r in rows for r in names):
        got = [row_class(rows[r]) for r in names]
        if all(g in ("done", "dropped") for g in got):
            return "done"
        first = str(rows[names[0]]).upper()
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


def model(cfg, repo):
    facts, notes, warns = gather(cfg, repo)
    stages = cfg.get("stages") or []
    need = sorted({int(n) for s in stages for n in _list(s.get("pr")) if str(n).isdigit()})
    unread = {"prs": [], "jobs": [], "rows": [], "stages": []}
    if need:
        facts["pr_seen"], unread["prs"] = pr_read(repo, need, facts)
    stages = [dict(s, _state=stage_state(s, facts, repo)) for s in stages]
    for s in stages:                                     # a typed word used because the plan or GitHub could not be read
        if names_a_source(s) and derived_state(s, facts) is None:
            s["_unconfirmed"] = True
            unread["stages"].append(str(s.get("id") or s.get("title") or "?"))
    clash = []
    for s in stages:
        typed = str(s.get("state") or "").lower()
        if typed in ("done", "doing", "todo") and derived_state(s, facts) and typed != s["_state"]:
            clash.append({"stage": str(s.get("id") or s.get("title") or "?"), "typed": typed, "true": s["_state"]})
    out = {"cfg": cfg, "facts": facts, "notes": notes, "warns": warns, "stages": stages, "clash": clash, "unread": unread}
    if facts.get("rows") and facts.get("plan"):
        try:
            c = check_rows(facts["rows"], repo, facts)
            out["false_rows"] = c["rows"]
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
        out += [pre + w["running_since"].format(what=j["what"], since=j["since"]) for j in f["running"]] or [pre + w["none_yet"]]
        out += [pre + w["waits"].format(what=j["what"]) for j in f.get("waiting") or []] + [""]
    out += [h2 + w["stages"], ""]
    if not m["stages"]:
        out += [w["empty_hint"], ""]
    elif not text:
        out += [f"| {w['stage']} | {w['state']} |", "|---|---|"]
    for s in m["stages"]:
        label = f"{s.get('id', '')}. {s.get('title', '')}".strip(". ") + (f" ({s['words']})" if s.get("words") else "")
        st = w[s["_state"]] + (" " + w["unconfirmed"] if s.get("_unconfirmed") else "")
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
        fp = fingerprint(cfg, repo, now)
        same = _same_page(out_path, fp, cfg, lang, now)
        if same:
            return same                                  # nothing it reads changed: only the time and the stamp move
        m = model(cfg, repo)
        if leave:
            leave_false_rows(m)
        body = "\n".join(render(m, lang, now, since)) + "\n"
        stamp = since if m["warns"] else time.strftime("%Y-%m-%d_%H:%M", time.localtime(now))
        clean = not m["warns"] and not unread_count(m)
        return body + (f"<!-- fk-roadmap ok={stamp} -->\n" if stamp else "") + (f"<!-- fk-roadmap fp={fp} -->\n" if clean and fp else "")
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


FP = re.compile(r"<!-- fk-roadmap fp=(\w+) -->\n?")

def fingerprint(cfg, repo, now=None):
    """A cheap hash of everything a page reads: origin/main and HEAD, the pull-request snapshots, the job ledger's size and
    time, the roadmaps file's time, the definition itself and the local date ("closed today"). Never a network call."""
    import hashlib
    bits = [json.dumps(cfg, sort_keys=True, default=str), str(repo), time.strftime("%Y-%m-%d", time.localtime(now or time.time()))]
    for ref in ("origin/main", "HEAD"):
        try:
            bits.append(_run(["git", "rev-parse", "--verify", "--quiet", ref], repo, 10))
        except (SourceError, OSError, subprocess.TimeoutExpired):
            bits.append("no-" + ref)
    try:
        from fieldkit.github import ghcore
        from fieldkit.lifecycle import tasks
        from . import cli
        for f in [*tasks.ledger_files(), cli.state_file(), *sorted(ghcore.state_dir().glob("ghpr-*"))]:
            try:
                st = f.stat()
                bits.append(f"{f.name}:{st.st_size}:{st.st_mtime_ns}")
            except OSError:
                bits.append(f"{f.name}:-")
    except Exception:
        return ""                                        # a source of the fingerprint cannot be read: always rebuild
    return hashlib.sha1("\n".join(bits).encode("utf-8", "replace")).hexdigest()[:16]

def _same_page(out_path, fp, cfg, lang, now):
    """The old page with a new "Updated" time and stamp, when it was built clean from the same fingerprint; else ''."""
    if not fp:
        return ""
    try:
        old = Path(out_path).read_text(encoding="utf-8")
    except OSError:
        return ""
    f = FP.search(old)
    if STALE_MARK in old or not f or f.group(1) != fp or not STAMP.search(old):
        return ""
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(now))
    pat = re.escape(words(lang)["updated"]).replace(re.escape("{when}"), r"\d{4}-\d\d-\d\d \d\d:\d\d")
    new, n = re.subn(pat, lambda _: words(lang)["updated"].format(when=when), old, 1)
    if not n:
        return ""
    return STAMP.sub(f"<!-- fk-roadmap ok={time.strftime('%Y-%m-%d_%H:%M', time.localtime(now))} -->", new, 1)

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
