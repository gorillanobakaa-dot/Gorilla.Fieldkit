"""Live HDMI test suite (runs against the real laptop + TV).

Levels
  quick       non-disruptive: detection, EDID, driver modes, signal, short stability
  full        + disruptive: mode matrix, topology recovery, driver-restart recovery, agent recovery
  interactive + tests that need a human: hot-plug latency, picture confirmation per mode
"""

from fieldkit import proc as fkproc
import time
from dataclasses import dataclass, field

from . import config, fix, profile
from .tv import samsung
from .win import ccd, modes, system

LEVELS = {"quick": 0, "full": 1, "interactive": 2}


@dataclass
class TestResult:
    id: str
    name: str
    status: str            # PASS FAIL SKIP
    detail: str = ""
    seconds: float = 0.0
    data: dict = field(default_factory=dict)


TESTS = []


def test(id, name, level="quick", admin=False):
    def deco(fn):
        TESTS.append((id, name, level, admin, fn))
        return fn
    return deco


def _need_tv():
    if not ccd.status()[0]:
        raise Skip("no TV on the cable")


class Skip(Exception):
    pass


# ------------------------------------------------------------ quick

@test("H01", "Hot-plug detect: TV present on cable")
def _h01(ctx):
    t = fix.tv_target()
    if not t:
        return False, "no external display detected"
    return True, f"{t.name} via {t.tech_name}"


@test("H02", "EDID readable and valid")
def _h02(ctx):
    _need_tv()
    e = fix.tv_edid()
    if not e:
        return False, "EDID missing"
    ok = e.valid_header and all(e.checksums_ok)
    return ok, f"{len(e.raw)} B, header {'ok' if e.valid_header else 'BAD'}, checksums {e.checksums_ok}"


@test("H03", "EDID read is stable (5 reads identical)")
def _h03(ctx):
    _need_tv()
    t = fix.tv_target()
    from . import edid
    reads = {edid.edid_for_device_path(t.device_path) for _ in range(5)}
    return len(reads) == 1, f"{len(reads)} distinct EDID(s) in 5 reads"


@test("H04", "Driver offers modes for the TV")
def _h04(ctx):
    _need_tv()
    n = fix.tv_mode_count()
    if n is None:
        raise Skip("TV inactive")
    return n > 0, f"{n} modes"


@test("H05", "Signal timing matches the Windows mode")
def _h05(ctx):
    _need_tv()
    s, g = ccd.tv_signal(), ccd.tv_gdi_name()
    if not (s and g):
        raise Skip("TV inactive")
    m = modes.current_mode(g)
    ok = (s["w"], s["h"]) == (m.w, m.h) or ctx["cfg"]["topology"] == "clone"
    return ok, f"desktop {m}, wire {s['w']}x{s['h']}@{s['hz']} {s['pixel_clock_hz'] / 1e6:.2f} MHz"


@test("H06", "Pixel clock within link budget")
def _h06(ctx):
    _need_tv()
    s, e = ccd.tv_signal(), fix.tv_edid()
    if not (s and e):
        raise Skip("TV inactive")
    lim = profile.link_limit_mhz(e, fix.source_limit(ctx["cfg"]))
    clk = s["pixel_clock_hz"] / 1e6
    return clk <= lim * 2, f"{clk:.1f} MHz vs {lim:.0f} MHz RGB limit ({'4:2:0' if clk > lim else 'RGB'})"


@test("H07", "Stability hold 15 s")
def _h07(ctx):
    _need_tv()
    ok, d = fix.hold(15, ctx["cfg"]["topology"])
    return ok, d


@test("H08", "TV network API reachable")
def _h08(ctx):
    ip, d = samsung.discover(log=lambda *_: None)
    if not ip:
        raise Skip(d)
    return True, f"{ip} {d.get('device', {}).get('modelName')}"


# ------------------------------------------------------------ full (disruptive)

@test("H10", "Repair from 'laptop only' (time to picture)", "full")
def _h10(ctx):
    _need_tv()
    ccd.set_topology("internal", lambda *_: None)
    if not system.wait_until(lambda: not ccd.status()[1], 6):
        return False, "could not switch TV off for the test"
    t0 = time.time()
    r = fix.ensure(ctx["cfg"], log=lambda *_: None, apply_mode=False)
    dt = time.time() - t0
    return r["ok"], f"recovered in {dt:.1f}s, topology {r.get('topology')}"


@test("H11", "Topology switch extend -> clone -> extend", "full")
def _h11(ctx):
    _need_tv()
    out = []
    for kind in ("clone", "extend"):
        t0 = time.time()
        ok = ccd.set_topology(kind, lambda *_: None)
        out.append(f"{kind} {'ok' if ok else 'FAIL'} {time.time() - t0:.1f}s")
        if not ok:
            fix.ensure(ctx["cfg"], log=lambda *_: None, apply_mode=False)
            return False, "; ".join(out)
    want = ctx["cfg"]["topology"]
    if want not in ("extend", "leave"):
        ccd.set_topology(want, lambda *_: None)
    return True, "; ".join(out)


@test("H12", "Mode matrix: each feasible profile mode holds 6 s", "full")
def _h12(ctx):
    _need_tv()
    g, e = ccd.tv_gdi_name(), fix.tv_edid()
    if not (g and e):
        raise Skip("TV inactive")
    orig = modes.current_mode(g)
    lim = fix.source_limit(ctx["cfg"])
    ms = modes.list_modes(g)
    picks = []
    for p in ("safe", "balanced", "clarity", "speed", "media"):
        c = profile.pick(e, ms, lim, p)
        if c and (c.w, c.h, c.hz) not in [(x.w, x.h, x.hz) for x in picks]:
            picks.append(c)
    rows, all_ok = [], True
    for c in picks:
        m = modes.Mode(c.w, c.h, c.hz)
        rc, rcn = modes.set_mode(g, m, persist=False)
        time.sleep(2)
        ok, d = fix.hold(6)
        cur = modes.current_mode(ccd.tv_gdi_name() or g)
        applied = cur and (cur.w, cur.h) == (m.w, m.h)
        good = rc == 0 and ok and applied
        all_ok &= good
        rows.append(f"{m} {c.encoding}: {'ok' if good else 'FAIL ' + rcn + ' ' + d}")
        if interactive(ctx) and good:
            good = fix.confirm_picture(10)
            rows[-1] += " (seen)" if good else " (NOT seen)"
        if not ccd.status()[1]:
            fix.ensure(ctx["cfg"], log=lambda *_: None, apply_mode=False)
    modes.set_mode(ccd.tv_gdi_name() or g, orig)
    ctx["mode_matrix"] = rows
    return all_ok, " | ".join(rows)


@test("H13", "Stuck-driver recovery (GPU driver restart)", "full", admin=True)
def _h13(ctx):
    _need_tv()
    t = fix.tv_target()
    t0 = time.time()
    # a test someone started on purpose - like the Desktop button, not limited by the agent's budget
    if not fix.restart_tv_gpu(t, ctx["cfg"], lambda *_: None, manual=True):
        return False, "restart failed"
    if not system.wait_until(lambda: ccd.status()[1], 10):
        fix.ensure(ctx["cfg"], log=lambda *_: None)
    ok = ccd.status()[1]
    return ok, f"TV {'back' if ok else 'NOT back'} {time.time() - t0:.1f}s after driver restart"


@test("H14", "Agent restores topology by itself", "full")
def _h14(ctx):
    _need_tv()
    from . import install
    from . import agent
    ti = system.task_info(install.TASK_NAME)
    if not ti or ti["State"] != "Running":
        raise Skip("agent not running")
    if not ctx["cfg"].get("agent_enforce_topology"):
        raise Skip("agent_enforce_topology is off")
    agent.resume()
    want = ctx["cfg"]["topology"]
    other = "clone" if want == "extend" else "extend"
    import os
    import subprocess
    exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "DisplaySwitch.exe")
    t0 = time.time()
    fkproc.run([exe, f"/{other}"], timeout=15, check=False)
    left = system.wait_until(lambda: ccd.topology() != want, 8, 0.1)   # the switch really happened
    if not left:
        return False, f"could not leave '{want}' to start the test"
    ok = system.wait_until(lambda: ccd.topology() == want, 25, 0.2)
    return ok, f"agent put back '{want}' {time.time() - t0:.1f}s after the change" if ok else \
        "agent did not react in 25 s"


# ------------------------------------------------------------ interactive

def interactive(ctx):
    return ctx["level"] >= LEVELS["interactive"]


@test("H20", "Hot-plug: unplug and replug the cable (latency)", "interactive")
def _h20(ctx):
    print("\n  >>> UNPLUG the HDMI cable now (waiting 30 s)...")
    if not system.wait_until(lambda: not ccd.status()[0], 30, 0.2):
        return False, "unplug not detected in 30 s"
    t_off = time.time()
    print("  >>> Detected. Now PLUG it back in (waiting 30 s)...")
    if not system.wait_until(lambda: ccd.status()[0], 30, 0.2):
        return False, "replug not detected"
    t_on = time.time()
    ok = system.wait_until(lambda: ccd.status()[1], 30, 0.5)
    t_act = time.time()
    return ok, (f"hot-plug seen after {t_on - t_off:.1f}s off; picture active {t_act - t_on:.1f}s after plug-in"
                + ("" if ok else " (NOT reactivated - is the agent running?)"))


# ------------------------------------------------------------ runner

def run(level="quick", cfg=None, log=print, only=None):
    from . import agent
    cfg = cfg or config.load()
    ctx = {"cfg": cfg, "level": LEVELS[level]}
    out = []
    for id_, name, lvl, admin, fn in TESTS:
        if LEVELS[lvl] > ctx["level"] or (only and id_ not in only):
            continue
        if lvl != "quick" and id_ != "H14":
            agent.pause(180)          # keep the agent from "repairing" what the test does
        if id_ == "H20":
            agent.resume()            # hot-plug test measures the real auto-connect path
        t0 = time.time()
        try:
            if admin and not system.is_admin():
                raise Skip("needs admin")
            ok, detail = fn(ctx)
            st = "PASS" if ok else "FAIL"
        except Skip as s:
            st, detail = "SKIP", str(s)
        except Exception as ex:
            st, detail = "FAIL", f"crashed: {ex!r}"
        r = TestResult(id_, name, st, detail, round(time.time() - t0, 1))
        log(f"[{st}] {id_} {name} ({r.seconds}s): {detail}")
        out.append(r)
    agent.resume()
    # leave the system in the configured state
    if ccd.status()[0]:
        fix.ensure(cfg, log=lambda *_: None, apply_mode=False)
    return out
