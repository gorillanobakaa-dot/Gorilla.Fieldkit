"""Diagnostic suite - laptop side and TV side.

Every check returns a Result with: status (PASS/WARN/FAIL/INFO/SKIP), what was
measured (evidence), what it means, and - where possible - an automatic fix.
"""

import time
from dataclasses import dataclass, field

from . import config, edid, fix, profile
from .tv import cec, samsung
from .win import ccd, modes, system

PASS, WARN, FAIL, INFO, SKIP = "PASS", "WARN", "FAIL", "INFO", "SKIP"


@dataclass
class Result:
    id: str
    area: str
    title: str
    status: str
    evidence: str = ""
    advice: str = ""
    fix: object = None            # callable() -> str, applied with --fix
    fixed: str = ""
    data: dict = field(default_factory=dict)


CHECKS = []


def check(id, area, title):
    def deco(fn):
        CHECKS.append((id, area, title, fn))
        return fn
    return deco


class Ctx:
    def __init__(self, cfg):
        self.cfg = cfg
        self.target = fix.tv_target()
        self.edid = fix.tv_edid(self.target) if self.target else None
        self.gdi = ccd.tv_gdi_name()
        self.modes = modes.list_modes(self.gdi) if self.gdi else []
        self.gpus = system.gpus()
        self.tv_ip = None
        self.tv_info = None


# ============================================================ WINDOWS

@check("W01", "laptop", "Running elevated")
def _w01(c):
    u = system.uac_mode()
    if system.is_admin():
        return PASS, f"admin=yes; UAC: {u['text']}", ""
    return WARN, f"admin=no; UAC: {u['text']}", "Driver restarts and task install need admin - run via HDMI_Harness.bat"


@check("W02", "laptop", "GPU adapters and drivers")
def _w02(c):
    bad, lines = [], []
    for g in c.gpus:
        state = "phantom (old instance)" if not g.get("Present") else g.get("Status")
        lines.append(f"{g['Name']} [{g['vendor']}] {state} drv {g.get('Driver')}")
        if g.get("Present") and g.get("Status") != "OK":
            bad.append(g)
    if bad:
        g = bad[0]

        def do():
            ok, out = system.enable_gpu(g["InstanceId"])
            return f"Enable-PnpDevice {g['Name']}: {'OK' if ok else out[:150]}"
        return (FAIL, "; ".join(lines),
                f"{g['Name']} is present but {g.get('Status')} (problem {g.get('Problem')}). If disabled in BIOS "
                "(Dell: Video > Switchable Graphics) enable it there.", do)
    return PASS, "; ".join(lines), ""


@check("W03", "laptop", "Which GPU drives the HDMI port")
def _w03(c):
    t = c.target
    if not t:
        ext = [x for x in ccd.targets() if x.external]
        return INFO, f"TV not connected; {len(ext)} external outputs exist", ""
    iid = fix.adapter_instance_id(t.adapter) or "?"
    vendor = "NVIDIA" if "VEN_10DE" in iid else "Intel" if "VEN_8086" in iid else "AMD" if "VEN_1002" in iid else "?"
    return PASS, f"TV on {vendor} ({iid.split(chr(92))[1][:21] if chr(92) in iid else iid}), port type {t.tech_name}", \
        "This routing is fixed by the laptop's wiring - software cannot move HDMI to another GPU."


@check("W04", "laptop", "TV detected on the cable (hot-plug + EDID)")
def _w04(c):
    if not c.target:
        return FAIL, "no external display with hot-plug detect", \
            "Cable not seated / TV off / broken cable or port. Re-seat both ends, try another HDMI input on the TV."
    return PASS, f"{c.target.name or 'unnamed'} target {c.target.target_id}, available", ""


@check("W05", "laptop", "TV active on the desktop")
def _w05(c):
    if not c.target:
        return SKIP, "no TV", ""
    if c.target.active:
        return PASS, f"active as {c.gdi}, topology {ccd.topology()}", ""

    def do():
        r = fix.ensure(c.cfg, log=lambda *_: None)
        return f"repair -> {'OK' if r['ok'] else r.get('reason')}"
    return FAIL, "TV connected but Windows is not sending it a picture", "Run fix (auto-activates, restarts stuck driver)", do


@check("W06", "laptop", "GPU driver offers modes for the TV (stuck-driver test)")
def _w06(c):
    if not c.gdi:
        return SKIP, "TV inactive - covered by W05 (repair restarts a stuck driver)", ""
    n = len(c.modes)
    if n == 0:
        def do():
            ok = fix.restart_tv_gpu(c.target, c.cfg, lambda *_: None)
            return f"driver restart: {'OK' if ok else 'failed/limited'}"
        return FAIL, "0 modes - driver is stuck (can follow a BIOS change)", "Restart the GPU driver", do
    return PASS, f"{n} modes offered", ""


@check("W07", "laptop", "Topology matches configuration")
def _w07(c):
    want, topo = c.cfg["topology"], ccd.topology()
    if not c.gdi or want == "leave":
        return SKIP, f"topology {topo}", ""
    if topo == want:
        return PASS, f"{topo}", ""
    return WARN, f"is {topo}, configured {want}", "", lambda: f"set {want}: {ccd.set_topology(want, lambda *_: None)}"


@check("W08", "laptop", "Signal actually sent to the TV")
def _w08(c):
    s = ccd.tv_signal()
    if not s:
        return SKIP, "no active TV signal", ""
    return PASS, f"{s['w']}x{s['h']} @ {s['hz']} Hz, pixel clock {s['pixel_clock_hz'] / 1e6:.2f} MHz", ""


@check("W09", "laptop", "Current mode vs best profile")
def _w09(c):
    if not (c.gdi and c.edid):
        return SKIP, "TV inactive or no EDID", ""
    name = c.cfg["profile"] if c.cfg["profile"] != "keep" else "balanced"
    best = profile.pick(c.edid, c.modes, fix.source_limit(c.cfg, c.target), name)
    cur = modes.current_mode(c.gdi)
    ranked = profile.evaluate(c.edid, c.modes, fix.source_limit(c.cfg, c.target), name)
    curc = next((x for x in ranked if cur and (x.w, x.h, x.hz) == (cur.w, cur.h, cur.hz)), None)
    ev = f"current {cur} (score {curc.score if curc else '?'}), best for '{name}': {best}"
    if best and cur and (best.w, best.h, best.hz) == (cur.w, cur.h, cur.hz):
        return PASS, ev, ""
    return WARN, ev, "Apply the recommended profile (verified; auto-revert if the TV drops)", \
        lambda: f"profile: {fix.apply_profile(c.cfg, print, interactive=True)}"


@check("W10", "laptop", "Link bandwidth headroom")
def _w10(c):
    s = ccd.tv_signal()
    if not (s and c.edid):
        return SKIP, "", ""
    lim = profile.link_limit_mhz(c.edid, fix.source_limit(c.cfg, c.target))
    use = s["pixel_clock_hz"] / 1e6 / lim
    ev = f"{s['pixel_clock_hz'] / 1e6:.1f} of {lim:.0f} MHz ({use * 100:.0f}%)"
    if use > 1.0:
        return WARN, ev + " (above RGB limit -> driver must be using 4:2:0)", "Expect soft/colour-fringed text"
    if use > 0.97:
        return WARN, ev, "At the limit: a long or cheap cable may flicker/drop - prefer 'balanced'"
    return PASS, ev, ""


@check("W11", "laptop", "Display driver errors / resets (24 h)")
def _w11(c):
    ev = system.display_events(24)
    tdr = [e for e in ev if e.get("Id") in (4101,) or e.get("ProviderName") in ("nvlddmkm", "igfx", "igfxn", "amdkmdag")]
    crash = [e for e in ev if e.get("Id") == 41]
    txt = f"{len(tdr)} driver events, {len(crash)} unclean reboots"
    if tdr:
        txt += "; last: " + f"{tdr[0].get('Time')} {tdr[0].get('ProviderName')} {tdr[0].get('Id')}"
        return WARN, txt, "Driver timeouts/resets drop the TV. Update the GPU driver from Dell/NVIDIA."
    if crash:
        return WARN, txt + f"; last {crash[0].get('Time')}", \
            "Unclean shutdown (power loss / forced off, e.g. holding power to enter BIOS). Harmless once; " \
            "repeated ones point to driver hangs."
    return PASS, txt, ""


@check("W12", "laptop", "PCIe link power management (can drop the dGPU link)")
def _w12(c):
    a = system.pcie_aspm()
    names = {0: "off", 1: "moderate", 2: "maximum"}
    ev = f"AC={names.get(a['ac'], a['ac'])} DC={names.get(a['dc'], a['dc'])}"
    if a["ac"] in (0, None) and a["dc"] in (0, None):
        return PASS, ev, ""

    def do():
        system.set_pcie_aspm_off()
        return f"ASPM now {system.pcie_aspm()}"
    return WARN, ev, "On hybrid laptops ASPM on the NVIDIA link can blank external displays; turn it off", do


@check("W13", "laptop", "Auto-connect agent installed correctly")
def _w13(c):
    from . import install
    ti = system.task_info(install.TASK_NAME)
    old = system.task_info(install.OLD_TASK)
    if not ti:
        return (WARN, "agent not installed" + (f"; old watchdog present ({old['State']})" if old else ""),
                "Install the agent (option 'install')", lambda: install.install(lambda *_: None))
    probs = []
    if ti.get("NoStartOnBattery"):
        probs.append("won't start on battery")
    if ti.get("StopOnBattery"):
        probs.append("killed when unplugging charger")
    if ti.get("TimeLimit") not in ("PT0S", None, ""):
        probs.append(f"time limit {ti.get('TimeLimit')}")
    if ti.get("RunLevel") != "Highest":
        probs.append("not elevated")
    ev = f"state {ti['State']}, run level {ti['RunLevel']}"
    if probs:
        return FAIL, ev + "; " + ", ".join(probs), "Reinstall the agent", lambda: install.install(lambda *_: None)
    if ti["State"] != "Running":
        return WARN, ev, "Agent not running", lambda: install.start(lambda *_: None)
    return PASS, ev, ""


@check("W14", "laptop", "Laptop can host a Wi-Fi network for the TV")
def _w14(c):
    from .win import hotspot
    r = hotspot.probe()
    if not r.get("ok"):
        return FAIL, r.get("error", "?"), "Mobile hotspot unavailable - the laptop needs an internet connection"
    ev = (f"capability {r['capability']}, bands {r.get('bands')}, auth {r.get('auth_kinds')}, "
          f"state {r.get('state')} '{r.get('ssid')}', clients {r.get('client_count')}, "
          f"power-saving auto-off {'ON' if hotspot.power_saving() else 'off'}")
    if r["capability"] != "Enabled":
        return FAIL, ev, "Hotspot disabled by policy/driver"
    if hotspot.power_saving() and c.cfg.get("hotspot_for_tv"):
        return WARN, ev, "Windows turns the hotspot off after 5 min without devices - the TV loses Wi-Fi", \
            lambda: f"power saving off: {hotspot.disable_power_saving()}"
    return PASS, ev, ""


@check("W15", "laptop", "Phone hotspot usable by a TV")
def _w15(c):
    from .win import wifi
    conn = wifi.current()
    if not conn:
        return INFO, "laptop not on Wi-Fi", ""
    rep = wifi.analyze(conn.get("SSID"), conn)
    ev = f"'{rep['ssid']}' {rep['facts'].get('band')} ch {rep['facts'].get('channel')} {rep['facts'].get('auth')}"
    if rep["findings"]:
        return (WARN, ev + " | " + " | ".join(f[1] for f in rep["findings"]),
                " / ".join(f[2] for f in rep["findings"]) + "  (or use the wizard: laptop hotspot 'TV-Laptop')")
    return PASS, ev, ""


# ============================================================ TV (via cable)

@check("T01", "tv", "EDID integrity")
def _t01(c):
    e = c.edid
    if not c.target:
        return SKIP, "no TV", ""
    if not e:
        return FAIL, "EDID not readable", "Bad cable (DDC lines) or TV port; try another cable/port"
    if e.problems:
        return FAIL, "; ".join(e.problems), "Corrupt EDID -> wrong modes/black screen. Replace cable, power-cycle TV."
    return PASS, f"{len(e.raw)} bytes, checksums OK, {e.manufacturer} '{e.name}' {e.product_code:04X} made {e.year}", ""


@check("T02", "tv", "TV identity / operating system")
def _t02(c):
    e = c.edid
    if not e:
        return SKIP, "", ""
    os_ = "Tizen" if e.manufacturer == "SAM" and e.year >= 2015 else ("webOS" if e.manufacturer == "GSM" else "?")
    return INFO, f"{e.manufacturer} {e.name}, model year {e.year}, OS {os_} (Samsung TVs are not Android - no ADB)", ""


@check("T03", "tv", "TV HDMI capabilities")
def _t03(c):
    e = c.edid
    if not e:
        return SKIP, "", ""
    y420 = ", ".join(f"{w}x{h}@{hz}" for w, h, hz, *_ in (edid.VIC[v] for v in e.y420_only_vics if v in edid.VIC))
    return INFO, (f"native {e.native}, preferred {e.preferred}, max TMDS {e.max_tmds_mhz} MHz, "
                  f"range {e.range_limits}, 4:2:0-only: {y420 or 'none'}, deep colour {e.hdmi_vsdb.get('deep_color')}, "
                  f"HDR {e.hdr.get('eotf')}, audio {sorted(set(e.audio_formats))}"), ""


@check("T04", "tv", "Samsung 'Input Signal Plus' on this TV port")
def _t04(c):
    e = c.edid
    if not e:
        return SKIP, "", ""
    isp = e.input_signal_plus
    if isp:
        return WARN, "ON (TV advertises HDMI 2.0 / 600 MHz modes)", \
            ("The laptop port is HDMI 1.4 (340 MHz). If the picture is black/flickers, TV: Settings > General > "
             "External Device Manager > Input Signal Plus > turn OFF for this HDMI port.")
    return PASS, "OFF (HDMI 1.4 EDID) - correct for an HDMI 1.4 port", ""


@check("T05", "tv", "TV reachable on the network")
def _t05(c):
    ip = c.cfg.get("tv_ip")
    if ip:
        try:
            c.tv_ip, c.tv_info = ip, samsung.info(ip)
        except Exception as ex:
            # network is optional (HDMI is the main link) - not a failure
            return INFO, f"last known {ip} not answering now ({ex.__class__.__name__})", \
                "Only needed for remote control / TV internet. HDMI does not depend on it."
    else:
        ip, d = samsung.discover(log=lambda *_: None)
        if not ip:
            nets = ", ".join(map(str, samsung.local_networks())) or "none"
            return INFO, f"not found (laptop networks: {nets})", \
                ("Connect the TV to the SAME Wi-Fi as the laptop (TV: Settings > General > Network). Needed for "
                 "remote control (switch input, wake). The Smart Hub 'network problem' message is this.")
        c.tv_ip, c.tv_info = ip, d
    dev = (c.tv_info or {}).get("device", {})
    return PASS, (f"{c.tv_ip}: {dev.get('modelName')} '{dev.get('name')}' OS {dev.get('OS')} "
                  f"power {dev.get('PowerState')} net {dev.get('networkType')} res {dev.get('resolution')}"), ""


@check("T08", "tv", "TV's own Wi-Fi radio is on the air")
def _t08(c):
    ok, d = samsung.wifi_radio_on_air(c.tv_ip, 20)
    if ok is None:
        return SKIP, d, ""
    if ok:
        return PASS, (f"Wi-Fi Direct {d.get('address')} present, signal {d.get('signal')} - chip and antenna work"
                      + (" (TV on cable)" if (c.tv_info or {}).get("device", {}).get("networkType") == "wired" else "")), \
            ("If the TV still lists no Wi-Fi networks, it is a TV software fault: TV Settings > General > Network > "
             "Reset Network; unplug the TV from the wall 2 min; Support > Software Update (works over the cable).")
    return FAIL, "TV Wi-Fi radio not heard (Wi-Fi Direct absent for 20 s)", \
        "TV Wi-Fi module off or faulty: power-cycle from the wall; if still absent -> Samsung service (Wi-Fi module)."


@check("T09", "tv", "TV firmware vs samsung.com")
def _t09(c):
    from .tv import support
    model = samsung.load_state().get("model") or ((c.tv_info or {}).get("device", {}).get("modelName"))
    if not model:
        return SKIP, "model unknown (TV not reached yet)", ""
    try:
        latest = support.latest_firmware(model)
    except Exception as ex:
        return WARN, f"samsung.com not reachable: {ex.__class__.__name__}", ""
    tv = support.tv_software()
    verdict = support.compare(tv, latest)
    ev = f"TV {tv or '?'} | samsung.com {latest and latest['version']} ({latest and latest['date']})"
    if verdict == "update-available":
        return WARN, ev, ("Newer firmware exists: TV Settings > Support > Software Update, or USB stick with "
                          f"{latest['file']} from {latest['page']}")
    if verdict == "unknown":
        return INFO, ev, "Tell the harness the TV version: config not needed - run 'tv sw T-XXXX-1234.5'"
    return PASS, ev + " - up to date (an update cannot fix this)", ""


@check("T10", "tv", "Every way to the TV: HDMI (main), network cable, Wi-Fi")
def _t10(c):
    from .win import hotspot, ics
    hdmi_ok = bool(c.target and c.target.active)
    eth, st = ics.ethernet_adapter()
    wired_tv = c.tv_ip if (c.tv_ip or "").startswith(ics.SUBNET) else None
    radio, d = samsung.wifi_radio_on_air(c.tv_ip, 12)
    hs = hotspot.status()
    parts = [f"HDMI: {'picture ON' if hdmi_ok else 'on cable, no picture' if c.target else 'not connected'}",
             f"network cable: port {st or 'none'}, TV {'reachable at ' + wired_tv if wired_tv else 'not on cable'}",
             f"Wi-Fi: TV radio {'on air' if radio else 'not heard' if radio is False else '?'}, "
             f"laptop hotspot {hs.get('state')}, TV on Wi-Fi: "
             f"{'yes' if c.tv_ip and not wired_tv and c.tv_ip else 'no'}"]
    reachable = False
    if c.tv_ip:
        try:
            samsung.info(c.tv_ip, timeout=2)
            reachable = True
        except Exception:
            pass
    if not reachable and not c.target and st != "Up":
        return INFO, " | ".join(parts), ("HDMI and network cable both dark at the same time = the TV is OFF / in "
                                         "standby. Turn it on - the agent reconnects both by itself.")
    if hdmi_ok:
        return PASS, " | ".join(parts), ("" if reachable else
                                         "Network to the TV is optional (remote control / TV internet only). TV Wi-Fi "
                                         "is faulty (Samsung service); a network cable works when available.")
    if reachable:
        return WARN, " | ".join(parts), "TV reachable on the network but no HDMI picture - use the Desktop button"
    return FAIL, " | ".join(parts), "No way to the TV: check the HDMI cable and that the TV is on"


@check("T06", "tv", "TV remote-control pairing")
def _t06(c):
    if not c.tv_ip:
        return SKIP, "TV not on network", ""
    import os
    if os.path.isfile(samsung.TOKEN):
        return PASS, "token stored", ""
    return WARN, "not paired", "Run 'tv pair' and press Allow on the TV once"


@check("T07", "tv", "HDMI-CEC control path")
def _t07(c):
    if cec.available():
        ok, out = cec.power_status()
        return PASS if ok else WARN, out[-200:], ""
    return INFO, "no USB-CEC adapter (laptop GPUs have no CEC)", \
        "Optional: a Pulse-Eight USB-CEC adapter lets the harness wake the TV and switch its input over HDMI."


# ============================================================ runner

def run(cfg=None, apply_fixes=False, areas=("laptop", "tv"), log=print):
    cfg = cfg or config.load()
    c = Ctx(cfg)
    out = []
    for id_, area, title, fn in CHECKS:
        if area not in areas:
            continue
        t0 = time.time()
        try:
            r = fn(c)
        except Exception as ex:
            r = (FAIL, f"check crashed: {ex!r}", "")
        status, evidence, advice, *rest = r
        res = Result(id_, area, title, status, evidence, advice, rest[0] if rest else None)
        if apply_fixes and res.fix and status in (FAIL, WARN):
            try:
                res.fixed = res.fix()
            except Exception as ex:
                res.fixed = f"fix failed: {ex!r}"
            c = Ctx(cfg)  # state changed - refresh for later checks
        res.data["ms"] = int((time.time() - t0) * 1000)
        log(f"[{res.status:4}] {res.id} {res.title}: {res.evidence}"
            + (f"\n        -> {res.advice}" if res.advice and res.status not in (PASS,) else "")
            + (f"\n        FIXED: {res.fixed}" if res.fixed else ""))
        out.append(res)
    return out
