"""A paced, read-only GitHub client with a shared on-disk ETag cache (Gorilla.Analytics, I-57).

Any Fieldkit tool may use it:  from fieldkit.analytics.ghclient import Client;  Client().get("repos/O/R/actions/runs")

Why: the GitHub API limit turned main red twice (2026-12-09, 2026-12-10) when many sessions polled at once. This
client never causes that:
- Every answer's X-RateLimit-Remaining/Reset is written to ONE file per computer (ratelimit.json in the cache folder),
  and every process using this client reads it before a call. Below the reserve (default 2500 of 5000 left for the
  other tools and sessions) it stops with Paused, saying when the limit resets; it never spends the last calls.
- A conditional request (If-None-Match with the stored ETag) that answers 304 does not count against the limit; the
  stored body is returned.
- Retry-After and the secondary limit ("You have exceeded a secondary rate limit") are honoured: wait, then retry,
  at most 3 times; one call at a time, at least MIN_INTERVAL_S apart.
- Read-only by construction: GET only, and POST only to /graphql with a query that is not a mutation.
- The token (GH_ANALYTICS_TOKEN, GH_TOKEN, GITHUB_TOKEN or `gh auth token`) stays in memory; it is never written,
  printed or sent anywhere but api.github.com. Log downloads follow GitHub's redirect WITHOUT the token.

Cache: FIELDKIT_GH_CACHE or ~/.fieldkit/gh-cache/ : http/<sha1 of the URL>.json {url, etag, status, body, fetched}
and ratelimit.json {core: {remaining, reset, at}, graphql: {...}}.
"""
import contextlib
import functools
import hashlib
import json
import threading
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://api.github.com/"
MIN_INTERVAL_S = 0.25          # at most 4 calls a second, far under the secondary limit of 900 points a minute
RESERVE = 2500                 # calls left for every other tool and session; this client never spends them
BUDGET = 1000                  # most calls one round spends: a first big crawl takes a fifth of the hour, not all
RETRIES = 3
SECONDARY_WAIT_S = 60


DAY_S = 86400
KEEP_S = 2 * DAY_S       # an answer is worth keeping only while its question is asked again


def _put(path, text):
    """Write PATH through a temp file of this process only. Many sessions share the cache: one shared NAME.tmp made a
    second writer's os.replace fail with WinError 5 on Windows and every `fk gh` call failed (2026-12-15). A file
    another process holds is retried a few times; still held -> the write is skipped (a cache, never a failure)."""
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    for wait in (0, 0.05, 0.2, 0.5):
        time.sleep(wait)
        try:
            os.replace(tmp, path)
            return True
        except PermissionError:
            continue
    try:
        tmp.unlink()
    except OSError:
        pass
    return False


def _stored(path):
    """The answer kept at PATH, or None."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


class Paused(Exception):
    """The budget or the reserve is reached: stop now, resume after `reset` (epoch seconds)."""

    def __init__(self, why, reset=0):
        super().__init__(why)
        self.why, self.reset = why, int(reset or 0)


class ReadOnly(Exception):
    pass


def cache_dir():
    return Path(os.environ.get("FIELDKIT_GH_CACHE") or Path.home() / ".fieldkit" / "gh-cache")


_RUN = None                              # what one merge queue run keeps (inbox 783): memory only, None outside a run


@contextlib.contextmanager
def one_sign_in():
    """The sign-in is read once from here to the end of the block and forgotten there, also after an error. For one run of
    the merge queue: `gh auth token` was 19 to 25 of its 71 to 191 programs (2026-12-30). A sign-in that changes meanwhile
    fails this run; the next run reads the new one."""
    global _RUN
    _RUN = {}
    try:
        yield
    finally:
        _RUN = None


def _keep(token):
    from fieldkit.lifecycle import slotfill
    if _RUN is not None and token:
        _RUN["login"] = token
    return slotfill.round_keep(("gh-login",), token)


def _token():
    for name in ("GH_ANALYTICS_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"):
        if os.environ.get(name):
            return os.environ[name].strip()
    # One start per keeper round, kept in memory only (G19.132, inbox 692). The program starts HERE, in this function:
    # the churn scan (tests/test_hog_churn.py) follows the calls it can read, and a start handed over as a value
    # left its sight (2026-12-26: 16 reachable, 0 new, 1 stale).
    from fieldkit.lifecycle import slotfill
    kept = slotfill.round_kept(("gh-login",)) or (_RUN or {}).get("login")
    if kept:
        return kept
    from fieldkit import proc as fkproc
    try:
        r = fkproc.run(["gh", "auth", "token"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=30)
    except (OSError, ValueError) as e:
        _no_token(f"gh could not start: {e}")
        return ""
    if r.returncode != 0:
        _no_token("the token command failed")
    return _keep((r.stdout or "").strip() if r.returncode == 0 else "")


def _no_token(why):
    """G19.318 W168: the anonymous limit stays the fallback; one line says why and how to get a token."""
    import sys
    print(f"ghclient: no GitHub token ({why}); running with the anonymous limit. "
          "Fix: set the GH_TOKEN variable or sign in with the gh login command.", file=sys.stderr)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@functools.lru_cache(maxsize=2)
def _opener(follow):
    """One for the whole program: a new one reads the computer's list of trusted certificates again at every question
    (2026-12-31: about half of what a question costs)."""
    return urllib.request.build_opener() if follow else urllib.request.build_opener(_NoRedirect)


def _default_open(req, timeout=60, follow=True):
    return _opener(follow).open(req, timeout=timeout)


class Client:
    def __init__(self, token=None, budget=None, reserve=RESERVE, cache=None, opener=None, sleep=time.sleep,
                 clock=time.time, min_interval=MIN_INTERVAL_S):
        self._token = token if token is not None else None
        self.budget = budget                 # most calls this client makes (None: until the reserve)
        self.reserve = reserve
        self.cache = Path(cache) if cache else cache_dir()
        self._open = opener or _default_open
        self._sleep, self._clock = sleep, clock
        self.min_interval = min_interval
        self._last = 0.0
        self.calls = 0                       # calls that counted against the limit
        self.free = 0                        # 304 answers (free)
        self.waited_s = 0.0

    # -- the shared limit -------------------------------------------------------------------------------------------
    def _rl_file(self):
        return self.cache / "ratelimit.json"

    def limits(self):
        try:
            return json.loads(self._rl_file().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _note_limit(self, headers):
        rem, reset = headers.get("X-RateLimit-Remaining"), headers.get("X-RateLimit-Reset")
        if rem is None:
            return
        res = headers.get("X-RateLimit-Resource") or "core"
        data = self.limits()
        data[res] = {"remaining": int(rem), "reset": int(reset or 0), "at": int(self._clock())}
        self.cache.mkdir(parents=True, exist_ok=True)
        _put(self._rl_file(), json.dumps(data))

    def _gate(self, resource):
        if self.budget is not None and self.calls >= self.budget:
            raise Paused(f"this round's budget of {self.budget} calls is spent",
                         (self.limits().get(resource) or {}).get("reset", 0))   # --wait resumes at the reset
        lim = self.limits().get(resource) or {}
        if lim and lim.get("reset", 0) > self._clock() and lim.get("remaining", 5000) <= self.reserve:
            raise Paused(f"GitHub {resource} limit: {lim['remaining']} left, the reserve is {self.reserve}",
                         lim["reset"])
        wait = self._last + self.min_interval - self._clock()
        if wait > 0:
            self._sleep(wait)
            self.waited_s += wait
        if self._open is _default_open:          # the machine-wide pace, shared with every `gh` child (P59)
            from fieldkit import ghpace
            self.waited_s += ghpace.wait("read")
        self._last = self._clock()

    def _tok(self):
        if self._token is None:
            self._token = _token()
        return self._token

    # -- calls ------------------------------------------------------------------------------------------------------
    def _url(self, path, params=None):
        url = path if path.startswith("https://") else API + path.lstrip("/")
        if not url.startswith(API):
            raise ReadOnly(f"only {API} is called with the token: {url}")
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        return url

    def _send(self, url, data=None, method="GET", headers=None, resource="core"):
        if method != "GET" and not (method == "POST" and url == API + "graphql"):
            raise ReadOnly(f"{method} {url}: this client only reads")
        hdrs = {"Accept": "application/vnd.github+json", "User-Agent": "fieldkit-analytics",
                "X-GitHub-Api-Version": "2022-11-28", **(headers or {})}
        tok = self._tok()
        if tok:
            hdrs["Authorization"] = f"Bearer {tok}"
        backoff = SECONDARY_WAIT_S
        for attempt in range(RETRIES + 1):
            self._gate(resource)
            req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
            try:
                resp = self._open(req)
                status, rh, body = resp.status, dict(resp.headers), resp.read()
            except urllib.error.HTTPError as e:
                status, rh, body = e.code, dict(e.headers or {}), e.read() if hasattr(e, "read") else b""
            self._note_limit(rh)
            if status == 304:
                self.free += 1
            else:
                self.calls += 1
            text = body.decode("utf-8", "replace") if isinstance(body, bytes) else (body or "")
            limited = status == 429 or (status == 403 and ("rate limit" in text.lower() or "Retry-After" in rh))
            if limited:
                from fieldkit import ghpace
                ghpace.refused(text, rh.get("Retry-After"))         # every other process waits too
            if limited and attempt < RETRIES:
                after = rh.get("Retry-After")
                if after and str(after).isdigit():
                    wait = int(after)
                elif rh.get("X-RateLimit-Remaining") == "0":
                    raise Paused("GitHub said the limit is used up", int(rh.get("X-RateLimit-Reset") or 0))
                else:
                    wait, backoff = backoff, backoff * 2
                wait = min(wait, 900)
                self._sleep(wait)
                self.waited_s += wait
                continue
            return status, rh, text
        return status, rh, text

    def get(self, path, params=None):
        """GET with the ETag cache -> (status, parsed JSON or None, headers). 304 returns the stored body."""
        url = self._url(path, params)
        entry_file = self.cache / "http" / (hashlib.sha1(url.encode()).hexdigest() + ".json")
        cached = _stored(entry_file)
        headers = {"If-None-Match": cached["etag"]} if cached and cached.get("etag") else {}
        status, rh, text = self._send(url, headers=headers)
        if status == 304 and cached:
            with contextlib.suppress(OSError):
                os.utime(entry_file, (self._clock(),) * 2)        # still asked for: it stays
            return 200, json.loads(cached["body"]), rh
        body = None
        try:
            body = json.loads(text) if text else None
        except ValueError:
            body = None
        etag = rh.get("ETag") or rh.get("Etag")
        if status == 200 and etag:
            entry_file.parent.mkdir(parents=True, exist_ok=True)
            _put(entry_file, json.dumps({"url": url, "etag": etag, "status": status, "body": text,
                                         "fetched": int(self._clock())}))
            self._forget(entry_file.parent)
        return status, body, rh

    def _forget(self, folder):
        """Once a day: take away the answers nobody asked for in KEEP_S (7.6 GB in 32,529 files after two weeks)."""
        stamp, now = self.cache / "forgot", self._clock()
        with contextlib.suppress(OSError):
            if stamp.exists() and now - stamp.stat().st_mtime < DAY_S:
                return
            stamp.touch()
            os.utime(stamp, (now, now))
            with os.scandir(folder) as entries:
                old = [e.path for e in entries if now - e.stat().st_mtime > KEEP_S]
            for path in old:
                with contextlib.suppress(OSError):
                    os.unlink(path)

    def graphql(self, query, variables=None):
        q = query.lstrip()
        if q.startswith("mutation") or "mutation " in q.split("{", 1)[0]:
            raise ReadOnly("GraphQL mutations are refused: this client only reads")
        data = json.dumps({"query": query, "variables": variables or {}}).encode()
        status, rh, text = self._send(API + "graphql", data=data, method="POST",
                                      headers={"Content-Type": "application/json"}, resource="graphql")
        try:
            return status, json.loads(text)
        except ValueError:
            return status, None

    def log_lines(self, path):
        """A job's log, line by line (None when gone: older than retention, or no access). The redirect to the
        storage host is followed WITHOUT the token."""
        url = self._url(path)
        status, rh, _ = self._send_redirect(url)
        loc = rh.get("Location") or rh.get("location")
        if status not in (301, 302, 303, 307, 308) or not loc:
            return None
        req = urllib.request.Request(loc, headers={"User-Agent": "fieldkit-analytics"})
        try:
            resp = self._open(req, timeout=120)
        except (urllib.error.URLError, OSError):
            return None
        return (raw.decode("utf-8", "replace").rstrip("\r\n") for raw in resp)

    def _send_redirect(self, url):
        hdrs = {"Accept": "application/vnd.github+json", "User-Agent": "fieldkit-analytics"}
        tok = self._tok()
        if tok:
            hdrs["Authorization"] = f"Bearer {tok}"
        self._gate("core")
        req = urllib.request.Request(url, headers=hdrs)
        try:
            resp = self._open(req, follow=False)
            status, rh = resp.status, dict(resp.headers)
        except urllib.error.HTTPError as e:
            status, rh = e.code, dict(e.headers or {})
        self._note_limit(rh)
        self.calls += 1
        return status, rh, ""
