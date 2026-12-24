"""fieldkit dispatch: the one merge dispatcher. Sessions enqueue; only the dispatcher merges (plan G11.31).

    fk enqueue PR [PR ...]           queue a PR (label fk-queue + this computer's queue file) and keep working
    fk dispatch status [PR]          the board: queue, stack of batches, budget, slots (reads a file, never GitHub)
    fk dispatch plan                 what the next tick would build, with each PR's predicted CI time (no push)
    fk dispatch tick                 one step: poll once, merge the highest green batch, bisect a red one, build the
                                     next batch on top of the stack (the keeper timer runs it; no model)
    fieldkit dispatch dequeue PR     take a PR out of the queue

Why (2026-12-10): 15-20 sessions each merged their own PRs. 178 merges since 2026-12-03, 0 by batch; every merge made
every other PR BEHIND, each updated and ran its full CI again, the CI token hit 0 and main went red on GitHub's
secondary rate limit. The dispatcher replaces that with one deterministic loop:

1. Queue: `fk enqueue` (and `ship push --auto`, `ship ci-wait --merge`) only queue; nothing else merges.
2. Duration: each PR's CI wall time is predicted (fieldkit/method/duration.py: tests it touches + job history).
3. Batches by duration: PRs within `similar_ratio` (or `similar_abs_s`) of each other share a batch, so a batch
   finishes together.
4. Stack: batch N+1 is built on batch N's branch. GitHub never fast-forwards a PR merge, so ANY merge makes every
   other branch BEHIND; the dispatcher therefore merges only the HIGHEST green batch of the stack, which lands every
   batch below it in one merge. A green batch waits `wait_above_min` for the one above it; then it merges and the
   batches above are rebuilt once (one rebuild per merge, not one per PR).
5. Conflicts: PRs that share a file go into the same batch; `git merge-tree` decides before any push, and a PR that
   really conflicts with an earlier one waits (serialized) until that one has merged.
6. Red: the culprit is named from the failing tests (batch.find_culprit); unexplained, a CI bisect runs (each green
   probe is itself a mergeable batch). Only the culprit goes back: a PR comment, label fk-culprit, `zero send`.
7. API budget: one poller per computer (a lock), ETag requests (a 304 is free), a counted budget for the REST limit
   and for the CI token; it backs off BEFORE the reserve, never after an error.
8. Runner slots: a batch is started only when its predicted shards + e2e jobs fit the free Windows and Linux slots.

Data: fieldkit/method/dispatch.yaml. State per computer: ~/.fieldkit/dispatch/<owner__repo>/ (queue.json, state.json,
board.json, budget.json, journal.jsonl). Exit 0 fine, 3 refused or held (with why), 2 bad usage.
"""
import argparse
import json
import math
import os
import sys
import time
from pathlib import Path

from . import duration as dur
from . import throughput
from ..core import heldfile

POLICY = Path(__file__).with_name("dispatch.yaml")
GREEN = {"success", "neutral", "skipped"}
RED = {"failure", "cancelled", "timed_out", "action_required", "startup_failure", "stale"}
CULPRIT_LABEL = "fk-culprit"


def policy(path=None):
    import yaml
    pol = (yaml.safe_load(Path(path or POLICY).read_text(encoding="utf-8")) or {}).get("dispatch") or {}
    if not path:                                   # the runner slots are the working limit of fieldkit/github/limits.yaml
        from fieldkit.github import limits
        w = limits.working()
        pol["slots"] = {"windows": w["windows"], "linux": w["linux"]}
    return pol


def home(slug):
    return dur.ledger_dir() / slug.replace("/", "__")


def _read(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(p, data):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8", newline="\n")
    heldfile.replace_quiet(tmp, p)


def journal(slug, kind, **kw):
    p = home(slug) / "journal.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    row = dict(kw, kind=kind, at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    with p.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row, sort_keys=True) + "\n")
    return row


# -- 7. the API budget -------------------------------------------------------------------------------------------------
class Budget:
    """Counted calls per clock hour, for the REST limit and for the CI token. `allow` answers BEFORE a call."""

    def __init__(self, slug, pol=None, clock=time.time, limits=None):
        self.pol, self.clock = (pol or policy()).get("budget") or {}, clock
        self.path = home(slug) / "budget.json"
        self.limits = limits                               # () -> {"core": {"remaining", "reset"}} (shared file)
        self.st = _read(self.path, {})
        hour = int(clock() // 3600)
        if self.st.get("hour") != hour:
            self.st = {"hour": hour, "rest": 0, "ci_calls": 0, "ci_runs": 0}

    def _known_remaining(self):
        try:
            core = (self.limits() if self.limits else {}).get("core") or {}
        except Exception:
            return None
        if core.get("reset") and core["reset"] < self.clock():
            return None                                    # an old answer: the hour has reset since
        return core.get("remaining")

    def allow_rest(self, n=1):
        """-> (ok, why). The dispatcher's own hourly count AND the computer-wide remaining both keep the reserve."""
        per, reserve = int(self.pol.get("rest_per_hour", 5000)), int(self.pol.get("rest_reserve", 1500))
        if self.st["rest"] + n > per - reserve:
            return False, f"dispatcher budget: {self.st['rest']} of {per - reserve} REST calls used this hour"
        left = self._known_remaining()
        if left is not None and left - n < reserve:
            return False, f"GitHub says {left} REST calls left; the reserve of {reserve} stays for everyone else"
        return True, ""

    def allow_ci_run(self, calls=None):
        per, reserve = int(self.pol.get("ci_token_per_hour", 1000)), int(self.pol.get("ci_token_reserve", 200))
        calls = int(calls or self.pol.get("ci_calls_per_run", 60))
        if self.st["ci_calls"] + calls > per - reserve:
            return False, (f"CI token: {self.st['ci_calls']} of {per - reserve} calls this hour are spoken for; "
                           f"a new CI run needs about {calls}")
        return True, ""

    def spend_rest(self, n=1):
        self.st["rest"] += n
        self.save()

    def spend_ci_run(self, calls=None):
        self.st["ci_calls"] += int(calls or self.pol.get("ci_calls_per_run", 60))
        self.st["ci_runs"] += 1
        self.save()

    def save(self):
        _write(self.path, self.st)

    def view(self):
        return dict(self.st, rest_cap=int(self.pol.get("rest_per_hour", 5000)) - int(self.pol.get("rest_reserve", 1500)),
                    ci_cap=int(self.pol.get("ci_token_per_hour", 1000)) - int(self.pol.get("ci_token_reserve", 200)))


# -- 1. the queue ------------------------------------------------------------------------------------------------------
def load_queue(slug):
    return _read(home(slug) / "queue.json", {"prs": {}})


def enqueue(slug, prs, gh=None, who="", now=None):
    q = load_queue(slug)
    added = []
    for n in prs:
        k = str(int(n))
        if k not in q["prs"]:
            q["prs"][k] = {"at": now or time.time(), "by": who or os.environ.get("FIELDKIT_STATION", "")}
            added.append(int(n))
    _write(home(slug) / "queue.json", q)
    for n in added:
        if gh is not None:
            gh.queue_label(n, True)
        journal(slug, "enqueued", pr=n, by=q["prs"][str(n)]["by"])
    if added and gh is not None:
        try:
            from ..lifecycle import costguard
            costguard.retire_current(added, now)
        except Exception:  # noqa: BLE001 - retiring never stops a queue
            pass
    return {"ok": True, "added": added, "queued": sorted(int(k) for k in q["prs"])}


def dequeue(slug, prs, gh=None):
    q = load_queue(slug)
    gone = [int(n) for n in prs if q["prs"].pop(str(int(n)), None) is not None]
    _write(home(slug) / "queue.json", q)
    for n in gone:
        if gh is not None:
            gh.queue_label(n, False)
        journal(slug, "dequeued", pr=n)
    return {"ok": True, "removed": gone}


# -- 3 and 5. grouping: overlap units, then batches by predicted duration ----------------------------------------------
def overlap_units(prs, mergeable=()):
    """PRs that share a file are one unit (union-find): they go into the same batch or wait for each other.
    prs: [{"pr", "files", "pred_s", "at"}] -> [[pr rows]] each unit sorted by enqueue time."""
    parent = {p["pr"]: p["pr"] for p in prs}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    owner = {}
    for p in sorted(prs, key=lambda r: (r.get("at", 0), r["pr"])):
        for f in p.get("files") or []:
            if f in mergeable:                      # plan rows and generated files tie nobody together
                continue
            if f in owner:
                parent[find(p["pr"])] = find(owner[f])
            else:
                owner[f] = p["pr"]
    units = {}
    for p in prs:
        units.setdefault(find(p["pr"]), []).append(p)
    return sorted((sorted(u, key=lambda r: (r.get("at", 0), r["pr"])) for u in units.values()),
                  key=lambda u: (max(r["pred_s"] for r in u), u[0]["pr"]))


def group_by_duration(units, pol=None):
    """-> [[pr rows]]: shortest first. A unit joins the open batch while its longest predicted time is within
    similar_ratio of the batch's shortest (or under similar_abs_s longer: a 100 s gap saves nothing) and the batch
    has room; a unit is never split."""
    pol = pol or policy()
    ratio, cap = float(pol.get("similar_ratio", 1.5)), int(pol.get("max_members", 12))
    gap = float(pol.get("similar_abs_s", 0))
    batches, cur, floor = [], [], None
    for u in units:
        longest = max(r["pred_s"] for r in u)
        if cur and ((longest > floor * ratio and longest - floor >= gap) or len(cur) + len(u) > cap):
            batches.append(cur)
            cur, floor = [], None
        if not cur:
            floor = max(min(r["pred_s"] for r in u), 1.0)
        cur = cur + list(u)
    if cur:
        batches.append(cur)
    return batches


def slots_needed(pred, pol=None):
    return {o: int((pred.get("slots") or {}).get(o, 0)) for o in dur.OSES}


def fits(need, used, pol=None):
    from fieldkit.github import limits
    cap = {**{o: limits.working()[o] for o in dur.OSES}, **((pol or policy()).get("slots") or {})}
    return all(used.get(o, 0) + need.get(o, 0) <= int(cap[o]) for o in dur.OSES)


# -- 4. which batch of the stack merges --------------------------------------------------------------------------------
def merge_choice(stack, now, pol=None):
    """-> index of the batch to merge now, or None. Only the HIGHEST green batch merges (it carries every batch below
    it). It waits for a still-running batch directly above while that one is predicted to finish within
    wait_above_min, counted from when this batch turned green."""
    wait_s = float((pol or policy()).get("wait_above_min", 10)) * 60
    top_green = None
    for i, b in enumerate(stack):
        if b["ci"] == "green":
            top_green = i
        elif b["ci"] == "red":
            break                                          # nothing above a red batch can merge: it carries the red
    if top_green is None:
        return None
    above = stack[top_green + 1] if top_green + 1 < len(stack) else None
    if above is None or above["ci"] != "pending":
        return top_green
    g = stack[top_green]
    green_at = g.get("green_at") or now
    eta = above.get("started", now) + above.get("pred_s", 0)
    if eta - green_at <= wait_s and now - green_at < wait_s:
        return None                                        # one merge will land both: wait for it
    return top_green


# -- 6. a deterministic CI bisect --------------------------------------------------------------------------------------
def bisect_probe(state):
    """-> the members of the next probe: the known-good PRs plus the first half of the suspects."""
    s = state["suspects"]
    return state["good"] + s[: max(1, len(s) // 2)]


def bisect_step(state, probe_green):
    """-> the new state. {"culprit": N} only when a red probe proved it (the known good PRs plus N alone, red); a
    last suspect left by green probes gets its own probe first. {"clean": True} when every suspect came back green:
    the red did not reproduce (a flaky test or runner) and nobody is blamed (a real run, 2026-12-10)."""
    s = state["suspects"]
    half = s[: max(1, len(s) // 2)]
    st = dict(state, rounds=state.get("rounds", 0) + 1)
    if probe_green:
        st["good"], st["suspects"] = state["good"] + half, s[len(half):]
        if not st["suspects"]:
            st["clean"] = True
    else:
        st["suspects"] = half
        if len(half) == 1:
            st["culprit"] = half[0]
    return st


def bisect_budget(n, pol=None):
    return math.ceil(math.log2(max(n, 2))) + int((pol or policy()).get("bisect_max_rounds_extra", 1))


# -- verdict of a batch head from its check runs -----------------------------------------------------------------------
def verdict(check_runs, required):
    """-> green | red | pending, from the check runs of exactly the batch head and the base's required names."""
    by = {}
    for c in check_runs or []:
        by.setdefault(c.get("name"), []).append(c)
    if any((c.get("conclusion") or "").lower() in RED for cs in by.values() for c in cs
           if c.get("name") in required or str(c.get("name", "")).startswith("shard")):
        return "red"
    for name in required:
        cs = by.get(name) or []
        if not cs or any(c.get("status") != "completed" for c in cs):
            return "pending"
        if not all((c.get("conclusion") or "").lower() in GREEN for c in cs):
            return "red"
    return "green" if required else "pending"


# -- GitHub: reads through the ETag client, writes through gh (counted) ------------------------------------------------
class GH:
    def __init__(self, repo=".", slug=None, budget=None, client=None, writer=None):
        from . import batch
        self.writer = writer or batch.BatchGH(repo)
        self.slug = slug or self.writer.slug
        self.budget = budget
        self._client = client

    def client(self):
        if self._client is None:
            from fieldkit.analytics.ghclient import Client
            self._client = Client(reserve=int(((policy().get("budget") or {}).get("rest_reserve", 1500))))
        return self._client

    def _get(self, path, params=None):
        ok, why = self.budget.allow_rest(1) if self.budget else (True, "")
        if not ok:
            raise Held(why)
        st, body, _ = self.client().get(path, params or {})
        if self.budget and st != 304:
            self.budget.spend_rest(1)
        return body if st in (200, 304) else None

    def _w(self):
        if self.budget:
            ok, why = self.budget.allow_rest(1)
            if not ok:
                raise Held(why)
            self.budget.spend_rest(1)

    def open_prs(self):
        return self._get(f"repos/{self.slug}/pulls", {"state": "open", "per_page": 100}) or []

    def files(self, n):
        return [f["filename"] for f in self._get(f"repos/{self.slug}/pulls/{n}/files", {"per_page": 100}) or []]

    def check_runs(self, sha):
        runs = []
        for page in range(1, 11):                         # a full CI run has over 100: one page hides red shards
            got = (self._get(f"repos/{self.slug}/commits/{sha}/check-runs",
                             {"per_page": 100, "page": page}) or {}).get("check_runs") or []
            runs += got
            if len(got) < 100:
                break
        return runs

    def log(self, job_id):
        return self.client().log_lines(f"repos/{self.slug}/actions/jobs/{job_id}/logs") or []

    def required(self):
        from .ship import expected_contexts
        return tuple(expected_contexts(self.slug))

    def create_pr(self, branch, title, body):
        self._w()
        return self.writer.create_pr(branch, "main", title, body)

    def merge(self, n, head):
        self._w()
        return self.writer.merge(n, head)

    def close(self, n, why):
        self._w()
        return self.writer.close(n, why)

    def comment(self, n, body):
        self._w()
        return self.writer.comment(n, body)

    def queue_label(self, n, add, name=None):
        self._w()
        name = name or policy().get("label", "fk-queue")
        if add:
            self.writer._gh("label", "create", name, "-R", self.slug, "--color", "1D76DB", "--force")
            self.writer._gh("pr", "merge", str(n), "-R", self.slug, "--disable-auto")    # only the dispatcher merges
        return self.writer._gh("pr", "edit", str(n), "-R", self.slug, "--add-label" if add else "--remove-label", name)

    def rerun_failed(self, run_id):
        self._w()
        return self.writer._gh("run", "rerun", str(run_id), "-R", self.slug, "--failed")


class Held(Exception):
    """The budget says no: stop this tick now, before the limit."""


# -- the tick ----------------------------------------------------------------------------------------------------------
def _born(pid):
    """-> the start time of a live process, or None when there is none."""
    import psutil
    from fieldkit.core.proc import exited
    try:
        p = psutil.Process(int(pid))
        if p.status() == psutil.STATUS_ZOMBIE:
            return None
        born = p.create_time()
        return None if exited(pid) else born    # an exited process stays visible while anyone holds a handle to it
    except (psutil.Error, ValueError, OverflowError):
        return None


def holder(slug, now, wall_s):
    """Who holds the tick lock -> None, or {"pid", "at", "alive", "ours", "stale"}. `ours` = the live process is the one
    that wrote the lock (a reused pid is not, and is never killed). stale = PROOF it is dead (its process is gone or the
    pid is another process now); a live tick past its wall clock is `slow`, never stale: slow is not stuck (owner
    2026-12-11, docs/LONG-HORIZON-TIMERS.md). A lock with no readable pid has no one to prove, so only there age counts."""
    p = home(slug) / "tick.lock"
    try:
        text, mtime = p.read_text(encoding="utf-8"), p.stat().st_mtime
    except OSError:
        return None
    try:
        d = json.loads(text)
        d = d if isinstance(d, dict) else {"pid": int(d)}      # the lock of an older Fieldkit: a bare pid
    except (ValueError, TypeError):
        d = {}                                                  # being written this instant: only its age counts
    born = _born(d["pid"]) if d.get("pid") else None
    at = d.get("at", mtime)
    alive = born is not None
    old = now - at > wall_s
    dead = bool(d.get("pid")) and (not alive or (d.get("born") is not None and abs(born - d["born"]) > 2))
    return {"pid": d.get("pid"), "at": at, "alive": alive and not dead,
            "ours": alive and d.get("born") is not None and not dead,
            "slow": bool(old and alive and not dead), "stale": dead or (old and not d.get("pid"))}


def _once_slow(slug, pid):
    """One journal line per slow holder, not one per tick (a tick that runs for days is not stuck)."""
    f = home(slug) / "tick.slow"
    try:
        if f.read_text(encoding="utf-8").strip() == str(pid):
            return False
    except OSError:
        pass
    try:
        f.write_text(str(pid), encoding="utf-8")
    except OSError:
        pass
    return True


def _free(p):
    """Free the lock's name. A rename first: Windows keeps a deleted file's name taken while any program still holds
    it open (a virus scanner reading the new file), up to past the 30 s the takeover waits (main red 2026-12-21,
    test_lock_retries_while_windows_still_shows_a_deleted_lock); a renamed file frees the name at once. Old renamed
    locks are removed when they can be."""
    for old in p.parent.glob(p.name + ".dead-*"):
        try:
            old.unlink()
        except OSError:
            pass
    try:
        os.replace(p, p.with_name(f"{p.name}.dead-{os.getpid()}-{time.monotonic_ns()}"))
    except OSError:
        try:
            p.unlink(missing_ok=True)
        except OSError:
            pass


def _lock(slug, now, wall_s=120, kill=None):
    p = home(slug) / "tick.lock"
    p.parent.mkdir(parents=True, exist_ok=True)
    t0, attempt = time.monotonic(), -1
    while attempt < 60 or time.monotonic() - t0 < 30:   # Windows keeps a deleted file visible for a moment (up to ~10 s on a loaded runner): retry after a takeover, for at least 30 s of wall time
        attempt += 1
        try:
            fd = os.open(str(p), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, json.dumps({"pid": os.getpid(), "at": now, "born": _born(os.getpid())}).encode())
            os.close(fd)
            return p
        except (FileExistsError, PermissionError):   # a delete-pending file answers PermissionError on Windows
            h = holder(slug, now, wall_s)
            if h is not None and not h["stale"]:
                if h.get("slow") and _once_slow(slug, h["pid"]):  # a waiter says who holds the lock; it never breaks it
                    journal(slug, "lock-held-slow", pid=h["pid"], age_s=round(now - h["at"]))
                return None
            if h is not None:
                journal(slug, "lock-taken-over", pid=h["pid"], age_s=round(now - h["at"]), alive=h["alive"])
            _free(p)
            time.sleep(min(0.05 * (attempt + 1), 0.25))
    return None


def wall_s(pol=None):
    return float((pol or policy()).get("tick_wall_s", 120))


# psutil's create_time on Linux is boot time (whole seconds) plus clock ticks: it can read up to a second early, so a child
# born a millisecond before the watchdog looked older than it and was spared (flaky red main, 2026-12-13).
CHILD_AGE_MARGIN_S = 5


def arm_watchdog(slug, seconds, die=None):
    """The tick's wall clock: every child gets the time left as its timeout, git never asks for a password, and when
    the time is up the whole tick (children first) ends. -> the timer; `.cancel()` it when the tick ends in time."""
    import threading
    from fieldkit import proc as fkproc
    armed_at = time.time()
    # The prompts-off variables are put back when the watchdog is cancelled: one tick's settings never outlive it
    # (a leaked set changed every later test in the same worker, 2026-12-12).
    wanted = {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "GH_PROMPT_DISABLED": "1"}
    saved = {k: os.environ.get(k) for k in wanted}
    os.environ.update(wanted)
    fkproc.set_deadline(time.monotonic() + seconds)

    state = {"done": False, "off": False}

    def end():
        try:
            journal(slug, "tick-timeout", pid=os.getpid(), after_s=round(seconds))
            if state["off"]:
                return                    # the backstop ended the tick, or the tick was cancelled, while this waited: kill nothing
            import psutil
            for c in psutil.Process().children(recursive=True):
                try:
                    if c.create_time() < armed_at - CHILD_AGE_MARGIN_S:
                        continue          # started before this tick: not the tick's to kill
                    c.kill()
                except psutil.Error:
                    pass
            (home(slug) / "tick.lock").unlink(missing_ok=True)
        finally:
            if not state["off"]:
                state["done"] = True
                (die or os._exit)(3)

    def hard():
        """The clean stop above can itself block (a journal write, a child that will not die): 7.5 hours of a hung tick on
        2026-12-11. Fifteen seconds later the process ends with nothing in between. A clean stop still blocked then is
        called off: with `die` standing in for the exit (a test) it would wake later and kill the next test's git."""
        if not state["done"]:
            state["off"] = True
            (die or os._exit)(3)
    timer = threading.Timer(seconds, end)
    backstop = threading.Timer(seconds + HARD_AFTER_S, hard)
    for t in (timer, backstop):
        t.daemon = True
        t.start()
    return _Dog(timer, backstop, state=state, restore=saved)


HARD_AFTER_S = 15


class _Dog:
    def __init__(self, *timers, state=None, restore=None):
        self.timers, self.state, self.restore = timers, state, restore

    def cancel(self):
        for k, v in (self.restore or {}).items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.restore = None
        if self.state is not None:
            self.state["off"] = True        # a clean stop already running (blocked in its journal) must not kill later
        for t in self.timers:
            t.cancel()


def tick_processes():
    """Every running `fieldkit dispatch tick` -> [(pid, create_time)] (identified by its command line, never by name alone)."""
    import psutil
    found = []
    for p in psutil.process_iter(["pid", "cmdline", "create_time"]):
        c = [str(x) for x in (p.info.get("cmdline") or [])]
        if "fieldkit" in c and c[c.index("fieldkit"):][1:3] == ["dispatch", "tick"] and p.info["pid"] != os.getpid():
            found.append((p.info["pid"], p.info["create_time"]))
    return found


def sweep_overdue(slug, now=None, wall=None, kill=None, procs=None):
    """A tick older than twice its own wall clock has outlived its watchdog: the proof is its age and its command line.
    Stopped by PID, journaled, and the lock it may still hold is freed. -> the PIDs stopped."""
    from fieldkit import proc as fkproc
    now = time.time() if now is None else now
    limit = 2 * (wall if wall is not None else wall_s())
    stopped = []
    for pid, born in (procs if procs is not None else tick_processes()):
        if now - born > limit:
            (kill or fkproc.kill_tree)(pid)
            journal(slug, "tick-orphan-stopped", pid=pid, age_s=round(now - born))
            stopped.append(pid)
    if stopped:
        (home(slug) / "tick.lock").unlink(missing_ok=True)
    return stopped


def candidates(q, open_prs, st, label):
    """-> queued PRs that may join a batch now: open, not draft, not in flight, not a culprit waiting for a fix."""
    flight = {m for b in st.get("stack", []) for m in b["members"]}
    held = {int(k) for k in st.get("held", {})}
    out = []
    for p in open_prs:
        n = p["number"]
        labels = {l.get("name") for l in p.get("labels") or []}
        if str(n) not in q["prs"] and label not in labels:
            continue
        if p.get("draft") or n in flight or n in held or CULPRIT_LABEL in labels:
            continue
        if (p.get("head") or {}).get("ref", "").startswith("night/"):
            continue
        out.append({"pr": n, "branch": p["head"]["ref"], "head": p["head"]["sha"],
                    "at": (q["prs"].get(str(n)) or {}).get("at", 0)})
    return out


def next_batch(rows, used, pol, now, mergeable=()):
    """-> the members of the next batch (shortest group first) and its prediction, or (None, why)."""
    if not rows:
        return None, "the queue is empty"
    groups = group_by_duration(overlap_units(rows, mergeable), pol)
    for g in groups:
        need = {o: max(r["pred"]["slots"][o] for r in g) for o in dur.OSES}
        lone_ok = now - min(r.get("at", now) for r in g) > float(pol.get("lone_after_min", 45)) * 60
        if len(g) < int(pol.get("min_members", 2)) and not lone_ok:
            continue
        if not fits(need, used, pol):
            return None, f"runner slots: {need} more would pass the limit {pol.get('slots')} (in use {used})"
        return g, ""
    return None, f"fewer than {pol.get('min_members', 2)} PRs of similar duration; the lone one waits {pol.get('lone_after_min', 45)} min"


def tick(repo=".", gh=None, pol=None, now=None, builder=None, predictor=None, conflicts=None, culprit_finder=None,
         notify=None, dry_run=False):
    """One deterministic step. Returns a report dict; never raises on a GitHub refusal (it holds instead)."""
    pol = pol or policy()
    now = now or time.time()
    gh = gh or GH(repo, budget=None)
    slug = gh.slug
    if getattr(gh, "budget", None) is None and hasattr(gh, "budget"):
        gh.budget = Budget(slug, pol, limits=lambda: gh.client().limits())
    lock = None if dry_run else _lock(slug, now, wall_s(pol))
    if not dry_run and lock is None:
        return {"ok": True, "state": "busy", "next": "another tick runs on this computer; read the board"}
    st = _read(home(slug) / "state.json", {"stack": [], "held": {}, "files": {}})
    rep = {"ok": True, "state": "idle", "merged": [], "built": None, "held": [], "notes": []}
    try:
        return _tick(repo, gh, pol, now, st, rep, builder, predictor, conflicts, culprit_finder, notify, dry_run)
    except Held as e:
        rep.update(ok=False, state="budget-hold", error=str(e), next="the next tick tries again after the hour resets")
        return rep
    finally:
        if not dry_run:
            _write(home(slug) / "state.json", st)
            write_board(slug, st, rep, gh, pol)
            if lock:
                lock.unlink(missing_ok=True)


def _tick(repo, gh, pol, now, st, rep, builder, predictor, conflicts, culprit_finder, notify, dry_run):
    slug, label = gh.slug, pol.get("label", "fk-queue")
    open_prs = gh.open_prs()
    mine = {b["branch"] for b in st["stack"]}
    others = [p["head"]["ref"] for p in open_prs
              if p["head"]["ref"].startswith(("night/dispatch-", "night/batch-")) and p["head"]["ref"] not in mine]
    required = gh.required()
    heads = {p["number"]: p["head"]["sha"] for p in open_prs}
    # 0. a member that landed but is still open is closed with a note; a culprit whose head changed comes back
    for m in st.pop("landed", []):
        if m in heads and not dry_run:
            gh.close(m, "Merged by the dispatcher (its commits are in main).")
    for k, h in list(st["held"].items()):
        if int(k) not in heads or (h.get("head") and heads[int(k)] != h["head"]):
            st["held"].pop(k)
            if int(k) in heads and not dry_run:
                gh.queue_label(int(k), False, name=CULPRIT_LABEL)
            rep["notes"].append(f"#{k} released: its head changed (or it closed)")
    st["heads"] = {str(n): h for n, h in heads.items()}
    # 1. read every batch in flight
    for b in st["stack"]:
        if b["ci"] in ("pending", "green"):
            runs = gh.check_runs(b["head"])
            v = verdict(runs, required)
            if v == "green" and b["ci"] != "green":
                b["green_at"] = now
                if b.get("bisect") and not b.get("stepped"):     # a green probe: its half is good, and it merges
                    b["stepped"] = True
                    nxt = bisect_step(b["bisect"], True)
                    if nxt.get("clean"):
                        rep["notes"].append(f"bisect of #{nxt.get('of')}: every suspect green, the red did not "
                                            f"reproduce; nobody is held")
                        journal(gh.slug, "bisect-clean", of=nxt.get("of"), rounds=nxt["rounds"])
                        st.pop("bisect", None)
                    else:
                        st["bisect"] = nxt
            b["ci"] = v
    # 2. a red batch: everything above it is invalid; find the culprit
    for i, b in enumerate(st["stack"]):
        if b["ci"] != "red":
            continue
        for above in st["stack"][i + 1:]:
            if not dry_run:
                gh.close(above["pr"], f"Rebuilt: batch #{b['pr']} below it is red.")
            rep["notes"].append(f"#{above['pr']} closed: built on red #{b['pr']}")
        del st["stack"][i + 1:]
        _red(repo, gh, pol, st, b, rep, culprit_finder, notify, dry_run, now)
        break
    # 3. merge the highest green batch
    k = merge_choice(st["stack"], now, pol)
    if k is not None:
        b = st["stack"][k]
        ok, why = (True, "dry run") if dry_run else gh.merge(b["pr"], b["head"])
        if ok:
            landed = [m for x in st["stack"][: k + 1] for m in x["members"]]
            rep["merged"] = landed
            rep["state"] = "merged"
            for x in st["stack"][k + 1:]:
                if not dry_run:
                    gh.close(x["pr"], f"Rebuilt on the new main: #{b['pr']} merged under it.")
            for x in st["stack"][:k]:
                if not dry_run:
                    gh.close(x["pr"], f"Merged through #{b['pr']} (its commits are in main).")
            q = load_queue(slug)
            for m in landed:
                q["prs"].pop(str(m), None)
            if not dry_run:
                _write(home(slug) / "queue.json", q)
                journal(slug, "merged", pr=b["pr"], branch=b["branch"], members=landed, pred_s=b.get("pred_s"),
                        took_s=round(now - b.get("started", now)))
            st["stack"] = []
            st["landed"] = landed
        else:
            rep["notes"].append(f"merge of #{b['pr']} refused: {why}")
    # 4. build the next batch on top of the stack
    if others:
        rep["notes"].append(f"another dispatcher's batch is open ({others[0]}): this one only watches")
    elif len(st["stack"]) < int(pol.get("stack_depth", 3)) and not (st["stack"] and st["stack"][-1]["ci"] == "red"):
        gone = set(st.get("landed", []))                   # merged in step 3 of this tick: open_prs is older
        _build(repo, gh, pol, now, st, rep, [p for p in open_prs if p["number"] not in gone], label, builder,
               predictor, conflicts, dry_run, notify)
    return rep


def _red(repo, gh, pol, st, b, rep, culprit_finder, notify, dry_run, now):
    """A red batch -> a named culprit (from the failing tests), a re-run (infrastructure) or a CI bisect."""
    bis = b.get("bisect")
    if bis:                                               # this batch WAS a bisect probe: it answered red
        nxt = bisect_step(bis, False)
        return _after_probe(gh, pol, st, b, nxt, rep, notify, dry_run, now)
    found = culprit_finder(repo, gh, b) if culprit_finder else _find_culprit(repo, gh, b, st)
    rep["culprit"] = found
    st["excerpt"] = found.get("excerpt", "")
    if found.get("state") == "infra":
        if not b.get("rerun"):                            # G11.40: ONE automatic re-run, no model
            if not dry_run and found.get("run_id"):
                gh.rerun_failed(found["run_id"])
            b["ci"], b["rerun"] = "pending", 1
            rep["notes"].append(f"#{b['pr']} red on runner infrastructure: failed jobs re-run once, no bisect")
            return
        st["stack"].remove(b)
        if not dry_run:
            gh.close(b["pr"], "Batch CI red twice on runner infrastructure: its PRs stay queued and are rebuilt")
        rep["notes"].append(f"#{b['pr']} red twice on runner infrastructure: batch dropped, rebuilt, no model")
        return
    st["stack"].remove(b)
    if not dry_run:
        gh.close(b["pr"], "Batch CI red: " + (f"culprit #{found['pr']}" if found.get("pr") else "bisecting"))
    if found.get("state") == "culprit":
        _hold_culprit(gh, st, b, found["pr"], found.get("how", "failing tests"), rep, notify, dry_run, now)
        return
    suspects = sorted(found.get("candidates") or b["members"])   # the members that own a failing test, else all
    st["bisect"] = {"suspects": suspects, "good": [], "rounds": 0, "of": b["pr"],
                    "budget": bisect_budget(len(suspects), pol)}
    rep["notes"].append(f"#{b['pr']} red and not attributed: CI bisect of {len(suspects)} PR(s)")


def _after_probe(gh, pol, st, b, nxt, rep, notify, dry_run, now):
    st["stack"].remove(b)
    if not dry_run:
        gh.close(b["pr"], "Bisect probe red.")
    if nxt.get("culprit"):
        _hold_culprit(gh, st, b, nxt["culprit"], f"CI bisect, {nxt['rounds']} run(s)", rep, notify, dry_run, now)
        st.pop("bisect", None)
    elif nxt["rounds"] >= nxt.get("budget", 99):
        for m in nxt["suspects"]:
            st["held"][str(m)] = {"why": "bisect out of rounds: a model reads the log", "at": now}
        st.pop("bisect", None)
        rep["notes"].append(f"bisect used {nxt['rounds']} runs; suspects {nxt['suspects']} held for a model")
    else:
        st["bisect"] = nxt


def _hold_culprit(gh, st, b, pr, how, rep, notify, dry_run, now):
    st["held"][str(pr)] = {"why": f"culprit of batch #{b['pr']} ({how})", "at": now,
                           "head": (st.get("heads") or {}).get(str(pr), "")}
    rep["held"].append(pr)
    msg = (f"PR #{pr} fails inside dispatcher batch #{b['pr']} ({how}); every other PR goes on. Fix it on its branch "
           f"and push: the dispatcher takes it back when its head changes.")
    if not dry_run:
        gh.comment(pr, msg)
        gh.queue_label(pr, True, name=CULPRIT_LABEL)
        if notify:
            notify(msg)
        else:
            _notify(msg)
            _fix_job(pr, st["held"][str(pr)]["head"], msg, st.get("excerpt", ""))
        journal(gh.slug, "culprit", pr=pr, batch=b["pr"], how=how)


def _send_back(gh, st, pr, why, detail, rep, notify, now):
    st["held"][str(pr)] = {"why": why, "at": now, "head": (st.get("heads") or {}).get(str(pr), "")}
    rep["held"].append(pr)
    msg = f"PR #{pr} is back with its owner: {why}. Every other PR goes on; a new head brings it back."
    gh.comment(pr, msg + "\n\n" + detail)
    gh.queue_label(pr, True, name=CULPRIT_LABEL)
    (notify or _notify)(msg + " " + detail[:600])
    journal(gh.slug, "sent-back", pr=pr, why=why)


def _notify(msg):
    """Zero routes it to the PR's session (room + zero send); never raises."""
    from fieldkit import proc as fkproc
    try:
        fkproc.run([sys.executable, "-m", "fieldkit", "zero", "send", msg], capture_output=True, text=True,
                   timeout=60)
    except Exception:
        pass


def _fix_job(pr, head, msg, excerpt, start=None):
    """A failure proven to be the PR's own goes to a fresh small job with the log, never to the old session."""
    try:
        from ..lifecycle import costguard
        return costguard.fresh_job(f"pr{pr}-{head[:8]}", f"{msg}\nHead: {head}\n\n```\n{excerpt}\n```",
                                   "its own CI failure", start=start)
    except Exception as e:  # noqa: BLE001 - the PR comment already says what is wrong
        return {"started": False, "detail": str(e)[:200]}


def _member_files(gh, st, pr):
    """The file list _predict_rows stored for this PR (key `PR@head`); one REST call only when none is stored."""
    for key, saved in ((st or {}).get("files") or {}).items():
        if key.startswith(f"{pr}@") and isinstance(saved, dict) and saved.get("files") is not None:
            return saved["files"]
    return gh.files(pr)


def _find_culprit(repo, gh, b, st=None):
    """Failing test names -> the member whose tests they are (batch.find_culprit), else unexplained."""
    from . import batch
    runs = gh.check_runs(b["head"])
    failed = sorted((c for c in runs if (c.get("conclusion") or "").lower() in RED),
                    key=lambda c: not str(c.get("name", "")).startswith("shard"))   # shard logs name the tests
    log = []
    for c in failed[:3]:                                  # at most 3 logs: the budget, and 3 name the failing tests
        log += gh.log(c.get("id"))
    files = {m: _member_files(gh, st, m) for m in b["members"]}
    try:
        found = batch.find_culprit(log, files, repo, is_green=None)
    except Exception as e:
        return {"state": "unexplained", "why": str(e)[:200]}
    if found.get("state") == "infra":
        ids = sorted({str(c.get("details_url", "")).split("/runs/")[-1].split("/")[0] for c in failed} - {""})
        found["run_id"] = ids[0] if ids else ""
    found["excerpt"] = "\n".join(str(x)[:300] for x in log[-40:])
    return found


def _predict_rows(repo, gh, st, rows, predictor):
    h = None                                              # read once, and only for a PR with no stored prediction (109 s)
    for r in rows:
        key = f"{r['pr']}@{r['head']}"
        cached = st["files"].get(key)
        if not cached:
            files = gh.files(r["pr"])
            h = h or (None if predictor else dur.history())
            pred = (predictor or (lambda fs: dur.for_files(repo, fs, h)))(files)
            cached = {"files": files, "pred": pred}
            st["files"] = {k: v for k, v in st["files"].items() if not k.startswith(f"{r['pr']}@")}
            st["files"][key] = cached
        r.update(files=cached["files"], pred=cached["pred"], pred_s=cached["pred"]["wall_s"])
    return rows


def pairwise_conflicts(repo, members, generated=()):
    """`git merge-tree` of every pair that shares a file -> {(a, b): [files]} (real conflicts only)."""
    from . import mergeproof as mp
    out = {}
    for m in members:                                     # the heads must be here: fetch a missing one (no API call)
        if m.get("head") and mp._git(repo, "cat-file", "-e", m["head"], check=False).returncode:
            mp._git(repo, "fetch", "--quiet", "origin", f"pull/{m['pr']}/head", check=False)
    for i, a in enumerate(members):
        for c in members[i + 1:]:
            if not set(a.get("files") or []) & set(c.get("files") or []):
                continue
            r = mp._git(repo, "merge-tree", "--write-tree", "--name-only", "--no-messages", a["head"], c["head"], check=False)
            if r.returncode == 1:
                files = [f for f in r.stdout.splitlines()[1:] if f.strip() and f not in generated]
                if files:
                    out[(a["pr"], c["pr"])] = files
    return out


def _build(repo, gh, pol, now, st, rep, open_prs, label, builder, predictor, conflicts, dry_run, notify=None):
    q = load_queue(gh.slug)
    if st.get("unopened") and not dry_run:
        rep["notes"].append(f"retrying the PR of pushed batch {st['unopened']['branch']}")
        return _open(gh, st, rep, now, st["unopened"])
    if st.get("bisect"):
        bis = st["bisect"]
        byn = {p["number"]: p for p in open_prs}           # a good PR that already merged is in main: not rebuilt
        rows = [{"pr": n, "head": byn[n]["head"]["sha"], "branch": byn[n]["head"]["ref"]}
                for n in bisect_probe(bis) if n in byn]
        group, why = rows, "the bisect's PRs are all closed"
        if not rows:
            st.pop("bisect", None)
        else:                                              # a probe uses runners too (rule 8): predicted, then fitted
            rows = _predict_rows(repo, gh, st, rows, predictor)
            used = {o: sum(b.get("slots", {}).get(o, 0) for b in st["stack"] if b["ci"] == "pending") for o in dur.OSES}
            need = {o: max(r["pred"]["slots"][o] for r in rows) for o in dur.OSES}
            if not fits(need, used, pol):
                group, why = [], f"runner slots: the bisect probe needs {need} (in use {used})"
    else:
        rows = candidates(q, open_prs, st, label)
        if not rows:
            rep["notes"].append("the queue is empty")
            return
        rows = _predict_rows(repo, gh, st, rows, predictor)
        used = {o: sum(b.get("slots", {}).get(o, 0) for b in st["stack"] if b["ci"] == "pending") for o in dur.OSES}
        from . import batch
        gen = {g["path"] for g in batch.policy().get("generated") or []}
        group, why = next_batch(rows, used, pol, now, gen)
        if group:
            clash = (conflicts or (lambda ms: pairwise_conflicts(repo, ms, gen)))(group)
            later = set()
            for a, b in sorted(clash, key=lambda k: [m["pr"] for m in group].index(k[1])):
                if a not in later:                          # a PR that waits itself blocks nobody
                    later.add(b)
            for (a, b), files in clash.items():
                if a in later:
                    continue
                rep["notes"].append(f"#{b} conflicts with #{a} on {', '.join(files[:3])}: serialized after #{a}")
            group = [m for m in group if m["pr"] not in later]
    if not group:
        rep["notes"].append(why or "nothing to build")
        return
    ok, why = gh.budget.allow_ci_run() if getattr(gh, "budget", None) else (True, "")
    if not ok:
        rep["notes"].append(why)
        return
    base = st["stack"][-1]["branch"] if st["stack"] else "main"
    pred = max((r.get("pred_s", 0) for r in group), default=0)
    slots = {o: max((r.get("pred", {}).get("slots", {}).get(o, 0) for r in group), default=0) for o in dur.OSES}
    rep["plan"] = {"base": base, "members": [m["pr"] for m in group], "pred_s": pred, "slots": slots}
    if dry_run:
        rep["state"] = "planned"
        return
    from . import batch
    n_in = len(st["stack"]) + 1
    name = pol.get("branch", "night/dispatch-{stamp}-{n}").format(stamp=batch.stamp(now), n=n_in)
    members = [{"pr": m["pr"], "branch": m["branch"], "head": m["head"]} for m in group]

    def push(work, _base):
        from .ship import push as ship_push
        return ship_push(work, "main")
    b = (builder or batch.build)(repo, members, base=base, name=name, push=push)
    for x in b.get("left", []):
        rep["notes"].append(f"#{x.get('pr')} left out: {x.get('why')}")
        if x.get("gaps"):
            _send_back(gh, st, x["pr"], "not built in (docs/INTEGRATION.md)",
                       "It fails the integration check, so it joins no batch. Run `fk integrate` on its branch:\n\n```\n"
                       + "\n".join(x["gaps"][:60]) + "\n```", rep, notify, now)
        elif x.get("alone") and x.get("files") and base == "main":
            _send_back(gh, st, x["pr"], "conflicts with main in " + ", ".join(x["files"][:3]),
                       "It conflicts with main itself. Merge origin/main into its branch (`fieldkit ship update`).",
                       rep, notify, now)
    if not b.get("ok"):
        rep.update(ok=False, state=b.get("state", "build-failed"), error=b.get("error"))
        return
    joined = [m["pr"] for m in b["members"]]
    pending = {"branch": b["branch"], "head": b["head"], "members": joined, "base": base, "pred_s": pred,
               "slots": slots, "tries": 0}
    if st.get("bisect"):
        pending["bisect"] = st["bisect"]
    _open(gh, st, rep, now, pending)


def _open(gh, st, rep, now, pending):
    """Open the PR of a pushed batch branch. A GitHub error keeps it as st["unopened"]; the next tick retries the
    same branch (never a second build of the same PRs), and gives it up after 3 tries."""
    body = ("Dispatcher batch (fieldkit dispatch, plan G11.31). Built on `" + pending["base"] + "`.\n\n" +
            "\n".join(f"- #{m}" for m in pending["members"]) +
            f"\n\nPredicted CI: {pending['pred_s'] / 60:.1f} min. Only the dispatcher merges this.")
    n, err = gh.create_pr(pending["branch"], f"dispatch {pending['branch'].split('/')[-1]}: "
                                             f"{len(pending['members'])} PRs", body)
    if not n:
        pending["tries"] = pending.get("tries", 0) + 1
        if pending["tries"] >= 3:
            st.pop("unopened", None)
            journal(gh.slug, "unopened-dropped", branch=pending["branch"], error=err)
        else:
            st["unopened"] = pending
        rep.update(ok=False, state="pr-failed", error=err)
        return
    st.pop("unopened", None)
    gh.budget.spend_ci_run() if getattr(gh, "budget", None) else None
    entry = {"pr": n, "branch": pending["branch"], "head": pending["head"], "members": pending["members"],
             "base": pending["base"], "ci": "pending", "started": now, "pred_s": pending["pred_s"],
             "slots": pending["slots"]}
    if pending.get("bisect"):
        entry["bisect"] = pending["bisect"]
    st["stack"].append(entry)
    rep.update(state="built", built=entry)
    journal(gh.slug, "built", **{k: v for k, v in entry.items() if k != "bisect"})


# -- live switch, routing from ship, the keeper's detached start ------------------------------------------------------
def live(slug, pol=None):
    """True when this repository's merges go through the dispatcher (dispatch.yaml live_repos, fnmatch patterns)."""
    import fnmatch
    if os.environ.get("FIELDKIT_DISPATCH_OFF"):
        return False
    pats = (pol or policy()).get("live_repos") or []
    return bool(slug) and any(fnmatch.fnmatch(slug.lower(), str(x).lower()) for x in pats)


def route(repo, pr, gh=None):
    """`ship push --auto` and `ship ci-wait --merge` call this instead of merging: queue the PR, never merge it."""
    try:
        gh = gh or GH(repo)
        if getattr(gh, "budget", None) is None:
            gh.budget = Budget(gh.slug)
        r = enqueue(gh.slug, [pr], gh)
        return dict(r, queued=True, next=f"queued for the dispatcher (fk dispatch status {pr}); keep working")
    except Exception as e:  # noqa: BLE001 - the push stands; the queue file is written before any GitHub call
        return {"ok": False, "queued": False, "error": f"{type(e).__name__}: {str(e)[:160]}",
                "next": f"run `fk enqueue {pr}`"}


def release_queue(repo, slug, labelled=(), run=None, gh=None, parked=None):
    """G11.45: the dispatcher is off for this repository, so a PR left in its queue would wait forever. Each one gets
    GitHub's auto-merge (only where both OS checks are required) and leaves the queue. -> {"ok", "released"} or None."""
    prs = sorted({int(n) for n in load_queue(slug)["prs"]} | {int(n) for n in labelled})
    if not prs:
        return None                                      # nothing left: no API call
    from fieldkit import proc as fkproc
    from . import ship, strikes
    run, parked = run or fkproc.run, parked or strikes.parked_for
    held = _read(home(slug) / "state.json", {}).get("held") or {}
    done, gone = [], []
    for n in prs:
        ok, out, _ = ship._gh(run, repo, "pr", "view", str(n), "--json",
                              "state,isDraft,headRefOid,headRefName,baseRefName")
        try:
            p = json.loads(out) if ok else None
        except ValueError:
            p = None
        if not p:
            continue                                     # unreadable: the next pass tries again
        if p.get("state") != "OPEN":
            gone.append(n)
            continue
        if p.get("isDraft") or parked(p.get("headRefName") or ""):
            continue
        h = held.get(str(n))
        if h and h.get("head") in ("", None, p.get("headRefOid")):
            continue                                     # it broke a batch at this head: a new head releases it
        missing, _ = ship.unrequired(run, repo, p.get("baseRefName") or "main")
        if missing is None or missing:
            continue                                     # auto-merge there would merge before CI: stays open
        ok, _, _ = ship._gh(run, repo, "pr", "merge", str(n), "--auto", "--merge", "--match-head-commit", p["headRefOid"])
        if ok:
            done.append(n)
    if done or gone:
        try:
            dequeue(slug, done + gone, gh or GH(repo))
        except Exception as e:  # noqa: BLE001 - auto-merge is on; the label goes at a later pass
            journal(slug, "release-label-failed", error=f"{type(e).__name__}: {str(e)[:120]}")
    return {"ok": True, "released": done} if done else None


def start_detached(repo, spawn=None, slug=None, now=None):
    """The keeper runs one tick in the background. None is started while a live one holds the lock; one past its wall
    clock is stopped by the new tick as it takes the lock over."""
    import subprocess
    from fieldkit import proc as fkproc
    argv = [sys.executable, "-m", "fieldkit", "dispatch", "tick", "--repo", str(repo)]
    try:
        if spawn is None and slug and not live(slug):
            return {"ok": True, "skipped": True, "off": True}   # the dispatcher is off: nothing starts a tick
        h = holder(slug, now or time.time(), wall_s()) if slug else None
        if h and not h["stale"]:
            return {"ok": True, "skipped": True, "pid": h["pid"]}
        if spawn:
            return {"ok": True, "pid": spawn(argv)}
        kw = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "cwd": str(repo)}
        if os.name == "nt":
            kw["creationflags"] = fkproc.BACKGROUND
        else:
            kw["start_new_session"] = True
        return {"ok": True, "pid": fkproc.Popen(argv, **kw).pid}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {str(e)[:120]}"}


# -- the board: what every session reads instead of GitHub -------------------------------------------------------------
def write_board(slug, st, rep, gh=None, pol=None):
    q = load_queue(slug)
    b = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "repo": slug,
         "queue": sorted(int(k) for k in q["prs"]), "stack": st.get("stack", []), "held": st.get("held", {}),
         "bisect": st.get("bisect"), "last": {k: rep.get(k) for k in ("state", "merged", "held", "notes", "error", "plan")},
         "budget": gh.budget.view() if gh is not None and getattr(gh, "budget", None) else {}}
    _write(home(slug) / "board.json", b)
    return b


def status(slug, pr=None):
    b = _read(home(slug) / "board.json", {})
    if pr is None:
        age = throughput.merge_age_min(slug)
        return b if age is None else dict(b, last_merge_min=age)   # nothing known: an empty board stays {}
    pr = int(pr)
    where = "not queued"
    if pr in b.get("queue", []):
        where = "queued"
    for x in b.get("stack", []):
        if pr in x["members"]:
            where = f"in batch #{x['pr']} ({x['ci']})"
    if str(pr) in (b.get("held") or {}):
        where = "held: " + b["held"][str(pr)]["why"]
    return {"pr": pr, "where": where, "at": b.get("at")}


def lines(d):
    if "where" in d:
        return [f"PR #{d['pr']}: {d['where']} (board {d.get('at') or 'never written'})"]
    out = [f"board {d.get('at', 'never written')}: queue {d.get('queue', [])}"]
    age = d.get("last_merge_min")
    out.append("  last merge " + ("not seen yet" if age is None else f"{age} min ago"))
    for x in d.get("stack", []):
        out.append(f"  batch #{x['pr']} {x['ci']}: {x['members']} on {x['base']}, predicted {x.get('pred_s', 0) / 60:.1f} min")
    for k, v in (d.get("held") or {}).items():
        out.append(f"  held #{k}: {v['why']}")
    last = d.get("last") or {}
    for n in last.get("notes") or []:
        out.append(f"  - {n}")
    bud = d.get("budget") or {}
    if bud:
        out.append(f"  budget this hour: REST {bud.get('rest', 0)}/{bud.get('rest_cap')}, CI token {bud.get('ci_calls', 0)}/{bud.get('ci_cap')}")
    return out


def enqueue_main(argv=None, prog="fieldkit enqueue"):
    """`fk enqueue PR [PR ...]`: the short door for sessions."""
    ap = argparse.ArgumentParser(prog=prog, description="queue PR(s) for the merge dispatcher and keep working")
    ap.add_argument("prs", nargs="+", help="PR number(s)")      # str here, so `enqueue x --help` still helps
    ap.add_argument("--repo", default=".")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    bad = [x for x in a.prs if not str(x).isdigit()]
    if bad:
        ap.error(f"PR numbers only, not {', '.join(bad)}")
    return main(["enqueue", *a.prs, "--repo", a.repo] + (["--json"] if a.json else []))


def main(argv=None, prog="fieldkit dispatch"):
    ap = argparse.ArgumentParser(prog=prog, description=__doc__.split("\n")[0])
    ap.add_argument("action", nargs="?", default="status", choices=["status", "plan", "tick", "enqueue", "dequeue"])
    ap.add_argument("prs", nargs="*", type=int)
    ap.add_argument("--repo", default=".")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    from ..core import sync
    slug = sync._slug(a.repo)
    if not slug:
        print("not a GitHub clone: run it inside the repository", file=sys.stderr)
        return 2
    if a.action in ("enqueue", "tick", "plan"):
        sweep_overdue(slug)                                     # a tick that outlived its watchdog is stopped, not left to burn CPU
    if a.action in ("enqueue", "tick", "plan") and not live(slug) and not os.environ.get("FIELDKIT_DISPATCH_OFF"):
        # G11.45: `fk dispatch` points to the new path; what is still queued is handed to GitHub's auto-merge
        r = (None if a.action == "plan" else
             release_queue(a.repo, slug, labelled=a.prs if a.action == "enqueue" else ())) or {"released": []}
        print(json.dumps(dict(r, off=True), sort_keys=True) if a.json else
              f"the dispatcher is off for {slug}: GitHub merges by itself when the checks are green"
              + (f"; auto-merge now on for {r['released']}" if r["released"] else ""))
        print("NEXT: fieldkit ship push --auto (fk push) on the branch; fk gh-doctor checks the repository settings")
        return 0
    if a.action == "status":
        d = status(slug, a.prs[0] if a.prs else None)
        print(json.dumps(d, sort_keys=True) if a.json else "\n".join(lines(d)))
        print("NEXT: fk enqueue PR to queue one; the keeper runs fk dispatch tick" if live(slug) else
              "NEXT: the dispatcher is off (GitHub merges on green): fieldkit ship push --auto (fk push)")
        return 0
    if a.action in ("enqueue", "dequeue"):
        if not a.prs:
            print(f"{a.action}: name the PR number(s)", file=sys.stderr)
            return 2
        gh = GH(a.repo)
        gh.budget = Budget(slug)
        r = (enqueue if a.action == "enqueue" else dequeue)(slug, a.prs, gh)
        print(json.dumps(r, sort_keys=True) if a.json else
              f"{a.action}d: {r.get('added', r.get('removed'))}; queue {r.get('queued', '')}".rstrip("; queue "))
        print("NEXT: keep working; fk dispatch status PR says where it is (the dispatcher merges it)")
        return 0
    timer = arm_watchdog(slug, wall_s()) if a.action == "tick" else None
    try:
        r = tick(a.repo, dry_run=(a.action == "plan"))
    finally:
        if timer:
            from fieldkit import proc as fkproc
            timer.cancel()
            fkproc.set_deadline(None)
    print(json.dumps(r, sort_keys=True, default=str) if a.json else "\n".join(
        [f"dispatch {a.action}: {r['state']}" + (f" ({r.get('error')})" if r.get("error") else "")] +
        ([f"  plan: {r['plan']}"] if r.get("plan") else []) + [f"  - {n}" for n in r.get("notes", [])]))
    print("NEXT: " + (r.get("next") or "fk dispatch status"))
    return 0 if r.get("ok") else 3


if __name__ == "__main__":
    sys.exit(main())
