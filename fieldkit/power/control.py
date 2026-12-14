"""G14.36: put a computer to sleep, hibernate, hybrid-sleep or power it off, and wake it with a magic packet.

    fieldkit power sleep|hibernate|hybrid-sleep|off [--apply]     this computer (without --apply: only says what it would run)
    fieldkit power wake --mac AA:BB:CC:DD:EE:FF [--broadcast IP]   Wake-on-LAN magic packet over the cable or the LAN
    fieldkit peers link power ACTION --device D [--apply]          the same on the other computer (cable only, link_power.py)

Intel AMT is NOT available on the household laptops (L15 NIC I219-V needs I219-LM; the VAIO 2012 and Mac 2011 have no
AMT), so power-on is Wake-on-LAN only: it works from sleep, hibernate or off when the NIC keeps power and the BIOS
allows it. The commands are a fixed table, never text from a sender. An action a system lacks says so
(`not-this-platform`), it is never faked.
"""
import json
import socket
import sys

ACTIONS = ("sleep", "hibernate", "hybrid-sleep", "off")
ALIASES = {"poweroff": "off", "power-off": "off", "shutdown": "off", "suspend": "sleep"}

# system -> action -> argv. Windows has no hybrid-sleep verb of its own: it is left out rather than faked.
TABLE = {
    "linux": {"sleep": ["systemctl", "suspend"], "hibernate": ["systemctl", "hibernate"],
              "hybrid-sleep": ["systemctl", "hybrid-sleep"], "off": ["systemctl", "poweroff"]},
    "win32": {"sleep": ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
              "hibernate": ["shutdown.exe", "/h"], "off": ["shutdown.exe", "/s", "/t", "0"]},
    "darwin": {"sleep": ["pmset", "sleepnow"], "off": ["shutdown", "-h", "now"],
               "hibernate": ["pmset", "-a", "hibernatemode", "25"]},
}


def normalize(action):
    a = (action or "").strip().lower()
    return ALIASES.get(a, a)


def command(action, platform=None):
    """-> (argv or None, why). None when the action is unknown or this system has no such action."""
    a = normalize(action)
    if a not in ACTIONS:
        return None, f"unknown action {action!r}: one of {', '.join(ACTIONS)}"
    plat = platform or sys.platform
    key = "linux" if plat.startswith("linux") else "win32" if plat.startswith("win") else "darwin" if plat == "darwin" else ""
    argv = TABLE.get(key, {}).get(a)
    if not argv:
        return None, f"not-this-platform: {a} has no command on {plat}"
    return list(argv), "ok"


def magic_packet(mac):
    """The Wake-on-LAN magic packet: 6 x 0xFF then the MAC 16 times. ValueError on a bad MAC."""
    h = (mac or "").replace(":", "").replace("-", "").replace(".", "").strip()
    if len(h) != 12:
        raise ValueError(f"not a MAC address: {mac!r}")
    b = bytes.fromhex(h)
    return b"\xff" * 6 + b * 16


def wake(mac, broadcast="255.255.255.255", port=9, send=None):
    """Send the magic packet. -> {"ok", "mac", "to"}. `send(packet, (ip, port))` is replaceable for tests."""
    try:
        pkt = magic_packet(mac)
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    if send is None:
        def send(p, addr):
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                s.sendto(p, addr)
    try:
        send(pkt, (broadcast, int(port)))
    except OSError as e:
        return {"ok": False, "error": f"send failed: {e}"}
    return {"ok": True, "mac": mac, "to": f"{broadcast}:{port}"}


def do(action, apply=False, platform=None, run=None):
    """Run (apply) or only describe an action on THIS computer. -> {"ok", "action", "argv", "applied", "why"}."""
    a = normalize(action)
    argv, why = command(a, platform)
    if argv is None:
        return {"ok": False, "action": a, "applied": False, "why": why}
    if not apply:
        return {"ok": True, "action": a, "argv": argv, "applied": False, "why": "dry run: add --apply to do it"}
    if run is None:
        from .. import proc
        run = proc.run
    try:
        r = run(argv, capture_output=True, text=True, timeout=60)
    except OSError as e:
        return {"ok": False, "action": a, "argv": argv, "applied": False, "why": f"could not start: {e}"}
    rc = int(getattr(r, "returncode", 1) or 0)
    return {"ok": rc == 0, "action": a, "argv": argv, "applied": True, "why": "done" if rc == 0 else f"exit {rc}"}


def run_cmd(action, apply=False, mac=None, broadcast=None, as_json=False):
    """`fieldkit power ACTION`. -> exit code (0 fine, 3 refused or failed, 2 bad usage)."""
    if action == "wake":
        if not mac:
            print("wake needs --mac AA:BB:CC:DD:EE:FF (the other computer's wired MAC)")
            return 2
        r = wake(mac, broadcast or "255.255.255.255")
        line = f"wake {mac}: " + ("magic packet sent to " + r["to"] if r["ok"] else r["error"])
    else:
        r = do(action, apply=apply)
        line = f"{r['action']}: {r['why']}" + (f" ({' '.join(r['argv'])})" if r.get("argv") else "")
    if as_json:
        print(json.dumps(r, indent=1, ensure_ascii=False))
    else:
        print(line)
        print("NEXT: " + ("fieldkit power " + action + " --apply" if r["ok"] and action != "wake" and not r.get("applied")
                          else "fieldkit peers link hello"))
    return 0 if r["ok"] else 3
