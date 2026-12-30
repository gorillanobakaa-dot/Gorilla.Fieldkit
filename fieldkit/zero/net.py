# Version: 1.2.0 · updated 26-10-28-20-30
"""fieldkit net / fieldkit zero: the agent net. "Zero has been established", the military way, in deterministic code.

Owner, 2026-10-26 (former soldier, verbatim): "i will always think in terms of 0 has been established the military
way, maybe add a mention or an alias there so the harness does not get confused as of what the heck i mean when i
ask for a sit rep or asking it whether the zero has been established" / "a 0 protocol for all the comms between you
too, like time syn, comms check the whole shebang that makes a network stay alive so it does not become inactive
like last night". Correction, same day: "there is no A deputy (Zero Alpha) there is a 2IC a second in command".
The night before, the cable net went quiet with BOTH listeners down and nobody noticed until morning.

    fieldkit zero                         is Zero established? who, epoch, 2IC, every station UP / SILENT / MISSING
    fieldkit zero open [--2ic ST] [--interval 15] [--answer 10] [--quiet-hours 23:00-07:00] [--name TEXT]
                                          establish Zero (alias: establish): this session becomes net control
    fieldkit zero rollcall [--wait MIN] [--status]
                                          ask every station for its sitrep (alias: sitrep); LATE / MISSING listed
    fieldkit zero checkin [--ref ID] [--job .. --state .. --branch .. --waiting .. --not-verified .. --shared ..]
                          [--started .. --done-so-far .. --now .. --left ..]   the four parts (P24): a sitrep
                                          without all four is INCOMPLETE in the roll call; a rotation reports them first
                                          what a station runs at start and on its interval (and to answer a roll)
    fieldkit zero check [--revive-cable] the comms check (alias: comms): leases, misses, retries; a peer that is off is
                                          reported off and not retried (C4); the cable revive only on request
    fieldkit zero time                    the clocks: this OS's sync state, each cable peer's skew
    fieldkit zero handover --to ST | --take | --assume [--2ic ST]
                                          change of Zero; epoch +1, announced to every station
    fieldkit zero send TEXT [--to ST] [--flash] [--no-ack]   a message with an id that wants an ack
                                 (--roadblock, or a text that begins with the word: a plan row is written too)
    fieldkit zero ack ID                  acknowledge a message
    fieldkit zero log [N] [--verify]      the net log; --verify checks the hash chain and the signatures
    fieldkit zero close                   Zero closes the net
    fieldkit zero retire                  may this session archive itself? Zero only after a handover to an UP Zero
                                          and a fresh HANDOFF.md (retire.py; the tool router enforces it)
    fieldkit zero schedule [--apply | --remove]   the comms check every 15 min (Windows task / systemd / launchd)
    fieldkit zero doctor                  files, chain, hook, schedule, cable key, the agent rules, the clock
    fieldkit zero hooks AGENT [--apply]   inspect or install Codex, Gemini CLI, Antigravity or Gorilla OpenCode hooks
    fieldkit zero task ST --objective .. --area PATH[,PATH] --done ..   Zero gives a station its order and ground
    fieldkit zero task ST ... [--done-cmd CMD]   CMD proves done: `release ST --finished` runs it, refuses unless exit 0
    fieldkit zero release ST [--finished]  Zero closes an order; fieldkit zero orders lists them (command.py, set 2)
    fieldkit zero checkin --relieve OLD   a rotated station's relief takes its order and ground
    every verb: --as STATION (agents with no session id in their environment), --json, --epoch N (fencing)

Military term -> what it is in IT (the docs and the skill use both, so "zero" never confuses a model):
    net                     the set of agent sessions (stations) on this computer and the cable peer; a cluster
    Zero                    net control station (NCS): the coordinator / leader / primary. ONE at a time
    2IC (second in command) the standby / deputy for failover: assumes Zero when Zero is proven dead (`--assume`)
    outstation / station    a worker session (Claude Code, Gorilla OpenCode, Gemini, Antigravity, Codex, a shell)
    "Zero has been established"   leader elected and announced; NET.yaml holds it with an epoch
    epoch                   fencing token / term number: +1 on every change of Zero; a command carrying an older epoch
                            is refused, so two Zeros can never both act (split-brain refused)
    comms check / radio check   heartbeat / liveness probe; each check-in renews a lease (TTL = 2 x interval)
    SILENT / MISSING        lease expired once (flagged on the PLAN.md Board) / twice (an item in `fieldkit inbox`)
    IDLE                    Zero's lease lapsed with no proof of death (alive.py): the seat is never taken
    roll call / sitrep      a broadcast status request with a fixed reply schema; answers due within --answer min
    net log                 append-only audit log, hash-chained (each line carries the sha256 of the line before),
                            signed with the cable pairing key when this computer has one
    acknowledge / ack       delivery receipt; unacked messages are retried, then listed (store-and-forward)
    net discipline          rate limit (6 messages a minute a station) + quiet hours (routine traffic held)
    FLASH                   the highest precedence: sent at once, even in quiet hours

Files (state/coordination, beside PLAN.md; git-ignored; FIELDKIT_COORDINATION_DIR overrides):
    NET.yaml            the net: open/closed, Zero {station, machine, session}, epoch, 2IC, interval, quiet hours
    net-stations.json   one lease per station, its last sitrep, what it has seen
    net-log.jsonl       the net log
Every station works offline: no cloud, no telemetry, no new port, nothing calls home. channels.py lists the doors.

Exit codes: 0 OK, 1 WARN (late / silent / clock over 2 s), 3 ALARM (findings: missing / clock over 30 s / chain broken),
5 no net established, 4 REFUSED (not Zero, stale epoch, split-brain, net discipline). argparse uses 2 for bad usage.
"""
import argparse
import contextlib
import hashlib
import hmac
import json
import os
import re
import sys
import time
import uuid
from pathlib import Path

from . import alive
from . import channels as ch
from ..core.settings import state_root as _state_root
from ..core import heldfile
from fieldkit.core.settings import load_yaml

ROOT = Path(__file__).resolve().parents[2]
STATES = ("WORKING", "BLOCKED", "WAITING", "DONE", "IDLE")
SITREP = (("job", "job"), ("state", "state"), ("branch", "branch/PR"), ("waiting", "waiting on"),
          ("not_verified", "NOT verified"), ("shared", "shared ground"))
# P24: the four parts every station answers a comms check with (owner 2026-11-10): where I started, what I did, what I
# am doing now, what is left. Optional on input (older callers send the six above); a sitrep without all four is
# INCOMPLETE in the roll call.
SITREP4 = (("started", "started from"), ("done", "done so far"), ("now", "doing now"), ("left", "left to do"))
SITREP_MAX = 300
# per_minute 6: measured 2026-12-28 over the whole net log: 5133 notes, 3285 sender-minutes, p99 = 6 a minute, worst bursts
# 50-195 a minute. 6 holds a normal minute whole; a burst over it is queued and sent in order (G19.274), never refused.
DEFAULTS = {"interval_min": 15, "answer_min": 10, "retries": 3, "quiet": "", "per_minute": 6}
TRAFFIC = ("open", "handover", "close", "rollcall", "msg")
COMMAND = ("open", "handover", "close", "rollcall")       # command traffic: never held by quiet hours
OK, WARN, ALARM, NONET, REFUSED = 0, 1, 3, 5, 4          # 3 = findings, 2 stays bad usage (argparse)
LEVELS = {OK: "OK", WARN: "WARN", ALARM: "ALARM"}          # by value: a tuple index crashed on every ALARM (2026-12-20)
RENEW_EVERY_S = 60                                        # the hook renews a lease at most once a minute
CABLE_HOOK_TIMEOUT_S = 4                                  # a hook check-in to a far Zero waits at most this long
PENDING_TTL_S = 24 * 3600                                 # a rotated Zero's relief has a day to take over
HOOK_MAX_LINES = 6
ZERO_WAKE_AGE_S = 15 * 60       # unread this long at an IDLE Zero: it is woken, once


class Refused(Exception):
    """A command the net refuses: not Zero, stale epoch, split-brain, net discipline."""


# ---------------------------------------------------------------- places, lock, identity

def coord():
    return Path(os.environ.get("FIELDKIT_COORDINATION_DIR") or (_state_root(ROOT) / "state" / "coordination"))


def machine():
    import socket                    # lazy: the PreToolUse hook needs no socket module (hook speed, R7)
    return socket.gethostname()


LOCK_WAIT_S = 5                 # a hook gives up here: a tool call is behind it. A program nobody waits for sets more


class _Lock:
    """One writer at a time on net.lock (msvcrt on Windows, fcntl elsewhere), as the room does."""

    def __enter__(self):
        coord().mkdir(parents=True, exist_ok=True)
        self.f = open(coord() / "net.lock", "a+b")
        deadline = time.time() + LOCK_WAIT_S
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
                if time.time() > deadline:
                    self.f.close()
                    raise
                time.sleep(0.05)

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


def station_id(as_name=None, env=None, host=None):
    """The station this process speaks for: --as NAME, else the Claude Code session in the environment, else a shell
    of this account. Always NAME@MACHINE, so the same session id on two computers is two stations."""
    env = os.environ if env is None else env
    host = host or machine()
    if as_name:
        return as_name if "@" in as_name else f"{as_name}@{host}"
    kind, sid = _session_env(env)
    if sid:
        return hook_station(sid, host=host, kind=kind)
    return f"shell:{env.get('USERNAME') or env.get('USER') or '?'}@{host}"


def _session_env(env):
    for agent, keys in (("claude", ("CLAUDE_CODE_SESSION_ID",)),
                        ("codex", ("CODEX_THREAD_ID", "CODEX_SESSION_ID")),
                        ("gemini", ("GEMINI_SESSION_ID",))):
        for key in keys:
            if env.get(key):
                return agent, env[key]
    return None, None


def hook_station(session_id, host=None, kind=None):
    prefix = kind or "claude"
    return f"{prefix}:{(session_id or '?')[:8]}@{host or machine()}"


def tag_of(station):
    """-> the machine tag of the station's computer ([VAIO-LNX]) from the household registry (peers/machine.py);
    "" when the registry does not know that computer. Never raises."""
    try:
        from ..peers import machine as machine_tags
        return machine_tags.tag_of(machine_of(station))
    except Exception:  # noqa: BLE001
        return ""


def tagged_station(station, tag=""):
    """-> "[VAIO-LNX] claude:ab12cd34@host": the station as lines show it, its machine's tag first (`tag`: the one
    the station reported, used when this computer's registry does not know its machine)."""
    t = tag_of(station) or tag
    return f"{t} {station}" if t and station else station


def kind_of(station):
    return station.split(":", 1)[0] if ":" in station.split("@")[0] else "agent"


def machine_of(station):
    return station.rsplit("@", 1)[1] if "@" in station else ""


# ---------------------------------------------------------------- NET.yaml and the stations

def _atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    heldfile.replace_quiet(tmp, path)


def load_net():
    """NET.yaml, parsed. The parse is kept in NET.cache.json next to it, keyed by the file's size and mtime: the
    tool-call hook reads the net on every call, and importing the YAML parser was ~16 ms of it (C6)."""
    p = coord() / "NET.yaml"
    cache = coord() / "NET.cache.json"
    try:
        st = p.stat()
    except OSError:
        return {}
    key = [st.st_size, st.st_mtime_ns]
    try:
        c = json.loads(cache.read_text(encoding="utf-8"))
        if c.get("key") == key and isinstance(c.get("net"), dict):
            return c["net"]
    except (OSError, ValueError):
        pass
    import yaml
    try:
        d = load_yaml(p.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return {"broken": True}
    if not isinstance(d, dict):
        return {"broken": True}
    try:
        _atomic(cache, json.dumps({"key": key, "net": d}))      # a value JSON cannot hold (a date): no cache
    except (OSError, TypeError, ValueError):
        pass
    return d


def save_net(net):
    import yaml
    _atomic(coord() / "NET.yaml", "# the agent net: written by fieldkit net (fieldkit/zero/net.py); do not edit by hand\n"
            + yaml.safe_dump(net, sort_keys=False, allow_unicode=True))


def is_open(net):
    return net.get("net") == "open" and bool((net.get("zero") or {}).get("station"))


def zero_of(net):
    return (net.get("zero") or {}).get("station") if is_open(net) else None


def cfg(net, key):
    v = net.get(key)
    return DEFAULTS[key] if v in (None, "") else v


def load_stations():
    p = coord() / "net-stations.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    except (OSError, ValueError):
        d = {}
    d.setdefault("stations", {})
    d.setdefault("meta", {})
    return d


def save_stations(s):
    _atomic(coord() / "net-stations.json", json.dumps(s, ensure_ascii=False, separators=(",", ":")))


def ttl_s(net):
    return 2 * float(cfg(net, "interval_min")) * 60


def misses(rec, now):
    """0 while the lease holds; 1 once it expired (SILENT); 2+ after another TTL (MISSING). Pure, so it never
    double-counts however often it is asked."""
    lu, ttl = float(rec.get("lease_until") or 0), float(rec.get("ttl") or 1800)
    return 0 if now <= lu else 1 + int((now - lu) // ttl)


def state_of(rec, now):
    if rec.get("off"):
        return "OFF"
    m = misses(rec, now)
    return "UP" if m == 0 else "SILENT" if m == 1 else "MISSING"


def zero_state(station, rec, now):
    """The state of the station that holds the seat (I-60): UP / OFF while its lease holds, then IDLE unless there is
    proof of death (alive.py); SILENT / MISSING are for a proven dead Zero only. Only MISSING is assumable."""
    state = state_of(rec or {}, now)
    if state in ("UP", "OFF"):
        return state
    dead, _why = alive.proof(station, rec, machine())
    return state if dead is True else "IDLE"


def shown_state(station, rec, zero, now):
    return zero_state(station, rec, now) if station == zero else state_of(rec, now)


def leads_of(net):
    return {zero_of(net), (net.get("2ic") or {}).get("station")}


def is_ended(rec, sid, leads, now):
    """A station the hook checked in, two leases lapsed, not Zero or the 2IC: its session ended or sits idle. The
    comms check, `fieldkit zero` and Zero's prompt alarm all use this one rule (2026-11-10: 125 ended sessions were
    listed as MISSING on every roll and in every Zero prompt)."""
    if sid in leads or rec.get("off") or misses(rec, now) < 2:
        return False
    return rec.get("via") == "hook" or gone_proof(sid, rec)[0]


def long_silent(rec, sid, leads, now):
    """A station two leases lapsed, not heard for THIN_AFTER_S and NOT proven over (is_ended): shown as QUIET, one
    counted line. Never called ended: time alone proves nothing, and its next check-in lists it again.
    2026-12-25: 280 such stations stood one by one as MISSING in the comms check."""
    return (sid not in leads and not rec.get("off") and misses(rec, now) >= 2 and now - _heard(rec) >= THIN_AFTER_S
            and not is_ended(rec, sid, leads, now))


QUIET_HOW = "fieldkit zero status --all"          # lists the stations the counted lines fold
SHOWN_ORDER = {"UP": 0, "IDLE": 0, "SILENT": 1, "MISSING": 2, "OFF": 3, "QUIET": 4, "ENDED": 5}


def live_first(rows):
    """The rows as a person reads them: who is alive first. The order inside one state stays."""
    return sorted(rows, key=lambda x: SHOWN_ORDER.get(x["state"], 3))


def folded_lines(rows, everything=False):
    """-> one counted line for the QUIET stations and one for the ENDED ones, each with the command that lists them;
    nothing when `everything` is listed already. A row of the roll call carries its word as `status`."""
    if everything:
        return []
    words = [x.get("state") or x.get("status") for x in rows]
    n = {k: words.count(k) for k in ("QUIET", "ENDED")}
    return (([f"  QUIET    {n['QUIET']} silent over {THIN_AFTER_S // 86400} days, not proven over: {QUIET_HOW}"] if n["QUIET"] else [])
            + ([f"  ENDED    {n['ENDED']} session(s) over, not listed: {QUIET_HOW}"] if n["ENDED"] else []))


def gone_proof(sid, rec):
    """-> (True, why) for a station whose session is unknown and that has no process and no session file on this
    computer. Proof, never time alone (rules/CORE.md LONG HORIZON): the caller already saw its leases lapse."""
    rec = rec or {}
    if rec.get("session") or machine_of(sid) not in ("", machine()):
        return False, ""
    pid = rec.get("pid")
    if pid and alive.running(pid, rec.get("pid_start")):
        return False, ""
    return True, f"no session recorded, {'its process ' + str(pid) + ' is gone' if pid else 'no process recorded'}, no session file"


_GONE = {}                        # station -> (its last check-in, proven gone, when asked)


def _proof_due(rec, was, now):
    """Is the proof `was` of this station missing, older than its last check-in, or unproven for a whole lease?"""
    if was is None or was[0] != rec.get("last"):
        return True
    return not was[1] and now - was[2] >= float(rec.get("ttl") or 1800)


def gone_stations(stations, now):
    """-> the stations of this computer whose session is proven gone. Their leases lapsed AND its process is no longer
    there; an idle session stays. A proof holds until the station checks in again; an unproven one is asked again after a
    lease. 2026-12-24: one listener kept an ear open for 1,462 sessions, of which 13 were alive: every broadcast was
    written 1,462 times, and every 10 s it read as many files."""
    silent = {s: r for s, r in stations.items() if misses(r, now) >= 2}
    ask = [s for s, r in silent.items() if _proof_due(r, _GONE.get(s), now)]
    if ask:
        with alive.snapshot():
            for s in ask:
                _GONE[s] = (silent[s].get("last"), alive.proof(s, silent[s], machine())[0] is True, now)
    return {s for s in silent if _GONE[s][1]}


THIN_AFTER_S = 2 * 24 * 3600      # out of the file every hook call reads, into the archive beside it
ARCHIVE_S = 30 * 24 * 3600        # a check-in within a month finds its own record again


def _archive_path():
    return coord() / "net-stations-old.json"


def _archive():
    try:
        d = json.loads(_archive_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _keep_in_archive(out, now):
    kept = {s: r for s, r in _archive().items() if now - _heard(r) < ARCHIVE_S}
    _atomic(_archive_path(), json.dumps({**kept, **out}, ensure_ascii=False))


def _heard(rec):
    return float(rec.get("last") or rec.get("first") or 0)


def thin(st, leads, now):
    """Move the record of every station that ended over two days ago to the archive. -> the names moved.

    Every hook call and every roll reads the registry, and nothing ever took a record out (2026-12-23: 3,212
    stations, 1.9 MB, 1,800 of them not heard for over a week). Out goes a station that said OFF, or that the one
    rule calls ended (is_ended), when its last check-in is over two days old and it holds no open order. Zero, the
    2IC, a station heard in that time and a station that checks in by hand and is not proven gone (its MISSING alarm
    stands) all stay. Nothing is stopped and nothing is lost: a station that calls again gets its record back
    (renew), so it hears what was sent meanwhile. Two days, not a week (2026-12-24): 250 sessions a day begin and
    end here, and the 1,772 records of one week were read four times at every prompt."""
    out = {}
    for s, rec in list(st["stations"].items()):
        if s in leads or now - _heard(rec) < THIN_AFTER_S:
            continue
        if rec.get("order") and not rec["order"].get("closed"):
            continue
        if rec.get("off") or is_ended(rec, s, leads, now):
            out[s] = st["stations"].pop(s)
    if out:
        _keep_in_archive(out, now)
    return list(out)


def miss_due(logged, m, ended):
    """Is the `m`-th missed check-in news, when `logged` was the last one written? The first and the second are; after
    that an ended station is never written again and a missing one only when its count has doubled. 2026-12-24: 278
    stations, some silent since November, were written every half hour: 5 MB a day, most of a 160 MB log."""
    return logged < min(m, 2) or (not ended and m >= 2 * logged)


def thinned_line(names):
    return [f"{len(names)} station record(s) moved to the archive: ended over {THIN_AFTER_S // 86400} days ago"] if names else []


def renew(stations, sid, net, now, **info):
    if sid not in stations["stations"]:               # new here, or back after days: its own record, with what it had read
        stations["stations"][sid] = _archive().get(sid) or {"first": now, "kind": kind_of(sid), "machine": machine_of(sid)}
    rec = stations["stations"][sid]
    rec.update({k: v for k, v in info.items() if v not in (None, "")})
    rec.update(last=now, ttl=ttl_s(net), lease_until=now + ttl_s(net), epoch=net.get("epoch"), off=bool(info.get("off")))
    rec.pop("logged_miss", None)
    rec.pop("gone", None)
    return rec


# ---------------------------------------------------------------- the net log: append-only, hash-chained, signed

def log_path():
    return coord() / "net-log.jsonl"


def _key():
    try:
        from ..peers import link
        return link.key()
    except Exception:  # noqa: BLE001 - no key is "unsigned", said by verify, never a crash
        return None


def _canon(e):
    return json.dumps({k: e[k] for k in sorted(e) if k != "mac"}, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode("utf-8")


def _tail_line(path):
    if not path.is_file():
        return b""
    with open(path, "rb") as f:
        f.seek(0, 2)
        size = f.tell()
        f.seek(max(0, size - 65536))
        lines = [x for x in f.read().split(b"\n") if x.strip()]
    return lines[-1] if lines else b""


def new_id(prefix="M"):
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def append(kind, frm, to="*", text="", ref=None, data=None, want_ack=False, eid=None, now=None, epoch=None):
    """One line on the net log under the lock. -> the entry (with its seq and the byte offset it starts at)."""
    now = time.time() if now is None else now
    with _Lock():
        p = log_path()
        last = _tail_line(p)
        try:
            seq = json.loads(last)["seq"] + 1 if last else 1
        except (ValueError, KeyError):
            seq = 1
        e = {"seq": seq, "ts": round(now, 3), "at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)),
             "sent_at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now)),
             "epoch": epoch if epoch is not None else load_net().get("epoch", 0), "kind": kind, "from": frm, "to": to,
             "id": eid or new_id({"rollcall": "R", "msg": "M"}.get(kind, "E")),
             "prev": hashlib.sha256(last).hexdigest() if last else "0" * 64}
        if ref:
            e["ref"] = ref
        if text:
            e["text"] = str(text)[:4000]
        if data:
            e["data"] = data
        if want_ack:
            e["want_ack"] = True
        k = _key()
        if k:
            e["mac"] = hmac.new(k, _canon(e), hashlib.sha256).hexdigest()
        p.parent.mkdir(parents=True, exist_ok=True)
        off = p.stat().st_size if p.is_file() else 0
        with open(p, "ab") as f:
            f.write(json.dumps(e, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n")
    return dict(e, _off=off)


def iter_entries(since_off=0, max_bytes=None):
    """Stream (offset_after_line, entry) without retaining the decoded history; torn lines are skipped.
    max_bytes (G11.38, 4 GB budget): read at most the last max_bytes of the log, from a whole line. A 127 MB log read
    whole made every ear 570 MB; a caller that only wants recent notes passes a cap."""
    p = log_path()
    if not p.is_file():
        return
    with open(p, "rb") as f:
        skip_partial = False
        if max_bytes:
            size = p.stat().st_size
            if size - max_bytes > since_off:
                since_off, skip_partial = size - max_bytes, True
        f.seek(since_off)
        pos = since_off
        if skip_partial:                                  # a cut mid-line: drop the half line
            pos += len(f.readline())
        for raw in f:
            pos += len(raw)
            try:
                entry = json.loads(raw)
            except ValueError:
                continue
            yield pos, entry


def entries(since_off=0, max_bytes=None):
    """[(offset_after_line, entry)] from a byte offset on. Skip torn or foreign lines."""
    return list(iter_entries(since_off, max_bytes))


def offset_since(ts, slack=3600.0):
    """Byte offset of a line boundary at or before the first entry newer than `ts - slack` (the log is appended in time
    order, so a binary search over bytes replaces reading the whole history). 0 when unsure."""
    p = log_path()
    try:
        size = p.stat().st_size
        with open(p, "rb") as f:
            def ts_at(pos):
                f.seek(pos)
                if pos:
                    f.readline()                       # drop the partial line
                for _ in range(50):
                    raw = f.readline()
                    if not raw:
                        return None
                    try:
                        return float(json.loads(raw).get("ts"))
                    except (ValueError, TypeError, AttributeError):
                        continue
                return None
            lo, hi = 0, size
            while hi - lo > 65536:
                mid = (lo + hi) // 2
                t = ts_at(mid)
                if t is None or t >= ts - slack:
                    hi = mid
                else:
                    lo = mid
            return lo
    except OSError:
        return 0


def log_size():
    p = log_path()
    return p.stat().st_size if p.is_file() else 0


def _old_keys():
    try:
        from ..peers import link
        return link.old_keys()
    except Exception:  # noqa: BLE001 - no old keys: an old signature then reads as bad, never as good
        return []


def verify():
    """-> {"ok", "lines", "signed", "problems"}: seq +1 each line, prev = sha256 of the line before, mac valid."""
    p, k = log_path(), _key()
    ring = [x for x in [k, *_old_keys()] if x]
    problems, prev, seq, signed, n = [], b"", 0, 0, 0
    if p.is_file():
        for raw in p.read_bytes().split(b"\n"):
            if not raw.strip():
                continue
            n += 1
            try:
                e = json.loads(raw)
            except ValueError:
                problems.append(f"line {n}: not JSON")
                prev = raw
                continue
            if e.get("seq") != seq + 1:
                problems.append(f"line {n}: seq {e.get('seq')} after {seq}")
            want = hashlib.sha256(prev).hexdigest() if prev else "0" * 64
            if e.get("prev") != want:
                problems.append(f"line {n} (seq {e.get('seq')}): chain broken (a line before it was changed or removed)")
            if "mac" in e:
                signed += 1
                if k and not any(hmac.compare_digest(hmac.new(x, _canon(e), hashlib.sha256).hexdigest(), str(e["mac"]))
                                 for x in ring):
                    problems.append(f"line {n} (seq {e.get('seq')}): bad signature")
            seq, prev = e.get("seq") or seq + 1, raw
    return {"ok": not problems, "lines": n, "signed": signed, "key": bool(k), "problems": problems}


# ---------------------------------------------------------------- fencing

def require_zero(net, me, epoch=None):
    if not is_open(net):
        raise Refused("no net is established (fieldkit zero open)")
    if zero_of(net) != me:
        raise Refused(f"you are not Zero: you are {me}; Zero is {zero_of(net)} (epoch {net.get('epoch')})")
    if epoch is not None and int(epoch) != int(net.get("epoch") or 0):
        raise Refused(f"stale epoch {epoch}: the net is at epoch {net.get('epoch')} (Zero changed since)")


def _quiet(net, now):
    """True inside the quiet hours "HH:MM-HH:MM" (may cross midnight)."""
    m = re.fullmatch(r"(\d{1,2}):(\d{2})-(\d{1,2}):(\d{2})", str(cfg(net, "quiet") or "").strip())
    if not m:
        return False
    a, b = int(m[1]) * 60 + int(m[2]), int(m[3]) * 60 + int(m[4])
    t = time.localtime(now)
    x = t.tm_hour * 60 + t.tm_min
    return (a <= x < b) if a < b else (x >= a or x < b)


def _push(entry, net, channels, now, flash=False):
    if entry["kind"] not in COMMAND and not flash and _quiet(net, now):
        return [{"channel": "all", "target": "-", "ok": False, "detail": "held: quiet hours (net discipline); "
                 "the comms check sends it when they end"}]
    out = []
    for c in channels:
        try:
            out += c.push(entry, net)
        except Exception as e:  # noqa: BLE001 - one dead channel never silences the others
            out.append({"channel": getattr(c, "name", "?"), "target": "-", "ok": False, "detail": str(e)})
    return out


def _env_info(env=None):
    env = os.environ if env is None else env
    kind, session = _session_env(env)
    return {"session": session, "host_session": (session if kind == "codex" else env.get("CLAUDE_CODE_HOST_SESSION_ID")),
            "folder": os.getcwd(), **(alive.host_process(kind) if session else {})}


# ---------------------------------------------------------------- the verbs

def open_net(me, second=None, interval=None, answer=None, quiet=None, name="", channels=None, now=None, env=None):
    now = time.time() if now is None else now
    net = load_net()
    if is_open(net) and zero_of(net) != me:
        raise Refused(f"split-brain refused: Zero is already {zero_of(net)} (epoch {net.get('epoch')}). Only Zero "
                      f"hands over (fieldkit zero handover --to {me}); the 2IC assumes only when Zero is proven dead "
                      "(fieldkit zero handover --assume)")
    reopen = is_open(net)
    epoch = int(net.get("epoch") or 0) + (0 if reopen else 1)       # an epoch is never reused, even after close
    info = _env_info(env)
    new = {"net": "open",
           "zero": {"station": me, "machine": machine_of(me) or machine(), "session": info["session"],
                    "host_session": info["host_session"], "name": name or (net.get("zero") or {}).get("name") or ""},
           "epoch": epoch,
           "2ic": ({"station": second if "@" in second else f"{second}@{machine()}"} if second
                      else (net.get("2ic") if reopen else None)),
           "interval_min": interval or (net.get("interval_min") if reopen else None) or DEFAULTS["interval_min"],
           "answer_min": answer or (net.get("answer_min") if reopen else None) or DEFAULTS["answer_min"],
           "quiet": quiet if quiet is not None else (net.get("quiet") if reopen else "") or "",
           "opened": net.get("opened") if reopen else time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now)),
           "updated": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now))}
    with _Lock():
        save_net(new)
        st = load_stations()
        renew(st, me, new, now, name=new["zero"]["name"] or None, **info)
        save_stations(st)
    e = append("open", me, text=f"Zero has been established: {me}", data={"net": _public(new), "reopen": reopen},
               now=now, epoch=epoch)
    return {"net": new, "entry": e, "pushed": _push(e, new, channels or ch.default(), now)}


def _public(net):
    """What travels to other stations: no folders, no session ids beyond the station name."""
    z = net.get("zero") or {}
    return {"net": net.get("net"), "epoch": net.get("epoch"), "zero": {"station": z.get("station"),
            "machine": z.get("machine"), "name": z.get("name")}, "2ic": net.get("2ic"),
            "interval_min": net.get("interval_min"), "answer_min": net.get("answer_min"), "quiet": net.get("quiet")}


def _far_alive():
    """True when any computer of the cable answers hello (two computers: the other one). Never raises."""
    try:
        from . import channels as ch
        c = ch.Cable(timeout=5)
        return any(c.hello(d).get("ok") for d in c.devices())
    except Exception:  # noqa: BLE001
        return False


def handovers_from_log():
    """-> {previous station: {"ts", "at"}} of the newest handover that left each one, from one pass over the log."""
    out = {}
    for _off, e in iter_entries():
        prev = (e.get("data") or {}).get("previous")
        if e.get("kind") == "handover" and prev:
            out[prev] = {"ts": e.get("ts"), "at": e.get("at")}
    return out


def _record_handover(net, old, now):
    """G19.33: the newest handover from each station lives in NET.yaml, so the archive check reads no log. A net with
    none yet is filled from the log once, here, so no older handover is lost."""
    lh = net.get("last_handover")
    lh = dict(lh) if isinstance(lh, dict) else handovers_from_log()
    if old:
        lh[old] = {"ts": round(now, 3), "at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))}
    net["last_handover"] = lh
    _record_former(net, old)


def _record_former(net, old):
    """G19.32: the stations that held the Zero seat live in NET.yaml (every seat change calls this), so resolve_to
    reads no log. A net with none yet is filled from the newest SEAT_TAIL_B bytes of the log once, here."""
    fz = net.get("former_zeros")
    fz = set(fz) if isinstance(fz, list) else _former_from_log()
    if old:
        fz.add(old)
    net["former_zeros"] = sorted(fz)


def handover(me, to=None, take=False, assume=False, second=None, epoch=None, channels=None, now=None, env=None,
             far_alive=None):
    now = time.time() if now is None else now
    net = load_net()
    if not is_open(net):
        raise Refused("no net is established (fieldkit zero open)")
    old = zero_of(net)
    st = load_stations()
    if take:
        p = net.get("handover_pending") or {}
        if not p or now - float(p.get("ts") or 0) > PENDING_TTL_S:
            raise Refused("no handover is pending (a rotated Zero leaves one; else Zero runs handover --to YOU)")
        if int(p.get("epoch") or -1) != int(net.get("epoch") or 0):
            raise Refused(f"the pending handover was for epoch {p.get('epoch')}; the net is at {net.get('epoch')}")
        to, how = me, f"relief of rotated Zero {old}"
    elif assume:
        # owner 2026-12-11 (I-60): only the named 2IC assumes; with none, the owner moves the seat (depose)
        sec = (net.get("2ic") or {}).get("station")
        if sec != me:
            raise Refused(f"only the named 2IC ({sec or 'none named'}) assumes Zero; you are {me}. The owner moves "
                          "the seat with: fieldkit zero depose --why ...")
        # 2026-11-10 defect: the ThinkPad's "Fieldkit ZeroKeeper" task took Zero (epoch 36 -> 42) from a live Zero on
        # the VAIO: leases of the other computer's stations are only as fresh as the cable's last ingest, so MISSING
        # there is not proof. Zero on another computer that answers over the cable is never taken by an assume.
        if machine_of(old) and machine_of(old) != machine_of(me) and (far_alive or _far_alive)():
            raise Refused(f"Zero {old} is on {machine_of(old)}, which answers over the cable: a station on another "
                          "computer never assumes Zero from it (ask it to hand over: fieldkit zero handover --to YOU)")
        zrec = st["stations"].get(old) or {}
        zs = zero_state(old, zrec, now) if zrec else "unknown"
        if zs != "MISSING":
            raise Refused(f"Zero {old} is {zs}, not MISSING: the seat moves only when Zero missed two check-ins AND "
                          "there is proof it is dead (its process is gone, or its session is archived)")
        to, how = me, f"2IC assumed: Zero {old} MISSING"
    else:
        require_zero(net, me, epoch)
        if not to:
            raise Refused("handover needs --to STATION (or --take / --assume)")
        to = to if "@" in to else f"{to}@{machine()}"
        if to == me:
            raise Refused("you are already Zero")
        how = f"handed over by {me}"
    if machine_of(to) in (net.get("revoked") or {}):
        raise Refused(f"{to} is on a revoked computer: never Zero (fieldkit zero readmit, owner only)")
    info = _env_info(env) if to == me else {"session": None, "host_session": None}
    net = dict(net)
    net["epoch"] = int(net.get("epoch") or 0) + 1
    net["zero"] = {"station": to, "machine": machine_of(to), "session": info.get("session"),
                   "host_session": info.get("host_session"), "name": (net.get("zero") or {}).get("name") or ""}
    sec = (net.get("2ic") or {}).get("station")
    net["2ic"] = ({"station": second if "@" in second else f"{second}@{machine()}"} if second
                     else (None if sec == to else net.get("2ic")))
    net.pop("handover_pending", None)
    _record_handover(net, old, now)
    net["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now))
    with _Lock():
        cur = load_net()                              # the epoch fence: the check above ran before the lock
        if int(cur.get("epoch") or 0) != int(net["epoch"]) - 1:
            raise Refused(f"the net moved to epoch {cur.get('epoch')} while this handover was prepared: "
                          "another station won; nothing changed")
        save_net(net)
        st = load_stations()
        if to == me:
            renew(st, me, net, now, **info)
        save_stations(st)
    if take:                                          # the rotated Zero's order and ground go with the net
        from . import command
        command.carry(old, to, now)
    from .. import plan                               # the relief learns where the plan stands
    from . import failover
    pl = plan.line()
    e = append("handover", me, text=f"Zero is now {to} ({how})" + (f". {pl}" if pl else ""), data={"net": _public(net), "previous": old, "how": how,
                                                                                  **failover.ack_deadline(net, now)},
               now=now, epoch=net["epoch"])
    return {"net": net, "entry": e, "previous": old, "pushed": _push(e, net, channels or ch.default(), now),
            "board": _board_row_of(old)}


def _board_row_of(station):
    """Plan R3: the Zero that hands over leaves its Board row (from its transcript, when it has none). Only a Claude
    session on this computer can be read here. -> "written" / "present" / "no plan" / "unknown" / "not here"."""
    m = re.match(r"claude:(\w{8})@", str(station or ""))
    if not m or machine_of(station) != machine():
        return "not here"
    try:
        from ..lifecycle import board
        return board.ensure(m[1])
    except Exception:  # noqa: BLE001 - the Board row never breaks a handover
        return "unknown"


def on_rotate(session_id, now=None):
    """Called by `fieldkit rotate handover`: when the rotated session is Zero, leave a pending handover for its
    relief; when it holds an order, leave the order for its relief (command.on_rotate). -> the lines for the fresh
    session's brief, or "". Never raises."""
    try:
        now = time.time() if now is None else now
        net = load_net()
        me = hook_station(session_id)
        if not is_open(net):
            return ""
        from . import command
        order_line = command.on_rotate(me, now)
        if zero_of(net) != me:
            return order_line
        net = load_net()
        net["handover_pending"] = {"from": me, "epoch": net.get("epoch"), "ts": now,
                                   "at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))}
        with _Lock():
            save_net(net)
        append("msg", me, text=f"Zero {me} is rotating to a fresh session: its relief takes over with "
               "`fieldkit zero handover --take`", now=now)
        return (f"\nZERO: the session you continue was Zero of the agent net (epoch {net.get('epoch')}). Your FIRST "
                "command: fieldkit zero handover --take   (epoch +1, every station is told Zero is now you"
                + ("; Zero's order and its ground go with it" if order_line else "") + ")\n")
    except Exception:  # noqa: BLE001 - a rotation must never fail because of the net
        return ""


def close_net(me, epoch=None, channels=None, now=None):
    now = time.time() if now is None else now
    net = load_net()
    require_zero(net, me, epoch)
    net = dict(net, net="closed", closed=time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now)))
    with _Lock():
        save_net(net)
    e = append("close", me, text=f"net closed by Zero {me}", data={"net": _public(net)}, now=now)
    return {"net": net, "entry": e, "pushed": _push(e, net, channels or ch.default(), now)}


def check_sitrep(s):
    """-> the cleaned sitrep, or raise ValueError naming what is missing. The fixed format of fieldkit-sitrep's
    'Where we are now', one plain line per field, "-" for none."""
    out, bad = {}, []
    for k, label in SITREP:
        v = " ".join(str((s or {}).get(k) or "").split())
        if not v:
            bad.append(label)
            continue
        if len(v) > SITREP_MAX:
            raise ValueError(f"sitrep {label}: {len(v)} characters, at most {SITREP_MAX} (one plain line)")
        out[k] = v
    if bad:
        raise ValueError("sitrep incomplete, missing: " + ", ".join(bad) + " (use - for none)")
    for k, label in SITREP4:
        v = " ".join(str((s or {}).get(k) or "").split())
        if len(v) > SITREP_MAX:
            raise ValueError(f"sitrep {label}: {len(v)} characters, at most {SITREP_MAX} (one plain line)")
        if v:
            out[k] = v
    out["state"] = out["state"].upper()
    if out["state"] not in STATES:
        raise ValueError(f"sitrep state {out['state']!r}: one of {', '.join(STATES)}")
    return out


def sitrep_missing(sitrep):
    """-> the labels of the four parts (SITREP4) this sitrep lacks; [] when it is complete. Pure."""
    return [label for k, label in SITREP4 if not " ".join(str((sitrep or {}).get(k) or "").split())]


def _clip(text, n=SITREP_MAX):
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[:n - 3].rstrip() + "..."


def report_rotation(session_id, title, started, done, next_, not_verified="", branch="", now=None, env=None):
    """P24: a session that rotates reports to Zero first, in the four parts, from the hand-over's own fields. A
    checkin carrying the sitrep (it also answers an open roll call). -> {"sent": bool, "why": text}. No net open: it
    proceeds and says so. Never raises."""
    try:
        now = time.time() if now is None else now
        net = load_net()
        if not is_open(net):
            return {"sent": False, "why": "no net open: no report to Zero (nothing to wait for)"}
        me = hook_station(session_id)
        sit = {"job": _clip(title) or "-", "state": "WAITING", "branch": _clip(branch) or "-",
               "waiting": "my relief session to take over", "not_verified": _clip(not_verified) or "-", "shared": "-",
               "started": _clip(started) or "-", "done": _clip(done), "now": "rotating: handing over to a fresh session",
               "left": _clip(next_)}
        r = checkin(me, sit, now=now, env=env if env is not None else {"CLAUDE_CODE_SESSION_ID": session_id},
                    ingest=False)
        if not r.get("established"):
            return {"sent": False, "why": "no net open: no report to Zero"}
        return {"sent": True, "why": f"reported to Zero {zero_of(net)} as {me} ({r['entry']['id']})"}
    except Exception as e:  # noqa: BLE001 - a rotation never fails because of the net
        return {"sent": False, "why": f"report to Zero failed: {e}"}


def _addressed(e, me):
    if e.get("kind") not in TRAFFIC or e.get("from") == me:
        return False
    to = e.get("to")
    if str(e.get("from") or "").startswith("ear-supervisor@") and str(e.get("text") or "").startswith("WAKE "):
        return to == me                                   # I-58: a WAKE line is Zero's alone, never a broadcast
    if to in ("*", me):
        return True
    if "@" in me and to == me.rsplit("@", 1)[0]:
        return e.get("from") != to
    return False


def pending_for(me, rec, net, now):
    """Traffic for this station since it last looked: [(offset, entry)]."""
    off = rec.get("seen_off")
    if off is None:                                       # a new station: the open roll call, else from now on
        rc = net.get("rollcall") or {}
        off = rc.get("offset", log_size()) if now < float(rc.get("deadline") or 0) else log_size()
    off = min(int(off), log_size())
    return [(o, e) for o, e in iter_entries(off) if _addressed(e, me)]        # back after weeks: only its own notes are held


MOVES = ("handover", "depose", "failover")


def _fold_move(idx, e):
    """Keep the newest seat change made on this computer, until the other computer says it adopted it."""
    data = e.get("data") or {}
    if e.get("kind") in MOVES and not data.get("relayed"):
        idx["move"] = e
    elif e.get("kind") == "ack" and data.get("executed") and e.get("ref") == (idx["move"] or {}).get("id"):
        idx["move"] = None


def _packed(idx, e):
    """A message as the index keeps it: the stations it expects as numbers in one string. 2026-12-30: 969 messages to all
    named 1,479 stations 78,324 times, 3.5 MB read and written again for each new ack."""
    at, who = idx["at"], idx["who"]
    for s in (e.get("data") or {}).get("expect", []):
        if s not in at:
            at[s] = len(who)
            who.append(s)
    data = {**(e.get("data") or {}), "expect": " ".join(str(at[s]) for s in (e.get("data") or {}).get("expect", []))}
    return {**e, "data": data}


def _expects(idx, e):
    return [idx["who"][int(n)] for n in e["data"]["expect"].split()]


def _waits(idx, e):
    """-> the stations that have not acked this kept message."""
    acked = idx["acks"].get(e["id"], [])
    return [s for s in _expects(idx, e) if s not in acked]


def _fold(idx, new):
    """Add the new log lines to the ack index, one at a time; forget a message once every station it expects has acked."""
    idx["at"], touched = {s: n for n, s in enumerate(idx["who"])}, set()
    for off, e in new:
        idx["off"] = idx["moved_to"] = off
        _fold_move(idx, e)
        kind, ref = e.get("kind"), e.get("ref")
        if kind == "ack" and e.get("from") not in idx["acks"].get(ref, []):
            idx["acks"].setdefault(ref, []).append(e.get("from"))
            touched.add(ref)
        elif kind == "retry":
            idx["tries"][ref] = idx["tries"].get(ref, 0) + 1
        elif kind == "msg" and e.get("want_ack"):
            idx["wanting"].append(_packed(idx, e))
            touched.add(e["id"])
    del idx["at"]
    idx["wanting"] = [e for e in idx["wanting"] if e["id"] not in touched or _waits(idx, e)]


def _older_index():
    """The index as a Fieldkit from before 2026-12-30 kept it, packed; {} when there is none. The whole log (176 MB) is not
    read again for a new way to keep the same facts."""
    try:
        idx = json.loads((coord() / "NET.ackindex.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    idx["who"], idx["at"] = [], {}
    idx["wanting"] = [_packed(idx, e) for e in idx.get("wanting", [])]
    del idx["at"]
    return idx


def _keep_index(p, idx):
    try:
        _atomic(p, json.dumps(idx))
        p.with_name("NET.ackindex.json").unlink(missing_ok=True)
    except OSError:
        pass                                              # the index is a cache: the next call builds it again


def _ack_index():
    """What the log says about acks: {"off", "head", "acks": {ref: [from]}, "tries": {ref: n}, "who": [station],
    "wanting": [msg as _packed keeps it], "move": the newest seat change the other computer has not adopted}. Kept in
    NET.acks.json next to the log (NET.ackindex.json until 2026-12-30: taken over once); each
    call reads only the lines added since the last one (a log read whole
    cost 570 MB at 127 MB). A log that is shorter or begins differently is read again from the start."""
    p = coord() / "NET.acks.json"
    try:
        with log_path().open("rb") as f:
            head = f.read(256).hex()
    except OSError:
        head = ""
    try:
        idx = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        idx = _older_index()
    if not head.startswith(idx.get("head", "")) or idx.get("off", 0) > log_size():      # a young log's head still grows
        idx = {}
    if idx.get("moved_to") != idx.get("off"):              # a Fieldkit from before 2026-12-24 wrote it: read once more
        idx = {}
    idx = {"off": 0, "acks": {}, "tries": {}, "who": [], "wanting": [], "move": None, **idx, "head": head}
    was = idx["off"]
    _fold(idx, iter_entries(was))
    if idx["off"] == was and (p.exists() or not was):
        return idx
    _keep_index(p, idx)
    return idx


def _acked(ids, me):
    acks = _ack_index()["acks"]
    return {ref for ref in ids if me in acks.get(ref, [])}


def _deliver(me, items, now):
    """Mark seen, ack what wants an ack. -> the ids acked."""
    want = [e["id"] for _, e in items if e.get("want_ack")]
    done = _acked(set(want), me) if want else set()
    acked = []
    for i in want:
        if i not in done:
            append("ack", me, to="*", ref=i, now=now)
            acked.append(i)
    return acked


def _effort_warning(env=None):
    try:
        from . import effortcheck
        return effortcheck.check(env)
    except Exception:  # noqa: BLE001 - a warning never breaks a check-in
        return ""


def _auto_update(start=None):
    """G14.45 / I-45: an agent with no Claude Code room hook (Codex, Gemini, OpenCode, Antigravity) checks in by hand
    at session start; that check-in updates Fieldkit too (core/sync.auto_update: background, once per 10 min, a
    fast-forward to green CI only). -> True when an update was started. Never breaks a check-in."""
    try:
        if start is None:
            from ..core import sync
            start = sync.auto_update
        return bool(start())
    except Exception:  # noqa: BLE001
        return False


def checkin(me, sitrep=None, ref=None, off=False, channels=None, now=None, env=None, ingest=True, cable=None,
            relieve=None, start_ear=False):
    now = time.time() if now is None else now
    if ingest:
        ingest_cable()
    net = load_net()
    if not is_open(net):
        return {"net": net, "me": me, "established": False}
    clean = check_sitrep(sitrep) if sitrep else None
    rc = net.get("rollcall") or {}
    ref = ref or (rc.get("id") if clean else None)
    relieved = None
    if relieve:                                       # the relief of a rotated station takes its order and ground
        from . import command
        relieved = command.relieve(me, relieve, now)
    with _Lock():
        st = load_stations()
        rec = renew(st, me, net, now, off=off, sitrep=clean, sitrep_ref=ref if clean else None,
                    sitrep_at=now if clean else None, tag=tag_of(me), **_env_info(env))
        items = pending_for(me, rec, net, now)
        if off:
            rec.pop("ear_since", None)
        elif start_ear and os.environ.get("FIELDKIT_EAR_START") != "off":
            rec.setdefault("ear_since", log_size())
        save_stations(st)
    order = (rec.get("order") or {}).get("id") if not (rec.get("order") or {}).get("closed") else None
    e = append("checkin", me, to=zero_of(net), ref=ref,
               data={k: v for k, v in {"sitrep": clean, "off": off, "order": order, "tag": tag_of(me)}.items() if v},
               now=now)
    acked = _deliver(me, items, now)
    with _Lock():
        st = load_stations()
        st["stations"].setdefault(me, rec)["seen_off"] = log_size()
        save_stations(st)
    remote = []
    if machine_of(me) != (net.get("zero") or {}).get("machine"):  # Zero is on the other computer: tell it there
        remote = (cable or ch.Cable()).push(e, net)
    return {"net": net, "me": me, "established": True, "entry": e, "pending": [x for _, x in items],
            "acked": acked, "remote": remote, "rec": rec, "relieved": relieved, "ear": ear_at_checkin(me, off, start=True if start_ear and os.environ.get("FIELDKIT_EAR_START") != "off" else None),
            "effort_warning": _effort_warning(env)}


def ear_at_checkin(me, off=False, state=None, line=None, start=None):
    """G14.27 (I-27, owner 2026-11-10: "Fieldkit was supposed to talk in real time with another session"): every
    check-in, from any agent, answers whether this station's ear (`relay listen --as STATION`) runs, and when it does
    not, gives the exact line to start it as a background command. Zero sees the same station as deaf (deaf()).
    -> None when signing off or the ear runs; else {state, start}. Never fails the check-in."""
    if off:
        return None
    try:
        from ..peers import link_relay
        st = (state or link_relay.ear_state)(me)["state"]
        if st == "running":
            return None
        r = {"state": st, "start": (line or link_relay.ear_line)(me)}
        try:
            from ..peers import ear_hub
            got = (ear_hub.ensure if start is True else start)(me) if start else None
        except Exception:  # noqa: BLE001
            got = None
        if got:
            r.update(state="started", pid=got["pid"], log=got["log"])
        return r
    except Exception:  # noqa: BLE001
        return None


def wake_claude_session(entry, net, stations=None, now=None):
    """Wake an idle Claude Desktop session at once via the existing ear_wake -> Zero WAKE relay.

    Only called for addressed `claude:<id>@<host>` recipients (never broadcast, never non-Claude, never Zero itself).
    When Zero is on the other machine, pushes the WAKE entry over the cable immediately.
    """
    to = str(entry.get("to") or "")
    if not to.startswith("claude:") or "@" not in to:
        return None
    zero = zero_of(net)
    if not zero or to == zero:
        return {"ok": False, "detail": "recipient is Zero or no Zero established"}
    try:
        from ..lifecycle import costguard
        from ..peers import ear_wake
        g = costguard.guard(to, str(entry.get("text") or ""), now=now)
        if not g["allow"]:
            if g.get("queued"):                # I-75: the note is in the log and the ledger; it reads it at its next step
                return {"ok": False, "queued": g["queued"], "guard": g,
                        "detail": f"cost guard: not woken ({g['why']}); queued for a busy session, no second worker"}
            return {"ok": False, "detail": f"cost guard: not woken, {g['why']}", "guard": g}
        st = stations if stations is not None else load_stations().get("stations", {})
        rec = st.get(to) or {}
        host_session = rec.get("host_session") or rec.get("session") or ""
        w = {"station": to, "host_session": host_session, "id": entry.get("id") or ""}
        if not ear_wake.allow(host_session or to, now, ids=[w["id"]]):   # I-58: one wake per session per window, counted
            return {"ok": False, "detail": f"woken less than {ear_wake.WAKE_WINDOW_S // 60} min ago: folded"}
        text = ear_wake.wake_text(w)
        we = append("msg", "ear-supervisor@" + machine(), to=zero, text=text, want_ack=False, now=now)
        done = ear_wake.load_woken()
        if w["id"]:
            done.add(w["id"])
            ear_wake.save_woken(done)
        remote = []
        if machine_of(zero) and machine_of(zero) != machine():
            remote = ch.Cable(timeout=CABLE_HOOK_TIMEOUT_S).push(we, net)
        return {"ok": True, "wake": text, "to": zero, "entry_id": we.get("id"), "remote": remote}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "detail": str(exc)}


ZERO_NAMES = ("zero", "0")
SEAT_KINDS = ("open", "handover", "depose", "failover")
SEAT_TAIL_B = 4 << 20


def former_zeros(net=None):
    """-> the stations that held the Zero seat: NET.yaml's list. A net older than the list is read from the log once and
    the list is written: a permanent Zero never changes seat, so waiting for the next change would read it for ever."""
    fz = (net if net is not None else load_net()).get("former_zeros")
    if isinstance(fz, list):
        return set(fz)
    out = _former_from_log()
    with contextlib.suppress(OSError), _Lock():        # a busy lock: the next note writes it
        cur = load_net()
        if is_open(cur) and "former_zeros" not in cur:
            save_net({**cur, "former_zeros": sorted(out)})
    return out


def _former_from_log(tail_b=SEAT_TAIL_B):
    """-> the stations that held the Zero seat, from the log's seat changes (the newest SEAT_TAIL_B bytes)."""
    out = set()
    for _, e in entries(max(0, log_size() - tail_b)):
        if e.get("kind") not in SEAT_KINDS:
            continue
        d = e.get("data") or {}
        for s in (d.get("previous"), ((d.get("net") or {}).get("zero") or {}).get("station")):
            if s:
                out.add(s)
    return out


def resolve_to(me, to, net, now, stations=None):
    """-> (station, forwarded_from or None, why). I-59 (2026-12-11): notes for Zero landed at superseded stations.
    "zero" (any case, "0", "zero@HOST") is the current Zero, read now from NET.yaml, never a cached station; a note to
    a station that held Zero and lost the seat, or to an ended station, goes to the current Zero instead, said."""
    zero = zero_of(net)
    if to == "*" or not zero:
        return to, None, ""
    base = to.split("@", 1)[0].lower()
    if base in ZERO_NAMES and (("@" not in to) or to.split("@", 1)[1] in (machine(), "")
                               or to.split("@", 1)[1].lower() == machine().lower()):
        return zero, None, "the current Zero"
    to = to if "@" in to else f"{to}@{machine()}"
    if to == zero or me == zero:
        return to, None, ""
    if to in former_zeros(net):
        return zero, to, f"{to} lost the Zero seat"
    rec = (stations if stations is not None else load_stations()["stations"]).get(to)
    if rec and (rec.get("off") or is_ended(rec, to, leads_of(net), now)):
        return zero, to, f"{to} has ended"
    return to, None, ""


def _roster_state(s, r, leads, zero, now):
    if is_ended(r, s, leads, now):
        return "ENDED"
    return "QUIET" if long_silent(r, s, leads, now) else shown_state(s, r, zero, now)


def _off_on_proof(s, rec, leads, now, seen, events):
    """G19.275 W42: a missing station (2+ missed check-ins, not ended) whose process is PROVEN gone (alive.proof) is
    set OFF by program, one log line, and files no inbox line. Silence is no proof: no proof (None or alive) leaves it
    MISSING as before. Zero and the 2IC are never set off here: the seat has its own path. `seen` = (misses, ended,
    state). -> the state to show."""
    m, ended, state = seen
    if s in leads or ended or m < 2 or rec.get("off"):
        return "OFF" if rec.get("off") else state
    try:
        dead, why = alive.proof(s, rec, machine())
    except Exception:  # noqa: BLE001 - an unreadable proof is no proof
        return state
    if dead is not True:
        return state
    rec["off"], rec["off_why"] = True, f"proven gone at the comms check: {why}"
    events.append(f"{s} set OFF: {why}")
    return "OFF"


def _file_quiet(due, inbox_add, events):
    """The MISSING alarm of every QUIET station that never had one for this lease, joined into one item: 280 stations
    are one line, and none loses its alarm. A failed write is tried again at the next check."""
    if not due:
        return
    title = f"net: {len(due)} station(s) MISSING for over {THIN_AFTER_S // 86400} days, not proven over"
    why = (", ".join(s for s, _ in due[:10]) + (f" and {len(due) - 10} more" if len(due) > 10 else "")
           + f". Nothing is ended on silence alone. All of them: {QUIET_HOW}")
    try:
        if inbox_add:
            inbox_add(title, why, "")
        else:
            from ..autopilot import inbox
            inbox.add(title, why, "", kind="net")
    except Exception as e:  # noqa: BLE001 - said, and tried again at the next check
        events.append(f"{len(due)} quiet station(s): inbox not written ({e})")
        return
    for _, rec in due:
        rec["inbox_lease"] = rec.get("lease_until")
    events.append(f"{len(due)} quiet station(s) -> inbox, one line")


def _tell_seat_notes(now, inbox_add):
    """The unread notes to Zero become the owner's one line. The ear does this too; on 2026-12-25 it was down for
    16 hours. -> the events."""
    try:
        from ..peers import unread_ledger
        told = unread_ledger.escalate_seat(now, inbox_add)
    except Exception as e:  # noqa: BLE001 - a broken ledger never stops the check
        return [f"unread notes to Zero not looked at: {e}"]
    return [f"{len(told)} unread note(s) to Zero -> the owner"] if told else []


def _age(seconds):
    m = int(max(0, seconds) // 60)
    return f"{m} min" if m < 120 else f"{m // 60} h"


def _last_read(zero, now):
    """-> when Zero last acked or answered a note, in words. The ledger keeps a closed row two days."""
    try:
        from ..peers import unread_ledger
        at = unread_ledger.last_read(zero)
    except Exception:  # noqa: BLE001 - a broken ledger never stops a send
        return "when it last read a note is not known"
    return f"it last read a note {_age(now - at)} ago" if at else "it read no note in the last 2 days"


def zero_silence(net, now, stations=None, to=""):
    """"" when the note is not for Zero or Zero's lease holds, else one plain line: is there proof that Zero lives, how
    long it wrote nothing, when it last read a note. Silence moves no seat."""
    zero = zero_of(net)
    if not zero or (to.split("@")[0] != "zero" and to != zero):
        return ""
    rec = (stations if stations is not None else load_stations()["stations"]).get(zero)
    return _silence_line(zero, rec or {}, now)


def _silence_line(zero, rec, now):
    if rec and misses(rec, now) == 0:
        return ""
    wrote = f"has written nothing for {_age(now - _heard(rec))}" if _heard(rec) else "has never written"
    read = _last_read(zero, now)
    if rec and alive.proof(zero, rec, machine())[0] is False:      # idle is not dead (I-60)
        return f"Zero is alive but {wrote}; {read}. The note waits."
    return (f"NO PROOF OF A LIVE ZERO: {zero} {wrote}; {read}. This note waits unread "
            "(it is in the ledger; `fieldkit zero` shows who holds the seat)")


def _roadblock_row(text, me, asked):
    """-> one plain line when the note says a roadblock: its plan row, or that there is none; "" for any other note."""
    from ..gaps import roadblock
    if not (asked or roadblock.SAID.match(text)):
        return ""
    try:
        ident, new = roadblock.write(text, me)
    except Exception as e:  # noqa: BLE001 - the note is sent all the same; the sender hears that the row is missing
        return f"NO PLAN ROW for this roadblock ({type(e).__name__}: {e}): write one, `fieldkit plan row ID --text ...`"
    return f"PLAN ROW {ident}" + (" written: it is worked on whether Zero reads this or not" if new else ": it is on the plan already")


def _send_lines(r, a):
    if r.get("queued"):
        return [r["line"]]
    fw = (r["entry"].get("data") or {}).get("forwarded_from")
    return ([f"SENT {r['entry']['id']} to {r['entry'].get('to')}" + (" (FLASH)" if a.flash else "")
             + (", wants an ack" if not a.no_ack else "")
             + (f" (FORWARDED: {fw} is not Zero any more or has ended)" if fw else "")]
            + [r[k] for k in ("plan_row", "zero_silence") if r.get(k)] + pushed_lines(r["pushed"]))


def send_note(me, text, to, flash=False, want_ack=True, roadblock=False, **kw):
    """What `fieldkit zero send` does: the note, and for a roadblock its plan row. Not inside send(): a hook reaches
    that, and a hook writes no row."""
    r = send(me, text, to, flash, want_ack, **kw)
    return dict(r, plan_row=_roadblock_row(text, me, roadblock))


def outbox_path():
    return coord() / "net-outbox.jsonl"


def _outbox_rows():
    try:
        lines = outbox_path().read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    rows = []
    for ln in lines:
        try:
            rows.append(json.loads(ln))
        except ValueError:
            continue                                       # one odd line ends no read
    return rows


def _outbox_write(rows):
    from ..core import generated
    generated.put(outbox_path(), "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))


def _recent_sends(me, now):
    return [e for _, e in entries(max(0, log_size() - 262144))
            if e.get("kind") == "msg" and e.get("from") == me and now - float(e.get("ts") or 0) < 60]


def drain_outbox(me, now=None):
    """Send the queued notes of `me`, oldest first, while the minute has room (G19.274). A note that fails stays
    in the file with its count of tries: nothing is dropped. Returns how many were sent."""
    now = time.time() if now is None else now
    rows = _outbox_rows()
    mine = [r for r in rows if r.get("from") == me]
    if not mine:
        return 0
    room = max(0, int(cfg(load_net(), "per_minute")) - len(_recent_sends(me, now)))
    sent = 0
    for r in mine:
        if sent >= room:
            break
        try:
            send(me, r["text"], r.get("to", "*"), r.get("flash", False), r.get("want_ack", True), now=now, _drain=True)
        except Exception as e:  # noqa: BLE001 - the note stays queued and counted
            r["tries"] = int(r.get("tries") or 0) + 1
            r["last_error"] = f"{type(e).__name__}: {e}"
            break
        r["sent"] = True
        sent += 1
    _outbox_write([r for r in rows if not r.get("sent")])
    return sent


def stuck_outbox(min_tries=3):
    """Queued notes that failed `min_tries` times: one finding for the reader, never a drop."""
    return [r for r in _outbox_rows() if int(r.get("tries") or 0) >= min_tries]


def _queue_over_cap(me, to, text, want_ack, net, now, skip=False):
    """G19.274: first send what waits (if the minute has room), then queue this note when the cap is reached or older
    notes still wait: it goes at the next free place, in order; never refused, never dropped. None = send it now."""
    if skip:
        return None                                        # a flash, or the drain's own send
    drain_outbox(me, now)
    recent = _recent_sends(me, now)
    queued = [r for r in _outbox_rows() if r.get("from") == me]
    if len(recent) >= int(cfg(net, "per_minute")) or queued:
        _outbox_write(_outbox_rows() + [{"from": me, "to": to, "text": text, "flash": False,
                                         "want_ack": want_ack, "ts": now, "tries": 0}])
        place = len(queued) + 1
        return {"entry": {"id": f"queued-{place}", "to": to, "data": {}}, "pushed": [], "wake": None,
                "zero_silence": None, "queued": place,
                "line": f"QUEUED, place {place}: sent in order when the minute has room"}
    return None


def send(me, text, to="*", flash=False, want_ack=True, channels=None, now=None, wake=None, _drain=False):
    now = time.time() if now is None else now
    net = load_net()
    if not is_open(net):
        raise Refused("no net is established (fieldkit zero open)")
    to, forwarded, fwhy = resolve_to(me, to, net, now)
    if forwarded:                                          # logged: the entry says who it was for and why it moved
        text = f"[for {forwarded}, forwarded to Zero: {fwhy}] {text}"
    held = _queue_over_cap(me, to, text, want_ack, net, now, skip=_drain or flash)
    if held:
        return held
    to = to if to == "*" or "@" in to else f"{to}@{machine()}"
    st = load_stations()["stations"]
    expect = [to] if to != "*" else [s for s, r in st.items() if s != me and state_of(r, now) != "OFF"]
    data = {"expect": expect, "flash": flash} if want_ack else {"flash": flash}
    if forwarded:
        data.update(forwarded_from=forwarded, forwarded_why=fwhy)
    e = append("msg", me, to=to, text=text, want_ack=want_ack, data=data, now=now)
    _ledger(e, expect)                                     # unread_ledger: owner + age until acked or answered
    pushed = _push(e, net, channels or ch.default(), now, flash)
    wake_res = None
    # I-54/I-55: the Hub is the live line. Posted there, the reader PULLS it (its hook shows a few bytes), so no
    # session is woken with the whole message; the log above stays the signed record and the ledger still counts it.
    hubbed = False
    if not flash:
        from ..hub import client as hub
        hubbed = hub.bridge_send(e)
        if hubbed:
            pushed = list(pushed) + [{"channel": "hub", "target": to, "ok": True, "detail": "posted to the agents' net"}]
    if not hubbed and to.startswith("claude:") and "@" in to and not str(me).startswith("ear-supervisor@"):
        wake_fn = wake_claude_session if wake is None else wake
        wake_res = wake_fn(e, net, st, now)
        if isinstance(wake_res, dict) and wake_res.get("ok"):
            pushed = list(pushed) + [{"channel": "wake", "target": to, "ok": True,
                                      "detail": f"woke via Zero ({wake_res.get('wake')})"}]
    return {"entry": e, "pushed": pushed, "wake": wake_res, "zero_silence": zero_silence(net, now, st, to)}


def _ledger(e, owners):
    """Register a message that wants an ack in the unread ledger (fieldkit/peers/unread_ledger.py), one row per owner.
    A broken ledger never stops a send; the ear's sync takes the note in from the log anyway."""
    if not e.get("want_ack"):
        return
    try:
        from ..peers import unread_ledger
        for o in owners:
            if o and o != "*":
                unread_ledger.register("net", e["id"], o, e.get("from"), e.get("text", ""), ts=e.get("ts"))
    except Exception:  # noqa: BLE001
        pass


def ack(me, ref, now=None, did=""):
    """An ack. A note of a KPI alarm is closed only by `did` naming a plan row or a commit (alarmladder.answered)."""
    e = append("ack", me, ref=ref, now=now)
    try:
        from ..github import alarmladder
        e["alarm"] = alarmladder.answered(ref, did, time.time() if now is None else now)
    except Exception:  # noqa: BLE001 - an ack is never lost to the ladder
        pass
    return e


def ack_lines(ref, me, e):
    stays = [f"ALARM STAYS OPEN: a bare ack is no action. NEXT: fieldkit zero ack {ref} --did G12.3"] if e.get("alarm") == "bare" else []
    if e.get("alarm") == "action":
        stays = ["ALARM: the action is written down. It closes when its cause is gone; a cause that still stands reaches the owner."]
    if e.get("alarm") == "ended":
        stays = ["ALARM ENDED before this answer: its cause is gone. Nothing more to do."]
    return [f"ACKED {ref} as {me} (log seq {e['seq']})"] + stays


def rollcall(me, epoch=None, answer=None, channels=None, now=None):
    now = time.time() if now is None else now
    ingest_cable()
    net = load_net()
    require_zero(net, me, epoch)
    st = load_stations()["stations"]
    expect = sorted(s for s, r in st.items() if s != me and state_of(r, now) != "OFF")
    deadline = now + float(answer or cfg(net, "answer_min")) * 60
    off = log_size()
    e = append("rollcall", me, text="report your sitrep", want_ack=False,
               data={"deadline": deadline, "expect": expect}, now=now)
    with _Lock():
        net = load_net()
        net["rollcall"] = {"id": e["id"], "deadline": deadline, "offset": off,
                           "at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))}
        save_net(net)
    return {"entry": e, "expect": expect, "pushed": _push(e, net, channels or ch.default(), now)}


# ---------------------------------------------------------------- what is out there

def discover(now, hours=None, adapters=None, sessions=None, devices=None):
    """Stations that never checked in but are there: recent Claude Code / Antigravity sessions, live Gorilla OpenCode
    sessions, cable peers. -> [{station, kind, via, detail}]."""
    out = []
    try:
        from ..tokens import session_cost as sc
        for a in adapters if adapters is not None else sc.adapters_for("all"):
            for p in a.sessions()[:40]:
                try:
                    age = now - p.stat().st_mtime
                except OSError:
                    continue
                if age <= (hours or 1) * 3600:
                    k = "claude" if a.name == "claude-code" else a.name
                    via = "room" if k == "claude" else (ch.antigravity_via() if k == "antigravity" else "pull")
                    out.append({"station": f"{k}:{p.stem[:8]}@{machine()}", "kind": k,
                                "via": via,
                                "detail": f"transcript active {int(age // 60)} min ago"})
    except Exception:  # noqa: BLE001 - discovery is a hint; it never fails a roll call
        pass
    try:
        from ..peers import peers
        for s in (sessions or peers.sessions)():
            out.append({"station": f"opencode:{s['name']}@{machine()}", "kind": "opencode", "via": "opencode",
                        "detail": f"Gorilla OpenCode pid {s.get('pid')}"})
    except Exception:  # noqa: BLE001
        pass
    try:
        for d in (devices if devices is not None else ch.Cable().devices()):
            out.append({"station": f"*@{d}", "kind": "cable", "via": "cable", "detail": f"cable peer {d}"})
    except Exception:  # noqa: BLE001
        pass
    return out


def _missing_word(rec, s, net, now):
    """A station that is not there: QUIET when it is known and silent for days, else MISSING."""
    return "QUIET" if rec and long_silent(rec, s, leads_of(net), now) else "MISSING"


def roll(net, now, found=None):
    """The last roll call, station by station: ANSWERED / PENDING / LATE / MISSING / UNREGISTERED."""
    rc = net.get("rollcall") or {}
    st = load_stations()["stations"]
    rows, answered = [], {}
    if rc:
        for _, e in entries(int(rc.get("offset") or 0)):
            if e.get("kind") == "checkin" and e.get("ref") == rc["id"] and (e.get("data") or {}).get("sitrep"):
                answered[e["from"]] = e
        expect = next((e.get("data", {}).get("expect", []) for _, e in entries(int(rc.get("offset") or 0))
                       if e.get("id") == rc["id"]), [])
    else:
        expect = []
    zero = zero_of(net)
    for s in sorted(set(expect) | set(answered) | {s for s, r in st.items() if state_of(r, now) != "OFF"}):
        if s == zero:
            continue
        rec = st.get(s, {})
        if s not in answered and rec and (rec.get("gone") or is_ended(rec, s, leads_of(net), now)):
            continue                                  # proven gone: shown once by `zero check`, then dropped
        if s in answered:
            status = "INCOMPLETE" if sitrep_missing((answered[s].get("data") or {}).get("sitrep")) else "ANSWERED"
        elif state_of(rec, now) == "MISSING" or not rec:
            status = _missing_word(rec, s, net, now)
        elif rc and now < float(rc.get("deadline") or 0):
            status = "PENDING"
        elif rc:
            status = "LATE"
        else:
            status = state_of(rec, now)
        rows.append({"station": s, "status": status, "sitrep": (answered.get(s) or {}).get("data", {}).get("sitrep"),
                     "last": rec.get("last"), "kind": rec.get("kind") or kind_of(s), "host_session": rec.get("host_session"),
                     "session": rec.get("session"), "has_order": bool(rec.get("order") and not rec["order"].get("closed")),
                     "missing_parts": sitrep_missing((answered.get(s) or {}).get("data", {}).get("sitrep"))
                     if s in answered else [],
                     "name": rec.get("name"), "tag": tag_of(s) or rec.get("tag") or "", "ear": ear_label(rec, status)})
    known = set(st) | set(answered) | ({zero} if zero else set())
    devices_with_stations = {machine_of(s) for s in known}
    for f in found or []:
        if f["kind"] == "cable":
            if f["station"].split("@")[1] not in devices_with_stations:
                rows.append({"station": f["station"], "status": "NO STATION", "kind": "cable",
                             "detail": f"{f['detail']}: no station there has checked in"})
        elif f["station"] not in known:
            rows.append({"station": f["station"], "status": "UNREGISTERED", "kind": f["kind"],
                         "detail": f"{f['detail']}; " + ("pull only" if f["via"] == "pull" else f"reached via {f['via']}")})
    return {"rollcall": rc, "rows": rows, "unanswered": unanswered(rows)}


def act_line(station, host_session=None, kind=None, has_order=False):
    """The one exact line Zero can act on for a station that does not answer. Deterministic: a desktop session with a
    known host id is nudged by the app's send_message; one holding an order is relieved; any other is sent the call."""
    kind = kind or kind_of(station)
    if kind == "claude" and host_session:
        return f"send_message {host_session}"
    if has_order:
        return f"fieldkit zero checkin --relieve {station}   (run by its relief session)"
    return f'fieldkit zero send --to {station} "comms check: report your sitrep (fieldkit zero checkin)"'


def unanswered(rows):
    """P24: every station that did not answer the comms check (LATE or MISSING) with its session id, its desktop host
    session when known, and the one exact line to act on. Sorted by station; no guessing."""
    out = []
    for r in sorted(rows, key=lambda x: x["station"]):
        if r.get("status") not in ("LATE", "MISSING") and r.get("state") not in ("SILENT", "MISSING"):
            continue
        out.append({"station": r["station"], "status": r.get("status") or r.get("state"),
                    "session": r.get("session") or "", "host_session": r.get("host_session") or "",
                    "act": act_line(r["station"], r.get("host_session"), r.get("kind"), r.get("has_order"))})
    return out


def unanswered_lines(items):
    return [f"  UNANSWERED {x['station']} ({x['status']}) session {x['session'] or 'unknown'}"
            + (f", desktop host {x['host_session']}" if x["host_session"] else "") + f": {x['act']}" for x in items]


def roll_level(rows):
    s = {r["status"] for r in rows}
    return ALARM if "MISSING" in s else WARN if s & {"LATE", "PENDING", "SILENT", "QUIET", "NO STATION", "INCOMPLETE"} else OK


# ---------------------------------------------------------------- the cable: store-and-forward from the far side

def _to_opencode(e, net, opencode=None):
    """I-27: a msg or roll call from the other computer for an OpenCode session here (its station, or every station)
    is pushed to it through fieldkit peers (named pipe / Unix socket, same account; no port) as it is ingested, with
    the line that answers it over the cable. -> the push rows. Never raises."""
    to = e.get("to") or "*"
    try:
        if to == "*":
            oc = opencode or ch.OpenCode()
        elif to.startswith("opencode:") and machine_of(to) == machine():
            name = to.split(":", 1)[1].split("@", 1)[0]
            oc = opencode or ch.OpenCode(sessions=lambda: [{"name": name}])
        else:
            return []
        return oc.push(dict(e, text=f"{e.get('text', '')} (answer: fieldkit zero send --as opencode:NAME --to "
                                    f"{e.get('from')} \"TEXT\")"), net)
    except Exception:  # noqa: BLE001 - a dead OpenCode never stops the ingest
        return []


def _executed(e, now):
    try:
        from . import failover
        failover.executed(e, now)
    except Exception as x:  # noqa: BLE001 - no ack is a finding at the sender's deadline, never a lost ingest
        append("refused", "net", ref=e.get("id"), text=f"the ack of a seat change was not sent: {x}", now=now)


def ingest_cable(items=None, now=None):
    """Net entries that came over the cable go into this log (once, by id); a far Zero's announcement updates this
    computer's mirror of NET.yaml only with a HIGHER epoch; the same epoch with another Zero is split-brain, logged
    and refused. -> number ingested."""
    now = time.time() if now is None else now
    st = load_stations()
    since = since0 = int(st["meta"].get("cable_since") or 0)
    try:
        got = items if items is not None else ch.inbox_items(since)
    except Exception:  # noqa: BLE001 - not paired, no inbox: nothing came
        return 0
    seen = set(st["meta"].get("seen_ids") or [])
    seen0 = len(seen)
    n = 0
    for num, e in got:
        since = max(since, int(num))
        if e.get("id") in seen:                       # pushed again: the first ack was lost
            here = load_net()
            if int(((e.get("data") or {}).get("net") or {}).get("epoch") or -1) == int(here.get("epoch") or 0):
                _executed(e, now)
            continue
        seen.add(e["id"])
        k = e.get("kind")
        net = load_net()
        bad = [m for m in (e.get("from_host"), machine_of(str(e.get("from") or ""))) if m and m in (net.get("revoked") or {})]
        if bad:                                       # failover.py: a revoked computer's notes and claims are refused
            append("refused", "net", ref=e.get("id"), text=f"revoked computer {bad[0]}: {k} from {e.get('from')} refused",
                   now=now)
            continue
        if k in ("open", "handover", "close", "depose", "failover"):
            far = (e.get("data") or {}).get("net") or {}
            far_epoch, here = int(far.get("epoch") or e.get("epoch") or 0), int(net.get("epoch") or 0)
            far_zero = (far.get("zero") or {}).get("station")
            if far_epoch > here or (k == "close" and far_epoch == here and far_zero == zero_of(net)):
                mirror = dict(far, mirror_of=e.get("from_host"),
                              updated=time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now)))
                with _Lock():
                    save_net(mirror)
            elif far_epoch == here and far_zero and far_zero != zero_of(net):
                append("refused", "net", text=f"split-brain: {far_zero} claims epoch {far_epoch}, Zero here is "
                       f"{zero_of(net)}", data={"far": far}, now=now)
                continue
            elif far_epoch < here:
                append("refused", "net", ref=e.get("id"), text=f"stale epoch {far_epoch} from {e.get('from')} "
                       f"(here {here})", now=now)
                continue
        if k == "checkin":
            with _Lock():
                s2 = load_stations()
                d = e.get("data") or {}
                renew(s2, e["from"], net, now, via="cable", sitrep=d.get("sitrep"),
                      sitrep_ref=e.get("ref") if d.get("sitrep") else None, off=d.get("off"), tag=d.get("tag"),
                      ear=d.get("ear") if isinstance(d.get("ear"), dict) else None)
                s2["meta"] = st["meta"]
                st = s2
                save_stations(st)
        append(k, e.get("from"), to=e.get("to", "*"), text=e.get("text", ""), ref=e.get("ref"),
               data=dict(e.get("data") or {}, relayed=e.get("from_host")), want_ack=e.get("want_ack", False),
               eid=e["id"], now=now, epoch=e.get("epoch"))
        _executed(e, now)
        if k == "state":                              # replica.py: kept for the day this computer takes the seat
            try:
                from . import replica
                replica.store(e)
            except Exception as x:  # noqa: BLE001 - said; the next snapshot replaces it
                append("refused", "net", ref=e.get("id"), text=f"state snapshot not kept: {x}", now=now)
        if k in ("msg", "rollcall"):
            _to_opencode(e, net)
        if k == "msg" and e.get("want_ack"):
            _ledger(e, (e.get("data") or {}).get("expect") or [e.get("to", "*")])
        n += 1
    if since == since0 and len(seen) == seen0:       # C6: nothing came, nothing rewritten
        return n
    with _Lock():
        s3 = load_stations()
        s3["meta"].update(cable_since=since, seen_ids=sorted(seen)[-2000:])
        save_stations(s3)
    return n


# ---------------------------------------------------------------- the ears (I-27)

def _ear_of(station):
    """This computer's station's ear for the check-in (fieldkit/peers/link_relay.py), or None. Never raises."""
    try:
        from ..peers import link, link_relay
        return link_relay.ear_brief(station) if link.household() else None
    except Exception:  # noqa: BLE001 - the hook informs; it never fails a tool call
        return None


def ear_label(rec, state):
    """'running' / 'NOT RUNNING (N unheard)' for a Claude or Antigravity station that reported its ear; '' otherwise."""
    ear = rec.get("ear") if isinstance(rec.get("ear"), dict) else None
    if not ear or rec.get("kind", kind_of(rec.get("station", ""))) not in (None, "claude", "antigravity"):
        return ""
    if ear.get("state") == "running":
        return "running"
    return f"NOT RUNNING ({int(ear.get('unheard') or 0)} unheard)"


EAR_RESTART_S = 300   # a live session's hook starts a deaf ear again at most this often (G14.27)

def deaf(rows):
    """Stations that are up and whose ear is not running: a finding of the comms check, not noise (I-27)."""
    return sorted(r["station"] for r in rows if str(r.get("ear") or "").startswith("NOT RUNNING")
                  and r.get("state") in ("UP", "SILENT"))


# ---------------------------------------------------------------- the comms check

def unacked(net, now):
    """Messages that want an ack, with the stations that have not acked: [{entry, missing, attempts}]."""
    idx = _ack_index()
    out = []
    for e in idx["wanting"]:
        miss = _waits(idx, e)
        if miss:
            e = {**e, "data": {**e["data"], "expect": _expects(idx, e)}}
            out.append({"entry": e, "missing": miss, "attempts": 1 + idx["tries"].get(e["id"], 0)})
    return out


def _cable_layer(device):
    """True when the ladder finds the peer silent on every rung (down, asleep or unplugged): it is off, not lost."""
    from ..peers import link_heal, link_off
    try:
        rows, facts = link_heal.ladder(device)
        return link_off.looks_off(link_heal.verdict(rows, facts)[0])
    except (ValueError, OSError):
        return False


def _page_owner(st, net, watchdog, inbox_add, events):
    """A "page" nobody is told about is lost: the watchdog cannot act, so it becomes one inbox item (the owner's daily
    review), once per lapsed lease of that Zero."""
    z = zero_of(net)
    mark = f"{z}|{(st['stations'].get(z) or {}).get('lease_until')}"
    if st.setdefault("meta", {}).get("paged") == mark:
        return
    title, why = f"net: Zero {z} is gone and the watchdog cannot replace it", str(watchdog.get("why") or "")
    try:
        if inbox_add:
            inbox_add(title, why, "")
        else:
            from ..autopilot import inbox
            inbox.add(title, why + " (Zero checks with: fieldkit zero rollcall)", "", kind="net")
        st["meta"]["paged"] = mark
    except Exception as e:  # noqa: BLE001 - said, and tried again at the next check
        events.append(f"page not filed: {e}")


def renew_ear(station, seen=(0, False, ""), state_fn=None, start=None):
    """G19.275 W88: a station that checked in on THIS computer and whose ear has ended (state "stopped") gets its ear again
    at the comms check, so a quiet session does not go deaf after 12 h. A station with no ear ever ("never") is left alone.
    -> a list with one event line, or [] when nothing was started. Never raises."""
    from ..peers import link_relay
    try:
        misses_, ended, state = seen
        live = misses_ == 0 and not ended and state not in ("OFF", "IDLE")
        if not live or machine_of(station) not in (None, "", machine()):
            return []
        if (state_fn or link_relay.ear_state)(station).get("state") != "stopped":
            return []
        r = (start or link_relay.start_ear)(station)
    except Exception:  # noqa: BLE001
        return []
    return [f"{station} ear renewed (pid {r['pid']})"] if r else []


def check(heal=False, channels=None, now=None, reviver=None, inbox_add=None, board=True, cable=None, command_kw=None, classify=None):
    now = time.time() if now is None else now
    ingest_cable()
    try:                                  # P23: the refusals ledger of both computers meets at every comms check (15 min),
        from .. import refusals           # not in the prompt hook, which a dead cable would stall 3 s on every prompt
        refusals.sync_quiet()
    except Exception:  # noqa: BLE001
        pass
    net = load_net()
    if not is_open(net):
        return {"established": False, "net": net, "level": NONET}
    from . import failover                            # the watchdog: lease-expiry failover, quorum-gated, no model
    watchdog = failover.tick_quiet(now)
    if watchdog.get("action") == "failover":
        net = load_net()
    st = load_stations()
    rows, events = [], []
    if machine_of(zero_of(net)) == machine():         # Zero's heartbeat on the witness device (witness.py)
        from . import witness
        said = witness.beat(net, now or time.time())
        if said:
            events.append(said)
    if watchdog.get("action") not in ("none", None):
        events.append(f"watchdog {watchdog['action']}: {watchdog.get('why') or watchdog.get('to')}")
    if watchdog.get("action") == "page":
        _page_owner(st, net, watchdog, inbox_add, events)
    leads = {zero_of(net), (net.get("2ic") or {}).get("station")}
    quiet_due = []
    for s, rec in sorted(st["stations"].items()):
        state, m = state_of(rec, now), misses(rec, now)
        # A station the hook checked in renews only while its session makes calls: two missed leases mean the
        # session ended or sits idle, which nobody can act on (59 of 83 inbox items, 2026-10-25..27, were these).
        # Zero, the 2IC and stations that check in by hand keep the alarm; a hung headless job is liveness's.
        ended = is_ended(rec, s, leads, now)
        if ended:
            state = "ENDED"
            if rec.get("via") != "hook":              # proven gone (no session, no process): shown once, then dropped
                if rec.get("gone"):
                    continue
                rec["gone"] = now
                events.append(f"{s} GONE: {gone_proof(s, rec)[1]}")
        else:
            state = _roster_state(s, rec, leads, zero_of(net), now)
        state = _off_on_proof(s, rec, leads, now, (m, ended, state), events)     # G19.275 W42
        rows.append({"station": s, "state": state, "misses": m, "last": rec.get("last"), "kind": rec.get("kind"),
                     "ear": ear_label(rec, state),
                     "session": rec.get("session"), "host_session": rec.get("host_session"),
                     "has_order": bool(rec.get("order") and not rec["order"].get("closed"))})
        events.extend(renew_ear(s, (m, ended, state)))   # G19.275 W88
        if state in ("OFF", "IDLE") or m == 0:
            continue
        if miss_due(int(rec.get("logged_miss") or 0), m, ended):
            append("miss", "net", to=s, text=f"{s} {'SILENT' if m == 1 else state}: {m} missed check-in(s)",
                   data={"misses": m}, now=now)
            rec["logged_miss"] = m
            events.append(f"{s} {state}")
        if m >= 2 and not ended and rec.get("inbox_lease") != rec.get("lease_until"):
            if state == "QUIET":
                quiet_due.append((s, rec))
                continue
            title = f"net: station {s} MISSING (2 missed check-ins)"
            why = (f"Zero {zero_of(net)} has not heard {s} since "
                   f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(float(rec.get('last') or 0)))}. "
                   "Its session may have ended, hung, or lost the cable.")
            try:
                if inbox_add:
                    inbox_add(title, why, "")
                else:
                    from ..autopilot import inbox
                    inbox.add(title, why + " (Zero checks with: fieldkit zero rollcall)", "", kind="net")
                rec["inbox_lease"] = rec.get("lease_until")
                events.append(f"{s} -> inbox")
            except Exception as e:  # noqa: BLE001
                events.append(f"{s}: inbox not written ({e})")
    _file_quiet(quiet_due, inbox_add, events)
    events += _tell_seat_notes(now, inbox_add)
    with _Lock():
        cur = load_stations()
        for s, rec in st["stations"].items():
            if s in cur["stations"]:
                for k in ("logged_miss", "inbox_lease", "gone", "off", "off_why"):
                    if k in rec:
                        cur["stations"][s][k] = rec[k]
        thinned = thinned_line(thin(cur, leads, now))
        save_stations(cur)
    events += thinned
    retried, undelivered = [], []
    for u in unacked(net, now):
        if u["attempts"] > int(cfg(net, "retries")):
            undelivered.append({"id": u["entry"]["id"], "missing": u["missing"], "text": u["entry"].get("text", "")})
            continue
        if now - float(u["entry"].get("ts") or 0) < 60 * float(cfg(net, "interval_min")) / 3:
            continue                                  # give it a third of an interval before the first retry
        pushed = _push(u["entry"], net, channels or ch.default(), now, (u["entry"].get("data") or {}).get("flash"))
        if any("held" in p["detail"] for p in pushed):
            continue
        append("retry", "net", ref=u["entry"]["id"], data={"missing": u["missing"]}, now=now)
        retried.append(u["entry"]["id"])
    from ..peers import link_off                    # lazy: the hook never needs the cable code (hook speed)
    cab = cable or ch.Cable()
    links = []
    for d in cab.devices():
        r = cab.hello(d)
        row = {"device": d, "ok": bool(r.get("ok")), "detail": "answers" if r.get("ok") else str(r.get("error"))}
        if r.get("ok"):
            link_off.clear(d)
        elif link_off.is_off(d):
            row.update(off=True, detail="off: switched off or asleep, not retried until it answers")
        elif (classify or _cable_layer)(d):
            row.update(off=True, detail="off: no ping and no neighbor entry; marked off, not retried until it answers")
            link_off.mark(d, row["detail"])
        elif heal:
            try:
                if reviver:
                    rc = reviver(d)
                else:
                    from ..peers import link_heal
                    rc = link_heal.revive(d)
                row["revived"] = rc == 0
                row["detail"] += "; REVIVED by peers link heal" if rc == 0 else "; heal could not revive it (inbox)"
                append("miss" if rc else "checkin", "net", to=f"*@{d}", text=f"cable {d}: {row['detail']}", now=now)
            except Exception as e:  # noqa: BLE001
                row["detail"] += f"; heal failed: {e}"
        links.append(row)
    try:                                              # set 2: orders, drift, idle, archive, the wake (command.py)
        from . import command
        cmd = command.sweep(net, now, inbox_add=inbox_add, board=board, **(command_kw or {}))
    except Exception as e:  # noqa: BLE001 - the comms check still reports the net
        cmd = {"error": str(e), "findings": [], "new": []}
    late = failover.unexecuted(now)                   # a seat change the other computer never said it adopted
    if late:
        from . import pace                            # P cable, then A ssh; C the log keeps it, E the item below
        rung, _ = pace.push(late, net, cable=cab)
        events.append(f"{late['kind']} {late['id']} not acked by the other computer: pushed again (PACE {rung})")
        with _Lock():
            cur = load_stations()
            told = cur["meta"].get("handover_unacked") == late["id"]
        if not told:
            title, why = "net: the other computer has not adopted the new Zero", late.get("text", "")
            try:
                if inbox_add:
                    inbox_add(title, why, "")
                else:
                    from ..autopilot import inbox
                    inbox.add(title, why + " (Zero checks with: fieldkit zero rollcall)", "", kind="net")
                with _Lock():
                    cur = load_stations()
                    cur["meta"]["handover_unacked"] = late["id"]
                    save_stations(cur)
            except Exception as x:  # noqa: BLE001 - said, and tried again at the next check
                events.append(f"page not filed: {x}")
    try:                                              # the orders must survive this computer (replica.py)
        from . import replica
        said = replica.sync(net, cable=cab, now=now)
        if said:
            events.append(said)
    except Exception as x:  # noqa: BLE001 - the comms check still reports the net
        events.append(f"state not replicated: {x}")
    from ..peers import ear_wake as _ew               # P28 A: deaf stations with a note waiting > 20 s
    waiting_deaf = _ew.deaf_waiting(_ew.scan(now)[1])
    level = (ALARM if any(r["state"] == "MISSING" for r in rows) or any(not x["ok"] and not x.get("revived") and not x.get("off") for x in links)
             else WARN if any(r["state"] in ("SILENT", "QUIET") for r in rows) or undelivered or cmd.get("findings")
             or late or deaf(rows) or len(waiting_deaf) >= _ew.DEAF_WARN else OK)
    out = {"established": True, "deaf_waiting": waiting_deaf, "net": net, "rows": rows, "events": events, "retried": retried, "deaf": deaf(rows),
           "undelivered": undelivered, "links": links, "level": level, "command": cmd,
           "unanswered": unanswered([r for r in rows if r["state"] in ("SILENT", "MISSING")])}
    if board:
        try:
            out["board"] = write_board(board_row(net, rows, now))
        except OSError as e:
            out["board"] = f"not written: {e}"
    return out


# ---------------------------------------------------------------- the PLAN.md Board row

BOARD_KEY = "| Net (fieldkit zero) |"


def _quiet_part(rows):
    n = [r["state"] for r in rows].count("QUIET")
    return f"; {n} QUIET" if n else ""


def board_row(net, rows, now):
    up = [r["station"] for r in rows if r["state"] == "UP"]
    silent = [r["station"] for r in rows if r["state"] == "SILENT"]
    missing = [r["station"] for r in rows if r["state"] == "MISSING"]
    sec = (net.get("2ic") or {}).get("station") or "none"
    state = (f"{len(up)} UP" + (f"; SILENT: {', '.join(silent)}" if silent else "")
             + (f"; MISSING: {', '.join(missing)}" if missing else "") + _quiet_part(rows))
    return (f"{BOARD_KEY} ZERO ESTABLISHED: Zero {tagged_station(zero_of(net))}, epoch {net.get('epoch')}, 2IC "
            f"{tagged_station(sec) if sec != 'none' else sec} | {state} "
            f"(written by the comms check) | `fieldkit zero` for the roll; MISSING stations go to `fieldkit inbox` |")


def write_board(row, plan=None, key=BOARD_KEY):
    """Replace the net's own row (the one starting with `key`) on the Board, or add it under the Board's header;
    nothing else is touched. -> "written" / "unchanged" / "no board"."""
    plan = Path(plan or coord() / "PLAN.md")
    if not plan.is_file():
        return "no board"
    text = plan.read_text(encoding="utf-8")
    lines = text.split("\n")
    for i, ln in enumerate(lines):
        if ln.startswith(key):
            if ln == row:
                return "unchanged"
            lines[i] = row
            break
    else:
        b = next((i for i, ln in enumerate(lines) if ln.startswith("## Board")), None)
        if b is None:
            return "no board"
        sep = next((i for i in range(b, min(b + 8, len(lines))) if lines[i].startswith("|---")), None)
        if sep is None:
            return "no board"
        lines.insert(sep + 1, row)
    _atomic(plan, "\n".join(lines))
    return "written"


# ---------------------------------------------------------------- the hook rider (fieldkit/autopilot/room.py)

def hook_line(call, event, now=None):
    """The machine tag line (peers/machine.py: at SessionStart and a session's first prompt, net or no net), then the
    net's own lines. Never raises."""
    try:
        from ..peers import machine as machine_tags
        tagline = machine_tags.hook_line(call, event)
    except Exception:  # noqa: BLE001
        tagline = ""
    try:                                              # I-54/I-55: new #main lines in a few bytes (fieldkit/hub)
        from ..hub import client as hub
        if event == "SessionStart":
            hub.ensure()                              # R9: the room starts by itself with the first session
        hubline = hub.hook_line()
    except Exception:  # noqa: BLE001
        hubline = ""
    return "\n".join(x for x in (tagline, _net_line(call, event, now), hubline) if x)


def _hook_ingest(now):
    """What came over the cable, at most once a minute from the hook: without it a computer that is not Zero's never
    learns the net is open, so its sessions never check in (C2, 2026-10-28: the VAIO held Zero's open and 8 handovers
    unread in its link inbox, no NET.yaml, 0 stations). Never raises."""
    try:
        with _Lock():
            st = load_stations()
            if not _ingest_due(st, now):
                return 0
            save_stations(st)
        return ingest_cable(now=now)
    except Exception:  # noqa: BLE001
        return 0


def _ingest_due(st, now):
    """True (and the time stamped in st, which the caller saves before ingesting) once a minute per computer."""
    if now - float(st["meta"].get("hook_ingest_at") or 0) < RENEW_EVERY_S:
        return False
    st["meta"]["hook_ingest_at"] = now
    return True


def _auto_assume(me, net, event, now):
    """The hook of a live session, when Zero stopped checking in. The seat moves only when Zero is proven dead
    (zero_state MISSING) and only to the named 2IC (owner 2026-12-11, I-60: a takeover starts a cold Zero that rereads
    everything, and an idle Zero is not a dead one). An IDLE Zero with old unread traffic is woken instead.
    -> the lines to show."""
    zero = zero_of(net)
    if event not in ("UserPromptSubmit", "SessionStart") or not zero or zero == me:
        return []
    if os.environ.get("FIELDKIT_JOB_DIR"):
        # 2026-11-10: headless job T-20261110-062546 (d9fb524b) assumed Zero at 07:25 and exited at 07:26, leaving
        # the seat MISSING for 9 hours with 40 cable notes unheard. A job that ends on its own never holds the seat.
        return []
    stations = load_stations()["stations"]
    zrec = stations.get(zero)
    if zrec is None:
        return []
    state = zero_state(zero, zrec, now)
    if state == "IDLE":
        return _wake_idle_zero(me, net, zrec, now)
    if state != "MISSING":
        return []
    sec = (net.get("2ic") or {}).get("station")
    if sec == me:
        try:
            r = handover(me, assume=True, now=now)
            return [f"NET: Zero {zero} was proven dead; you are the 2IC and assumed Zero (epoch {r['net']['epoch']}). "
                    "Announce it: fieldkit zero rollcall"]
        except Refused:                               # a far Zero answering the cable, or another station won
            return []
    if sec and state_of(stations.get(sec) or {}, now) == "UP":
        return []                                     # the 2IC is there: its own hook assumes
    return _report_dead_zero(me, net, zero, sec, now)


def _once(key, value):
    """True the first time `value` is stamped under `key` in the stations meta (one note per event, net wide)."""
    with _Lock():
        st = load_stations()
        if st["meta"].get(key) == value:
            return False
        st["meta"][key] = value
        save_stations(st)
    return True


def _report_dead_zero(me, net, zero, sec, now):
    """Zero is proven dead and no 2IC can take over: one inbox item and one room line, never a takeover."""
    if not _once("dead_zero_told", f"{zero}|{net.get('epoch')}"):
        return []
    text = (f"Zero {zero} is dead and " + (f"the 2IC {sec} is not UP" if sec else "no 2IC is named")
            + f": the seat stays where it is until the owner moves it, e.g. to {me}")
    try:
        from ..autopilot import inbox, room
        inbox.add(f"net: Zero {zero} is dead, nobody may take the seat", text,
                  f'fieldkit zero depose --why "Zero is dead, move the seat" --to {me}', kind="net")
        room.append(room.line_for(me.split(":", 1)[-1].split("@")[0], os.getcwd(), "net", "zero-dead", text, now=now))
    except Exception:  # noqa: BLE001 - the line below still tells this session
        pass
    return [f"NET: {text} (filed once: fieldkit inbox ledger)"]


def _wake_idle_zero(me, net, zrec, now):
    """Instead of taking the seat: when traffic for an IDLE Zero has waited ZERO_WAKE_AGE_S, send it one wake. Once
    per idle spell (until Zero reads again). A system note, so the Zero ear hears it."""
    zero, seen = zero_of(net), zrec.get("seen_off")
    if seen is None:
        return []
    waiting = [e for _, e in iter_entries(min(int(seen), log_size())) if e.get("to") == zero and e.get("kind") == "msg"
               and not str(e.get("from")).startswith("net-wake@") and now - float(e.get("ts") or now) >= ZERO_WAKE_AGE_S]
    if waiting:
        done = _acked({e["id"] for e in waiting}, zero)
        waiting = [e for e in waiting if e["id"] not in done]
    if not waiting or not _once("zero_wake", f"{zero}|{seen}"):
        return []
    text = (f"WAKE: {len(waiting)} message(s) for you unread over {ZERO_WAKE_AGE_S // 60} min. Read them: "
            "fieldkit zero checkin")
    try:
        send(f"net-wake@{machine()}", text, to=zero, flash=True, now=now)
    except Refused:
        return []
    host = zrec.get("host_session")
    return [f"NET: Zero {zero} is IDLE (alive, between turns) with unread messages; it was woken, the seat stays."
            + (f" If you can message sessions, relay once to {host}: {text}" if host else "")]


def _net_line(call, event, now=None):
    """Every Claude Code session on this computer: checked in by the hook (the lease renewed at most once a minute),
    shown its unseen net traffic (acked), told once who Zero is. Zero is told which stations went quiet, once per
    change. Nothing when no net is open (net discipline: silence). Never raises."""
    try:
        from . import switch
        if not switch.enabled():                      # G13.11 part 10: Zero is off, the hook says nothing about it
            return ""
        now = time.time() if now is None else now
        sid = call.get("session_id")
        if not sid:
            return ""
        net = load_net()
        if not is_open(net):
            _hook_ingest(now)                         # the cable may be what opens the net here (C2)
            net = load_net()
            if not is_open(net):
                return ""
            ingest = False
        else:
            ingest = None
        me = hook_station(sid, kind=call.get("_agent_kind"))
        out = []
        far = machine_of(me) != (net.get("zero") or {}).get("machine")
        with _Lock():
            st = load_stations()
            rec = st["stations"].get(me)
            new = rec is None
            before = json.dumps(rec, sort_keys=True, default=str)
            if ingest is None:                        # C6: the ingest stamp rides the lease's write, not its own
                ingest = _ingest_due(st, now)
            if new or rec.get("via") != "hook" or now - float(rec.get("last") or 0) >= RENEW_EVERY_S or rec.get("off"):
                # I-60: the agent's process is recorded for proof of death; looked up only when it is not the one known
                host = ({} if rec and rec.get("pid") and alive.running(rec["pid"], rec.get("pid_start"))
                        else alive.host_process(call.get("_agent_kind") or "claude"))
                rec = renew(st, me, net, now, via="hook", folder=call.get("cwd"), session=sid, tag=tag_of(me), ear=_ear_of(me), **host,
                            host_session=call.get("host_session") or os.environ.get("CLAUDE_CODE_HOST_SESSION_ID"))
            end = log_size()
            items = pending_for(me, rec, net, now)
            more = max(0, len(items) - HOOK_MAX_LINES)
            items = items[:HOOK_MAX_LINES]
            if items:
                rec["seen_off"] = items[-1][0]
            elif rec.get("seen_off") is None:
                rec["seen_off"] = end
            ear_now = (rec.get("ear") or {}).get("state")
            if ear_now == "deaf" and now - float(rec.get("ear_start_at") or 0) >= EAR_RESTART_S:
                rec["ear_start_at"] = now
                try:
                    from ..peers import ear_hub
                    if os.environ.get("FIELDKIT_EAR_START") != "off":
                        rec.setdefault("ear_since", end)
                    # Hooks register interest. Only an explicit check-in can bootstrap a service.
                    if ear_at_checkin(me, start=ear_hub.owner):
                        rec["ear"] = _ear_of(me) or rec.get("ear")
                        ear_now = (rec.get("ear") or {}).get("state")
                except Exception:  # noqa: BLE001 - a hook never fails on the ear
                    pass
            tell_far = far and (new or now - float(rec.get("cable_at") or 0) >= float(cfg(net, "interval_min")) * 60
                                or (ear_now and ear_now != rec.get("ear_told")))   # I-27: Zero hears a deaf ear soon
            if tell_far:
                rec["cable_at"] = now
                rec["ear_told"] = ear_now                 # tried or not: the next try waits an interval (no hook stalls)
            if ingest or json.dumps(rec, sort_keys=True, default=str) != before:   # C6: no rewrite on every call
                save_stations(st)
        if ingest:
            try:
                ingest_cable(now=now)
            except Exception:  # noqa: BLE001
                pass
        if new or tell_far:
            e = append("checkin", me, to=zero_of(net), data={k: v for k, v in {"by": "hook", "tag": tag_of(me),
                                                                               "ear": rec.get("ear")}.items() if v},
                       now=now)
            if tell_far:                              # Zero is on the other computer: its lease is renewed there (C2)
                (ch.Cable(timeout=CABLE_HOOK_TIMEOUT_S)).push(e, net)
        out.extend(_auto_assume(me, net, event, now))
        if new:
            out.append(f"NET: Zero is {zero_of(net)} (epoch {net.get('epoch')}); you are station {me}, checked in by "
                       "the hook. Owner words: 'zero', 'comms check', 'roll call' mean fieldkit zero (skill "
                       "fieldkit-net); 'sitrep' means the session report (skill fieldkit-sitrep): where we started, "
                       "what we did, what is going on now, what is left.")
        try:                                          # shown once: what the Hub already carried is not repeated
            from ..hub import client as hub
            shown = [(o, e) for o, e in items if not hub.bridged(e.get("id"))]
        except Exception:  # noqa: BLE001
            shown = items
        for _, e in shown:
            out.append(ch.human(e, net, now=now))
        if more:
            out.append(f"  +{more} more: fieldkit zero checkin")
        if items:
            _deliver(me, items, now)
        if me == zero_of(net) and event in ("UserPromptSubmit", "SessionStart"):
            st = load_stations()
            leads = leads_of(net)
            quiet = sorted(f"{s} {state_of(r, now)}" for s, r in st["stations"].items()
                           if s != me and state_of(r, now) in ("SILENT", "MISSING")
                           and _roster_state(s, r, leads, me, now) not in ("QUIET", "ENDED"))
            key = hashlib.sha256("|".join(quiet).encode()).hexdigest()[:12]
            if quiet and st["meta"].get("zero_alert") != key:
                out.append("NET (you are Zero): " + "; ".join(quiet[:8]) + " - fieldkit zero rollcall")
            if st["meta"].get("zero_alert") != key:
                with _Lock():
                    s2 = load_stations()
                    s2["meta"]["zero_alert"] = key
                    save_stations(s2)
            try:                                      # Z1: a started task needs Zero; the 5-minute timer found it
                from ..lifecycle import watch
                out.extend(watch.hook_lines(now=now))
            except Exception:  # noqa: BLE001
                pass
        return "\n".join(out)
    except Exception:  # noqa: BLE001 - the hook informs; it never fails a tool call
        return ""


# ---------------------------------------------------------------- status, doctor

def status(now=None):
    now = time.time() if now is None else now
    ingest_cable()                                    # a far Zero's net and far check-ins: seen here first (C2)
    net = load_net()
    st = load_stations()["stations"]
    leads = leads_of(net)
    rows = [{"station": s, "state": _roster_state(s, r, leads, zero_of(net), now),
             "kind": r.get("kind"), "last": r.get("last"),
             "sitrep": r.get("sitrep"), "name": r.get("name"), "via": r.get("via"), "tag": tag_of(s) or r.get("tag") or ""}
            for s, r in sorted(st.items())]
    return {"established": is_open(net), "net": net, "rows": rows,
            "level": NONET if not is_open(net) else ALARM if any(r["state"] == "MISSING" for r in rows)
            else WARN if any(r["state"] in ("SILENT", "QUIET") for r in rows) else OK}


RULE_MARK = "fieldkit zero checkin"


def doctor(settings=None, gemini=None, agents=None, run=None):
    rows = []
    net = load_net()
    rows.append(("NET.yaml", not net.get("broken"),
                 "broken YAML" if net.get("broken") else ("open, epoch %s, Zero %s" % (net.get("epoch"), zero_of(net))
                                                          if is_open(net) else "no net open (fieldkit zero open)")))
    v = verify()
    rows.append(("net log", v["ok"], f"{v['lines']} lines, {v['signed']} signed, chain "
                 + ("intact" if v["ok"] else "BROKEN: " + "; ".join(v["problems"][:3]))))
    rows.append(("signing key", v["key"], "cable pairing key present: new lines are signed" if v["key"]
                 else "no pairing key: lines are hash-chained, not signed (fieldkit peers link pair)"))
    try:
        from ..autopilot import room
        r = room.doctor(settings)
        rows.append(("room hook (carries the net)", r["ok"], "wired" if r["ok"] else
                     "MISSING " + ", ".join(r["missing"]) + ": python -m fieldkit.autopilot.room doctor"))
    except Exception as e:  # noqa: BLE001
        rows.append(("room hook (carries the net)", False, str(e)))
    from . import command
    ok, detail, _snip = command.hook_doctor(settings)
    rows.append(("ground-claim hook (PreToolUse)", ok, detail))
    from . import schedule
    ok, detail = schedule.scheduled(run=run) if run else schedule.scheduled()
    rows.append(("scheduled comms check", ok, detail + ("" if ok else ": fieldkit zero schedule --apply")))
    for label, p in (("GEMINI.md rule", Path(gemini or Path.home() / ".gemini" / "GEMINI.md")),
                     ("AGENTS.md rule", Path(agents or ROOT / "AGENTS.md"))):
        try:
            has = RULE_MARK in p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            has = False
        rows.append((label, has, f"{p}: " + ("has the check-in rule" if has else f"no '{RULE_MARK}' rule")))
    return rows


# ---------------------------------------------------------------- what the person reads

def _when(ts):
    return time.strftime("%H:%M", time.localtime(float(ts))) if ts else "never"


def status_lines(r, now=None):
    """The lines of `fieldkit zero`; r["everything"] (--all) lists the QUIET and ENDED stations too."""
    everything = r.get("everything", False)
    net = r["net"]
    if not r["established"]:
        return ["ZERO NOT ESTABLISHED: no net is open. Establish it from the coordinating session: fieldkit zero open"
                + (f" (last: epoch {net.get('epoch')}, closed {net.get('closed')})" if net.get("epoch") else "")]
    z = net.get("zero") or {}
    hidden = () if everything else ("QUIET", "ENDED")
    sec = (net.get("2ic") or {}).get("station") or "none named"
    n = {k: sum(x["state"] == k for x in r["rows"]) for k in ("UP", "SILENT", "MISSING", "OFF", "QUIET", "ENDED")}
    out = [f"ZERO ESTABLISHED: Zero = {tagged_station(z.get('station'))}{' (' + z['name'] + ')' if z.get('name') else ''}, "
           f"epoch {net.get('epoch')}, 2IC = {sec}" + (f", mirror of {net['mirror_of']}" if net.get("mirror_of") else ""),
           f"  check-in every {cfg(net, 'interval_min')} min (lease {int(ttl_s(net) // 60)} min), roll answers due in "
           f"{cfg(net, 'answer_min')} min" + (f", quiet hours {net['quiet']}" if net.get("quiet") else ""),
           f"  {len(r['rows'])} station(s): {n['UP']} UP, {n['SILENT']} SILENT, {n['MISSING']} MISSING, {n['OFF']} OFF, "
           f"{n['QUIET']} QUIET, {n['ENDED']} ENDED"
           + (", Zero IDLE (alive or not proven dead: the seat stays)" if any(x["state"] == "IDLE" for x in r["rows"])
              else ""),
           "  machines: " + machines_line(r["rows"])]
    for x in sorted(live_first(r["rows"]), key=lambda x: x["station"] != z.get("station")):      # Zero, then who is alive
        if x["state"] in hidden and x["station"] != z.get("station"):
            continue
        tag = "ZERO" if x["station"] == z.get("station") else x["state"]
        line = f"  {tag:<8} {tagged_station(x['station'], x.get('tag', '')):<45} last {_when(x['last'])}"
        if x.get("sitrep"):
            line += f"  {x['sitrep']['state']}: {x['sitrep']['job']}"
        out.append(line)
    out += folded_lines(r["rows"], everything)
    dd = deaf(r["rows"])
    if dd:                                            # G14.27: the roll call names every deaf station, not one by one
        out.append(f"  DEAF STATIONS ({len(dd)}): {', '.join(dd)}: notes reach them only at their next call")
    if net.get("handover_pending"):
        out.append(f"  HANDOVER PENDING from {net['handover_pending']['from']}: its relief runs fieldkit zero handover --take")
    return out


def machines_line(rows):
    """-> "[L15-WIN] 3 (2 UP), [VAIO-LNX] 1 (1 UP)": stations per machine, so a machine that never checked in shows."""
    per = {}
    for x in rows:
        k = x.get("tag") or machine_of(x["station"]) or "?"
        n, up = per.get(k, (0, 0))
        per[k] = (n + 1, up + (x["state"] == "UP"))
    return ", ".join(f"{k} {n} ({up} UP)" for k, (n, up) in sorted(per.items())) or "none"


def roll_lines(r):
    rc = r["rollcall"]
    if not rc:
        return ["no roll call yet: fieldkit zero rollcall"]
    out = [f"ROLL CALL {rc['id']} sent {rc.get('at')}, answers due {_when(rc.get('deadline'))}"]
    for x in filter(lambda x: x["status"] != "QUIET", r["rows"]):
        out.append(f"  {x['status']:<12} {tagged_station(x['station'])}" + (f" ({x['name']})" if x.get("name") else "")
                   + (f" ear: {x['ear']}" if x.get("ear") else ""))
        if x.get("sitrep"):
            for k, label in SITREP + SITREP4:
                out.append(f"      {label + ':':<15}{x['sitrep'].get(k) or ('MISSING' if (k, label) in SITREP4 else '-')}")
            if x.get("missing_parts"):
                out.append(f"      INCOMPLETE: no {', no '.join(x['missing_parts'])}")
        elif x.get("detail"):
            out.append(f"      {x['detail']}")
        elif x["status"] in ("LATE", "PENDING", "MISSING") and x.get("kind") == "claude":
            out.append(f"      last heard {_when(x.get('last'))}; an idle Desktop session runs no hook: nudge it"
                       + (f" (send_message to {x['host_session']})" if x.get("host_session") else ""))
    out += folded_lines(r["rows"])
    dd = deaf(r["rows"])
    if dd:                                            # G14.27: Zero sees every deaf station in one line
        out.append(f"  DEAF STATIONS ({len(dd)}): {', '.join(dd)}")
    out += unanswered_lines(r.get("unanswered") or [])
    return out


def pushed_lines(pushed):
    return [f"  {'sent' if p['ok'] else 'NOT SENT':<8} {p['channel']:<8} {p['target']}: {p['detail']}" for p in pushed]


# ---------------------------------------------------------------- the command

VERBS = {"status": "status", "open": "open", "establish": "open", "rollcall": "rollcall", "sitrep": "rollcall",
         "checkin": "checkin", "check": "check", "comms": "check", "time": "time", "handover": "handover",
         "send": "send", "ack": "ack", "log": "log", "close": "close", "doctor": "doctor", "schedule": "schedule",
         "task": "task", "release": "release", "orders": "orders", "retire": "retire", "hooks": "hooks",
         "depose": "depose", "revoke": "revoke", "readmit": "readmit", "succession": "succession",
         "failover": "failover", "health": "health", "drill": "drill"}


def _emit(a, data, lines):
    if a.json:
        print(json.dumps(data, indent=1, default=str, ensure_ascii=False))
    else:
        print("\n".join(lines))


def _failover_verb(verb, a, me, ap):
    """depose / revoke / readmit / succession / failover / health / drill (failover.py)."""
    from . import failover as fo
    if verb == "depose":
        r = fo.depose(me, a.why, a.to)
        _emit(a, r, [f"ZERO DEPOSED: Zero is now {zero_of(r['net'])} (epoch {r['net']['epoch']}; was {r['previous']}). "
                     f"Post-mortem: {r['postmortem']}. Announced:"] + pushed_lines(r["pushed"]))
        return OK
    if verb in ("revoke", "readmit"):
        if len(a.rest) != 1:
            ap.error(f"{verb} needs the MACHINE")
        r = fo.revoke(me, a.rest[0], a.why) if verb == "revoke" else fo.readmit(me, a.rest[0])
        _emit(a, r, [f"{verb.upper()}D {a.rest[0]} (log seq {r['entry']['seq']}); revoked now: "
                     f"{', '.join(fo.revoked(r['net'])) or 'none'}"])
        return OK
    if verb == "succession":
        if a.rest:
            fo.set_succession(me, [x for v in a.rest for x in v.split(",")], a.epoch)
        order = fo.succession()
        _emit(a, order, ["SUCCESSION: " + (" > ".join(order) or "none (the 2IC first, then a written order)")])
        return OK
    if verb == "failover":
        r = fo.tick(apply=a.apply)
        _emit(a, r, [f"WATCHDOG {r['action'].upper()}: {r.get('why') or r.get('to')}"])
        return OK
    if verb == "health":
        rows = fo.health(more=fo.READERS)
        from . import pace
        _emit(a, rows, [f"  {s:<11} {d}" for s, d in rows] + pace.lines())
        return OK if rows[0][0] == "OK" else WARN
    rows = fo.drill()
    _emit(a, [{"case": n, "ok": o, "detail": d} for n, o, d in rows],
          [f"DRILL {'PASS' if all(o for _, o, _ in rows) else 'FAIL'}"] + [f"  {'PASS' if o else 'FAIL':<5} {n}: {d}"
                                                                           for n, o, d in rows])
    return OK if all(o for _, o, _ in rows) else ALARM


def main(argv=None, prog="fieldkit zero"):
    argv = sys.argv[1:] if argv is None else list(argv)
    ap = argparse.ArgumentParser(prog=prog, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("verb", nargs="?", default="status", choices=sorted(VERBS))
    ap.add_argument("rest", nargs="*", help="send: the text; ack: the id; log: how many lines")
    ap.add_argument("--as", dest="as_name", help="the station you speak for (agents with no session id)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--all", action="store_true", help="status: also list the stations silent for days and the ended ones")
    ap.add_argument("--epoch", type=int, help="fencing: refuse unless the net is still at this epoch")
    ap.add_argument("--2ic", "--second", dest="second", help="open/handover: the 2IC (second in command) station")
    ap.add_argument("--interval", type=float, help="open: check-in interval in minutes (15)")
    ap.add_argument("--answer", type=float, help="open/rollcall: minutes a station has to answer a roll call (10)")
    ap.add_argument("--quiet-hours", help="open: HH:MM-HH:MM, routine traffic held")
    ap.add_argument("--name", default="", help="open: a readable name for Zero, e.g. 'command post'")
    ap.add_argument("--to", help="handover: the new Zero; send: one station, 'zero' for the current Zero, '*' for "
                                 "every station (default: Zero; Zero's own default: every station)")
    ap.add_argument("--take", action="store_true", help="handover: the relief of a rotated Zero takes over")
    ap.add_argument("--assume", action="store_true", help="handover: the 2IC assumes Zero (Zero MISSING)")
    ap.add_argument("--ref", help="checkin: the roll call answered")
    for k, label in SITREP:
        ap.add_argument("--" + k.replace("_", "-"), dest=k, help=f"checkin: sitrep {label}")
    for k, label in SITREP4:                          # --done is the order's; the sitrep's is --done-so-far
        ap.add_argument("--" + ("done-so-far" if k == "done" else k), dest="sr_" + k,
                        help=f"checkin: sitrep part, {label} (all four parts or the roll call says INCOMPLETE)")
    ap.add_argument("--off", action="store_true", help="checkin: this station signs off the net")
    ap.add_argument("--flash", action="store_true", help="send: FLASH precedence, never held")
    ap.add_argument("--did", default="", help="ack: what was done, a plan row (G12.3) or a commit; closes a KPI alarm")
    ap.add_argument("--roadblock", action="store_true", help="send: the note is a roadblock: it gets a plan row too (so does "
                    "a note that begins with the word)")
    ap.add_argument("--no-ack", action="store_true", help="send: wants no ack")
    ap.add_argument("--wait", type=float, default=0, help="rollcall: wait up to N minutes for the answers")
    ap.add_argument("--status", action="store_true", help="rollcall: show the last roll call, send nothing")
    ap.add_argument("--revive-cable", action="store_true", help="check: run the heal ladder on a dead cable (off by default: "
                    "the service manager is the one keep-alive; heal is a command run on purpose)")
    ap.add_argument("--scheduled", action="store_true", help="check: run by the schedule (prints only problems)")
    ap.add_argument("--verify", action="store_true", help="log: check the hash chain and the signatures")
    ap.add_argument("--apply", action="store_true", help="schedule or hooks: install configuration")
    ap.add_argument("--remove", action="store_true", help="schedule: remove it")
    ap.add_argument("--objective", help="task: what the station is to achieve")
    ap.add_argument("--area", action="append", default=[], help="task: the folder(s) it may write, PATH[,PATH]")
    ap.add_argument("--done", help="task: what done looks like")
    ap.add_argument("--drift-min", type=float, help="task: minutes without progress while WORKING = DRIFT (45)")
    ap.add_argument("--idle-min", type=float, help="task: minutes without activity = asked why idle (45)")
    ap.add_argument("--done-cmd", help="task: a command that proves done (exit 0); `release --finished` runs it and "
                    "refuses to close the order unless it passes")
    ap.add_argument("--finished", action="store_true", help="release: the order is done; runs its --done-cmd, if any, "
                    "and refuses unless it exits 0 (else released)")
    ap.add_argument("--relieve", help="checkin: take over this rotated station's order and ground")
    ap.add_argument("--why", help="depose: the owner's words; revoke: what was seen (failover.py)")
    a = ap.parse_args(argv)
    verb = VERBS[a.verb]
    me = station_id(a.as_name)
    try:
        if verb in ("depose", "revoke", "readmit", "succession", "failover", "health", "drill"):
            return _failover_verb(verb, a, me, ap)
        if verb == "hooks":
            from . import hooks
            if len(a.rest) != 1 or a.rest[0] not in hooks.EVENTS:
                ap.error("hooks requires one of codex, gemini, antigravity, opencode")
            try:
                result = hooks.configure(a.rest[0], a.apply)
            except (OSError, ValueError, RecursionError) as exc:
                _emit(a, {"configured": False, "error": str(exc)}, [f"Zero hook installation refused: {exc}"])
                return NONET
            configured = result["configured"]
            result["checked_in"] = sorted(
                sid for sid, rec in load_stations()["stations"].items()
                if kind_of(sid) == a.rest[0] and machine_of(sid) == machine()
                and rec.get("via") == "hook" and state_of(rec, time.time()) == "UP"
            )
            lines = [f"Zero {a.rest[0]} hooks {'configured' if configured else 'missing or stale'}: {result['path']}"]
            if result["trust_review"] and configured:
                lines.append("Codex requires its native hook trust review. A live check-in verifies delivery.")
            lines.append("Live native hook stations: " + (", ".join(result["checked_in"]) or "none"))
            _emit(a, result, lines)
            return OK if configured else NONET
        if verb == "status":
            r = status()
            from .. import plan                       # the plan first: phase and open items (2026-10-28)
            r["plan"] = plan.line()
            head = [r["plan"], ""] if r["plan"] else []
            if r["established"] and (r["net"].get("rollcall") or {}):
                rr = roll(r["net"], time.time())
                _emit(a, dict(r, roll=rr), head + status_lines({**r, "everything": a.all}) + [""] + roll_lines(rr))
            else:
                _emit(a, r, head + status_lines({**r, "everything": a.all}))
            return r["level"]
        if verb == "open":
            r = open_net(me, a.second, a.interval, a.answer, a.quiet_hours, a.name)
            _emit(a, r, [f"ZERO HAS BEEN ESTABLISHED: Zero = {me}, epoch {r['net']['epoch']}, 2IC = "
                         f"{(r['net'].get('2ic') or {}).get('station') or 'none named'}. Announced:"]
                  + pushed_lines(r["pushed"]))
            return OK
        if verb == "rollcall":
            now = time.time()
            if not a.status:
                r = rollcall(me, a.epoch, a.answer)
                if not a.json:
                    print(f"ROLL CALL {r['entry']['id']} sent to {len(r['expect'])} known station(s):")
                    print("\n".join(pushed_lines(r["pushed"])))
            end = now + a.wait * 60
            while True:
                net = load_net()
                if not is_open(net):
                    print(status_lines(status())[0])
                    return NONET
                ingest_cable()
                rr = roll(net, time.time(), discover(time.time()))
                if time.time() >= end or not any(x["status"] == "PENDING" for x in rr["rows"]):
                    break
                time.sleep(15)
            _emit(a, rr, roll_lines(rr))
            return roll_level(rr["rows"])
        if verb == "checkin":
            sit = {k: getattr(a, k) for k, _ in SITREP}
            sit.update({k: getattr(a, "sr_" + k) for k, _ in SITREP4})
            sit = sit if any(sit.values()) else None
            r = checkin(me, sit, a.ref, a.off, relieve=a.relieve, start_ear=True)
            if not r["established"]:
                _emit(a, r, status_lines(status()))
                return NONET
            if not a.off:
                _auto_update()
            lines = [f"CHECKED IN: {me} -> Zero {zero_of(r['net'])} (epoch {r['net'].get('epoch')}), lease "
                     f"{int(ttl_s(r['net']) // 60)} min" + (", sitrep recorded" if sit else "")
                     + (f" (answers {r['entry']['ref']})" if r["entry"].get("ref") else "")
                     + (" - signed off" if a.off else "")]
            if r.get("relieved"):
                o = r["relieved"]
                lines.append(f"  RELIEVED {a.relieve}: order {o['id']} is yours: {o['objective']}; ground "
                             f"{', '.join(o['area'])}; done when: {o['done']}")
            lines += [ch.human(e, r["net"]) for e in r["pending"]] or ["  no traffic for you"]
            try:                                      # G9.16: notes from the other computer for this station, unread
                from ..peers import link_inbox
                lines += ["  LINK note: " + x.strip() for x in link_inbox.checkin_lines(me)]
            except Exception:  # noqa: BLE001
                pass
            if (r.get("ear") or {}).get("state") == "started":   # G14.27 stage 2: started for you
                lines.append(f"  EAR STARTED in the background (PID {r['ear']['pid']}): notes for you are written to "
                             f"{r['ear']['log']}; watch that file (Monitor: tail -f) to be woken")
            elif r.get("ear"):                        # G14.27: a deaf station is told at check-in, every agent
                lines.append(f"  EAR NOT RUNNING ({r['ear']['state']}): start it now as a BACKGROUND command, it ends "
                             f"when a note for you arrives and wakes you: {r['ear']['start']}")
            if r["acked"]:
                lines.append(f"  acked: {', '.join(r['acked'])}")
            lines += pushed_lines(r["remote"])
            _emit(a, {k: v for k, v in r.items() if k != "rec"}, lines)
            return OK
        if verb == "check":
            r = check(heal=a.revive_cable)
            if not r["established"]:
                if not a.scheduled:
                    _emit(a, r, status_lines(status()))
                return NONET
            lines = [f"COMMS CHECK {LEVELS[r['level']]}: Zero {zero_of(r['net'])}, epoch "
                     f"{r['net'].get('epoch')}"]
            lines += [f"  {x['state']:<8} {x['station']} (last {_when(x['last'])})"
                      + (f" ear: {x['ear']}" if x.get("ear") else "") for x in live_first(r["rows"])
                      if x["state"] not in ("QUIET", "ENDED")]
            lines += folded_lines(r["rows"])
            lines += [f"  DEAF     {x}: its ear is not running; notes reach it only at its next call (I-27: the "
                      "room hook gives it the line; an idle desktop session needs a nudge)" for x in r.get("deaf") or []]
            lines += [f"  WAITING  {x}: a note waits > 20 s on this deaf station; the ear supervisor sent Zero a WAKE "
                      "line (relay it with send_message)" for x in r.get("deaf_waiting") or []]
            lines += [f"  cable {x['device']}: {x['detail']}" for x in r["links"]] or ["  cable: not paired"]
            try:                                      # the SSH-only devices of the household (C1), no ping sweep
                from ..peers import household
                r["household"] = household.reach(sweep=False, only=("ssh",))
            except Exception as e:  # noqa: BLE001 - the comms check still reports the net
                r["household"] = [{"tag": "?", "path": "ssh", "state": "UNREAD", "detail": str(e)}]
            lines += [f"  ssh {x['tag']}: {x['state']} - {x['detail']}" for x in r["household"]]
            lines += [f"  event: {x}" for x in r["events"]]
            lines += [f"  retried {x}" for x in r["retried"]]
            lines += [f"  UNDELIVERED {x['id']} to {', '.join(x['missing'])}: {x['text'][:80]}" for x in r["undelivered"]]
            cmd = r.get("command") or {}
            lines += unanswered_lines(r.get("unanswered") or [])
            lines += [f"  {f['kind']}: {f['text']}" for f in cmd.get("findings", [])]
            if cmd.get("error"):
                lines.append(f"  command sweep failed: {cmd['error']}")
            if cmd.get("woke"):
                lines.append(f"  woke {cmd['woke']} with {len(cmd.get('new', []))} new finding(s)")
            lines.append(f"  PLAN.md Board: {r.get('board')}" + (f"; command row: {cmd['board']}" if cmd.get("board") else ""))
            if not a.scheduled or r["level"]:
                _emit(a, r, lines)
            return r["level"]
        if verb == "time":
            from . import clock
            cab = ch.Cable()
            r = clock.check(cab.devices(), cab.hello)
            append("time", me, text=f"clock {r['level']}", data={"peers": [{k: p[k] for k in ("device", "skew", "level")}
                                                                            for p in r["peers"]],
                                                                 "synced": r["local"]["synced"]})
            _emit(a, r, clock.lines(r))
            return {"OK": OK, "WARN": WARN, "STOP": ALARM}[r["level"]]
        if verb == "handover":
            r = handover(me, a.to, a.take, a.assume, a.second, a.epoch)
            _emit(a, r, [f"ZERO IS NOW {zero_of(r['net'])} (epoch {r['net']['epoch']}; was {r['previous']}). Announced:"]
                  + pushed_lines(r["pushed"]))
            return OK
        if verb == "send":
            if not a.rest:
                ap.error("send needs the text")
            to = a.to or ("*" if me == zero_of(load_net()) else "zero")    # I-59: a station's note goes to Zero
            r = send_note(me, " ".join(a.rest), to, a.flash, not a.no_ack, roadblock=a.roadblock)
            _emit(a, r, _send_lines(r, a))
            return OK
            fw = (r["entry"].get("data") or {}).get("forwarded_from")
            _emit(a, r, [f"SENT {r['entry']['id']} to {r['entry'].get('to')}" + (" (FLASH)" if a.flash else "")
                         + (", wants an ack" if not a.no_ack else "")
                         + (f" (FORWARDED: {fw} is not Zero any more or has ended)" if fw else "")]
                  + [r[k] for k in ("plan_row", "zero_silence") if r.get(k)] + pushed_lines(r["pushed"]))
            return OK
        if verb == "ack":
            if not a.rest:
                ap.error("ack needs the message id")
            e = ack(me, a.rest[0], did=a.did)
            _emit(a, e, ack_lines(a.rest[0], me, e))
            return OK
        if verb == "log":
            if a.verify:
                v = verify()
                _emit(a, v, [f"NET LOG {'INTACT' if v['ok'] else 'BROKEN'}: {v['lines']} lines, {v['signed']} signed"
                             + ("" if v["key"] else " (no pairing key here: signatures not checked)")]
                      + [f"  {p}" for p in v["problems"]])
                return OK if v["ok"] else ALARM
            n = int(a.rest[0]) if a.rest else 30
            es = [e for _, e in entries()][-n:]
            _emit(a, es, [f"{e['seq']:>5} {e['at']} e{e.get('epoch')} {e['kind']:<9} {e.get('from')} -> {e.get('to')} "
                          f"{e['id']}" + (f" re {e['ref']}" if e.get("ref") else "") + (f"  {e['text'][:100]}" if e.get("text") else "")
                          for e in es] or ["net log empty"])
            return OK
        if verb == "close":
            r = close_net(me, a.epoch)
            _emit(a, r, [f"NET CLOSED by {me} (epoch {r['net']['epoch']}). Announced:"] + pushed_lines(r["pushed"]))
            return OK
        if verb == "retire":
            from . import retire
            v = retire.verdict(me)
            _emit(a, v, retire.lines(v))
            return OK if v["ok"] else REFUSED
        if verb == "doctor":
            rows = doctor()
            _emit(a, [{"item": i, "ok": o, "detail": d} for i, o, d in rows],
                  [f"  {'OK' if o else 'MISSING':<8} {i}: {d}" for i, o, d in rows])
            return OK if all(o for _, o, _ in rows) else WARN
        if verb in ("task", "release", "orders"):
            from . import command
            if verb == "orders":
                rows = command.orders()
                _emit(a, rows, [f"ORDERS: {sum(r['open'] for r in rows)} open"] + command.order_lines(rows))
                return OK
            if not a.rest:
                ap.error(f"{verb} needs the STATION")
            if verb == "task":
                area = [x for v in a.area for x in v.split(",")]
                r = command.task(me, a.rest[0], a.objective, area, a.done, a.epoch, a.drift_min, a.idle_min,
                                 done_cmd=a.done_cmd)
                _emit(a, r, [f"ORDER {r['order']['id']} -> {r['station']}: {r['order']['objective']}",
                             f"  ground: {', '.join(r['order']['area'])} (claims written: writes outside it refused)",
                             f"  done when: {r['order']['done']}"] + pushed_lines(r["sent"].get("pushed", []))
                      + ([f"  NOT SENT: {r['sent']['refused']}"] if r["sent"].get("refused") else []))
                return OK
            r = command.release(me, a.rest[0], a.finished, a.epoch)
            _emit(a, r, [f"ORDER {r['order']['id']} {r['order']['outcome'].upper()}: {r['station']}'s ground is free"]
                  + ([f"  done proven: `{r['order']['done_cmd']}` exit {r['order']['done_proof']['exit']}"]
                     if r["order"].get("done_proof") else []))
            return OK
        if verb == "schedule":
            from . import schedule
            steps = schedule.remove_plan() if a.remove else schedule.plan(state=coord())
            if not (a.apply or a.remove):
                for s in steps:
                    print(f"would {s[0]} {s[1]}" if s[0] != "run" else f"would run: {' '.join(s[1])}")
                print("(nothing changed; --apply installs, --remove undoes)")
                return OK
            return schedule.apply(steps)
    except Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return REFUSED
    except ValueError as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return REFUSED
    return OK


if __name__ == "__main__":
    sys.exit(main())
