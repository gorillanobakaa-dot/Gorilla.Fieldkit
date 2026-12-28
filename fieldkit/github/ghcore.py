"""The one door to GitHub for `fk gh` and every tool that reads GitHub state (W3, docs/GITHUB-HARNESS.md).

Owner 2026-12-12: "merge everything together ... one cached reader". Three things live here, nothing else:

1. `reader()`: the transport. In normal use it is `ApiReader`, built on fieldkit/analytics/ghclient.py `Client`: an
   on-disk ETag cache (a 304 answer is free), ONE shared rate-limit file per computer, pacing, read-only by
   construction. Tests and e2e set FIELDKIT_GH (a fake `gh` program); then `GhReader` runs that program instead.
   Both speak the same small `gh`-shaped language (`api PATH`, `api graphql -f query=...`, `api -X GET PATH -f k=v`),
   so the verbs above never know which one they hold.
2. `reachable()`: every repository the signed-in user can push to - owned, collaborator and organisation - in one
   GraphQL query, never one project only. No owner or repository name lives in code.
3. The rate ledger: every snapshot notes how much of the hourly API limit was used (state/ghnow/rate-ledger.jsonl), so
   "API calls per hour" is measured, not guessed (`fk gh --since 24h` prints it).

LONG HORIZON: nothing here retries in a loop or waits on its own; a low limit stops the caller with one plain line.
"""
from __future__ import annotations

import json
import os
import shlex
import threading
import time
from pathlib import Path

READERS = 4                       # at most 4 parallel readers (brief), at below-normal priority (the caller lowers it)
RESERVE = 500                     # fk gh is the cheapest and most needed reader: it may go lower than analytics' 2500
PACE_S = 0.05                     # 20 calls a second at most, far under GitHub's secondary limit
WRITE_PERMS = ("ADMIN", "MAINTAIN", "WRITE")
LEDGER_MAX = 5000                 # lines kept in the rate ledger (about two weeks of 5-minute samples)


class Stop(Exception):
    """A plain reason to stop, with the exit code."""

    def __init__(self, text, code=1):
        super().__init__(text)
        self.text, self.code = text, code


def state_dir():
    from fieldkit.core import settings
    return Path(os.environ.get("FIELDKIT_GHNOW_DIR") or (Path(settings.state_root()) / "state" / "ghnow"))


# ---- transport ----------------------------------------------------------------------------------------------------
def gh_command():
    """The gh program: `gh`, or FIELDKIT_GH (a path, or a JSON list) - how a test points it at a fake."""
    v = os.environ.get("FIELDKIT_GH", "").strip()
    if v.startswith("["):
        try:
            return [str(x) for x in json.loads(v)]
        except ValueError:
            pass
    return [v] if v else ["gh"]


class _Base:
    def __init__(self):
        self.calls = 0                # calls that counted against the limit (as far as this reader can tell)
        self.free = 0                 # 304 answers: served from the ETag cache, not counted by GitHub
        self._lock = threading.Lock()

    def _count(self, n=1, free=0):
        with self._lock:
            self.calls += n
            self.free += free

    def json(self, *args):
        rc, out = self(*args)
        if rc != 0:
            return None, out
        if isinstance(out, (dict, list)):
            return out, ""
        try:
            return json.loads(out or "null"), ""
        except ValueError:
            return None, "gh gave an answer that is not JSON"


class GhReader(_Base):
    """The `gh` program (or a fake one). Returns (returncode, text); a missing gh is returncode 127."""
    kind = "gh"

    def __init__(self, run=None):
        super().__init__()
        if run is None:
            from fieldkit import proc
            run = proc.run
        self._run = run

    def __call__(self, *args):
        self._count()
        try:
            r = self._run([*gh_command(), *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=60)
        except FileNotFoundError:
            return 127, "gh is not installed"
        except Exception as e:                        # a timeout or a broken pipe: one plain reason, no traceback
            return 1, f"gh did not answer ({type(e).__name__})"
        return r.returncode, (r.stdout if r.returncode == 0 else (r.stderr or r.stdout or ""))


def parse_api(args):
    """`api [-X GET] PATH [-f k=v ...]` -> (path, params, method). graphql keeps its -f pairs as params."""
    args = list(args)
    if args[:1] == ["api"]:
        args = args[1:]
    method, path, params = "GET", None, {}
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-X", "--method") and i + 1 < len(args):
            method = args[i + 1].upper()
            i += 2
            continue
        if a in ("-f", "-F", "--raw-field", "--field") and i + 1 < len(args):
            k, _, v = args[i + 1].partition("=")
            params[k] = v
            i += 2
            continue
        if path is None and not a.startswith("-"):
            path = a
        i += 1
    return path, params, method


class ApiReader(_Base):
    """ghclient.Client behind the same gh-shaped calls: ETag cache, one shared limit file, read-only."""
    kind = "api"

    def __init__(self, client=None):
        super().__init__()
        if client is None:
            from fieldkit.analytics.ghclient import Client
            client = Client(reserve=RESERVE, min_interval=PACE_S)
        self.client = client

    def __call__(self, *args):
        from fieldkit.analytics.ghclient import Paused
        if args[:1] != ("api",) and list(args[:1]) != ["api"]:
            return 2, "this reader only answers `api` calls"
        path, params, method = parse_api(args)
        before_calls, before_free = self.client.calls, self.client.free
        try:
            if path == "graphql":
                q = params.pop("query", "")
                status, body = self.client.graphql(q, params)
                rc = 0 if status == 200 and body is not None else 1
                out = body if rc == 0 else _why(status, body)
            elif path and path.endswith("/logs"):
                lines = self.client.log_lines(path)
                rc, out = (0, "\n".join(lines)) if lines is not None else \
                    (1, "HTTP 404 BlobNotFound: the log is not there")
            else:
                if method != "GET":
                    return 2, f"{method} refused: this reader only reads"
                status, body, _ = self.client.get(path, params or None)
                rc = 0 if status == 200 else 1
                out = body if rc == 0 else _why(status, body)
        except Paused as e:
            when = time.strftime("%H:%M", time.localtime(e.reset)) if e.reset else "soon"
            return 1, f"rate limit low: {e.why}; it refills at {when}"
        except Exception as e:                        # no network, a refused token: one plain reason
            return 1, f"GitHub did not answer ({type(e).__name__}: {str(e)[:100]})"
        finally:
            used = self.client.calls - before_calls
            if path == "rate_limit":                  # GitHub does not count the rate_limit call itself
                used = 0
            self._count(used, self.client.free - before_free)
        return rc, out


def _why(status, body):
    msg = (body or {}).get("message") if isinstance(body, dict) else None
    if status == 401:
        return "HTTP 401: GitHub is not logged in (gh auth login)"
    return f"HTTP {status}: {msg or 'no reason given'}"


def reader():
    """The transport every verb uses: the fake gh when a test set FIELDKIT_GH, else the cached API client."""
    if os.environ.get("FIELDKIT_GH", "").strip():
        return GhReader()
    return ApiReader()


def run_jobs(gh, repo, rid, attempt=1):
    """-> every job of the last attempt of one run, as GitHub gives them; None when a page could not be read.
    The one reader of a run's jobs: a run here has up to 300, and a first page alone lost two thirds of them. GitHub
    needs about 0.15 s for each job of a run that was started again and gives up (HTTP 502) after 10 s, so those are
    asked for 30 at a time."""
    size, page, out = 100 if attempt < 2 else 30, 1, []
    while True:
        d, why = gh.json("api", f"repos/{repo}/actions/runs/{rid}/jobs?per_page={size}&filter=latest&page={page}")
        if d is None and size == 100 and "HTTP 50" in str(why):
            size, page, out = 30, 1, []
            continue
        if d is None:
            return None
        got = d.get("jobs") or []
        out += got
        if len(got) < size:
            return out
        page += 1


# ---- the rate limit -----------------------------------------------------------------------------------------------
RATE_FLOOR = 100                  # fewer REST calls left than this: say so and stop, never retry in a loop
FLOOR_SHARE = 50                  # G19.288 W51: on a smaller hourly limit the floor is 1/50 of it; the 100 never exceeds that
RESET_NEAR_S = 60                 # the hour refills within this many seconds: no floor, the read is only a wait away


def floor_for(r0, now=None):
    """The reads that must stay: RATE_FLOOR, or 1/FLOOR_SHARE of a smaller hourly limit, or 0 when the limit refills at once."""
    now = time.time() if now is None else now      # 0 is a real clock value in a test, not "no clock"
    if (r0.get("reset") or 0) - now <= RESET_NEAR_S and r0.get("reset"):
        return 0
    return min(RATE_FLOOR, (r0.get("core_limit") or RATE_FLOOR * FLOOR_SHARE) // FLOOR_SHARE)


def _say_once(key, title, command, why, base=None, now=None):
    """G19.307: a stop only a person can lift (a login error, a missing gh) writes ONE inbox line with the exact
    command, once a day per cause; the reader still stops, and the next read after the next sync tick tries again."""
    f = (base or state_dir()) / f"said-{key}.txt"
    day = time.strftime("%Y-%m-%d", time.localtime(now or time.time()))
    try:
        if f.is_file() and f.read_text(encoding="utf-8").strip() == day:
            return False
        from ..autopilot import inbox
        inbox.add(title, why, command, kind="failed")
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(day, encoding="utf-8")
        return True
    except Exception:  # noqa: BLE001 - telling the inbox never hides the stop itself
        return False


def rate(gh):
    d, why = gh.json("api", "rate_limit")
    if d is None:
        low = why.lower()
        if "not installed" in low:
            _say_once("gh-missing", "gh (GitHub's command line tool) is not installed on this computer",
                      "fieldkit ship doctor", "Install gh from https://cli.github.com, then log in.")
            raise Stop("gh (GitHub's command line tool) is not installed. Get it at https://cli.github.com, "
                       "then run: gh auth login")
        if any(w in low for w in ("auth login", "authentication", "401", "not logged", "gh_token")):
            _say_once("gh-login", "GitHub is not logged in on this computer", "fieldkit ship doctor",
                      "The next read after the next sync tick tries again.")
            raise Stop("GitHub is not logged in. Run: gh auth login")
        raise Stop("GitHub did not answer: " + (why.strip().splitlines() or ["no reason given"])[0][:140])
    core = (d.get("resources") or {}).get("core") or d.get("rate") or {}
    gql = (d.get("resources") or {}).get("graphql") or {}
    return {"core_remaining": core.get("remaining"), "core_limit": core.get("limit"), "reset": core.get("reset"),
            "core_used": core.get("used"), "graphql_remaining": gql.get("remaining"), "graphql_used": gql.get("used"),
            "graphql_reset": gql.get("reset")}


def guard(r0):
    if r0["core_remaining"] is not None and r0["core_remaining"] < floor_for(r0):
        when = time.strftime("%H:%M", time.localtime(r0["reset"])) if r0.get("reset") else "soon"
        raise Stop(f"GitHub says only {r0['core_remaining']} reads are left this hour; stopping so nothing else breaks. "
                   f"It refills at {when}.", 1)


def note_rate(r, now=None, base=None):
    """Append one sample of the hourly limit to the ledger (best effort; a full disk never breaks the sitrep)."""
    if r.get("core_used") is None:
        return
    f = (base or state_dir()) / "rate-ledger.jsonl"
    row = {"at": int(now or time.time()), "core_used": r.get("core_used"), "core_reset": r.get("reset"),
           "graphql_used": r.get("graphql_used"), "graphql_reset": r.get("graphql_reset")}
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        with open(f, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
        if f.stat().st_size > LEDGER_MAX * 200:
            lines = f.read_text(encoding="utf-8").splitlines()[-LEDGER_MAX:]
            f.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        pass


def calls_per_hour(since_s, now=None, base=None):
    """-> {core, graphql, windows, samples} measured from the ledger over the last `since_s` seconds, or None.

    GitHub counts calls in hourly windows that end at `reset`; the most `used` seen in a window is that window's
    spend (a floor: calls after the last sample are not seen). The rate is the sum over windows divided by hours."""
    now = now or time.time()
    f = (base or state_dir()) / "rate-ledger.jsonl"
    try:
        rows = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
    except (OSError, ValueError):
        return None
    rows = [r for r in rows if now - since_s <= r.get("at", 0) <= now]
    if not rows:
        return None
    out = {}
    for kind in ("core", "graphql"):
        win = {}
        for r in rows:
            k = r.get(f"{kind}_reset")
            if k is not None and r.get(f"{kind}_used") is not None:
                win[k] = max(win.get(k, 0), r[f"{kind}_used"])
        out[kind] = round(sum(win.values()) / max(1, len(win)))       # per hourly window
        out[f"{kind}_windows"] = len(win)
    out["samples"] = len(rows)
    return out


# ---- every repository you can reach -------------------------------------------------------------------------------
REPOS_QUERY = ("query($after:String){viewer{login repositories(first:100,after:$after,isArchived:false,"
               "ownerAffiliations:[OWNER,COLLABORATOR,ORGANIZATION_MEMBER],"
               "affiliations:[OWNER,COLLABORATOR,ORGANIZATION_MEMBER]){pageInfo{hasNextPage endCursor} "
               "nodes{nameWithOwner pushedAt defaultBranchRef{name} viewerPermission owner{login __typename}}}}}")


REACH_TTL = 30          # seconds a listing of reachable repositories is reused (as ghnow.cached)


def _shared_per_client(fn):
    """One paged listing per client per REACH_TTL, so snapshot and speed share it (G19.94). An explicit repository list
    is not a listing and is never kept."""
    def door(gh, owner=None, repos=None, pages=10):
        mem, key = getattr(gh, "_reach", None) or {}, (owner, pages)
        if repos or (key in mem and time.time() - mem[key][0] < REACH_TTL):
            return fn(gh, owner, repos, pages) if repos else mem[key][1]
        res = fn(gh, owner, repos, pages)
        try:
            gh._reach = {**mem, key: (time.time(), res)}
        except AttributeError:
            pass
        return res
    return door


@_shared_per_client
def reachable(gh, owner=None, repos=None, pages=10):
    """-> (login, [{nameWithOwner, pushedAt}], search scope words).

    Default: every non-archived repository the user can push to (owned, collaborator, organisation). `owner` narrows to
    one account; `repos` (OWNER/NAME list) to those repositories. The scope words feed GitHub search (`user:A org:B`
    or `repo:A/B ...`); the caller keeps only items of the listed repositories."""
    if repos:
        return (repos[0].split("/")[0], [{"nameWithOwner": x, "pushedAt": None} for x in repos],
                " ".join(f"repo:{x}" for x in repos))
    rows, after, login, kinds = [], None, None, {}
    for _ in range(pages):
        args = ["api", "graphql", "-f", f"query={REPOS_QUERY}"] + (["-f", f"after={after}"] if after else [])
        d, why = gh.json(*args)
        v = ((d or {}).get("data") or {}).get("viewer")
        if not v:
            low = (why or "").lower()
            if any(w in low for w in ("auth login", "401", "not logged")):
                raise Stop("GitHub is not logged in. Run: gh auth login")
            raise Stop("Could not list your repositories: " + ((why or "no answer").strip().splitlines() or ["?"])[0][:120])
        login = v.get("login")
        page = v.get("repositories") or {}
        for n in page.get("nodes") or []:
            if not n or (n.get("viewerPermission") or "WRITE") not in WRITE_PERMS:
                continue
            o = n.get("owner") or {}
            if owner and (o.get("login") or "").lower() != owner.lower():
                continue
            kinds[o.get("login")] = o.get("__typename")
            rows.append({"nameWithOwner": n.get("nameWithOwner"), "pushedAt": n.get("pushedAt"),
                         "defaultBranchRef": n.get("defaultBranchRef")})
        pi = page.get("pageInfo") or {}
        if not pi.get("hasNextPage"):
            break
        after = pi.get("endCursor")
    if owner and not rows:
        kinds = {owner: "User"}
    scope = " ".join(f"{'org' if t == 'Organization' else 'user'}:{k}" for k, t in sorted(kinds.items()) if k)
    return login, rows, scope or f"user:{login}"
