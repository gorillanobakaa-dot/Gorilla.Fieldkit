"""Gorilla Scorecard Audit - fieldkit models scorecard (fk scorecard): what a FINISHED job really costs, per way of starting it.

    fieldkit models scorecard [--months 6] [--out DIR] [--offline] [--json] [--lang ro] [--cost]

The default run leads with real dollars per finished job (every try, from the token counts in the agents' own logs
times prices.json) and the recommended start per kind of task; first-try success rates follow as inputs. It reads
records only: agent logs, the Fieldkit job ledger when there is one, and GitHub (pull requests and main's CI, through
the read-only reader of `fk gh`). Writes under state/reports/model-scorecard/: README.md, cost.routing.md,
cost.routing.yaml, success.failure.profile.for.models.yaml and raw.csv. --cost writes only the two cost files.
"""
import argparse
import bisect
import collections
import csv
import datetime as dt
import glob
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import zlib
from pathlib import Path
from fieldkit.core.settings import load_yaml

try:
    from fieldkit import proc                           # hidden windows on Windows
except ImportError:                                     # the standalone copy has no Fieldkit
    proc = subprocess

DATA = Path(__file__).with_name("scorecard.yaml")
OUT_NAME = "success.failure.profile.for.models.yaml"
UNKNOWN, NOEFFORT = "unknown", "not recorded"
SUCCESS, MODEL_FAILURE, HARNESS_STOP, NOT_JUDGED = "success", "model_failure", "harness_stop", "not_judged"
TASK_ID = re.compile(r"T-\d{8}-\d{6}-[0-9a-f]{6}")
MADE_BRANCH = re.compile(r"(?:checkout\s+-b|switch\s+-c|worktree\s+add\b[^|;&\n]*?\s-b)\s+[\"']?([A-Za-z0-9][\w.-]*/[\w./-]+)")
PR_URL = re.compile(r"github\.com/([^/\s]+/[^/\s]+)/pull/(\d+)")
RULES = {
    "success": "the job's PR is merged, no second job followed for the same plan row or brief, and the PR's first CI "
               "was green, or red from outside the job (the same checks red on main, only cancelled checks, same commit "
               "re-run green, only merge commits after it)",
    "model_failure": "the job ended blocked or failed with no outside cause shown, or a fix commit followed a red "
                     "first CI, or the same plan row or brief needed a second job",
    "harness_stop": "the job stopped for an outside cause: push refused, gate or hook refusal, main red, usage limit, "
                    "crash with no report; counted apart, never a model failure",
}
COLUMNS = ("id", "date", "repo", "kind", "model", "effort", "agent", "outcome", "rule", "pr", "evidence")


def config(path=None):
    return load_yaml(Path(path or DATA).read_text(encoding="utf-8"))


# ---- names ------------------------------------------------------------------------------------------------------------
def model_name(name):
    """-> the short id (sonnet-5-5); a bare family word stays apart as `sonnet-unversioned`, never merged."""
    n = re.sub(r"\[[^\]]*\]$", "", str(name or "").strip().lower())
    if not n or n.startswith("<"):
        return UNKNOWN
    if n in ("haiku", "sonnet", "opus", "fable"):
        return f"{n}-unversioned"
    m = re.match(r"(?:claude-)?((?:haiku|sonnet|opus|fable)-\d+(?:-\d{1,2})?)(?:-\d{8})?$", n)
    return m.group(1) if m else n


def kind_of(title, brief, cfg):
    for text in (title, (brief or "")[:600]):
        low = (text or "").lower()
        for name, words in cfg["kinds"].items():
            if any(re.search(r"(?<![a-z0-9])" + re.escape(w), low) for w in words):
                return name
    return "other"


def most(counter, none):
    return counter.most_common(1)[0][0] if counter else none


def when(value):
    """-> aware datetime from a ledger 'YYYY-MM-DD HH:MM:SS', an ISO stamp or epoch ms; None when unreadable."""
    try:
        if isinstance(value, (int, float)):
            return dt.datetime.fromtimestamp(value / (1000 if value > 1e11 else 1), dt.timezone.utc)
        d = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return d if d.tzinfo else d.astimezone()
    except (ValueError, OverflowError, OSError):
        return None


def jsonl(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict):
                    yield r
    except OSError:
        return


# ---- readers (a reader whose records do not exist returns nothing) -----------------------------------------------------
def read_ledger(life):
    """-> {id: task} with the reports merged, plus `_evidence` from the job's state file."""
    out = {}
    files = [Path(life) / "tasks.jsonl", *sorted(Path(life).glob("tasks-??????.jsonl"))]
    for r in (r for f in files for r in jsonl(f)):
        if r.get("id"):
            out.setdefault(r["id"], {}).update({k: v for k, v in r.items() if v not in (None, "")})
    for tid, t in out.items():
        try:
            st = json.loads((Path(life) / "tasks" / tid / f"{tid}.state.json").read_text(encoding="utf-8"))
            t["_evidence"] = " ".join(str(s.get("evidence") or "") for s in (st.get("steps") or {}).values()
                                      if isinstance(s, dict) and s.get("status") != "done")
        except (OSError, ValueError, AttributeError):
            pass
    return out


# What scorecard_cost.tokens and .messages read of a usage record. The records are kept packed: 2026-12-25 the weekly run
# held 310,000 whole records as Python objects, 900 MB of the 1,053 MB it reached; packed they take 18 MB (2,869 sessions).
USAGE_KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "cache_creation",
              "speed")


def usage_line(r, msg):
    """-> one assistant record as a line of bytes, with only what the cost step reads."""
    usage = {k: msg["usage"][k] for k in USAGE_KEYS if k in msg["usage"]}
    row = {"type": r.get("type"), "timestamp": r.get("timestamp"), "uuid": r.get("uuid"), "isSidechain": r.get("isSidechain"),
           "message": {"id": msg.get("id"), "model": msg.get("model"), "usage": usage}}
    return (json.dumps(row) + "\n").encode("utf-8")


def read_transcript(path):
    """-> one Claude Code session: its models, efforts, branches, PRs, start time, title and first task id."""
    s = {"id": Path(path).stem, "models": collections.Counter(), "efforts": collections.Counter(),
         "branches": collections.Counter(), "prs": set(), "at": None, "title": "", "text": "", "task": None,
         "cwd": "", "agent": "claude", "path": str(path), "committed": False, "turns": 0, "usage_of": str(path)}
    pack, packed = zlib.compressobj(1), bytearray()
    for r in jsonl(path):
        t = r.get("type")
        if s["at"] is None and r.get("timestamp"):
            s["at"] = when(r["timestamp"])
        s["cwd"] = s["cwd"] or r.get("cwd") or ""
        b = r.get("gitBranch")
        if b and b not in ("HEAD", "main", "master"):
            s["branches"][b] += 1
        msg = r.get("message") if isinstance(r.get("message"), dict) else {}
        if t == "assistant" and isinstance(msg.get("usage"), dict):      # kept for scorecard_cost.messages: one read, not two
            packed += pack.compress(usage_line(r, msg))
        if t == "assistant" and not r.get("isSidechain"):
            m = model_name(msg.get("model"))
            if m != UNKNOWN:
                s["models"][m] += 1
                if r.get("effort"):
                    s["efforts"][str(r["effort"])] += 1
            for part in msg.get("content") if isinstance(msg.get("content"), list) else ():
                if isinstance(part, dict) and part.get("type") == "tool_use":
                    command = str((part.get("input") or {}).get("command") or "")
                    s["branches"].update(MADE_BRANCH.findall(command))       # a branch this session created
                    s["committed"] = s["committed"] or "git commit" in command
        elif t == "user" and not r.get("isMeta") and not r.get("isSidechain") and not r.get("isCompactSummary"):
            c = msg.get("content")
            if isinstance(c, list):
                c = " ".join(str(p.get("text") or "") for p in c if isinstance(p, dict))
            c = re.sub(r"<system-reminder>.*?</system-reminder>", " ", str(c or ""), flags=re.S).strip()
            if c and not c.startswith(("<", "[", "Another Claude session", "Caveat:")):
                s["turns"] += 1                              # a message a person (or the brief) typed
            if c and not s["text"]:
                s["text"] = c[:1000]
                found = TASK_ID.search(c)
                s["task"] = found.group() if found else None
        elif t == "pr-link" and r.get("prRepository") and r.get("prNumber"):
            s["prs"].add((r["prRepository"], int(r["prNumber"])))
        elif t in ("ai-title", "custom-title"):
            s["title"] = r.get("aiTitle") or r.get("customTitle") or s["title"]
    folder = TASK_ID.search(Path(path).parent.name)     # a job's own worktree (wt-job-<id>) names it for certain,
    if folder:                                          # a message may only mention another job
        s["task"] = folder.group()
    s["usage_rows"] = bytes(packed + pack.flush())
    return s


def usage_rows(packed):
    """-> the usage records read_transcript kept of one session, in the order it read them."""
    for line in zlib.decompress(packed).splitlines():
        yield json.loads(line)


def expand(pattern, home, env):
    """-> the pattern with ~ and $NAME filled in from `home` and `env`; "" when a name is not set on this computer."""
    missing = []

    def var(m):
        value = env.get(m.group(1))
        if not value:
            missing.append(m.group(1))
        return value or ""

    out = re.sub(r"\$([A-Z_]+)", var, pattern)
    if out.startswith("~"):
        out = str(home) + out[1:]
    return "" if missing else out


def platform_key(platform=None):
    p = platform or sys.platform
    return "windows" if p == "win32" else "darwin" if p == "darwin" else "linux"


def files_of(adapter, key, platform=None, home=None, env=None):
    """-> the files one adapter names on this system (`paths` per OS, or `all` for every one)."""
    paths = adapter.get(key) or {}
    paths = list(paths.get("all") or ()) + list(paths.get(platform_key(platform)) or ())
    found = []
    for pattern in paths:
        full = expand(pattern, home or Path.home(), os.environ if env is None else env)
        if full:
            found += glob.glob(full, recursive=True)
    return sorted(set(found))


def reader_version():
    """-> a word that changes when the code that reads a transcript changes: a kept result of another one is not trusted."""
    import hashlib
    code = b"".join(f.__code__.co_code + repr(f.__code__.co_consts).encode() for f in (read_transcript, usage_line, model_name, when))
    return hashlib.sha256(code + repr(USAGE_KEYS).encode()).hexdigest()[:16]


def open_kept(path=None):
    """-> the small database of kept transcript reads, or None where it cannot be made (then every log is read, as before).
    G19.128: a finished session's log never changes, so its result is kept by the log's path, size and time changed."""
    try:
        if path is None:
            from fieldkit.core import settings
            path = os.environ.get("FIELDKIT_SCORECARD_CACHE") or settings.state_root() / "state" / "scorecard" / "reads.sqlite"
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(str(path), timeout=30)   # waiter: another reader holds the file
        c.execute("create table if not exists reads (path text primary key, size integer, mtime integer, version text, "
                  "meta text, usage blob)")
        return c
    except (ImportError, OSError, sqlite3.Error):
        return None


def read_transcript_kept(path, store, version=None):
    """-> read_transcript(path); a log whose path, size and time changed match its kept result is not opened."""
    if store is None:
        return read_transcript(path)
    version = version or reader_version()
    try:
        st = os.stat(path)
        row = store.execute("select size, mtime, version, meta, usage from reads where path=?", (str(path),)).fetchone()
        if row and row[:3] == (st.st_size, st.st_mtime_ns, version):
            m = json.loads(row[3])
            m.update(models=collections.Counter(m["models"]), efforts=collections.Counter(m["efforts"]),
                     branches=collections.Counter(m["branches"]), prs={tuple(x) for x in m["prs"]},
                     at=dt.datetime.fromisoformat(m["at"]) if m["at"] else None, usage_rows=bytes(row[4]))
            return m
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
        pass
    s = read_transcript(path)
    try:
        m = dict(s, at=s["at"].isoformat() if s["at"] else None, prs=sorted(s["prs"]))
        usage = m.pop("usage_rows")
        store.execute("insert or replace into reads values (?,?,?,?,?,?)",
                      (str(path), st.st_size, st.st_mtime_ns, version, json.dumps(m), usage))
        store.commit()
    except (OSError, ValueError, TypeError, sqlite3.Error):
        pass                                             # a result that cannot be kept is read again next time
    return s


def read_transcripts(files, since):
    store = open_kept()
    try:
        return _read_transcripts(files, since, store)
    finally:
        if store is not None:
            store.close()


def _read_transcripts(files, since, store):
    out = []
    for f in files:
        try:
            if os.path.getmtime(f) < since.timestamp():
                continue
        except OSError:
            continue
        s = read_transcript_kept(f, store)
        if s["at"] and s["at"] >= since:
            out.append(s)
    return out


def read_desktop(files):
    """-> {cli session id: {title, model, effort, prs}} from the desktop app's session records."""
    out = {}
    for f in files:
        try:
            d = json.loads(Path(f).read_text(encoding="utf-8"))
            prs = {(p["repo"], int(p["prNumber"])) for p in d.get("prs") or ()
                   if isinstance(p, dict) and p.get("repo") and p.get("prNumber")}
            out[d["cliSessionId"]] = {"title": d.get("title") or "", "model": model_name(d.get("model")),
                                      "effort": d.get("effort") or "", "prs": prs}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return out


def dotted(record, path):
    for key in str(path or "").split("."):
        record = record.get(key) if isinstance(record, dict) else None
    return record if isinstance(record, (str, int, float)) else None


def _session(agent, sid):
    return {"id": sid, "agent": agent, "models": collections.Counter(), "efforts": collections.Counter(),
            "at": None, "title": ""}


def _lines_of(path):
    """The lines of a transcript one at a time (a .zst one is decompressed as a stream): no whole-file bytes and no
    whole-file string. Raises on a missing file or a missing zstandard at the first line."""
    if str(path).endswith(".zst"):
        import io
        import zstandard
        with open(path, "rb") as raw:
            text = io.TextIOWrapper(zstandard.ZstdDecompressor().stream_reader(raw), encoding="utf-8", errors="replace")
            yield from text
        return
    with open(path, encoding="utf-8", errors="replace") as fh:
        yield from fh


def read_jsonl_agent(name, adapter, files):
    """One file is one session; the adapter names the fields that hold the model, effort, time and title."""
    out = []
    for f in files:
        path = Path(f)
        s = _session(name, path.parent.name if path.name == "messages.jsonl" else path.name.split(".")[0])
        try:
            for line in _lines_of(f):
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                s["at"] = s["at"] or when(dotted(r, adapter.get("time")))
                model, effort = dotted(r, adapter.get("model")), dotted(r, adapter.get("effort"))
                if model:
                    s["models"][model_name(model)] += 1
                if effort:
                    s["efforts"][str(effort)] += 1
                s["title"] = s["title"] or str(dotted(r, adapter.get("title")) or "")[:200]
        except Exception:                               # a missing zstandard or a torn file: skipped, not guessed
            continue
        out.append(s)
    return out


def read_sqlite_agent(name, adapter, files):
    """The adapter's query returns (session id, title, model or NULL, time); the database is opened read-only."""
    by = {}
    for db in files:
        try:
            c = sqlite3.connect(Path(db).resolve().as_uri() + "?mode=ro", uri=True)
            try:
                rows = c.execute(adapter["query"]).fetchall()
            finally:
                c.close()
        except sqlite3.Error:
            continue
        for sid, title, model, at in rows:
            s = by.setdefault(sid, _session(name, str(sid)))
            s["title"], s["at"] = title or s["title"], s["at"] or when(at)
            if model:
                s["models"][model_name(model)] += 1
    return list(by.values())


def read_agents(cfg, since, platform=None, home=None, env=None):
    """-> (Claude sessions, desktop records, other agents' sessions, {agent: files found | "not found"})."""
    sessions, desktop, others, found = [], {}, [], {}
    for name, adapter in cfg["agents"].items():
        files = files_of(adapter, "paths", platform, home, env)
        found[name] = len(files) or "not found"
        kind = adapter["format"]
        if kind == "claude":
            sessions += read_transcripts(files, since)
            desktop.update(read_desktop(files_of(adapter, "desktop", platform, home, env)))
        elif kind == "jsonl":
            others += read_jsonl_agent(name, adapter, files)
        elif kind == "sqlite":
            others += read_sqlite_agent(name, adapter, files)
        else:
            raise ValueError(f"agent {name}: unknown log format {kind!r}")
    return sessions, desktop, others, found


# ---- GitHub, read only -------------------------------------------------------------------------------------------------
Q_REPOS = ("query($c: String) { viewer { repositories(first: 100, after: $c, ownerAffiliations: OWNER) "
           "{ pageInfo { hasNextPage endCursor } nodes { nameWithOwner isArchived } } } }")
Q_PRS = ("query($o: String!, $n: String!, $c: String) { repository(owner: $o, name: $n) { pullRequests(first: 40, "
         "after: $c, orderBy: {field: CREATED_AT, direction: DESC}) { pageInfo { hasNextPage endCursor } nodes { "
         "number title headRefName state createdAt mergedAt commits(first: 50) { nodes { commit { oid committedDate "
         "parents { totalCount } statusCheckRollup { state } } } } } } } }")
Q_MAIN = ("query($o: String!, $n: String!, $c: String, $s: GitTimestamp!) { repository(owner: $o, name: $n) { "
          "defaultBranchRef { target { ... on Commit { history(first: 100, after: $c, since: $s) { pageInfo "
          "{ hasNextPage endCursor } nodes { oid committedDate "
          "parents(first: 1) { nodes { oid } } statusCheckRollup { state } } } } } } } }")
Q_CHECKS = ("statusCheckRollup { contexts(first: 100) { nodes { ... on CheckRun { name conclusion } "
            "... on StatusContext { context state } } } }")
BROKEN = ("FAILURE", "TIMED_OUT", "STARTUP_FAILURE", "ERROR")
RED = ("FAILURE", "ERROR")


class GitHubError(RuntimeError):
    pass


class GhCli:
    """The `gh` program, used when Fieldkit's cached reader is not there."""

    def json(self, *args):
        if not shutil.which("gh"):
            return None, "gh is not installed"
        try:
            r = proc.run(["gh", *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=120)
            if r.returncode:
                return None, (r.stderr or r.stdout or "gh failed").strip()[:200]
            return json.loads(r.stdout), ""
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            return None, f"gh did not answer ({type(e).__name__})"


def github_reader():
    try:
        from fieldkit.github import ghcore
        return ghcore.reader()
    except ImportError:
        return GhCli()


def _ask(gh, args, tries=4, pause=time.sleep):
    """-> the GraphQL body. A momentary failure (another reader holds the shared cache file) is tried again."""
    for n in range(tries):
        body, why = gh.json(*args)
        if body is not None and not body.get("errors"):
            return body
        if n + 1 < tries:
            pause(2 * (n + 1))
    raise GitHubError(why or str(body.get("errors"))[:200])


def _pages(gh, query, variables, pick, stop=None):
    cursor = None
    while True:
        args = ["api", "graphql", "-f", f"query={query}"]
        for k, v in dict(variables, **({"c": cursor} if cursor else {})).items():
            args += ["-f", f"{k}={v}"]
        page = pick(_ask(gh, args)["data"])
        if not page:
            return
        yield from page["nodes"]
        if not page["pageInfo"]["hasNextPage"] or (stop and stop(page["nodes"])):
            return
        cursor = page["pageInfo"]["endCursor"]


def failed_checks(gh, repo, oids, batch=20):
    """-> {commit: [names of the checks that broke]}; a cancelled check is a runner matter, not a broken one."""
    owner, name = repo.split("/", 1)
    out = {}
    for i in range(0, len(oids), batch):
        part = oids[i:i + batch]
        parts = " ".join(f'c{n}: object(oid: "{o}") {{ ... on Commit {{ {Q_CHECKS} }} }}' for n, o in enumerate(part))
        body = _ask(gh, ["api", "graphql", "-f",
                         f'query=query {{ repository(owner: "{owner}", name: "{name}") {{ {parts} }} }}'])
        for n, o in enumerate(part):
            roll = (body["data"]["repository"].get(f"c{n}") or {}).get("statusCheckRollup") or {}
            out[o] = sorted({c.get("name") or c.get("context") for c in (roll.get("contexts") or {}).get("nodes") or ()
                             if (c.get("conclusion") or c.get("state")) in BROKEN})
    return out


def first_parent_line(history):
    """`history` also lists the commits of merged branches; -> only main's own tips, so a PR cannot excuse itself."""
    by = {c["oid"]: c for c in history}
    c, line = history[0] if history else None, []
    while c:
        line.append(c)
        up = (c.get("parents") or {}).get("nodes") or []
        c = by.get(up[0]["oid"]) if up else None
    return line


def first_ci(pr):
    return next((i for i, c in enumerate(pr["commits"]) if c.get("ci")), None)


def fetch_github(gh, since):
    """-> {"prs": [...], "main": {repo: [main's verdicts, oldest first]}, "repos": [...], "errors": [...]}."""
    out = {"prs": [], "main": {}, "repos": [], "errors": []}
    repos = [r["nameWithOwner"] for r in _pages(gh, Q_REPOS, {}, lambda d: d["viewer"]["repositories"])]
    iso = since.strftime("%Y-%m-%dT%H:%M:%SZ")
    for repo in repos:
        owner, name = repo.split("/", 1)
        v = {"o": owner, "n": name}
        try:
            found = []
            for p in _pages(gh, Q_PRS, v, lambda d: d["repository"]["pullRequests"],
                            stop=lambda nodes: bool(nodes) and nodes[-1]["createdAt"] < iso):
                if p["createdAt"] >= iso:
                    found.append({"repo": repo, "number": p["number"], "title": p["title"],
                                  "branch": p["headRefName"], "state": p["state"], "created": p["createdAt"],
                                  "commits": [{"oid": c["commit"]["oid"], "at": c["commit"]["committedDate"],
                                               "parents": c["commit"]["parents"]["totalCount"],
                                               "ci": (c["commit"]["statusCheckRollup"] or {}).get("state")}
                                              for c in p["commits"]["nodes"]]})
            if not found:
                continue
            history = list(_pages(gh, Q_MAIN, dict(v, s=iso), lambda d: (
                (d["repository"]["defaultBranchRef"] or {}).get("target") or {}).get("history")))
            main = [{"at": c["committedDate"], "oid": c["oid"], "ci": c["statusCheckRollup"]["state"]}
                    for c in first_parent_line(history)
                    if (c.get("statusCheckRollup") or {}).get("state") in RED + ("SUCCESS",)]
            main.sort(key=lambda c: c["at"])
            red = []
            for p in found:
                i = first_ci(p)
                if i is not None and p["commits"][i]["ci"] in RED:
                    red.append(p["commits"][i])
            checks = failed_checks(gh, repo, [c["oid"] for c in red]
                                   + [c["oid"] for c in main if c["ci"] in RED])
            for c in red + main:
                if c["oid"] in checks:
                    c["failed"] = checks[c["oid"]]
            out["prs"] += found
            out["repos"].append(repo)
            out["main"][repo] = main
        except GitHubError as e:
            out["errors"].append(f"{repo}: {e}")
    return out


def ci_verdict(pr, main):
    """-> (SUCCESS | MODEL_FAILURE | NOT_JUDGED, rule) for a MERGED pull request from its commits' CI."""
    first = first_ci(pr)
    if first is None:
        return NOT_JUDGED, "merged, no CI run recorded"
    commit = pr["commits"][first]
    state = commit["ci"]
    if state == "SUCCESS":
        return SUCCESS, "merged, first CI green"
    if state not in RED:
        return NOT_JUDGED, f"merged, first CI {state.lower()}"
    failed = commit.get("failed")
    if failed == []:
        return SUCCESS, "merged, first CI only cancelled (runners), no check broke"
    i = bisect.bisect_right([c["at"] for c in main], commit["at"]) - 1
    if i >= 0 and main[i]["ci"] in RED and failed and set(failed) <= set(main[i].get("failed") or ()):
        return SUCCESS, "merged, first CI red on checks main was failing too"
    if any(c["parents"] < 2 for c in pr["commits"][first + 1:]):
        return MODEL_FAILURE, "fix commit after a red first CI"
    return SUCCESS, "merged, first CI red from outside (no fix commit followed)"


# ---- jobs -------------------------------------------------------------------------------------------------------------
def _norm_title(title):
    t = re.sub(r"\[[^\]]*\]|\(?\b(try|attempt|retry)\s*\d+\)?|\bkeeper resume of\b.*", " ", (title or "").lower())
    return " ".join(re.findall(r"[a-z0-9]+", t))


def _alike(a, b):
    x, y = set(_norm_title(a).split()), set(_norm_title(b).split())
    return bool(x and y) and len(x & y) / len(x | y) >= 0.6


def work_links(tasks):
    """-> (earlier id, later id) pairs that are the same work: the same brief or title, a job the ledger itself marks
    as a resume of it, or the same plan row with a try-2 mark or a like title (one plan id can cover many jobs)."""
    briefs, titles, rows = {}, {}, {}
    for t in sorted(tasks, key=lambda t: t.get("at") or ""):
        if t.get("status") == "not-started":
            continue
        tid, again = t["id"], str(t.get("again") or "")
        earlier = [i for i in TASK_ID.findall(again) if i != tid]
        for seen, key in ((briefs, t.get("hash")), (titles, _norm_title(t.get("title")))):
            if key:
                if key in seen:
                    earlier.append(seen[key])
                seen[key] = tid
        if t.get("plan"):
            row = rows.setdefault((t.get("project"), t["plan"]), [])
            marked = re.match(r"\s*try \d", again)
            earlier += [o["id"] for o in row[-1:] if marked or _alike(o.get("title"), t.get("title"))]
            row.append(t)
        for i in earlier:
            yield i, tid


def second_jobs(tasks):
    """-> {task id: the id of a later job for the same work}."""
    later = {}
    for first, second in work_links(tasks):
        later.setdefault(first, second)
    return later


def not_run(task, cfg):
    """-> why a ledger record is not a model job at all, or ''."""
    if task.get("status") == "not-started":
        return "never started"
    if "no AI" in str(task.get("how")):
        return "a job with no model (link run)"
    if re.search(cfg["not_a_job"], str(task.get("note") or ""), re.I):
        return "test record, or closed or superseded by Zero"
    return ""


def judge(job, cfg, main):
    """job {status, note, prs: [pr], second} -> (outcome, rule)."""
    status, prs, second = job.get("status"), job.get("prs") or [], job.get("second")
    said = f"{job.get('note') or ''} {job.get('evidence') or ''}"
    own = re.search(cfg["own_failure"], said, re.I)
    outside = None if own else re.search(cfg["harness_stop"], said, re.I)
    if status in ("blocked", "failed"):
        if outside:
            return HARNESS_STOP, f"{status}: outside cause ({outside.group().strip()[:30]})"
        return MODEL_FAILURE, f"{status}, no outside cause shown"
    if second:
        if outside:
            return HARNESS_STOP, "second job needed after an outside cause"
        return MODEL_FAILURE, "second job for the same row or brief"
    merged = [p for p in prs if p["state"] == "MERGED"]
    if merged:
        verdicts = [ci_verdict(p, main.get(p["repo"], [])) for p in merged]
        for wanted in (MODEL_FAILURE, SUCCESS):
            for v in verdicts:
                if v[0] == wanted:
                    return v
        return verdicts[0]
    if prs:
        return NOT_JUDGED, "PR still open" if any(p["state"] == "OPEN" for p in prs) else "PR closed, not merged"
    if status == "done":
        return NOT_JUDGED, "done, no PR"
    return NOT_JUDGED, "no result recorded"


def build(records, cfg, since):
    """records {tasks, sessions, desktop, others, github} -> job rows, one per ledger job or unclaimed PR/session."""
    gh = records.get("github") or {}
    prs = {(p["repo"], p["number"]): p for p in gh.get("prs") or ()}
    by_branch = collections.defaultdict(list)
    for key, p in prs.items():
        by_branch[p["branch"]].append(key)
    desk = records.get("desktop") or {}
    sessions = records.get("sessions") or []
    of_task, of_branch, of_pr = collections.defaultdict(list), collections.defaultdict(list), collections.defaultdict(list)
    for s in sessions:
        d = desk.get(s["id"]) or {}
        linked = set(s["prs"]) | set(d.get("prs") or ())
        if s["task"]:
            of_task[s["task"]].append(s)
        for b in s["branches"]:
            of_branch[b].append(s)
        if len(linked) == 1:                              # a session with many PRs coordinates; it did not write one
            of_pr[next(iter(linked))].append(s)

    def who(found, asked="", effort=""):
        models, efforts = collections.Counter(), collections.Counter()
        for s in found:
            models += s["models"]
            efforts += s["efforts"]
        model, level = most(models, ""), most(efforts, "")
        for s in found:
            d = desk.get(s["id"]) or {}
            model = model or ("" if d.get("model") == UNKNOWN else d.get("model", ""))
            level = level or d.get("effort", "")
        return model or model_name(asked), level or effort or NOEFFORT

    rows, claimed = [], set()
    tasks = records.get("tasks") or {}
    live = {i: t for i, t in tasks.items() if (when(t.get("at")) or since) >= since}
    later = second_jobs(live.values())
    skipped = collections.Counter()
    for tid, t in live.items():
        keys = [(m.group(1), int(m.group(2))) for m in [PR_URL.search(str(t.get("pr") or ""))] if m]
        keys = keys or by_branch.get(t.get("branch") or "", [])
        claimed.update(keys)                              # a skipped record still owns its PR
        why = not_run(t, cfg)
        if why:
            skipped[why] += 1
            continue
        found = of_task.get(tid) or of_branch.get(t.get("branch") or "", [])
        model, effort = who(found, t.get("model"), t.get("thinking"))
        brief = ""
        try:
            brief = Path(t.get("brief") or "").read_text(encoding="utf-8", errors="replace")[:600] if t.get("brief") else ""
        except OSError:
            pass
        mine = [prs[k] for k in keys if k in prs]
        outcome, rule = judge({"status": t.get("status"), "note": t.get("note"), "evidence": t.get("_evidence"),
                               "prs": mine, "second": later.get(tid)}, cfg, gh.get("main") or {})
        rows.append({"id": tid, "date": str(t.get("at"))[:10], "repo": mine[0]["repo"] if mine else t.get("project") or "",
                     "kind": kind_of(t.get("title"), brief, cfg), "model": model, "effort": effort,
                     "agent": t.get("agent") or "claude", "outcome": outcome, "rule": rule,
                     "pr": " ".join(f"{p['repo']}#{p['number']}" for p in mine[:3]),
                     "evidence": " ".join(str(t.get("note") or t.get("title") or "").split())[:120]})

    for key, p in prs.items():                            # every PR no ledger job claimed is a job of its own
        if key in claimed:
            continue
        found = of_pr.get(key) or of_branch.get(p["branch"], [])
        model, effort = who(found)
        outcome, rule = judge({"prs": [p], "status": "done"}, cfg, gh.get("main") or {})
        rows.append({"id": f"{p['repo']}#{p['number']}", "date": p["created"][:10], "repo": p["repo"],
                     "kind": kind_of(p["title"], "", cfg), "model": model, "effort": effort, "agent": "claude" if found else UNKNOWN,
                     "outcome": outcome, "rule": rule, "pr": f"{p['repo']}#{p['number']}",
                     "evidence": " ".join(p["title"].split())[:120]})

    for s in records.get("others") or ():                 # other agents: listed under their own name, no PR link
        if not s["at"] or s["at"] < since:
            continue
        rows.append({"id": s["id"], "date": s["at"].date().isoformat(), "repo": "", "kind": kind_of(s["title"], "", cfg),
                     "model": most(s["models"], UNKNOWN), "effort": most(s["efforts"], NOEFFORT), "agent": s["agent"],
                     "outcome": NOT_JUDGED, "rule": "no PR recorded by this agent", "pr": "",
                     "evidence": " ".join(s["title"].split())[:120]})
    return rows, skipped


def cells(rows, too_few):
    """-> one cell per kind (plus `all`) x model x effort. rate = successes / (successes + model failures)."""
    by = collections.defaultdict(collections.Counter)
    for r in rows:
        for kind in (r["kind"], "all"):
            c = by[(kind, r["model"], r["effort"])]
            c["jobs"] += 1
            c[r["outcome"]] += 1
    out = []
    for (kind, model, effort), c in sorted(by.items()):
        judged = c[SUCCESS] + c[MODEL_FAILURE]
        out.append({"kind": kind, "model": model, "effort": effort, "jobs": c["jobs"], "judged": judged,
                    "first_try_success": c[SUCCESS], "rate": round(c[SUCCESS] / judged, 2) if judged else None,
                    "model_failures": c[MODEL_FAILURE], "harness_stops": c[HARNESS_STOP],
                    "not_judged": c[NOT_JUDGED], "too_few": judged < too_few})
    return out


def readme(profile, rows, cfg, ledger_start, lang="en", money=()):
    t = cfg["readme"][lang]
    word = {UNKNOWN: t["unknown_model"], NOEFFORT: t["not_recorded"]}
    every = [c for c in profile["cells"] if c["kind"] == "all" and c["judged"] + c["harness_stops"]]
    every.sort(key=lambda c: (c["too_few"], -c["judged"]))
    tot = collections.Counter(r["outcome"] for r in rows)
    lines = [f"# {t['title']}", "", *money, f"## {t['rates_title']}", "", t["intro"].format(jobs=len(rows), start=profile["window"]["from"],
                                                      end=profile["window"]["to"],
                                                      judged=tot[SUCCESS] + tot[MODEL_FAILURE]), "",
             f"## {t['findings_title']}", ""]
    solid = [c for c in every if not c["too_few"] and c["model"] != UNKNOWN and not c["model"].endswith("unversioned")]
    facts = []
    if solid:
        for key, c in (("best", max(solid, key=lambda c: c["rate"])), ("worst", min(solid, key=lambda c: c["rate"]))):
            facts.append(t[key].format(model=c["model"], effort=word.get(c["effort"], c["effort"]),
                                       rate=round(c["rate"] * 100), n=c["judged"]))
    seen = tot[SUCCESS] + tot[MODEL_FAILURE] + tot[HARNESS_STOP]
    if seen:
        facts.append(t["stops"].format(total=seen, harness=tot[HARNESS_STOP], own=tot[MODEL_FAILURE],
                                       pct=round(100 * tot[HARNESS_STOP] / seen)))
    lines += [f"{i}. {f}" for i, f in enumerate(facts, 1)]
    lines += ["", t["missing"].format(unknown=sum(r["model"] == UNKNOWN for r in rows),
                                      noeffort=sum(r["effort"] == NOEFFORT for r in rows)), "",
              "| " + " | ".join(t["table_head"]) + " |", "|" + "---|" * len(t["table_head"])]
    for c in every:
        rate = "-" if c["rate"] is None else f"{round(c['rate'] * 100)}%"
        if c["too_few"]:
            rate += f" ({t['too_few']})"
        lines.append(f"| {word.get(c['model'], c['model'])} | {word.get(c['effort'], c['effort'])} | {c['jobs']} | "
                     f"{c['first_try_success']} | {c['model_failures']} | {c['harness_stops']} | {rate} |")
    lines += ["", f"## {t['limits_title']}", ""]
    lines += ["- " + x.format(ledger_start=ledger_start) for x in t["limits"]]
    return "\n".join(lines + ["", t["details"], ""])


def measure(records, cfg, today, since, out, lang="en", money=()):
    """Write the three files into `out`; -> the profile."""
    import yaml
    rows, skipped = build(records, cfg, since)
    rows.sort(key=lambda r: (r["date"], r["id"]))
    gh = records.get("github") or {}
    dates = [r["date"] for r in rows]
    profile = {
        "measured": today.date().isoformat(),
        "window": {"from": min(dates, default=since.date().isoformat()), "to": today.date().isoformat(),
                   "asked_from": since.date().isoformat()},
        "sources": {"jobs": len(rows), "ledger_jobs": len(records.get("tasks") or {}),
                    "transcripts": len(records.get("sessions") or ()), "desktop_sessions": len(records.get("desktop") or {}),
                    "prs": len(gh.get("prs") or ()), "repos": gh.get("repos") or [],
                    "other_agent_sessions": dict(collections.Counter(s["agent"] for s in records.get("others") or ())),
                    "agent_logs": records.get("found") or {}, "github_errors": gh.get("errors") or [],
                    "not_jobs": dict(skipped)},
        "rules": dict(RULES), "kinds": cfg["kinds"], "cells": cells(rows, cfg["too_few_below"]),
    }
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / OUT_NAME).write_text(yaml.safe_dump(profile, sort_keys=False, allow_unicode=True, width=120),
                                encoding="utf-8", newline="\n")
    with open(out / "raw.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, COLUMNS)
        w.writeheader()
        w.writerows(rows)
    start = min((str(t.get("at"))[:10] for t in (records.get("tasks") or {}).values() if t.get("at")), default=NOEFFORT)
    (out / cfg["readme"]["file"]).write_text(readme(profile, rows, cfg, start, lang, money), encoding="utf-8",
                                             newline="\n")
    return profile


def fieldkit_places():
    """-> (the ledger folder, the reports folder) inside Fieldkit; (None, ./) when this file runs on its own."""
    try:
        from fieldkit.core import settings
        from fieldkit.lifecycle.friction import state_dir
    except ImportError:
        return None, Path.cwd()
    return state_dir(), settings.state_root() / "state" / "reports"


def export(target):
    """Copy the standalone tool (code, data, launchers, card, README, test) into `target`."""
    here = Path(__file__).resolve().parent
    target = Path(target)
    target.mkdir(parents=True, exist_ok=True)
    files = [here / "scorecard.py", here / "scorecard_cost.py", DATA, here.parent / "tokens" / "prices.json",
             *sorted((here / "scorecard_standalone").iterdir())]
    tests = [here.parents[1] / "tests" / f"test_{n}.py" for n in ("scorecard", "scorecard_cost")]
    for f in files + [t for t in tests if t.is_file()]:
        if f.is_file():
            shutil.copy2(f, target / f.name)
    return sorted(p.name for p in target.iterdir())


WEEK_MIN = 7 * 24 * 60
JOB = {"task": "Fieldkit scorecard audit", "unit": "fieldkit-scorecard", "label": "com.fieldkit.scorecard",
       "args": ["-m", "fieldkit", "models", "scorecard", "--scheduled"], "every": WEEK_MIN, "limit": 0,
       "what": "fieldkit models scorecard: the weekly count of first-try success per model and effort"}
LOOP = "scorecard"


def due(report, now, every_min=WEEK_MIN):
    """Is the timer's run due? Yes with no report, or one older than the interval less half a day. 2026-12-25: the
    weekly task also had a logon trigger, so the six-month read (2.4 GB, 0.6 GB of memory) ran after every logon."""
    try:
        return now.timestamp() - os.path.getmtime(report) >= (every_min - 12 * 60) * 60
    except OSError:
        return True


def background():
    """The timer's run steps aside for the person's work and is counted as a loop. -> the loop registry, or None."""
    try:
        from fieldkit.core import lowprio
        from fieldkit.hog import registry
    except ImportError:                                 # the standalone copy
        return None
    lowprio.lower()
    registry.count_children()
    return registry


def schedule(apply, remove):
    """The weekly run Zero keeps: the same task / timer / LaunchAgent code as the net check. Dry without --apply."""
    try:
        from fieldkit.zero import schedule as zs
    except ImportError:
        print("models scorecard: the schedule needs Fieldkit; start scorecard.cmd or scorecard.sh from your own timer")
        return 1
    steps = (zs.remove_plan if remove else zs.plan)(job=JOB)
    if apply:
        return zs.apply(steps)
    for step in steps:
        print(" ".join(map(str, step[1])) if step[0] == "run" else f"{step[0]} {step[1]}")
    print("Nothing changed. NEXT: fk scorecard --schedule --apply")
    return 0


def cost_module():
    try:
        from fieldkit.lifecycle import scorecard_cost
    except ImportError:                                 # the standalone copy, also under `python -I`
        import importlib.util
        spec = importlib.util.spec_from_file_location("scorecard_cost", Path(__file__).with_name("scorecard_cost.py"))
        scorecard_cost = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(scorecard_cost)
    return scorecard_cost


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fieldkit models scorecard",
                                 description="Gorilla Scorecard Audit: what a finished job really costs, per way of starting "
                                             "it, from the agents' own logs on this computer and GitHub. Read only.")
    ap.add_argument("--months", type=int, default=6, help="how far back to look (default 6)")
    ap.add_argument("--out", help="folder for the three files (default: state/reports/model-scorecard in Fieldkit, "
                                  "else ./model-scorecard)")
    ap.add_argument("--ledger", help="a Fieldkit state/lifecycle folder to read (found by itself inside Fieldkit)")
    ap.add_argument("--offline", action="store_true", help="use the GitHub data saved by the last run; ask nothing")
    ap.add_argument("--json", action="store_true", help="print the profile as JSON")
    ap.add_argument("--cost", action="store_true",
                    help="write only the two cost files (the default run writes them too)")
    ap.add_argument("--lang", default="en", choices=("en", "ro"), help="language of README.md (default en)")
    ap.add_argument("--export-standalone", metavar="DIR", help="copy the tool into DIR; it runs there without Fieldkit")
    ap.add_argument("--schedule", action="store_true", help="show the weekly run; with --apply create it")
    ap.add_argument("--unschedule", action="store_true", help="show how the weekly run is removed; with --apply do it")
    ap.add_argument("--apply", action="store_true", help="really change the schedule (only with --schedule/--unschedule)")
    ap.add_argument("--scheduled", action="store_true",
                    help="the weekly timer's run: low priority, and nothing while the last report is under a week old")
    a = ap.parse_args(argv)
    if a.months < 1:
        ap.error("--months must be 1 or more")
    if a.schedule or a.unschedule:
        return schedule(a.apply, a.unschedule)
    if a.export_standalone:
        print("copied: " + ", ".join(export(a.export_standalone)) + f"\nNEXT: run scorecard.cmd or scorecard.sh in "
              f"{a.export_standalone}")
        return 0
    today = dt.datetime.now(dt.timezone.utc)
    life, reports = fieldkit_places()
    life = Path(a.ledger) if a.ledger else life
    out = Path(a.out) if a.out else reports / "model-scorecard"
    if not a.scheduled:
        return run(a, today, life, out)
    if not due(out / OUT_NAME, today):
        print(f"models scorecard: the report in {out} is under a week old; nothing to do\nNEXT: fk scorecard (to run it now)")
        return 0
    meter = background()
    try:
        return run(a, today, life, out)
    finally:
        if meter:
            meter.note_loop(LOOP)


def github_data(a, since, out):
    """-> GitHub's records: asked now and saved, or with --offline the saved ones (None when there are none)."""
    cache = out / "github.json"
    if a.offline:
        try:
            return json.loads(cache.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            print(f"models scorecard: no saved GitHub data at {cache}\nNEXT: fk scorecard (without --offline)")
            return None
    try:
        github = fetch_github(github_reader(), since)
        out.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(github), encoding="utf-8")
        return github
    except GitHubError as e:
        return {"errors": [f"GitHub not read: gh missing or not logged in ({e})"]}


def say_cost(a, data, errors, answer, where):
    if a.json:
        print(json.dumps(data, ensure_ascii=False))
    else:
        print(answer)
        for kind, route in data["route"].items():
            print(f"  {kind:<22} {route}")
        for e in errors:
            print(f"  NOT READ: {e}")
        print(f"NEXT: read {where}")
    return 3 if errors else 0


def say_profile(a, profile, answer, where):
    if a.json:
        print(json.dumps(profile, ensure_ascii=False))
        return 0
    src = profile["sources"]
    print(answer)
    print(f"Scorecard: {src['jobs']} jobs, {src['transcripts']} transcripts, {src['prs']} PRs in {len(src['repos'])} repos.")
    for c in profile["cells"]:
        if c["kind"] == "all" and not c["too_few"]:
            print(f"  {c['model']:<22} {c['effort']:<13} {round(c['rate'] * 100):>3}% of {c['judged']}"
                  f"  (harness stops {c['harness_stops']})")
    print("Agent logs: " + ", ".join(f"{k} {v}" for k, v in src["agent_logs"].items()))
    for e in src["github_errors"]:
        print(f"  NOT READ: {e}")
    print(f"NEXT: read {where}")
    return 3 if src["github_errors"] else 0


def run(a, today, life, out):
    """Read the records, write the files into `out`, print the answer."""
    cfg = config()
    since = today - dt.timedelta(days=round(a.months * 30.44))
    github = github_data(a, since, out)
    if github is None:
        return 1
    sessions, desktop, others, found = read_agents(cfg, since)
    records = {"tasks": read_ledger(life) if life else {}, "github": github, "desktop": desktop,
               "sessions": sessions, "others": others, "found": found}
    cost = cost_module()
    records["runs"], records["no_tokens"] = cost.read_runs(sys.modules[__name__], cfg, since)
    data = cost.report(sys.modules[__name__], records, cfg, today, since, out)
    money = cost.money_lines(data, cfg["cost"], a.lang)
    answer = money[0].strip("*")
    if a.cost:
        return say_cost(a, data, github.get("errors") or [], answer, out / cfg["cost"]["file_md"])
    profile = measure(records, cfg, today, since, out, a.lang, money)
    return say_profile(a, profile, answer, out / cfg["readme"]["file"])


if __name__ == "__main__":
    sys.exit(main())
