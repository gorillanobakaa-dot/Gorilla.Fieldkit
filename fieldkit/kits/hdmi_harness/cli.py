"""hdmi.py - HDMI Harness command line.

  hdmi.py                      interactive menu
  hdmi.py status               current state in one screen
  hdmi.py diag [--fix] [--area laptop|tv]
  hdmi.py test [quick|full|interactive] [--only H01,H07]
  hdmi.py fix                  connect the TV now (topology + confirmed profile)
  hdmi.py profile list|apply NAME|reset
  hdmi.py tv discover|info|pair|key KEY [N]|hdmi N|wake|apps
  hdmi.py install | uninstall  auto-connect agent (logon task, elevated)
  hdmi.py agent                run the agent in the foreground
  hdmi.py config [key value]
  hdmi.py connect              the Desktop button (GUI)
  hdmi.py selftest             every test suite
  hdmi.py doctor | setup       new computer: scan / install everything (run by START.bat)

Runs elevated by default (UAC). --no-elevate to stay unelevated.
"""

from fieldkit import asking
import argparse
import os
import sys

from . import MODULE, ROOT, __version__, config, diag, fix, hwtests, install, profile, report
from .tv import samsung
from .win import ccd, modes, system

NO_ELEVATE = {"agent", "status", "config", "doctor"}


def cmd_doctor(a, cfg):
    from . import env
    ok = env.print_scan(env.scan())
    print("\nREADY" if ok else "\nMISSING REQUIRED ITEMS - run setup (START) to install them")
    return 0 if ok else 1


def cmd_setup(a, cfg):
    from . import env
    ok = env.setup()
    print("\nSETUP OK - the TV connects by itself; Desktop button 'Connect TV'" if ok else "\nSETUP INCOMPLETE")
    return 0 if ok else 1


def ctypes_msg(text, title="HDMI Harness"):
    import ctypes
    ctypes.windll.user32.MessageBoxW(None, text, title, 0x40 | 0x40000)  # info icon, topmost


def banner():
    print("=" * 66)
    print(f"  HDMI Harness {__version__}   admin={'yes' if system.is_admin() else 'no'}"
          f"   UAC: {system.uac_mode()['text']}")
    print("=" * 66)


def cmd_status(a, cfg):
    t = fix.tv_target()
    print(f"TV on cable : {'yes - ' + (t.name or '?') + ' via ' + t.tech_name if t else 'NO'}")
    c, act = ccd.status()
    print(f"TV active   : {act}   topology: {ccd.topology()} (configured: {cfg['topology']})")
    s = ccd.tv_signal()
    if s:
        print(f"Signal      : {s['w']}x{s['h']} @ {s['hz']} Hz, {s['pixel_clock_hz'] / 1e6:.2f} MHz")
    ti = system.task_info(install.TASK_NAME)
    print(f"Agent       : {ti['State'] if ti else 'not installed'}")
    print(f"Profile     : {cfg['profile']}   state: {fix._load(fix.PROFILE_STATE, {})}")
    return 0


def cmd_diag(a, cfg):
    areas = (a.area,) if a.area else ("laptop", "tv")
    lines = []

    def lg(s):
        print(s)
        lines.append(s)
    res = diag.run(cfg, apply_fixes=a.fix, areas=areas, log=lg)
    c = report.counts(res)
    lg(f"\nSummary: {c}")
    print("Report:", report.save("diag", res, text_lines=lines))
    return 1 if c.get("FAIL") else 0


def cmd_test(a, cfg):
    lines = []

    def lg(s):
        print(s)
        lines.append(s)
    only = set(a.only.split(",")) if a.only else None
    res = hwtests.run(a.level, cfg, lg, only)
    c = report.counts(res)
    lg(f"\nSummary: {c}")
    print("Report:", report.save(f"test_{a.level}", res, text_lines=lines))
    return 1 if c.get("FAIL") else 0


def cmd_fix(a, cfg):
    r = fix.ensure(cfg, log=print, apply_mode=False, manual=True)
    if r["ok"]:
        ok, d = fix.hold(cfg["hold_seconds"], cfg["topology"])
        print(f"Stability: {d}")
        r["ok"] = ok
    print("Result:", r)
    return 0 if r["ok"] else 1


def cmd_profile(a, cfg):
    g, e = ccd.tv_gdi_name(), fix.tv_edid()
    if a.action == "reset":
        fix._save(fix.PROFILE_STATE, {})
        print("profile state cleared (rejected/confirmed modes forgotten)")
        return 0
    if not (g and e):
        print("TV not active - run 'fix' first")
        return 1
    lim = fix.source_limit(cfg)
    ms = modes.list_modes(g)
    if a.action == "list":
        print(f"TV native {e.native}, link limit {profile.link_limit_mhz(e, lim):.0f} MHz, current {modes.current_mode(g)}")
        for name in ("balanced", "clarity", "speed", "media", "safe"):
            print(f"  {name:<9} -> {profile.pick(e, ms, lim, name)}")
        print("\nAll modes (balanced scoring):")
        for c in profile.evaluate(e, ms, lim, a.name or "balanced"):
            print("  ", c, "|", "; ".join(c.reasons))
        return 0
    name = a.name or cfg["profile"]
    best = fix.apply_profile(cfg, print, interactive=True, name=name)
    if best:
        cfg["profile"] = name
        config.save(cfg)
        print(f"Profile '{name}' confirmed and saved: {best}")
        return 0
    return 1


def cmd_hotspot(a, cfg):
    from .win import hotspot
    r = {"status": hotspot.status, "start": hotspot.start, "stop": hotspot.stop}[a.action]()
    ssid, pw = hotspot.credentials()
    print(f"state {r.get('state')}  ssid {r.get('ssid')}  band {r.get('band')}  auth {r.get('auth')}  "
          f"clients {r.get('client_count')}  upstream {r.get('upstream')}  {r.get('error') or ''}")
    for c in r.get("clients") or []:
        print("   client", c)
    print(f"TV network: {ssid}   password: {pw}   power-saving auto-off: {hotspot.power_saving()}")
    return 0 if r.get("ok") else 1


def cmd_selftest(a, cfg):
    """Everything: live quick + full HDMI suites, full diagnostics."""
    rc = 0
    for level in ("quick", "full"):
        print(f"== {1 if level == 'quick' else 2}/3 live HDMI suite: {level}")
        a2 = argparse.Namespace(level=level, only=None)
        rc |= cmd_test(a2, cfg)
    print("== 3/3 diagnostics")
    rc |= cmd_diag(argparse.Namespace(area=None, fix=False), cfg)
    print("\nSELFTEST", "PASSED" if rc == 0 else "HAS FAILURES (see above)")
    return rc


def cmd_share(a, cfg):
    from .win import ics
    r = {"status": ics.status, "enable": ics.enable, "disable": ics.disable}[a.action]()
    eth = ics.ethernet_adapter()
    print(f"ethernet {eth}, upstream {ics.upstream_name()}, TVs on cable: {ics.wired_neighbours()}")
    for c in r.get("connections") or []:
        print(f"   {c['name']:<34} shared={c['shared']} role={c['role']}")
    if r.get("error"):
        print("error:", r["error"])
    return 0 if r.get("ok") else 1


def cmd_wifi_report(a, cfg):
    from .win import wifi
    conn = wifi.current()
    ssid = a.arg or (conn or {}).get("SSID")
    if not ssid:
        print("laptop not connected to Wi-Fi; pass a network name")
        return 1
    rep = wifi.analyze(ssid, conn)
    print(f"Network '{ssid}': {rep['facts']}")
    for sev, what, how in rep["findings"] or [("OK", "nothing that would hide it from a TV", "")]:
        print(f"  [{sev}] {what}\n         -> {how}")
    nets, _ = wifi.scan()
    print("TV-friendly networks in range:", sorted({n['ssid'] for n in wifi.tv_friendly(nets)}) or "none")
    return 1 if rep["findings"] else 0


def cmd_tv(a, cfg):
    ip = cfg.get("tv_ip")
    if a.action == "wifi":
        from .gui import wizard
        wizard.main(a.arg)          # tv wifi [wifi|wired] - skip the choice screen
        return 0
    if a.action == "wifi-report":
        return cmd_wifi_report(a, cfg)
    if a.action == "wake":
        print(samsung.wake_on_lan(ip=ip)[1])
        return 0
    if not ip:
        ip, d = samsung.discover()
        if not ip:
            print(d)
            return 1
    if a.action in ("discover", "info"):
        import json
        print(ip)
        print(json.dumps(samsung.info(ip), indent=1))
    elif a.action == "pair":
        print("Look at the TV and press ALLOW ...")
        samsung.send_key(ip, "KEY_HOME")
        print("paired, token saved" if os.path.isfile(samsung.TOKEN) else "no token received")
    elif a.action == "key":
        samsung.send_key(ip, a.arg, int(a.arg2 or 1))
        print("sent", a.arg)
    elif a.action == "hdmi":
        samsung.send_key(ip, f"KEY_HDMI{a.arg or ''}")
        print("input switched")
    elif a.action == "done":
        st = samsung.load_state()
        samsung.save_state({"steps_done": list(dict.fromkeys(st.get("steps_done", []) + [a.arg]))})
        print("recorded step:", a.arg)
    elif a.action == "sw":
        samsung.save_state({"software_version": a.arg})
        print("TV software version saved:", a.arg)
    elif a.action == "support-report":
        from .tv import support
        st = samsung.load_state()
        try:
            dev = samsung.info(ip, timeout=3).get("device", {})
            ok, d = samsung.wifi_radio_on_air(ip, 15)
            radio = (f"Wi-Fi Direct interface {st.get('p2p_mac')} "
                     + (f"answers discovery (signal {d.get('signal')})" if ok else "NOT heard"))
        except Exception:
            dev = {"modelName": st.get("model"), "networkType": "wired", "OS": "Tizen"}
            radio = (f"Wi-Fi Direct interface {st.get('p2p_mac')} answered discovery "
                     "(signal 54-56) while the TV listed no networks")
        latest = support.latest_firmware(dev.get("modelName") or st.get("model", ""))
        ev = [f"TV reachable over wired LAN at {ip}; networkType={dev.get('networkType')}, OS {dev.get('OS')}",
              radio,
              f"samsung.com latest firmware {latest and latest['version']} ({latest and latest['date']}); "
              f"TV has {support.tv_software()}",
              "Networks the TV should see (seen by the PC at the TV): " +
              ", ".join(sorted({n['ssid'] for n in __import__('fieldkit.kits.hdmi_harness.win.wifi', fromlist=['x']).tv_friendly(
                  __import__('fieldkit.kits.hdmi_harness.win.wifi', fromlist=['x']).scan()[0])})) + ", TV-Laptop (WPA2, 2.4 GHz)"]
        path, text = support.support_report(ev)
        print(text)
        print("\nSaved:", path)
    elif a.action == "radio":
        ok, d = samsung.wifi_radio_on_air(ip, 20)
        print("TV Wi-Fi radio on the air:", ok, d)
    elif a.action == "reboot":
        samsung.reboot(ip)
        print("TV restarting (hold POWER sent)")
    elif a.action == "apps":
        for x in samsung.apps(ip) or []:
            print(x)
    return 0


def cmd_config(a, cfg):
    if a.key:
        v = a.value
        cur = config.DEFAULTS.get(a.key)
        if isinstance(cur, bool):
            v = v.lower() in ("1", "true", "yes", "da")
        elif isinstance(cur, int) and v is not None:
            v = int(v)
        elif v in ("null", "none", ""):
            v = None
        cfg[a.key] = v
        config.save(cfg)
    for k, v in cfg.items():
        print(f"  {k} = {v}")
    return 0


def menu(cfg):
    items = [
        ("Connect the TV over HDMI now (fix)", ["fix"]),
        ("All tests (selftest)", ["selftest"]),
        ("Internet for the TV: Wi-Fi or network cable (wizard)", ["tv", "wifi"]),
        ("Diagnose laptop + TV", ["diag"]),
        ("Diagnose and auto-fix", ["diag", "--fix"]),
        ("Quick test suite (safe)", ["test", "quick"]),
        ("Full test suite (screen will blink)", ["test", "full"]),
        ("Interactive tests (hot-plug, confirm picture per mode)", ["test", "interactive"]),
        ("Show best HDMI profiles", ["profile", "list"]),
        ("Apply best profile (you confirm the picture)", ["profile", "apply"]),
        ("TV over network: info", ["tv", "info"]),
        ("Install / repair auto-connect agent", ["install"]),
        ("Status", ["status"]),
    ]
    while True:
        print()
        for i, (t, _) in enumerate(items, 1):
            print(f"  {i:>2}. {t}")
        print("   0. Exit")
        ch = asking.read("\nChoose: ").strip()
        if ch in ("0", "", "q"):
            return 0
        if ch.isdigit() and 1 <= int(ch) <= len(items):
            try:
                dispatch(items[int(ch) - 1][1], cfg)
            except Exception as ex:
                print("error:", ex)


def parser():
    p = argparse.ArgumentParser(prog="hdmi.py")
    p.add_argument("--no-elevate", action="store_true")
    p.add_argument("--pause", action="store_true", help=argparse.SUPPRESS)
    sp = p.add_subparsers(dest="cmd")
    sp.add_parser("status", help="the current state on one screen")
    sp.add_parser("connect", help="one-click: connect the TV over HDMI (the Desktop button)")
    sp.add_parser("selftest", help="run every test suite (offline + live + diagnostics)")
    sp.add_parser("doctor", help="scan this computer: what the tool needs vs what is installed")
    sp.add_parser("setup", help="new computer: install missing packages, agent, Desktop button")
    d = sp.add_parser("diag", help="diagnose the TV connection")
    d.add_argument("--fix", action="store_true")
    d.add_argument("--area", choices=["laptop", "tv"])
    t = sp.add_parser("test", help="run the display tests")
    t.add_argument("level", nargs="?", default="quick", choices=list(hwtests.LEVELS))
    t.add_argument("--only")
    sp.add_parser("fix", help="connect the TV now")
    pr = sp.add_parser("profile", help="show or save the display profile")
    pr.add_argument("action", nargs="?", default="list", choices=["list", "apply", "reset"])
    pr.add_argument("name", nargs="?", choices=["balanced", "clarity", "speed", "media", "safe"])
    tv = sp.add_parser("tv", help="TV controls")
    tv.add_argument("action", choices=["wifi", "wifi-report", "discover", "info", "pair", "key", "hdmi",
                                       "wake", "apps", "radio", "reboot", "sw", "done", "support-report"])
    tv.add_argument("arg", nargs="?")
    tv.add_argument("arg2", nargs="?")
    sh = sp.add_parser("share", help="file sharing: status, on or off")
    sh.add_argument("action", nargs="?", default="status", choices=["status", "enable", "disable"])
    hs = sp.add_parser("hotspot", help="hotspot: status, start or stop")
    hs.add_argument("action", nargs="?", default="status", choices=["status", "start", "stop"])
    sp.add_parser("install", help="install the auto-connect agent")
    sp.add_parser("uninstall", help="remove the auto-connect agent")
    sp.add_parser("agent", help="run the auto-connect agent")
    c = sp.add_parser("config", help="show or set a setting")
    c.add_argument("key", nargs="?")
    c.add_argument("value", nargs="?")
    return p


def dispatch(argv, cfg):
    a = parser().parse_args(argv)
    fn = {"status": cmd_status, "diag": cmd_diag, "test": cmd_test, "fix": cmd_fix,
          "profile": cmd_profile, "tv": cmd_tv, "config": cmd_config, "hotspot": cmd_hotspot, "share": cmd_share, "selftest": cmd_selftest,
          "doctor": cmd_doctor, "setup": cmd_setup,
          "install": lambda a, c: 0 if "installed" in install.install() else 1,
          "uninstall": lambda a, c: (install.uninstall(), 0)[1]}.get(a.cmd)
    return fn(a, cfg) if fn else 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    a = parser().parse_args(argv)
    if a.cmd == "agent":
        from . import agent
        agent.main()
        return 0
    if a.cmd == "connect" and (system.is_admin() or a.no_elevate):
        from .gui import connect
        connect.main()
        return 0
    gui = a.cmd == "connect" or (a.cmd == "tv" and getattr(a, "action", "") == "wifi")
    if not a.no_elevate and a.cmd not in NO_ELEVATE and not system.is_admin():
        u = system.uac_mode()
        if u.get("EnableLUA") and u.get("ConsentPromptBehaviorAdmin") not in (0, None):
            # Windows WILL show a UAC window: say what it is first (plain words, one button)
            ctypes_msg("Windows will now ask for permission (the \"User Account Control\" window).\n\n"
                       "This is our program. Click \"Yes\".")
        if system.relaunch_elevated(["-m", MODULE] + argv + ([] if gui else ["--pause"]), gui=gui, cwd=ROOT):
            return 0
        print("Elevation refused/failed - continuing without admin (driver restarts disabled)")
    cfg = config.load()
    banner()
    rest = [x for x in argv if x not in ("--no-elevate", "--pause")]
    try:
        rc = menu(cfg) if not a.cmd else dispatch(rest, cfg)
    except KeyboardInterrupt:
        rc = 130
    if a.pause:
        asking.read("\nPress ENTER to close...")
    return rc
