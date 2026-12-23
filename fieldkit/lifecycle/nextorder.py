"""fieldkit next-order: no worker sits idle with work left (plan G11.42, owner 2026-12-11 06:25).

    fk next [--session ID] [--cwd DIR] [--json]   what this session's next order is (exit 3 = an order, 0 = nothing)
    fieldkit next-order leases [--json]           who holds which plan row or orphaned order, and until when
    fieldkit next-order release KEY [--why W]     give a row back (PARKED, wrong row, done elsewhere)
    fieldkit next-order pool SESSION              let this session take plan rows (a brief line `PLAN ROWS: pool` too)
    fieldkit next-order free [--json]             worker sessions that stopped with nothing left: free to archive
    fieldkit next-order --stop-hook [--agent A]   the Stop hook (Claude Code: run from `fieldkit rotate --stop-hook`)

Why: a session works only during a turn. Room notes and Zero's orders reach it at its next tool call, and an idle
session makes none. The per-session `ci-wait` used to wake it; the single dispatcher (G11.31) replaced that and nothing
took its place, so 14 sessions ended "PR queued, nothing left in progress" and never heard again.

The fix is a standing order read at the end of every worker turn. When a worker tries to stop, this looks on disk, in
the order of nextorder.yaml `sources`:

  1. own_pr        its own PR held by the dispatcher (or an event the dispatcher sent it: prwake.py): fix that first;
  2. zero_order    an order from Zero addressed to it and not acknowledged;
  3. orphan_order  an open order of a session that was archived before it finished (orders live on disk, not in a
                   session's memory): taken with a lease;
  4. plan_row      POOL sessions only (nextorder.yaml `pool`): the oldest open plan row (P53, then HARNESS-PLAN)
                   nobody holds and no open PR names, taken with a lease, so no two sessions do one row;
  5. nothing left  the stop happens, and the session is listed as free to archive.

A session is SCOPED to its own job unless it is in the pool: a one-job or test session is never offered a plan row
(2026-12-11: such sessions were leased row after row, one wasted turn each). After ONE release a session is offered
neither a row nor an orphaned order for the rest of its life.

Brakes: Zero and the owner's own chats are exempt (only a WORKER, nextorder.yaml `worker`, is held back); at most
`max_per_hour` orders per session per hour; no new order past `usd_line`. Every agent through the `adapters` table.
State: ~/.fieldkit/nextorder/ (leases/, sessions/, orders/, free.json, journal.jsonl). Same on Windows and Linux.
"""
import argparse
import contextlib
import json
import os
import re
import socket
import sys
import time
from pathlib import Path
from .roles import kept

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
POLICY = HERE / "nextorder.yaml"
TAG = "NEXT ORDER (fieldkit next-order, G11.42)"


def load(path=None):
    import yaml
    return yaml.safe_load(Path(path or POLICY).read_text(encoding="utf-8")) or {}


def policy(path=None):
    return load(path).get("nextorder") or {}


def home():
    return Path(os.environ.get("FIELDKIT_NEXTORDER_HOME") or Path.home() / ".fieldkit" / "nextorder")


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
    os.replace(tmp, p)


def log(kind, **kw):
    """One line in journal.jsonl: every order given, lease taken or taken over, brake and free mark."""
    p = home() / "journal.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    row = dict(kw, kind=kind, at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    with p.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row, sort_keys=True) + "\n")
    return row


def _safe(key):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", str(key))[:120]


# -- leases: one holder per plan row or orphaned order ------------------------------------------------------------------
@contextlib.contextmanager
def _locked(name="leases", wait_s=5.0):
    """A cross-process lock file (O_EXCL) with the holder's PID; it is broken only when that process is gone."""
    from .jobpid import lock_left
    p = home() / f".{name}.lock"
    p.parent.mkdir(parents=True, exist_ok=True)
    end = time.time() + wait_s
    while True:
        try:
            fd = os.open(str(p), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            break
        except FileExistsError:
            with contextlib.suppress(OSError):
                if lock_left(p):
                    p.unlink()
                    continue
            if time.time() > end:
                raise TimeoutError(f"lock {p} held")
            time.sleep(0.05)
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            p.unlink()


def _lease_file(key):
    return home() / "leases" / (_safe(key) + ".json")


def lease_live(rec, now, pol, gone=frozenset(), live=frozenset()):
    """A lease holds while its holder stopped (or took it) within lease_min and its session is not archived.
    Past lease_min it still holds while the holder's session is alive (`live`: the names in the peers register,
    peers.sessions): a clock alone never frees a row whose holder works (G14.47)."""
    if not rec:
        return False
    sid = str(rec.get("session") or "")
    if any(g and (g == sid or g.startswith(sid[:8])) for g in gone):
        return False
    if now - float(rec.get("beat") or 0) < float(pol.get("lease_min", 180)) * 60:
        return True
    return any(x and str(x).lower() in live for x in (rec.get("station"), sid))


def leases():
    out = []
    for f in sorted((home() / "leases").glob("*.json")):
        rec = _read(f, None)
        if isinstance(rec, dict):
            out.append(rec)
    return out


def _override(why, session):
    """A stuck lease is a workflow gate: `fieldkit override next-order --why ...` takes it over once (logged, one
    repair; fieldkit/autopilot/override.py). Never raises."""
    try:
        from ..autopilot import override
        return bool(override.allows("next-order", why, session=session or ""))
    except Exception:  # noqa: BLE001
        return False


def take(key, session, now, pol, what="", gone=frozenset(), live=frozenset(), station=""):
    """-> (ok, why). The same holder renews; another live holder refuses; a stale lease is taken over (logged)."""
    with _locked():
        f = _lease_file(key)
        cur = _read(f, None)
        if cur and cur.get("session") != session and lease_live(cur, now, pol, gone, live):
            why = f"{key} is held by {str(cur.get('session'))[:8]} since {cur.get('since_h', '?')}"
            if not _override(why, session):
                return False, why
        if cur and cur.get("session") != session:
            log("takeover", key=key, session=session, from_session=cur.get("session"), beat=cur.get("beat"))
        rec = {"key": key, "session": session, "what": what[:300], "host": socket.gethostname(), "station": station or "",
               "since": (cur or {}).get("since", now) if (cur or {}).get("session") == session else now, "beat": now}
        rec["since_h"] = time.strftime("%Y-%m-%d %H:%M", time.localtime(rec["since"]))
        _write(f, rec)
        if not cur or cur.get("session") != session:
            log("lease", key=key, session=session, what=what[:120])
        return True, ""


def release(key, session=None, why=""):
    """-> True when a lease was given back. Only its holder (or a caller naming none: a person) releases it."""
    with _locked():
        f = _lease_file(key)
        cur = _read(f, None)
        if not cur or (session and cur.get("session") != session):
            return False
        with contextlib.suppress(OSError):
            f.unlink()
        log("release", key=key, session=cur.get("session"), why=why[:200])
        gave = _read(home() / "given_back.json", {})        # never offered back to the session that gave it back
        mine = [k for k in gave.get(cur.get("session"), []) if k != key][-199:]
        gave[cur.get("session")] = mine + [key]
        _write(home() / "given_back.json", gave)
        return True


def given_back(session):
    """-> the keys this session gave back: the Stop hook never offers them to it again (unhobbling item 9)."""
    return set(_read(home() / "given_back.json", {}).get(session, []))


def in_pool(session, facts, pol, env=None):
    """True only for a session meant to take plan rows: its brief says so (nextorder.yaml `pool`), or it was marked by
    `fieldkit next-order pool SESSION`. A `never` line in the brief wins. Everything else is scoped to its own job."""
    pool = pol.get("pool") or {}
    first = facts.get("task") or ""
    if any(re.search(p, first, re.I | re.M) for p in pool.get("never") or []):
        return False
    if (home() / "pool" / _safe(session[:8])).is_file():
        return True
    env = os.environ if env is None else env
    if any(env.get(k) for k in pool.get("env") or []):
        return True
    return any(re.search(p, first, re.I | re.M) for p in pool.get("first_message") or [])


def held_by(session, now, pol, gone=frozenset(), live=frozenset()):
    return [r for r in leases() if r.get("session") == session and lease_live(r, now, pol, gone, live)]


def renew(session, now):
    """The holder stopped again: each of its leases gets a fresh beat (it is still on the job)."""
    with contextlib.suppress(Exception), _locked():
        for r in leases():
            if r.get("session") == session:
                r["beat"] = now
                _write(_lease_file(r["key"]), r)


# -- disk orders (prwake writes them for a PR's owner) ------------------------------------------------------------------
def orders_file(station):
    return home() / "orders" / (_safe(station) + ".json")


def add_order(station, key, text, now=None):
    """An order for a station, kept on disk until a stop of that station delivers it. Deduplicated by key."""
    with _locked("orders"):
        f = orders_file(station)
        d = _read(f, {})
        if key in d:
            return False
        d[key] = {"text": kept(text, 1000), "at": now or time.time(), "delivered": 0}
        _write(f, d)
        return True


def pending_orders(station):
    return [(k, v) for k, v in sorted(_read(orders_file(station), {}).items(), key=lambda kv: kv[1].get("at", 0))
            if not v.get("delivered")]


def mark_delivered(station, key, now):
    with contextlib.suppress(Exception), _locked("orders"):
        f = orders_file(station)
        d = _read(f, {})
        if key in d:
            d[key]["delivered"] = now
            _write(f, d)


# -- the ports: everything read from outside, replaceable in tests ------------------------------------------------------
class Ports:
    def __init__(self, cwd=None):
        self.cwd = cwd

    def facts(self, transcript):
        """-> {prs: {numbers it pushed}, usd, task (its first user message)} from the transcript meter."""
        try:
            from ..tokens import rotate, session_cost as sc
            a, p = sc.resolve(str(transcript), [sc.ClaudeCode(), sc.Antigravity()])
            if a is None:
                return {"prs": set(), "usd": 0.0, "task": ""}
            m = rotate.measure(a, p)
            prs = {int(x) for u in m.get("pushed_prs") or [] for x in re.findall(r"/pull/(\d+)", u)}
            return {"prs": prs, "usd": float(m.get("usd") or 0), "task": m.get("task") or "",
                    "usd_at_most": float(m.get("usd_at_most") or m.get("usd") or 0)}
        except Exception:  # noqa: BLE001 - an unreadable transcript: no PRs, no spend, no task
            return {"prs": set(), "usd": 0.0, "task": ""}

    def station(self, session_id):
        from ..zero import net
        return net.hook_station(session_id)

    def stations(self):
        from ..zero import net
        return net.load_stations().get("stations") or {}

    def zero(self):
        from ..zero import net
        return net.zero_of(net.load_net()) or ""

    def is_zero(self, session_id, transcript):
        from ..tokens import rotate_stop
        from . import readrun
        return rotate_stop.permanent_zero(Path(transcript or "").stem) or readrun.is_zero(session_id)

    def holds(self):
        """-> {pr: {why, at, slug}} from every dispatcher state on this computer (it never asks GitHub)."""
        out = {}
        try:
            from ..method import duration as dur
            for st in Path(dur.ledger_dir()).glob("*/state.json"):
                for pr, h in (_read(st, {}).get("held") or {}).items():
                    with contextlib.suppress(ValueError, TypeError):
                        out[int(pr)] = dict(h, slug=st.parent.name)
        except Exception:  # noqa: BLE001
            pass
        return out

    def unread_from_zero(self, me, zero):
        """-> [entry] Zero sent to this station (or its session) that it never acknowledged (the last 1 MB of the log)."""
        if not zero or not me:
            return []
        from ..zero import net
        start = max(0, net.log_size() - 1048576)
        log = [e for _, e in net.entries(start)]                    # one read and parse of the 1 MB, not two
        items = [e for e in log if e.get("kind") == "msg" and e.get("from") == zero
                 and e.get("to") in (me, me.rsplit("@", 1)[0])]
        if not items:
            return []
        acked = {e.get("ref") for e in log if e.get("kind") == "ack" and e.get("from") == me}
        return [e for e in items if e.get("id") not in acked]

    def live(self):
        """-> lowercase names of the sessions alive on this computer (the peers register)."""
        from ..peers import peers
        return {e["name"].lower() for e in peers.sessions()}

    def gone(self):
        from ..tokens import rotate
        return rotate.archived_ids()

    def plan_text(self, rel):
        if rel == MASTER:
            return master_text(self.cwd if self.cwd and (Path(self.cwd) / "docs/plan/rows").is_dir() else ROOT)
        base = Path(self.cwd) if self.cwd and (Path(self.cwd) / rel).is_file() else ROOT
        from .. import planrows
        return planrows.plan_text(rel, base)

    def open_pr_text(self):
        """-> {pr: title + branch} of the open PRs, as the keeper's last pass saw them (save_open_prs). The Stop hook
        starts no program (hog churn budget: Stop 0), so it never asks GitHub itself."""
        return {int(k): v for k, v in (_read(home() / "open-prs.json", {}).get("prs") or {}).items()}


MASTER = "master"                  # nextorder.yaml plans: the one master plan (fk master), never a retired list


def master_text(root):
    """The master plan as one table: every row once, its own row file's state, an alias id never offered again. The
    action plan first, then the master table, then the rows that live only in their own file."""
    from .. import masterplan, planrows
    sig = _master_sig(root, masterplan, planrows)
    keep = home() / "master-text.json"
    got = _read(keep, {})
    if sig and got.get("sig") == sig and got.get("root") == str(root) and isinstance(got.get("text"), str):
        return got["text"]                                 # no plan file or row file changed: nothing is read or parsed again
    text = _master_build(root, masterplan, planrows)
    if sig:
        with contextlib.suppress(OSError):
            _write(keep, {"sig": sig, "root": str(root), "text": text})
    return text


def _master_sig(root, masterplan, planrows):
    """A hash of the name, size and time of every file the master text is built from; reads no file body. '' = cannot say."""
    import hashlib
    h = hashlib.sha256()
    try:
        files = [Path(root) / rel for rel in masterplan.PLAN_FILES]
        for d in (planrows.private_dir(root), Path(root) / planrows.FOLDER):
            files += sorted(d.glob("*.md"))
        for f in files:
            try:
                st = f.stat()
            except OSError:
                h.update(f"{f}:-\n".encode())
                continue
            h.update(f"{f}:{st.st_size}:{st.st_mtime_ns}\n".encode())
    except OSError:
        return ""
    return h.hexdigest()


def _master_build(root, masterplan, planrows):
    rank = {planrows.DEFAULT: 0, "docs/HARNESS-PLAN.md": 1}
    rows = sorted(masterplan.entries(root).items(), key=lambda kv: rank.get(kv[1]["plan"], 2))
    out = ["| Step | What | State |", "|---|---|---|"]
    for ident, r in rows:
        out.append(f"| {ident} | {' '.join(r['text'].split()).replace('|', '/')} | {r['state'].replace('|', '/')} |")
    return "\n".join(out) + "\n"


def save_open_prs(prs, now=None):
    """The keeper's open-PR list (number, title, headRefName, body if any) for the hook: a row an open PR names is
    nobody's next job. Called once per keeper pass with what it already read; no extra GitHub call."""
    rows = {int(x["number"]): f"{x.get('title', '')} {x.get('headRefName', '')} {(x.get('body') or '')[:4000]}"
            for x in prs or [] if isinstance(x, dict) and x.get("number")}
    _write(home() / "open-prs.json", {"at": now or time.time(), "prs": rows})
    return len(rows)


# -- who is a worker ----------------------------------------------------------------------------------------------------
def role(session_id, transcript, facts, ports, pol, env=None):
    """-> "zero", "worker" or "owner". Only a worker is ever held back; the owner's own chats and Zero never are."""
    env = os.environ if env is None else env
    try:
        if ports.is_zero(session_id, transcript):
            return "zero"
    except Exception:  # noqa: BLE001 - unknown seat: not held back either way below unless a worker mark says so
        pass
    w = pol.get("worker") or {}
    if any(env.get(k) for k in w.get("env") or []):
        return "worker"
    if w.get("station_order", True):
        with contextlib.suppress(Exception):
            if (ports.stations().get(ports.station(session_id)) or {}).get("order"):
                return "worker"
    first = facts.get("task") or ""
    if any(re.search(p, first, re.I | re.M) for p in w.get("first_message") or []):
        return "worker"
    if (home() / "workers" / _safe(session_id[:8])).is_file():
        return "worker"                                    # marked by `fieldkit next-order worker SESSION`
    if in_pool(session_id, facts, pol, env):
        return "worker"
    return "owner"


# -- the sources --------------------------------------------------------------------------------------------------------
def src_own_pr(ctx):
    for key, o in pending_orders(ctx["station"]):
        return {"kind": "own_pr", "key": key, "text": o["text"], "deliver": (ctx["station"], key)}
    holds = ctx["ports"].holds()
    for pr in sorted(ctx["facts"]["prs"]):
        h = holds.get(pr)
        if h:
            return {"kind": "own_pr", "key": f"held:{pr}:{h.get('at')}",
                    "text": (f"your PR #{pr} is HELD by the dispatcher: {h.get('why', '?')}. Fix it on its branch and "
                             "push; the dispatcher takes it back when its head changes. Read why: `fk dispatch status "
                             f"{pr}`.")}
    return None


def src_zero_order(ctx):
    pol, st = ctx["pol"], ctx["sess"]
    for e in ctx["ports"].unread_from_zero(ctx["station"], ctx["zero"]):
        n = st.setdefault("zero_given", {}).get(e["id"], 0)
        if n >= int(pol.get("zero_order_redeliver", 1)):
            continue
        st["zero_given"][e["id"]] = n + 1
        return {"kind": "zero_order", "key": e["id"],
                "text": (f"Zero's order {e['id']} is unread: {kept(e.get('text', ''), 1000)} -- do it, then "
                         f"`fieldkit net ack {e['id']}` and report with `fieldkit zero send`.")}
    return None


def src_orphan_order(ctx):
    gone = ctx["gone"]
    for station, rec in sorted(ctx["ports"].stations().items()):
        o = rec.get("order") or {}
        if not o or o.get("closed") or (rec.get("report") or {}).get("status") == "done" or station == ctx["station"]:
            continue
        sid8 = station.split(":", 1)[-1].split("@", 1)[0]
        if not any(g.startswith(sid8) for g in gone if g):
            continue                                       # its session lives: the order is still its own
        key = f"order:{o.get('id')}"
        ok, _ = take(key, ctx["session"], ctx["now"], ctx["pol"], what=str(o.get("objective", "")), gone=gone, live=ctx["live"], station=ctx["station"] or "")
        if ok:
            return {"kind": "orphan_order", "key": key,
                    "text": (f"order {o.get('id')} of archived station {station} was never finished; you hold it now: "
                             f"{kept(o.get('objective', ''), 500)}. Its last report: "
                             f"{kept((rec.get('report') or {}).get('text', '(none)'), 500)}. Finish it and report to Zero "
                             "with `fieldkit zero send`.")}
    return None


def plan_rows(text):
    """-> [(id, row text, status)] of every plan table whose last header is State or Status, in file order."""
    from .. import plan_progress as pp
    lines, out, inside = text.splitlines(), [], False
    for k, line in enumerate(lines):
        if not line.startswith("|"):
            inside = False
            continue
        if k + 1 < len(lines) and pp.SEPARATOR.match(lines[k + 1]):
            inside = pp._cells(line)[-1].lower() in ("state", "status")
            continue
        if not inside or pp.SEPARATOR.match(line):
            continue
        c = pp._cells(line)
        ident = c[0].strip("*` ")
        if len(c) > 1 and pp.ROW_ID.match(ident):
            out.append((ident, " | ".join(c[1:-1]), c[-1]))
    return out


RANGE = re.compile(r"(?<![\w.])([A-Z]{1,2}\d+(?:\.\d+)*)\s*(?:-|–|\.\.|to)\s*([A-Z]{1,2}\d+(?:\.\d+)*)(?![\w])")


def _split(ident):
    m = re.match(r"([A-Z]{1,2})(\d+(?:\.\d+)*)$", ident)
    return (m.group(1), [int(x) for x in m.group(2).split(".")]) if m else (None, [])


def named(ident, text):
    """True when an open PR's text names this row, alone (G11.42) or inside a range (B1.3-B1.5, C1-C5)."""
    if re.search(r"(?<![\w.])" + re.escape(ident) + r"(?![\w]|\.\d)", text):
        return True
    pre, num = _split(ident)
    for lo, hi in RANGE.findall(text):
        (p1, a), (p2, b) = _split(lo), _split(hi)
        if pre == p1 == p2 and len(a) == len(b) == len(num) and a[:-1] == b[:-1] == num[:-1] and a[-1] <= num[-1] <= b[-1]:
            return True
    return False


def free_row(rows, held, in_flight, skip):
    """Pure: the first open row not skipped by its status, not leased and not named by an open PR."""
    from .. import plan_progress as pp
    for ident, text, status in rows:
        if pp.kind(status) != "open":
            continue
        up = status.upper()
        if any(w in up for w in skip):
            continue
        if ident in held:
            continue
        if any(named(ident, t) for t in in_flight.values()):
            continue
        return ident, text, status
    return None


def src_plan_row(ctx):
    pol, ports, now = ctx["pol"], ctx["ports"], ctx["now"]
    mine = [r for r in held_by(ctx["session"], now, pol, ctx["gone"], ctx["live"]) if str(r["key"]).startswith("row:")]
    if len(mine) >= int(pol.get("rows_in_hand", 2)):
        return None
    held = {str(r["key"])[4:] for r in leases() if str(r["key"]).startswith("row:") and lease_live(r, now, pol, ctx["gone"], ctx["live"])}
    in_flight = ports.open_pr_text()
    skip = [s.upper() for s in pol.get("skip_status") or []]
    for rel in pol.get("plans") or []:
        rows = plan_rows(ports.plan_text(rel))
        tried = set()
        while True:
            hit = free_row(rows, held | tried, in_flight, skip)
            if not hit:
                break
            ident, text, status = hit
            ok, _ = take(f"row:{ident}", ctx["session"], now, pol, what=f"{rel}: {text}", gone=ctx["gone"], live=ctx["live"], station=ctx["station"] or "")
            if ok:
                return {"kind": "plan_row", "key": f"row:{ident}",
                        "text": (f"the oldest free plan row is {ident} ({rel}, status {status[:60]}): {text[:900]}. "
                                 f"You hold its lease; nobody else gets it. Work it to a merged PR (`fieldkit ship push "
                                 f"--auto`) and mark it DONE (`fieldkit plan row {ident} --state \"DONE (PR #N)\"`), or give it back with the reason: `python -m "
                                 f"fieldkit.lifecycle.nextorder release row:{ident} --why WHY`.")}
            tried.add(ident)
    return None


SOURCES = {"own_pr": src_own_pr, "zero_order": src_zero_order, "orphan_order": src_orphan_order,
           "plan_row": src_plan_row}


# -- the decision -------------------------------------------------------------------------------------------------------
def _sess_file(session):
    return home() / "sessions" / (_safe(session[:36]) + ".json")


def mark_free(session, station, now, why):
    with contextlib.suppress(Exception), _locked("free"):
        d = _read(home() / "free.json", {})
        if session not in d:
            log("free", session=session, why=why)
        d[session] = {"station": station, "at": now, "why": why}
        _write(home() / "free.json", d)


def _unfree(session):
    with contextlib.suppress(Exception), _locked("free"):
        d = _read(home() / "free.json", {})
        if d.pop(session, None) is not None:
            _write(home() / "free.json", d)


def decide(session_id, transcript="", cwd=None, now=None, ports=None, pol=None, env=None, give=True):
    """-> {"action": exempt|order|brake|stop, "kind", "key", "text", "why"}. `give` False: say, take nothing."""
    pol = pol or policy()
    now = time.time() if now is None else now
    ports = ports or Ports(cwd)
    facts = ports.facts(transcript) if transcript else {"prs": set(), "usd": 0.0, "task": ""}
    r = role(session_id, transcript, facts, ports, pol, env)
    if r != "worker":
        return {"action": "exempt", "why": f"{r} session: never held back"}
    station = ports.station(session_id)
    if give:
        renew(session_id, now)
    sf = _sess_file(session_id)
    sess = _read(sf, {})
    given = [t for t in sess.get("given") or [] if now - t < 3600]
    if len(given) >= int(pol.get("max_per_hour", 6)):
        log("brake", session=session_id, why="max_per_hour", n=len(given))
        return {"action": "brake", "why": f"{len(given)} orders in the last hour (max_per_hour): this stop happens"}
    spent = facts.get("usd_at_most", facts.get("usd", 0))      # an unpriced model counts at its upper bound
    if spent > float(pol.get("usd_line", 40)):
        log("brake", session=session_id, why="usd_line", usd=spent)
        return {"action": "brake", "why": f"${spent:.0f} spent (usd_line {pol.get('usd_line')}): no new order; "
                                          "a fresh small session takes the next row"}
    try:
        gone = ports.gone()
    except Exception:  # noqa: BLE001
        gone = set()
    try:
        live = frozenset(ports.live())
    except Exception:  # noqa: BLE001
        live = frozenset()
    ctx = {"session": session_id, "station": station, "zero": "", "facts": facts, "ports": ports, "pol": pol,
           "now": now, "sess": sess, "gone": gone, "live": live}
    with contextlib.suppress(Exception):
        ctx["zero"] = ports.zero()
    for name in pol.get("sources") or list(SOURCES):
        fn = SOURCES.get(name)
        if not fn or (not give and name in ("orphan_order", "plan_row")):
            continue
        if name == "plan_row" and not in_pool(session_id, facts, pol, env):
            continue                                       # scoped to its own job: never offered a row
        if name in ("orphan_order", "plan_row") and given_back(session_id):
            continue                                       # it gave one back: no further offers, ever
        try:
            o = fn(ctx)
        except Exception as e:  # noqa: BLE001 - one broken source never stops the others
            log("source-failed", source=name, error=f"{type(e).__name__}: {str(e)[:160]}")
            continue
        if o:
            if give:
                if o.get("deliver"):
                    mark_delivered(*o["deliver"], now)
                sess["given"] = given + [now]
                _write(sf, sess)
                _unfree(session_id)
                log("order", session=session_id, source=o["kind"], key=o["key"])
            return {"action": "order", **{k: v for k, v in o.items() if k != "deliver"}}
    if give:
        _write(sf, sess)
        mark_free(session_id, station, now, "nothing left at the end of a turn")
    return {"action": "stop", "why": "nothing left: free to archive"}


def block_json(d, agent="claude", pol=None):
    """-> the agent's Stop-hook answer for an order (adapters table), or None."""
    if d.get("action") != "order":
        return None
    ad = ((pol or policy()).get("adapters") or {}).get(agent) or {"block": "block"}
    return {"decision": ad.get("block", "block"),
            "reason": f"{TAG}: {d['text']} -- when nothing is left the hook lets you stop."}


def from_payload(payload, agent="claude", pol=None):
    """-> (session_id, transcript, cwd) read through the agent's adapter row."""
    ad = ((pol or policy()).get("adapters") or {}).get(agent) or {}
    tp = str(payload.get(ad.get("transcript", "transcript_path")) or "")
    sid = str(payload.get(ad.get("session", "session_id")) or "") or (Path(tp).stem if tp else "")
    return sid, tp, payload.get(ad.get("cwd", "cwd"))


def stop_hook(payload, agent="claude", ports=None, now=None):
    """-> the block dict for an order, else None. Never raises: a broken check never keeps a session from stopping."""
    try:
        pol = policy()
        sid, tp, cwd = from_payload(payload, agent, pol)
        if not sid:
            return None
        return block_json(decide(sid, tp, cwd, now=now, ports=ports, pol=pol), agent, pol)
    except Exception:  # noqa: BLE001
        return None


# -- the command --------------------------------------------------------------------------------------------------------
def main(argv=None, prog="fieldkit next-order"):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["--stop-hook"]:
        agent = argv[argv.index("--agent") + 1] if "--agent" in argv else "claude"
        try:
            payload = json.loads(sys.stdin.read() or "{}")
        except ValueError:
            payload = {}
        out = stop_hook(payload, agent)
        if out:
            sys.stdout.write(json.dumps(out))
        return 0
    ap = argparse.ArgumentParser(prog=prog, description="The next order of a worker session at the end of its turn.")
    ap.add_argument("action", nargs="?", default="show", choices=["show", "leases", "release", "free", "worker", "pool"])
    ap.add_argument("arg", nargs="?", default="")
    ap.add_argument("--session", default=os.environ.get("CLAUDE_CODE_SESSION_ID", ""))
    ap.add_argument("--transcript", default="")
    ap.add_argument("--cwd", default=os.getcwd())
    ap.add_argument("--why", default="")
    ap.add_argument("--take", action="store_true", help="show: also take the lease and count the order (a loop runner)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.action == "leases":
        now, pol = time.time(), policy()
        rows = [dict(r, live=lease_live(r, now, pol)) for r in leases()]
        if a.json:
            print(json.dumps(rows, indent=1))
        for r in [] if a.json else rows:
            print(f"{'LIVE ' if r['live'] else 'stale'} {r['key']:<16} {str(r.get('session'))[:8]} since {r.get('since_h')}  "
                  f"{str(r.get('what'))[:90]}")
        if not rows and not a.json:
            print("no leases")
        from fieldkit.readable import err as _err
        _err("NEXT: python -m fieldkit.lifecycle.nextorder release KEY --why WHY gives one back")
        return 0
    if a.action == "release":
        if not a.arg:
            ap.error("release needs a KEY (row:G11.42, order:ID)")
        ok = release(a.arg, why=a.why or "released by hand")
        print(f"{'RELEASED' if ok else 'NO LEASE'} {a.arg}")
        return 0 if ok else 3
    if a.action == "free":
        d = _read(home() / "free.json", {})
        if a.json:
            print(json.dumps(d, indent=1))
        else:
            for sid, r in sorted(d.items(), key=lambda kv: kv[1].get("at", 0)):
                print(f"FREE {sid[:8]} {r.get('station', '')} since {time.strftime('%m-%d %H:%M', time.localtime(r['at']))}")
            print(f"{len(d)} worker session(s) stopped with nothing left: free to archive")
        return 0
    if a.action in ("worker", "pool"):
        sid = a.arg or a.session
        if not sid:
            ap.error(f"{a.action} needs a SESSION id")
        p = home() / (a.action + ("s" if a.action == "worker" else "")) / _safe(sid[:8])
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(str(time.time()), encoding="utf-8")
        print(f"{a.action.upper()} {sid[:8]}: its stops now get the next order" +
              (", plan rows included" if a.action == "pool" else ""))
        return 0
    if not a.session:
        ap.error("no session: pass --session ID (Claude Code sets CLAUDE_CODE_SESSION_ID)")
    d = decide(a.session, a.transcript, a.cwd, give=a.take)
    if a.json:
        print(json.dumps(d, indent=1, default=list))
    else:
        print(f"{d['action'].upper()}: " + (f"[{d['kind']}] {d['text']}" if d["action"] == "order" else d["why"]))
        print("NEXT: " + ("do it; the Stop hook gives the next one" if d["action"] == "order" else "nothing waits"),
              file=sys.stderr)
    return 3 if d["action"] == "order" else 0


if __name__ == "__main__":
    sys.exit(main())
