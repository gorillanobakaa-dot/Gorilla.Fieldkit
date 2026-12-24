"""Zero failover from any machine (owner order 2026-12-10): the net never waits for a dead Zero to read anything.

Owner intent: in a long job the computer holding Zero WILL disappear (dead battery, broken hardware, compromised, cut
off). Zero must be takeable from any computer, deterministically, with no model, and two Zeros must still never act.

    fieldkit zero depose --why "OWNER WORDS" [--to ST]   the owner's order: the seat moves now, epoch +1, logged with
                                          the words. A Zero still in lease is deposed only by the owner at a real
                                          terminal; a Zero whose lease lapsed (as seen here) needs only the words.
    fieldkit zero revoke MACHINE --why TEXT   a compromised computer: its notes and Zero claims are refused
    fieldkit zero readmit MACHINE         only the owner, at a real terminal
    fieldkit zero succession [ST,ST,...]  the standing succession order (Zero sets it; empty shows it)
    fieldkit zero failover                the watchdog tick, by hand (the comms check runs it every 15 min)
    fieldkit zero health                  named health states of this computer (disk, clock)
    fieldkit zero drill                   game day: a dead Zero, a live Zero, a cut cable, a revoked computer, a
                                          stale epoch, each in a throwaway net; a path never drilled counts as broken

The watchdog (tick) moves the seat by itself only when all hold:
    1. Zero's lease lapsed more than GRACE_S ago (lease 30 min, so RTO <= lease + 5 min),
    2. the first UP station of the succession order (2IC first) lives on THIS computer (only one computer acts),
    3. a quorum of 2 of 3 voters says Zero is gone: this computer, Zero's own computer (it hosts Zero's leases, so a
       Zero on this computer is a vote), and the witness (a signed file on a third device, the MacBook Air). A Zero
       on another computer with no witness reachable is a partition: fail closed, never a takeover; the owner deposes.
    4. this computer's clock is within MAX_SKEW_S and it is not revoked.
Every seat change is an epoch +1 under the net lock (net.py fences every command by epoch; a Zero that comes back
reads the higher epoch from the cable and is no longer Zero), a line on the signed hash-chained net log, and a
post-mortem file (UTC) in state/coordination/postmortems/.
"""
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

from . import alive
from . import net as N

GRACE_S = 5 * 60                       # RTO target: lease + 5 min
MAX_SKEW_S = 120                       # a computer whose clock is off by more than this never takes a lease
DISK_MIN_B = 1 << 30                   # under 1 GiB free in the coordination folder: DISK-LOW
AGENT_ENV = ("CLAUDE_CODE_SESSION_ID", "CLAUDECODE", "CODEX_THREAD_ID", "CODEX_SESSION_ID", "GEMINI_SESSION_ID",
             "FIELDKIT_AUTOPILOT_JOB")


TAIL_B = 4 << 20                       # how much of the net log end is read for "heard Zero lately"


def last_heard(station, tail_b=TAIL_B):
    """-> the newest ts of a net-log line written by this station (here or relayed over the cable), or 0. A far
    Zero's lease is not mirrored here (2026-11-10 defect; 2026-12-10: a VAIO Zero 6 min old looked lapsed), but its
    own announcements and relayed lines are: a line from it within one lease means it is alive.
    A `state` line is written by the comms check in Zero's name (replica.py), so it proves the computer, not Zero. On
    Zero's own computer it does not count: on 2026-12-20 a deleted Zero was "heard" for an hour through the very check
    that was asking whether it lived, and the watchdog could never act."""
    own = N.machine_of(station) == N.machine()
    p = N.log_path()
    try:
        with open(p, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - tail_b))
            raw = f.read()
    except OSError:
        return 0.0
    needle = f'"from":"{station}"'.encode("utf-8")
    best = 0.0
    for line in raw.split(b"\n"):
        if needle in line:
            try:
                row = json.loads(line)
                if not (own and row.get("kind") == "state"):
                    best = max(best, float(row.get("ts") or 0))
            except ValueError:
                continue
    return best


def lapsed(net, zrec, now, station=None, heard=None):
    """True when Zero's lease ended here AND no line from it reached the log within one lease. Pure but for the log."""
    if N.misses(zrec, now) == 0:
        return False
    if heard is None:
        heard = last_heard(station or N.zero_of(net))
    return not (heard and now - heard <= N.ttl_s(net))


def utc(ts):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(float(ts or 0)))


def owner_present(env=None, stdin=None, stdout=None):
    """True only for a person at a real terminal: both ends are a TTY and no agent session is in the environment."""
    env = os.environ if env is None else env
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    try:
        tty = stdin.isatty() and stdout.isatty()
    except (AttributeError, ValueError):
        tty = False
    return bool(tty) and not any(env.get(k) for k in AGENT_ENV)


# ---------------------------------------------------------------- revoked computers

def revoked(net=None):
    return dict((net if net is not None else N.load_net()).get("revoked") or {})


def is_revoked(station_or_machine, net=None):
    m = N.machine_of(station_or_machine) or station_or_machine
    return bool(m) and m in revoked(net)


def revoke(me, machine, why, owner=None, now=None, channels=None):
    now = time.time() if now is None else now
    net = N.load_net()
    if not str(why or "").strip():
        raise N.Refused("revoke needs --why TEXT (what was seen)")
    if not (owner if owner is not None else owner_present()):
        N.require_zero(net, me)
    if machine == N.machine_of(me):
        raise N.Refused("a computer never revokes itself")
    rv = revoked(net)
    rv[machine] = {"why": why, "by": me, "at": utc(now)}
    return _save_and_log(dict(net, revoked=rv), "revoke", me, f"computer {machine} REVOKED: {why}",
                         {"machine": machine, "why": why}, now, channels)


def readmit(me, machine, owner=None, now=None, channels=None):
    now = time.time() if now is None else now
    if not (owner if owner is not None else owner_present()):
        raise N.Refused("only the owner re-admits a revoked computer, at a real terminal")
    net = N.load_net()
    rv = revoked(net)
    if machine not in rv:
        raise N.Refused(f"{machine} is not revoked")
    rv.pop(machine)
    return _save_and_log(dict(net, revoked=rv), "readmit", me, f"computer {machine} re-admitted by the owner",
                         {"machine": machine}, now, channels)


def _save_and_log(net, kind, me, text, data, now, channels):
    with N._Lock():
        N.save_net(net)
    e = N.append(kind, me, text=text, data=data, now=now)
    return {"net": net, "entry": e, "pushed": N._push(e, net, channels if channels is not None else N.ch.default(), now)}


# ---------------------------------------------------------------- the succession order

def succession(net=None):
    """The standing order: the 2IC first, then the written list, each once, Zero excluded."""
    net = net if net is not None else N.load_net()
    out = []
    for s in [(net.get("2ic") or {}).get("station")] + list(net.get("succession") or []):
        if s and s not in out and s != N.zero_of(net):
            out.append(s)
    return out


def set_succession(me, stations, epoch=None, now=None):
    now = time.time() if now is None else now
    net = N.load_net()
    N.require_zero(net, me, epoch)
    order = [s if "@" in s else f"{s}@{N.machine()}" for s in stations if s]
    bad = [s for s in order if is_revoked(s, net)]
    if bad:
        raise N.Refused(f"revoked computer in the order: {', '.join(bad)}")
    return _save_and_log(dict(net, succession=order), "succession", me, "succession order: " + " > ".join(order),
                         {"succession": order}, now, [])


def successor(net, stations, now):
    """The first station of the order that is UP and not on a revoked computer, or None. Pure."""
    for s in succession(net):
        rec = stations.get(s)
        if rec and N.state_of(rec, now) == "UP" and not is_revoked(s, net):
            return s
    return None


# ---------------------------------------------------------------- a seat change pushed over the cable, with a deadline

MOVES = ("handover", "depose", "failover")


def ack_deadline(net, now):
    """-> {"ack_by": t} when another computer is paired: its listener must say it adopted the change by then."""
    return {"ack_by": now + 60 * float(N.cfg(net, "answer_min"))} if N.ch.Cable().devices() else {}


def executed(e, now):
    """The listener's side: the change was adopted here, say so back over the cable. A lost ack is sent again when
    the change is pushed again."""
    if e.get("kind") in MOVES and (e.get("data") or {}).get("ack_by"):
        ack = N.append("ack", f"net@{N.machine()}", ref=e.get("id"), data={"executed": True}, now=now)
        N.ch.Cable().push(ack, N.load_net())


def unexecuted(now):
    """The sender's side: the newest seat change made here that is past its deadline with no ack, or None."""
    last, acked = None, set()
    for _, e in N.entries():
        data = e.get("data") or {}
        if e.get("kind") in MOVES and not data.get("relayed"):
            last = e
        elif e.get("kind") == "ack" and data.get("executed"):
            acked.add(e.get("ref"))
    if not last or last.get("id") in acked:
        return None
    by = (last.get("data") or {}).get("ack_by")
    return last if by and now > float(by) else None


# ---------------------------------------------------------------- health

HOT_C = 90.0


def thermal_state(now, temp=None):
    if temp is None:
        from ..thermal import budget
        temp = budget.temperature()[0]
    return ("THERMAL-HOT", f"CPU {temp:.0f} C (>= {HOT_C:.0f} C)") if temp is not None and temp >= HOT_C else None


def credentials_state(now, check=None):
    if check is None:
        from ..lifecycle import modelauth
        check = modelauth.check
    r = check()
    return None if r.get("ok") else ("CREDENTIALS", str(r.get("why") or "the model login failed"))


def quota_state(now, goals=None):
    """A goal run that is paused on the account's usage limit: no model job starts until the reset."""
    if goals is None:
        from ..autopilot import goal
        goals = goal.GOALS
    for p in sorted(goals.glob("*/state.json")) if goals.is_dir() else []:
        try:
            st = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        until, why = float(st.get("paused_until") or 0), str(st.get("pause_why") or "")
        if until > now and "usage_limit" in why:
            return ("QUOTA", f"usage limit, paused until {utc(until)} ({p.parent.name})")
    return None


READERS = (thermal_state, credentials_state, quota_state)


def health(now=None, skew_s=None, disk_free=None, more=()):
    """-> [(state, detail)] for this computer; [("OK", ...)] when nothing is wrong. Named states: DISK-LOW,
    CLOCK-SKEW, and from `more` (READERS, what `zero health` asks) THERMAL-HOT, CREDENTIALS, QUOTA. The watchdog asks
    none of them: they cost a sensor read or a login check, and only the clock stops a lease."""
    out = []
    now = time.time() if now is None else now
    if disk_free is None:
        try:
            N.coord().mkdir(parents=True, exist_ok=True)
            disk_free = shutil.disk_usage(N.coord()).free
        except OSError:
            disk_free = None
    if disk_free is not None and disk_free < DISK_MIN_B:
        out.append(("DISK-LOW", f"{disk_free // (1 << 20)} MiB free in {N.coord()}"))
    if skew_s is not None and abs(float(skew_s)) > MAX_SKEW_S:
        out.append(("CLOCK-SKEW", f"clock off by {float(skew_s):.0f} s (> {MAX_SKEW_S} s): no lease is taken here"))
    for read in more:
        try:
            found = read(now)
        except Exception as e:  # noqa: BLE001 - an unreadable state is said, never taken for fine
            found = ("UNKNOWN", f"{read.__name__}: {e}")
        if found:
            out.append(found)
    return out or [("OK", "nothing wrong found" if more else "disk and clock fine")]


# ---------------------------------------------------------------- the quorum

def quorum(net, stations, now, witness=None, heard=None):
    """-> (met, votes). Each voter says whether Zero is gone. Zero on this computer: this computer's leases are
    Zero's own, so it counts for two voters (here and Zero's computer). Zero elsewhere: this computer's stale view is
    one vote, the witness is the second; without a witness it is a partition and the quorum is not met."""
    z = N.zero_of(net)
    zrec = stations.get(z) or {}
    if heard is None:
        heard = last_heard(z)                         # one 4 MB log read; tick passes the one it already made
    gone_here = (lapsed(net, zrec, now, z, heard) and now > float(zrec.get("lease_until") or 0) + GRACE_S
                 and now > heard + N.ttl_s(net) + GRACE_S)
    votes = {"here": gone_here}
    if N.machine_of(z) == N.machine():
        votes["zero-computer"] = gone_here
    else:
        votes["zero-computer"] = None                 # not readable from here: never assumed
    try:
        w = witness(net, now) if witness else None
    except Exception:  # noqa: BLE001 - an unreadable witness is no vote, never a yes
        w = None
    votes["witness"] = w
    return sum(1 for v in votes.values() if v is True) >= 2, votes


# ---------------------------------------------------------------- the seat change

def _seat(frm, to, kind, how, data, now, channels, env=None):
    net = N.load_net()
    if not N.is_open(net):
        raise N.Refused("no net is established (fieldkit zero open)")
    if is_revoked(to, net):
        raise N.Refused(f"{to} is on a revoked computer: never Zero")
    old = N.zero_of(net)
    st = N.load_stations()
    orec = st["stations"].get(old) or {}
    info = N._env_info(env) if to == frm else {"session": None, "host_session": None}
    new = dict(net)
    new["epoch"] = int(net.get("epoch") or 0) + 1
    new["zero"] = {"station": to, "machine": N.machine_of(to), "session": info.get("session"),
                   "host_session": info.get("host_session"), "name": (net.get("zero") or {}).get("name") or ""}
    if (net.get("2ic") or {}).get("station") == to:
        new["2ic"] = None
    new.pop("handover_pending", None)
    N._record_former(new, old)
    new["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now))
    with N._Lock():
        cur = N.load_net()                            # the epoch fence: only one seat change per epoch wins
        if int(cur.get("epoch") or 0) != int(new["epoch"]) - 1:
            raise N.Refused(f"the net moved to epoch {cur.get('epoch')} meanwhile: another station won; nothing changed")
        N.save_net(new)
        st = N.load_stations()
        if to == frm:
            N.renew(st, frm, new, now, **info)
        N.save_stations(st)
    e = N.append(kind, frm, text=f"Zero is now {to} ({how})", now=now, epoch=new["epoch"],
                 data=dict(data, net=N._public(new), previous=old, how=how, **ack_deadline(new, now)))
    pm = postmortem(kind, old, to, new["epoch"], how, orec, now, data)
    return {"net": new, "entry": e, "previous": old, "postmortem": str(pm) if pm else None,
            "pushed": N._push(e, new, channels if channels is not None else N.ch.default(), now)}


def postmortem(kind, old, to, epoch, how, orec, now, data):
    """The automatic post-mortem of a seat change: what happened, in UTC, with the measured recovery time."""
    try:
        d = N.coord() / "postmortems"
        d.mkdir(parents=True, exist_ok=True)
        lu = float(orec.get("lease_until") or 0)
        rto = f"{(now - lu) / 60:.1f} min after the old lease ended" if lu else "old lease unknown here"
        p = d / f"{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime(now))}-{kind}-e{epoch}.md"
        p.write_text("\n".join([
            f"# Zero {kind}: epoch {epoch}", "",
            f"- When (UTC): {utc(now)}",
            f"- Old Zero: {old} (last check-in seen here {utc(orec.get('last')) if orec.get('last') else 'never'})",
            f"- New Zero: {to}",
            f"- How: {how}",
            f"- Recovery time: {rto} (target: lease + {GRACE_S // 60} min)",
            "- Orders lost: 0 (the order ledger is on both computers; command.py carries it with the seat)",
            f"- Facts: {json.dumps(data, sort_keys=True, default=str)}", "",
            "Fencing: the old Zero reads the higher epoch at its next cable ingest and is no longer Zero.", ""]),
            encoding="utf-8", newline="\n")
        return p
    except OSError:
        return None


def depose(me, why, to=None, owner=None, now=None, channels=None, env=None, ingest=None):
    """The owner's order: the seat moves now. A Zero in lease (as seen here) only with the owner at a real terminal."""
    now = time.time() if now is None else now
    why = " ".join(str(why or "").split())
    if len(why) < 8:
        raise N.Refused("depose needs --why with the owner's words (at least 8 characters)")
    (ingest or N.ingest_cable)()                      # the freshest view of the far leases first
    net = N.load_net()
    if not N.is_open(net):
        raise N.Refused("no net is established (fieldkit zero open)")
    to = (to if "@" in to else f"{to}@{N.machine()}") if to else me
    old = N.zero_of(net)
    if to == old:
        raise N.Refused(f"{to} is already Zero")
    zrec = N.load_stations()["stations"].get(old) or {}
    # I-60: an idle Zero whose process runs is as live as one in lease
    in_lease = (not is_revoked(old, net)
                and (not lapsed(net, zrec, now, old) or alive.proof(old, zrec, N.machine())[0] is False))
    is_owner = owner if owner is not None else owner_present(env)
    if in_lease and not is_owner:
        raise N.Refused(f"Zero {old} is live (lease until {utc(zrec.get('lease_until'))}, or its process runs): "
                        "only the owner deposes a live "
                        "Zero, at a real terminal (fieldkit zero depose --why ...); else wait for the lease to lapse")
    how = f"deposed by order of the owner: {why}" + (" (owner at the terminal)" if is_owner else "")
    return _seat(me, to, "depose", how, {"why": why, "owner_tty": bool(is_owner), "in_lease": in_lease}, now,
                 channels, env)


def tick(now=None, witness=None, skew_s=None, channels=None, apply=True):
    """The watchdog: one deterministic step, run by the comms check on every computer. -> {"action", "why", ...}."""
    now = time.time() if now is None else now
    net = N.load_net()
    if not N.is_open(net):
        return {"action": "none", "why": "no net"}
    st = N.load_stations()["stations"]
    z = N.zero_of(net)
    zrec = st.get(z) or {}
    heard = last_heard(z) if N.misses(zrec, now) else 0.0     # read the log once for the whole tick
    if not lapsed(net, zrec, now, z, heard) and not is_revoked(z, net):
        return {"action": "none", "why": f"Zero {z} in lease (or heard within one lease)"}
    # I-60: a Zero on this computer is gone only with proof of death. A far one needs the witness quorum below.
    if N.machine_of(z) == N.machine() and not is_revoked(z, net):
        dead, why = alive.proof(z, zrec, N.machine())
        if dead is not True:
            return {"action": "none", "why": f"Zero {z} is IDLE, not dead ({why}): the seat stays"}
    nxt = successor(net, st, now)
    if not nxt:
        return {"action": "page", "why": f"Zero {z} lapsed and no station of the succession order is UP"}
    if N.machine_of(nxt) != N.machine():
        return {"action": "none", "why": f"successor {nxt} is on {N.machine_of(nxt)}: its watchdog acts"}
    if is_revoked(N.machine(), net):
        return {"action": "none", "why": "this computer is revoked"}
    bad = [s for s, _ in health(now, skew_s=skew_s) if s == "CLOCK-SKEW"]
    if bad:
        return {"action": "none", "why": "clock skew over the limit: no lease is taken here"}
    if is_revoked(z, net):
        met, votes = True, {"revoked": True}
    else:
        met, votes = quorum(net, st, now, witness, heard)
    if not met:
        return {"action": "page", "why": f"Zero {z} lapsed but the quorum is not met {votes}: partition, fail closed; "
                "the owner deposes (fieldkit zero depose --why ...)", "votes": votes}
    if not apply:
        return {"action": "would-failover", "to": nxt, "votes": votes}
    r = _seat(nxt, nxt, "failover", f"lease-expiry failover: Zero {z} lapsed, {nxt} next in the succession order",
              {"votes": votes}, now, channels)
    return dict(r, action="failover", to=nxt, votes=votes)


def tick_quiet(now=None):
    """For the comms check: never raises. -> the tick result, or {"action": "error"}."""
    try:
        from . import witness
        return tick(now, witness=witness.vote)
    except Exception as e:  # noqa: BLE001 - the comms check still reports the net
        return {"action": "error", "why": str(e)}


# ---------------------------------------------------------------- the drill (game day)

class _NoCable:
    def devices(self):
        return []

    def hello(self, d):
        return {"ok": False}

    def push(self, entry, net):
        return []


def drill(now=None):
    """Each failure path in a throwaway net (its own folder, no channels, no cable). -> [(name, ok, detail)]."""
    now = time.time() if now is None else now
    old_env, old_machine, old_ingest, old_cable = (os.environ.get("FIELDKIT_COORDINATION_DIR"), N.machine,
                                                   N.ingest_cable, N.ch.Cable)
    out = []
    here, far = "DRILL-A", "DRILL-B"
    zero_far, zero_here, two = f"claude:z0000000@{far}", f"claude:z1111111@{here}", f"claude:s2222222@{here}"
    tmp = tempfile.mkdtemp(prefix="zero-drill-")
    try:
        N.machine, N.ingest_cable, N.ch.Cable = (lambda: here), (lambda *a, **k: 0), (lambda *a, **k: _NoCable())

        def fresh(zero, t):
            sub = Path(tmp) / f"n{len(out)}"
            os.environ["FIELDKIT_COORDINATION_DIR"] = str(sub)
            N.open_net(zero, channels=[], now=t, env={})
            N.checkin(two, now=t + 60, env={}, ingest=False, cable=_NoCable())

        def case(name, fn):
            try:
                out.append((name, True, fn()))
            except Exception as e:  # noqa: BLE001
                out.append((name, False, f"{type(e).__name__}: {e}"))

        def expect_refused(fn, what):
            try:
                fn()
            except N.Refused as e:
                return f"refused as it must: {e}"
            raise AssertionError(f"NOT refused: {what}")

        def live_zero():
            fresh(zero_here, now)
            r = tick(now + 120, channels=[])
            assert r["action"] == "none", r
            return expect_refused(lambda: depose(two, "drill: owner words here", owner=False, now=now + 120,
                                                 channels=[]), "an agent deposed a Zero in lease")

        def kill(station):
            """The drill's dead Zero: a recorded process number that no computer has."""
            st = N.load_stations()
            st["stations"][station].update(pid=2 ** 31 - 2, pid_start=1.0)
            N.save_stations(st)

        def dead_zero_here():
            t = now + 2 * 3600
            fresh(zero_here, now)
            kill(zero_here)
            N.checkin(two, now=t, env={}, ingest=False, cable=_NoCable())
            N.save_net(dict(N.load_net(), **{"2ic": {"station": two}}))
            r = tick(t + 60, channels=[])
            assert r["action"] == "failover" and N.zero_of(N.load_net()) == two, r
            return f"failover to {two} at epoch {r['net']['epoch']}"

        def cut_cable():
            t = now + 2 * 3600
            fresh(zero_far, now)
            N.checkin(two, now=t, env={}, ingest=False, cable=_NoCable())
            N.save_net(dict(N.load_net(), **{"2ic": {"station": two}}))
            r = tick(t + 60, channels=[])
            assert r["action"] == "page" and N.zero_of(N.load_net()) == zero_far, r
            r = tick(t + 60, witness=lambda n, x: True, channels=[])
            assert r["action"] == "failover", r
            return "no witness: fail closed; witness says gone: failover"

        def owner_depose():
            fresh(zero_far, now)
            r = depose(two, "drill: owner says move Zero", owner=True, now=now + 60, channels=[])
            assert N.zero_of(N.load_net()) == two and r["postmortem"], r
            return f"owner deposed a live Zero; post-mortem {Path(r['postmortem']).name}"

        def revoked_computer():
            fresh(zero_here, now)
            revoke(zero_here, far, "drill: compromised", now=now + 60, channels=[])
            return expect_refused(lambda: _seat(zero_here, zero_far, "depose", "drill", {}, now + 90, []),
                                  "a revoked computer took Zero")

        def stale_epoch():
            fresh(zero_here, now)
            ep = int(N.load_net()["epoch"])
            depose(two, "drill: owner says move Zero", owner=True, now=now + 60, channels=[])
            return expect_refused(lambda: N.require_zero(N.load_net(), zero_here, ep), "the old Zero acted")

        for name, fn in (("live Zero stays", live_zero), ("dead Zero here fails over", dead_zero_here),
                         ("cut cable fails closed", cut_cable), ("owner depose", owner_depose),
                         ("revoked computer", revoked_computer), ("stale epoch fenced", stale_epoch)):
            case(name, fn)
    finally:
        N.machine, N.ingest_cable, N.ch.Cable = old_machine, old_ingest, old_cable
        if old_env is None:
            os.environ.pop("FIELDKIT_COORDINATION_DIR", None)
        else:
            os.environ["FIELDKIT_COORDINATION_DIR"] = old_env
        shutil.rmtree(tmp, ignore_errors=True)       # the scratch net only: made by this drill, nothing else
    return out
