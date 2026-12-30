"""Solo / Multiplayer and the model router (owner order 2026-11-02: one hour of parallel jobs and a 300k-context Opus
session burned the 5-hour quota). Deterministic: no network, no model, no third-party router (LiteLLM, Portkey,
RouteLLM and Langfuse are doors to a vendor; the same three moves are done here with a score and a table).

    choice()                  -> {mode, ceiling, accepted, fresh}: the owner's last accept (kept until changed), else the cheap defaults
    set_choice(mode, ceiling) the accept (`fieldkit route choose --mode solo --agent agy --model argon --thinking high`)
    assess(text, plan)        -> {score, rung, reasons}: the cheapest rung the brief's risk needs
    route(text, requested, pin) -> {model, rung, ceiling, action, why}; action is use | downgrade | capped | park
    cascade(model, failures, ceiling) -> the next rung after a failed round, never above the ceiling, or ""
    admit(tasks, on, now)     -> (ok, why): solo = one job at a time and nothing on another device; multi = a cap;
                                 and no new job once the 5-hour window is nearly spent
    admit_goal(where, live)   the same gate for the goal supervisor's workers
    plan_round(text, requested, failures) -> route() with the cascade applied (only while the rung below really fails)
    outcome(model, ok) / failure_rate(model)   what each rung really did
    refresh_window()          the last 5 hours' dollars from the transcripts into state/lifecycle/window.json
    hook_line(call, event)    the room hook's line: the session ASKS the owner when today's accept is missing

A model is never raised above the owner's ceiling. A job whose risk needs the park_at rung (Fable) is parked in the
owner inbox and not started. Every decision is one line in state/lifecycle/routing.jsonl.
"""
import json
import os
import re
import time
from pathlib import Path

from ..core import filecache

import yaml
from fieldkit.core.settings import load_yaml

DATA = Path(__file__).with_name("routing.yaml")
MODES = ("solo", "multi")
# A path starts where its run of characters starts, and a file name has 255 characters at most: without the two bounds each
# character of a long run was a new start, and 40,000 characters with no space took about 39 s. `re` lets no other
# thread run meanwhile, so a stall watch in the same process is silent too (G19.218, 2026-12-27).
PATHISH = re.compile(r"(?<![\w.\-])[\w.\-]+[/\\][\w.\-/\\]+|\b[\w\-]{1,255}\.(?:py|yaml|yml|md|go|rs|ts|json|sh|ps1)\b")


class ModeRefused(ValueError):
    """The mode does not let this job start now; the message says why and what changes it."""


class ModelParked(ValueError):
    """The job needs the strongest model and is parked in the owner inbox, not started."""


def load(path=None):
    p = Path(path or DATA)
    try:
        d = load_yaml(p.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as e:
        raise ValueError(f"routing data unreadable: {p}: {e}") from e
    miss = [k for k in ("mode", "ceiling", "ladder", "park_at", "parallel", "score", "high_words", "low_words")
            if k not in d]
    if miss or d["mode"] not in MODES or d["ceiling"] not in d.get("ladder", []):
        raise ValueError(f"routing data {p}: bad or missing {', '.join(miss) or 'mode/ceiling'}")
    return d


def state_dir():
    from .friction import state_dir as s
    return s()


def _choice_path():
    return state_dir() / "mode.json"


def _rung_of(model, ladder):
    m = (model or "").lower()
    for i, name in enumerate(ladder):
        if name in m:
            return i
    return -1


def choice(data=None, today=None):
    """-> {mode, ceiling, agent, thinking, accepted (date or ""), fresh}. The last accepted choice stays in force until
    the owner changes it (a date change never refuses a running or queued job); `fresh` only says it was made today,
    so the room hook can remind. A missing or damaged accept gives the data's cheap defaults (solo, sonnet)."""
    d = data or load()
    out = {"mode": d["mode"], "ceiling": d["ceiling"], "agent": "", "thinking": "", "accepted": "", "fresh": False}
    env = os.environ.get("FIELDKIT_ROUTING_MODE")
    if env in MODES:
        out["mode"] = env
    try:
        c = json.loads(_choice_path().read_text(encoding="utf-8"))
        day = time.strptime(c["accepted"], "%Y-%m-%d")
        age = ((today or time.time()) - time.mktime(day)) / 86400
        if c["mode"] in MODES and (_rung_of(c["ceiling"], d["ladder"]) >= 0 or c.get("agent")):
            out.update(mode=env if env in MODES else c["mode"], ceiling=c["ceiling"],
                       agent=c.get("agent", ""), thinking=c.get("thinking", ""),
                       accepted=c["accepted"], fresh=age < d.get("accept_valid_days", 1))
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return out


def set_choice(mode, ceiling, data=None, agent=None, thinking=None):
    """The owner's accept. -> the stored choice. Raises ValueError for a mode, agent, model, or thinking level off the catalogue."""
    d = data or load()
    if mode not in MODES:
        raise ValueError(f"mode is one of {', '.join(MODES)}")
    if agent or thinking:
        from . import models
        chk = models.validate_agent_choice(agent=agent, model=ceiling, thinking=thinking, require_explicit=True,
                                           role="worker", origin="route choose")
        if not chk["ok"]:
            raise ValueError(chk["why"])
        rec = {"mode": mode, "agent": chk["agent"], "ceiling": chk["model"], "thinking": chk["thinking"],
               "accepted": time.strftime("%Y-%m-%d")}
    else:
        names = [n for n in d["ladder"] if n in (ceiling or "").lower()]
        if not names:
            raise ValueError(f"model is one of {', '.join(d['ladder'])}")
        rec = {"mode": mode, "ceiling": names[0], "accepted": time.strftime("%Y-%m-%d")}
    p = _choice_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    from ..method import undo
    with undo.record("setting", [p], what="of the work mode and model ceiling"):
        p.write_text(json.dumps(rec), encoding="utf-8")
    return rec


def assess(text, plan=None, data=None):
    """-> {score, rung, reasons}: the cheapest ladder rung the brief's risk needs. Same text, same answer."""
    d = data or load()
    low = (text or "").lower()
    s = d["score"]
    score, why = 0, []
    hi = sorted({w for w in d["high_words"] if w in low})
    lo = sorted({w for w in d["low_words"] if re.search(r"\b" + re.escape(w), low)})
    if hi:
        score += 2 * len(hi)
        why.append("high: " + ", ".join(hi))
    if lo:
        score -= len(lo)
        why.append("low: " + ", ".join(lo))
    n = len(text or "") // int(s["chars_per_point"])
    if n:
        score += n
        why.append(f"length +{n}")
    paths = len({m.group(0) for m in PATHISH.finditer(text or "")}) // int(s["paths_per_point"])
    if paths:
        score += paths
        why.append(f"paths +{paths}")
    lad = d["ladder"]
    rung = (lad[0] if score <= s["haiku_max"] else lad[1] if score <= s["sonnet_max"]
            else lad[2] if score <= s["opus_max"] else lad[3])
    fl = d.get("floor") or {}
    hits = sorted({w for w in fl.get("words", []) if w in low})
    floor = fl.get("rung", "") if hits and fl.get("rung") in lad else ""
    if floor:
        why.append(f"floor {floor}: " + ", ".join(hits))
        if lad.index(rung) < lad.index(floor):
            rung = floor
    return {"score": score, "rung": rung, "floor": floor, "reasons": why or ["no risk or ease words"]}


def route(text, requested=None, pin=False, plan=None, data=None, ch=None):
    """-> {model, rung, ceiling, action, why}. requested (the owner's --model, else the accepted ceiling) is the
    ceiling. pin keeps exactly that model. action: use (rung = ceiling), downgrade (the risk needs less), capped
    (the risk needs more than the ceiling; the ceiling stands, the cascade and the reviewer may lift it), park (the
    risk needs park_at: not started)."""
    d = data or load()
    lad = d["ladder"]
    ceiling = (requested or (ch or choice(d))["ceiling"]).strip()
    cr = _rung_of(ceiling, lad)
    if cr < 0:
        return {"model": ceiling, "rung": "", "ceiling": ceiling, "action": "use",
                "why": "a model off the ladder is left to the cost guard (models.py)"}
    a = assess(text, plan, d)
    need = lad.index(a["rung"])
    if pin:
        return {"model": ceiling, "rung": a["rung"], "ceiling": ceiling, "action": "use", "why": "pinned by the owner"}
    if lad[need] == d["park_at"]:
        return {"model": "", "rung": a["rung"], "ceiling": ceiling, "action": "park",
                "why": f"risk score {a['score']} needs {d['park_at']} ({'; '.join(a['reasons'])})"}
    top = _rung_of(d.get("worker_top", ceiling), lad)
    pick = min(need, cr, top if top >= 0 else cr)
    w = window_state(d)
    if w and w["fraction"] >= d["window"]["squeeze_fraction"]:
        pick = 0                                       # the window is running out: the cheapest rung only
    fr = lad.index(a["floor"]) if a.get("floor") else -1
    if fr > cr:                                        # the floor is above the owner's ceiling: parked, not shrunk
        return {"model": "", "rung": a["rung"], "ceiling": ceiling, "action": "park",
                "why": f"floor {a['floor']} is above the ceiling {ceiling} ({'; '.join(a['reasons'])})"}
    pick = max(pick, fr)                               # never below the floor, not even in the squeeze
    why = f"score {a['score']} -> {a['rung']} ({'; '.join(a['reasons'])}); ceiling {ceiling}"
    # P9: a model that is out of budget is skipped: the nearest available rung below it (never below the floor); none
    # left: parked with that reason and the retry time, not a failure
    from . import models
    want = pick
    while pick >= max(fr, 0) and not models.is_available(lad[pick], data=models.load()):
        why += f"; {models.availability(lad[pick])[1]}: skipped"
        pick -= 1
    if pick < max(fr, 0):
        back = models.retry_at(lad[max(fr, 0):want + 1])
        return {"model": "", "rung": a["rung"], "ceiling": ceiling, "action": "park",
                "why": why + "; no available model for this job"
                       + (f", retry after {time.strftime('%Y-%m-%d %H:%M', time.localtime(back))}" if back else "")}
    model = ceiling if pick == cr else lad[pick]
    action = "downgrade" if pick < cr else "capped" if need > pick else "use"
    return {"model": model, "rung": a["rung"], "ceiling": ceiling, "action": action, "why": why}


def cascade(model, failures, ceiling, data=None):
    """-> the model for the next round after `failures` failed rounds: one rung up per failed round, never above the
    ceiling or worker_top. "" = nothing cheaper-than-the-reviewer is left: the reviewer role repairs it."""
    d = data or load()
    lad = d["ladder"]
    cur, cap = _rung_of(model, lad), _rung_of(ceiling, lad)
    top = _rung_of(d.get("worker_top", ceiling), lad)
    if cur < 0 or cap < 0 or int(failures) < int(d.get("escalate_after_failures", 1)):
        return model
    nxt = min(cur + int(failures) // int(d.get("escalate_after_failures", 1)), cap, top if top >= 0 else cap)
    return lad[nxt] if nxt > cur else ""


def running(tasks, now=None, alive=None):
    """The started tasks that hold a place, by the one rule of tasks.is_live: here, its own live process says so and no
    clock does; elsewhere, its time limit when it has one: past it the job is left alone and not started again, but a
    computer that was switched off must not hold this one's only place for ever. (2026-12-22: a job without a limit was read as 120 minutes, so
    after 2 h 15 min a working job was not counted, its place was given away and one job too many ran.)"""
    from .tasks import is_live
    now = now or time.time()
    out = []
    for t in tasks.values():
        try:
            if t.get("status") != "started" or not is_live(t, now, alive):
                continue
            if t.get("on") not in (None, "", "here") and _past_limit(t, now):
                continue
            out.append(t)
        except (OSError, ValueError):
            continue
    return out


def _past_limit(t, now):
    from .tasks import past_wall
    try:
        return past_wall(t, (now - time.mktime(time.strptime(t["at"], "%Y-%m-%d %H:%M:%S"))) / 60)
    except (KeyError, ValueError):
        return True                                    # no readable start: it cannot be counted


def machine_now():
    """-> {cores, ram_gb, free_gb, temp_c, hot, cpu, klass}: what this computer has now. `hot` is the owner's pause
    line, `cpu` the share of the whole processor in use over half a second (every program on the machine, not only
    Fieldkit's), `klass` the saved profile's class (core/machine.py: "old" or "modern")."""
    import psutil
    from ..thermal import governor
    v = psutil.virtual_memory()
    try:
        from .. import admission
        temp = admission.temperature()
    except Exception:  # noqa: BLE001 - no reading is not a hot machine
        temp = None
    before, t0 = psutil.disk_io_counters(), time.monotonic()
    cpu = psutil.cpu_percent(interval=0.5)
    disk = disk_busy(before, psutil.disk_io_counters(), time.monotonic() - t0)
    return {"disk": disk, "cores": psutil.cpu_count() or 1, "ram_gb": v.total / 2 ** 30, "free_gb": v.available / 2 ** 30,
            "temp_c": temp, "hot": governor.HOT, "cpu": cpu, "klass": machine_klass(),
            "programs": len(psutil.pids())}


def disk_busy(before, after, seconds):
    """-> the percent of the time between two readings that the disks worked, or None. Linux counts the busy time
    itself; elsewhere it is the time of the reads and writes, so a queue of them reads as 100."""
    if before is None or after is None or seconds <= 0:
        return None
    def spent(c):
        return c.busy_time if hasattr(c, "busy_time") else getattr(c, "read_time", 0) + getattr(c, "write_time", 0)
    return min(100.0, max(0.0, (spent(after) - spent(before)) / (seconds * 10)))


def machine_klass():
    """The class of this computer from its saved profile (measured once, at the first start); "old" when it cannot be
    read: the weakest machine is the safe guess."""
    try:
        from ..core import machine
        return machine.klass(machine.profile())
    except Exception:  # noqa: BLE001
        return "old"


MACHINE = machine_now                      # the one reader `places` asks; tests/conftest.py puts a fixed machine here


def places(d, mode, m=None):
    """-> (n, why): the jobs this computer runs at once. parallel.MODE is the upper bound; under it the machine
    decides (routing.yaml parallel: spare_cores, ram_gib_per_job, free_gib_floor). ONE at the pause line or under the
    memory floor, never none: slow is not dead. A machine that cannot be read counts as the smallest. `why` is empty
    when the configured number stands."""
    par = d["parallel"]
    cap = int(par[mode])
    if cap <= 1 or "ram_gib_per_job" not in par:
        return cap, ""
    try:
        m = MACHINE() if m is None else m
        cores, ram, free = int(m["cores"]), float(m["ram_gb"]), float(m["free_gb"])
        n = max(1, min(cap, cores - int(par.get("spare_cores", 1)), int(ram // float(par["ram_gib_per_job"]))))
    except Exception:  # noqa: BLE001
        return 1, "this computer's cores and memory could not be read: one job at a time"
    why = held_to_one(m, par)
    if why:
        return 1, why
    return n, ("" if n == cap else f"this computer ({cores} cores, {ram:.0f} GiB) carries {n} of the {cap} allowed")


def held_to_one(m, par):
    """-> why this computer runs one job at a time now ("" = it does not): heat, memory, or a full processor."""
    free, temp, hot = float(m["free_gb"]), m.get("temp_c"), m.get("hot")
    if temp is not None and hot is not None and temp >= hot:
        return f"the processor is at {temp:.0f} C (pause line {hot:.0f} C): one job at a time until it cools"
    if free < float(par.get("free_gib_floor", 0)):
        return f"{free:.1f} GiB of memory is free (floor {par['free_gib_floor']} GiB): one job at a time"
    full = full_now(m, par)
    if full:
        return (f"{full} and this {m['klass']}-class computer may be used up to {use_line(m, par):.0f} %: no new job "
                f"starts beside a running one until it has room")
    return ""


def _old_line(m, par):
    """G19.521: the absolute lines of the 2010 class: megabytes still free and programs alive. -> why, or ""."""
    ab = par.get("old_absolute") or {}
    free_mb = float(m["free_gb"]) * 1024
    if free_mb < float(ab.get("free_mb_floor", 0)):
        return f"only {free_mb:.0f} MB of memory is free (line {ab['free_mb_floor']} MB)"
    if float(m.get("disk") or 0) >= float(ab.get("disk_percent", 101)):
        return f"the disk is {m['disk']:.0f} % busy"
    if m.get("programs") is not None and int(m["programs"]) > int(ab.get("programs_max", 10 ** 9)):
        return f"{m['programs']} programs are alive (line {ab['programs_max']})"
    return ""


def use_line(m, par):
    """-> the percent of the processor and memory this computer may be filled to now, None for a class with no line. It
    falls as the processor heats: from `heat_falls_from_c` on, down to half at the pause line, so the work shrinks
    before the pause and not all at once."""
    line = (par.get("use_percent") or {}).get(m.get("klass"))
    temp, hot, warm = m.get("temp_c"), m.get("hot"), par.get("heat_falls_from_c")
    if None in (line, temp, hot, warm) or not warm < temp or hot <= warm:
        return line
    return float(line) * (1 - 0.5 * min(1.0, (temp - warm) / (hot - warm)))


def full_now(m, par):
    """G19.518 (28 Dec 2026): five jobs, the keeper and the commit checks started 7 programs a second and held a
    12-core laptop at 94 to 100 %; the place number looked at heat and memory only. -> why the machine is full now
    ("" = it has room): the whole processor, or the memory, is past the share its class may use (routing.yaml
    parallel.use_percent; owner: 80 % on a modern laptop, less on an old one). Read fresh at every job start: the
    answer moves with the load. No reading, or a machine of no known class, is not a full machine."""
    line = use_line(m, par)
    if line is None:
        return ""
    if m.get("klass") == "old" and (why := _old_line(m, par)):    # G19.521: absolute lines beside the share
        return why
    cpu, ram, free = m.get("cpu"), float(m["ram_gb"]), float(m["free_gb"])
    used = 100 * (1 - free / ram) if ram else 0
    if cpu is not None and float(cpu) >= float(line):
        return f"the processor is {cpu:.0f} % in use"
    return f"the memory is {used:.0f} % in use" if used >= float(line) else ""


def admit(tasks, on=None, now=None, data=None, ch=None, alive=None, window=None, machine=None):
    """-> (ok, why). solo: one job at a time and none on another device; multi: at most parallel.multi; and no new
    job once the 5-hour window is nearly spent (window.json, kept by refresh_window)."""
    d = data or load()
    ch = ch or choice(d)
    w = window if window is not None else window_state(d, now)
    if w and w["fraction"] >= d["window"]["stop_fraction"]:
        return False, (f"the {d['window']['hours']}-hour window is {w['fraction']:.0%} spent (${w['usd']:.2f} of "
                       f"${w['limit']:.0f}); no new job until it falls, or raise window.usd_limit in routing.yaml")
    if ch["mode"] == "solo" and on and not d["parallel"].get("solo_allows_peer"):
        return False, (f"solo mode sends nothing to another device (--on {on}); "
                       "`fieldkit route choose --mode multi` allows it")
    cap, bound = places(d, ch["mode"], machine)
    live = running(tasks, now, alive)
    if len(live) >= cap:
        ids = ", ".join(t["id"] for t in live)
        return False, (f"{ch['mode']} mode runs {cap} job(s) at once and {len(live)} still run ({ids}); "
                       + (bound + "; " if bound else "") + "wait for one "
                       "(`fieldkit task watch ID`) or `fieldkit route choose --mode multi`")
    return True, f"{ch['mode']} mode, {len(live)} of {cap} running"


def admit_goal(where, live, tasks=None, now=None, data=None, ch=None, window=None):
    """The goal supervisor's gate for one more worker: `live` workers already run (here and on peers)."""
    d = data or load()
    ch = ch or choice(d)
    if where == "peer" and ch["mode"] == "solo" and not d["parallel"].get("solo_allows_peer"):
        return False, "solo mode sends nothing to another device (`fieldkit route choose --mode multi` allows it)"
    ok, why = admit(tasks or {}, None, now, d, ch, window=window)
    if not ok:
        return ok, why
    cap = places(d, ch["mode"])[0]
    if live >= cap:
        return False, f"{ch['mode']} mode runs {cap} job(s) at once and {live} worker(s) already run"
    return True, why


def window_state(data=None, now=None):
    """-> {usd, limit, fraction, at} from window.json, or None when it is missing, unreadable or older than
    window.max_age_min (a stale reading is no reading: the gate never blocks on old news)."""
    d = data or load()
    try:
        w = json.loads((state_dir() / "window.json").read_text(encoding="utf-8"))
        if (now or time.time()) - float(w["at"]) > d["window"]["max_age_min"] * 60:
            return None
        lim = float(d["window"]["usd_limit"])
        return {"usd": float(w["usd"]), "limit": lim, "fraction": float(w["usd"]) / lim, "at": float(w["at"])}
    except (OSError, ValueError, KeyError, TypeError, ZeroDivisionError):
        return None


def _window_usd(hours, now):
    from datetime import datetime, timezone
    from ..tokens import session_cost as sc
    since = datetime.fromtimestamp(now - hours * 3600, tz=timezone.utc)
    total = 0.0
    for ad, path in sc.touched_since(sc.adapters_for("all"), since):
        calls, _ = sc.measure(ad, path, None, since, None)
        total += sum(float(c.get("usd_at_most", c.get("usd")) or 0) for c in calls)
    return total


def refresh_window(data=None, now=None, spend=None, force=False):
    """Read the last window.hours of dollars from every session transcript (tokens/session_cost.py, read-only) into
    window.json, at most every window.refresh_s seconds. -> the state, or None when it could not be read."""
    d = data or load()
    now = now or time.time()
    if not force:
        cur = window_state(d, now)
        if cur and now - cur["at"] < d["window"]["refresh_s"]:
            return cur
    try:
        usd = float(spend) if spend is not None else _window_usd(d["window"]["hours"], now)
        p = state_dir() / "window.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"at": now, "usd": round(usd, 4), "hours": d["window"]["hours"]}), encoding="utf-8")
    except Exception:  # noqa: BLE001 - a meter that cannot be read leaves the old reading to expire
        return None
    return window_state(d, now)


def outcome(model, ok):
    """One line per finished round: what this model did. The cascade reads them (failure_rate)."""
    log({"action": "outcome", "model": model, "ok": bool(ok)})


def failure_rate(model, data=None):
    """-> (rate, n) over the last 100 outcomes of this rung; (None, n) when n < cascade.min_samples."""
    d = data or load()
    rung = _rung_of(model, d["ladder"])
    rows = []
    try:
        for line in filecache.tail_lines(state_dir() / "routing.jsonl", 2000):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("action") == "outcome" and _rung_of(r.get("model"), d["ladder"]) == rung:
                rows.append(bool(r.get("ok")))
    except OSError:
        pass
    rows = rows[-100:]
    if len(rows) < int(d["cascade"]["min_samples"]):
        return None, len(rows)
    return round(1 - sum(rows) / len(rows), 3), len(rows)


def plan_round(text, requested=None, failures=0, pin=False, plan=None, data=None, ch=None):
    """route() for round number failures+1: the router's pick, climbed one rung per failed round, but only while the
    rung below really fails (failure_rate >= cascade.climb_at, or too few samples to know). -> the route dict."""
    d = data or load()
    r = route(text, requested, pin, plan, d, ch)
    if pin or r["action"] == "park" or not r["model"] or int(failures) < 1:
        return r
    rate, n = failure_rate(r["model"], d)
    if rate is not None and rate < float(d["cascade"]["climb_at"]):
        return dict(r, why=r["why"] + f"; stays on {r['model']} (it fails {rate:.0%} of {n}, below the climb line)")
    up = cascade(r["model"], failures, r["ceiling"], d)
    if up and up != r["model"]:
        return dict(r, model=up, action="escalate", why=r["why"] + f"; round {int(failures) + 1} climbs to {up}")
    return dict(r, why=r["why"] + "; the ceiling is reached: the reviewer role repairs it")


def session_caps(data=None):
    """-> {speed: total cap} from routing.yaml session_modes (the owner's numbers: 0, 6, 1000)."""
    d = data or load()
    return dict((d.get("session_modes") or {}).get("caps") or {})


def set_session_mode(code, session, data=None, **kw):
    """The owner's answer to 'How would you like this session to be run?': writes state/mode/<session>.json. -> the record."""
    from . import sessionmode
    rec = sessionmode.write(session, code, session_caps(data), **kw)
    log({"action": "session-mode", "session": session, "mode": rec["mode"], "cap": rec["cap"]})
    return rec


def hook_line(call, event, data=None, ch=None):
    """The room hook's line on a prompt when today's accept is missing: the session asks the owner, once, in its first
    reply. Never inside a headless job. Also keeps window.json fresh. Never raises."""
    try:
        if event != "UserPromptSubmit" or os.environ.get("FIELDKIT_JOB_DIR") or os.environ.get("FIELDKIT_AUTOPILOT"):
            return ""
        if "wt-job-" in str(call.get("cwd") or ""):
            return ""
        d = data or load()
        w = refresh_window(d)
        ch = ch or choice(d)
        out = []
        if not ch["fresh"]:
            # O4 (2026-11-22): the session asks the owner's five-mode question (room._mode, once per session); this
            # line no longer asks "Solo or Multiplayer". The job ceiling stays in force until the owner changes it.
            out.append(f"ROUTE: the job ceiling ({ch['ceiling']}) stays in force; jobs are routed to the cheapest model "
                       "that fits, never above it, and a job that needs Fable is parked for the owner.")
        if w and w["fraction"] >= d["window"]["warn_fraction"]:
            out.append(f"ROUTE: the {d['window']['hours']}-hour window is {w['fraction']:.0%} spent (${w['usd']:.2f}); "
                       "start no job unless it is needed, and keep this session's replies short.")
        return "\n".join(out)
    except Exception:  # noqa: BLE001 - a courtesy line never breaks the hook
        return ""


def log(rec):
    try:
        with open(state_dir() / "routing.jsonl", "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(dict(rec, at=time.strftime("%Y-%m-%d %H:%M:%S")), ensure_ascii=False) + "\n")
    except OSError:
        pass                              # the decision stands; the ledger is a record, not a gate


def park(title, why):
    """The one exception: a job that needs the strongest model waits in the owner inbox."""
    from ..autopilot import inbox
    inbox.add(f"Parked: {title[:80]}", why, kind="approval")


def main(argv=None):
    argv = list(argv or [])
    cmd = argv[0] if argv else "status"
    if cmd in ("-h", "--help", "help"):
        print("route status | choose --mode solo|multi [--agent AGENT] --model MODEL [--thinking LEVEL] | "
              "assess BRIEF.md | window [--refresh]")
        return 0
    if cmd == "choose" and ("-h" in argv or "--help" in argv):                    # L05: help, never an error
        print("route choose --mode solo|multi [--agent AGENT] --model MODEL [--thinking LEVEL]   the model ceiling\n"
              "route choose --session-mode 1|2|3|4a|4b|4c|5a|5b|5c --session ID [--second-search] [--search-spent USD]\n"
              "route choose --session-agent AGENT --session-model MODEL                         one session's agent\n"
              "NEXT: only the owner picks a mode; --session is the session id the refusal names")
        return 0
    d = load()
    if cmd == "window":
        w = refresh_window(d, force="--refresh" in argv) if "--refresh" in argv else window_state(d)
        print(f"WINDOW  {w['fraction']:.0%} of ${w['limit']:.0f} spent (${w['usd']:.2f}, last {d['window']['hours']} h)"
              if w else "WINDOW  no fresh reading: fieldkit route window --refresh")
        print("NEXT: jobs squeeze to the cheapest model at "
              f"{d['window']['squeeze_fraction']:.0%} and stop at {d['window']['stop_fraction']:.0%}")
        return 0
    if cmd == "choose" and "--session-agent" in argv:
        it = iter(argv[1:])
        ag = prov = mod = th = sid = None
        for a in it:
            if a == "--session-agent":
                ag = next(it, None)
            elif a == "--session-provider":
                prov = next(it, None)
            elif a == "--session-model":
                mod = next(it, None)
            elif a == "--session-thinking":
                th = next(it, None)
            elif a == "--session":
                sid = next(it, None)
        from . import session_choice, sessionmode
        sid = sid or sessionmode.session_id({})
        if sid == "unknown":                         # L01: a file named unknown.json is a mode no session reads
            print("ERROR  this session's id is not known here, so no mode file was written")
            print("NEXT: fieldkit route choose --session-mode CODE --session SESSION_ID")
            return 2
        try:
            rec = session_choice.write(sid, ag or "", mod or "", th or "", provider=prov)
        except ValueError as e:
            print(f"ERROR  {e}")
            return 2
        p_txt = f" / {rec['provider']}" if rec.get("provider") else ""
        print(f"SESSION AGENT  {rec['agent']}{p_txt} / {rec['model']} / {rec['thinking']}, session {sid}")
        print("NEXT: peers link ask and task start in this session now allow this owner-chosen agent and model")
        return 0
    if cmd == "choose" and "--session-mode" in argv:
        it = iter(argv[1:])
        code = sid = None
        kw = {}
        for a in it:
            if a == "--session-mode":
                code = next(it, None)
            elif a == "--second-search":             # the owner opens the second Economy search slot for this session
                kw["second_search"] = True
            elif a == "--search-spent":              # what the rotated session's searches cost: the job's limit goes on
                kw["search_spent"] = next(it, None)
            elif a == "--session":
                sid = next(it, None)
        from . import sessionmode
        sid = sid or sessionmode.session_id({})
        if sid == "unknown":                         # L01: a file named unknown.json is a mode no session reads
            print("ERROR  this session's id is not known here, so no mode file was written")
            print("NEXT: fieldkit route choose --session-mode CODE --session SESSION_ID")
            return 2
        try:
            rec = set_session_mode(code or "", sid, d, **kw)
        except ValueError as e:
            print(f"ERROR  {e}")
            return 2
        print(f"SESSION MODE  {rec['mode']} ({rec['speed']}), at most {rec['cap']} sub-agents, session {sid}")
        print("NEXT: the tool router now enforces this cap on every Agent call; a rotated or peer session inherits it")
        return 0
    if cmd == "choose":
        mode = ceil = ag = th = None
        it = iter(argv[1:])
        for a in it:
            if a == "--mode":
                mode = next(it, None)
            elif a == "--model":
                ceil = next(it, None)
            elif a == "--agent":
                ag = next(it, None)
            elif a == "--thinking":
                th = next(it, None)
        try:
            rec = set_choice(mode, ceil, d, agent=ag, thinking=th)
        except ValueError as e:
            print(f"ERROR  {e}")
            return 2
        extra = f", agent {rec['agent']}, thinking {rec['thinking']}" if rec.get("agent") else ""
        print(f"ACCEPTED  mode {rec['mode']}, strongest model {rec['ceiling']}{extra}, on {rec['accepted']}")
        print("NEXT: jobs now route themselves under this ceiling; one accept per day")
        return 0
    if cmd == "assess":
        text = Path(argv[1]).read_text(encoding="utf-8") if len(argv) > 1 and Path(argv[1]).is_file() else " ".join(argv[1:])
        r = route(text, data=d)
        print(f"{r['action'].upper()}  {r['model'] or 'PARKED'}  {r['why']}")
        print("NEXT: fieldkit task start BRIEF.md   (routes by itself; --model M --pin keeps M)")
        return 0
    if cmd == "status":
        ch = choice(d)
        from . import tasks
        ok, why = admit(tasks.ledger(), None, data=d, ch=ch)
        print(f"MODE  {ch['mode']}  strongest {ch['ceiling']}  accept {ch['accepted'] or 'none (cheap defaults)'}"
              f"{'' if ch['fresh'] else '  (not confirmed today; stays in force)'}")
        print(f"ROOM  {why}")
        from ..core import machine
        print(machine.line(machine.profile(), d["parallel"]))
        from . import sessionmode
        sm = sessionmode.current(sessionmode.session_id({}))
        print(f"SESSION MODE  {sm['mode']} ({sm['speed']}), sub-agent cap {sm['cap']}"
              f"{'  (default: nobody answered)' if sm.get('default') else ''}")
        from . import modelexception
        st = modelexception.standing()
        if st:                               # P78: a grant only raises the ceiling; jobmodel.decide picks the model
            print(f"GRANT (models allow): up to {st['model']} permitted until {st['until']}; "
                  "default stays normal (Sonnet); `fk hard BRIEF` for a hard job")
        from . import models
        for line in models.unavailable_lines() or ["MODELS  every model is available"]:
            print(line)
        print("NEXT: fieldkit route choose --mode solo|multi --model haiku|sonnet|opus|fable")
        return 0
    print("route status | choose --mode solo|multi --model M | assess BRIEF.md")
    return 2
