"""Repair engine: get the TV on screen in the configured topology and the best
profile, verify it, and recover from a stuck GPU driver - with rate limits."""

from fieldkit import asking
import json
import os
import time

from . import LOG_DIR, STATE_DIR, edid, profile
from .win import ccd, modes, system

RESTARTS = os.path.join(STATE_DIR, "driver_restarts.json")
RUN_LOG = os.path.join(LOG_DIR, "connect.log")


def run_log(msg):
    """Log for one-click connect runs (the window itself shows only plain words)."""
    try:
        if os.path.isfile(RUN_LOG) and os.path.getsize(RUN_LOG) > 500_000:
            os.replace(RUN_LOG, RUN_LOG + ".1")
        with open(RUN_LOG, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}\n")
    except OSError:
        pass
PROFILE_STATE = os.path.join(STATE_DIR, "profile.json")


def _load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _save(path, v):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(v, f, indent=1)


# ------------------------------------------------------------------ helpers

def tv_target():
    ext = ccd.external_targets()
    return ext[0] if ext else None


def tv_edid(t=None):
    t = t or tv_target()
    raw = edid.edid_for_device_path(t.device_path) if t else None
    return edid.parse(raw) if raw else None


def source_limit(cfg, t=None):
    if cfg.get("source_max_tmds_mhz"):
        return cfg["source_max_tmds_mhz"]
    t = t or tv_target()
    return profile.DEFAULT_SOURCE_MAX_TMDS.get(t.tech, 340) if t else 340


def adapter_instance_id(adapter_key):
    """CCD adapter LUID -> PnP instance id (e.g. PCI\\VEN_10DE&...\\4&23c3cf15&0&0008)."""
    luid = ccd.LUID(adapter_key[0], adapter_key[1])
    p = ccd.adapter_path(luid)  # \\?\PCI#VEN_10DE&DEV..#4&23c3cf15&0&0008#{guid}
    parts = p.split("#")
    return "\\".join(parts[0:3]).replace("\\\\?\\", "") if len(parts) >= 3 else None


def tv_mode_count():
    """Modes the driver offers for the active TV (0 = stuck driver); None if TV inactive."""
    g = ccd.tv_gdi_name()
    return len(modes.list_modes(g)) if g else None


def restart_budget_left(cfg):
    now = time.time()
    hist = [t for t in _load(RESTARTS, []) if now - t < 3600]
    _save(RESTARTS, hist)
    return cfg["max_driver_restarts_per_hour"] - len(hist)


def restart_tv_gpu(t, cfg, log, manual=False):
    """manual=True: the person clicked 'connect' - always allowed (the hourly budget only
    limits the unattended agent; on 2026-09-25 it blocked a needed restart)."""
    if not system.is_admin():
        log("  cannot restart the GPU driver: not elevated")
        return False
    if not manual and restart_budget_left(cfg) <= 0:
        log(f"  GPU driver restart skipped: already {cfg['max_driver_restarts_per_hour']} in the last hour")
        return False
    iid = adapter_instance_id(t.adapter)
    if not iid:
        log("  could not map the TV's adapter to a device")
        return False
    ok, out = system.restart_gpu(iid)
    _save(RESTARTS, _load(RESTARTS, []) + [time.time()])
    log(f"  GPU driver restart ({iid.split(chr(92))[1][:21]}): {'OK' if ok else 'FAILED ' + out[-120:]}")
    time.sleep(6)
    return ok


# ------------------------------------------------------------------ profile

def apply_profile(cfg, log, interactive=False, name=None):
    name = name or cfg["profile"]
    if name == "keep":
        return None
    t = tv_target()
    g = ccd.tv_gdi_name()
    e = tv_edid(t)
    if not (t and g and e):
        log("  profile: TV not active or EDID unreadable - skipped")
        return None
    state = _load(PROFILE_STATE, {})
    bad = {tuple(x) for x in state.get("rejected", [])}
    ms = modes.list_modes(g)
    if not interactive:
        # Unattended (agent): software can't see the TV picture, so only re-apply a
        # mode the user confirmed. New modes are only tried with a human watching.
        conf = state.get("applied")
        if not conf or state.get("profile") != name:
            log("  profile: no user-confirmed mode yet - leaving the driver's choice")
            return None
        ranked = profile.evaluate(e, ms, source_limit(cfg, t), name)
        best = next((c for c in ranked if [c.w, c.h, c.hz] == conf and c.feasible), None)
    else:
        best = profile.pick(e, ms, source_limit(cfg, t), name, exclude=bad)
    if not best:
        log("  profile: no feasible mode")
        return None
    cur = modes.current_mode(g)
    want = modes.Mode(best.w, best.h, best.hz)
    if cur and (cur.w, cur.h, cur.hz) == (want.w, want.h, want.hz):
        log(f"  profile '{name}': already {best}")
        return best
    rc, rcn = modes.set_mode(g, want)
    log(f"  profile '{name}': {cur} -> {want} ({best.encoding}, {best.pixel_clock_mhz} MHz): {rcn}")
    if rc != 0:
        return None
    time.sleep(3)
    ok = ccd.status()[1]
    if ok and interactive:
        ok = confirm_picture(cfg["confirm_new_mode_seconds"])
    if not ok:
        log(f"  {want} rejected ({'TV dropped' if not ccd.status()[1] else 'not confirmed'}) -> reverting")
        state.setdefault("rejected", []).append([want.w, want.h, want.hz])
        _save(PROFILE_STATE, state)
        g2 = ccd.tv_gdi_name() or g
        if cur:
            modes.set_mode(g2, cur)
        return None
    state["applied"] = [want.w, want.h, want.hz]
    state["profile"] = name
    _save(PROFILE_STATE, state)
    return best


def confirm_picture(seconds):
    """Windows-style 'Keep changes?' in the console: auto-revert if no answer."""
    import msvcrt
    print(f"\n  >>> Do you see a clear picture on the TV? Press Y to keep, N to revert "
          f"(auto-revert in {seconds}s)")
    asking.flush_typed()                  # a key pressed before the question must not keep or revert
    end = time.time() + seconds
    while time.time() < end:
        if msvcrt.kbhit():
            c = msvcrt.getwch().lower()
            if c in ("y", "d"):
                return True
            if c == "n":
                return False
        time.sleep(0.1)
    return False


# ------------------------------------------------------------------ main repair

def ensure(cfg, log=print, interactive=False, apply_mode=True, allow_restart=True, manual=False):
    """Bring the TV up. Returns dict(ok, steps...)."""
    res = {"ok": False, "actions": []}
    t = tv_target()
    if not t:
        res["reason"] = "no TV detected on the cable (unplugged, TV off, or wrong cable)"
        return res
    want = cfg["topology"]
    connected, active = ccd.status()

    if not active:
        res["actions"].append("activate")
        ok = ccd.set_topology(want if want in ("extend", "clone", "external") else "extend", log)
        if not ok and not ccd.status()[1]:
            ok2, detail = ccd.add_external_extend(log)
            if not ok2 and not allow_restart:
                log(f"  activation failed: {detail} - TV just appeared, waiting before any driver restart")
            elif not ok2:
                log(f"  activation failed: {detail} -> GPU driver looks stuck")
                res["actions"].append("driver-restart")
                if restart_tv_gpu(t, cfg, log, manual=manual):
                    system.wait_until(lambda: ccd.status()[1], 12)
                    if not ccd.status()[1]:
                        ccd.add_external_extend(log)
    if not ccd.status()[1]:
        res["reason"] = "TV connected but Windows cannot activate it"
        return res

    if want != "leave" and ccd.topology() != want:
        res["actions"].append(f"topology->{want}")
        if not ccd.set_topology(want, log):
            log(f"  could not switch to {want}; staying in {ccd.topology()} (no driver restart - TV is active)")

    if apply_mode:
        best = apply_profile(cfg, log, interactive)
        if best:
            res["profile"] = str(best)

    res["ok"] = ccd.status()[1]
    res["topology"] = ccd.topology()
    res["signal"] = ccd.tv_signal()
    return res


def hold(seconds, want_topology=None):
    """Stability: TV must stay active (and in the topology) for `seconds`."""
    for s in range(int(seconds)):
        time.sleep(1)
        if not ccd.status()[1]:
            return False, f"TV dropped after {s + 1}s"
        if want_topology and want_topology != "leave" and ccd.topology() != want_topology:
            return False, f"topology changed to {ccd.topology()} after {s + 1}s"
    return True, f"stable {seconds}s"
