"""Laptop Mobile Hotspot: a TV-friendly network (visible, WPA2, 2.4 GHz) the
laptop controls, so TV and laptop end up on the same network automatically."""

import sys
from fieldkit import proc as fkproc
import json
import os
import secrets
import subprocess
import time
import winreg

from .. import STATE_DIR

PS1 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hotspot.ps1")
STATE = os.path.join(STATE_DIR, "hotspot.json")
DEFAULT_SSID = "TV-Laptop"
NO_WINDOW = 0x08000000
ICS_KEY = r"SYSTEM\CurrentControlSet\Services\icssvc\Settings"


def _run(action, **kw):
    if sys.platform != "win32":
        return {"ok": False, "error": "not-this-platform: Windows only"}
    args = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", PS1, "-Action", action]
    for k, v in kw.items():
        if v:
            args += [f"-{k}", str(v)]
    r = fkproc.run(args, capture_output=True, text=True, timeout=120, creationflags=NO_WINDOW)
    line = next((x for x in reversed(r.stdout.splitlines()) if x.strip().startswith("{")), "")
    try:
        return json.loads(line)
    except ValueError:
        return {"ok": False, "error": (r.stderr or r.stdout).strip()[-400:]}


def easy_password():
    """10 digits: typed on a TV remote without the letter keyboard. No 4 identical in a row."""
    while True:
        p = "".join(secrets.choice("23456789") for _ in range(10))
        if not any(p[i] == p[i + 1] == p[i + 2] for i in range(8)):
            return p


def load():
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save(d):
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1)


def credentials():
    """Stable name/password (generated once, reused so the TV reconnects by itself)."""
    s = load()
    if not s.get("ssid") or not s.get("password"):
        s = {"ssid": DEFAULT_SSID, "password": easy_password(), "created": time.strftime("%Y-%m-%d %H:%M")}
        save(s)
    return s["ssid"], s["password"]


def probe():
    return _run("probe")


def status():
    return _run("status")


def start(band="TwoPointFourGigahertz"):
    ssid, pw = credentials()
    return _run("start", Ssid=ssid, Pass=pw, Band=band)


def stop():
    return _run("stop")


def power_saving():
    """True if Windows turns the hotspot off when no device is connected."""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, ICS_KEY) as k:
            return bool(winreg.QueryValueEx(k, "PeerlessTimeoutEnabled")[0])
    except OSError:
        return True   # Windows default: on (5 min)


def disable_power_saving():
    """Keep the hotspot on while the TV is off/asleep (needs admin)."""
    with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, ICS_KEY, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "PeerlessTimeoutEnabled", 0, winreg.REG_DWORD, 0)
    return True


def client_ip(mac):
    """IP of a hotspot client by MAC (ARP/neighbor table)."""
    if sys.platform != "win32":
        return {"ok": False, "error": "not-this-platform: Windows only"}
    want = mac.lower().replace(":", "-")
    r = fkproc.run(["powershell", "-NoProfile", "-Command",
                        "Get-NetNeighbor -AddressFamily IPv4 | Where-Object { $_.State -ne 'Unreachable' } | "
                        "ForEach-Object { $_.IPAddress + ' ' + $_.LinkLayerAddress }"],
                       capture_output=True, text=True, creationflags=NO_WINDOW)
    for line in r.stdout.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lower() == want:
            return parts[0]
    return None


def hotspot_subnet_hosts():
    """ICS always uses 192.168.137.0/24."""
    import ipaddress
    return list(ipaddress.ip_network("192.168.137.0/24").hosts())
