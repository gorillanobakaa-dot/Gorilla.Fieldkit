"""Wired TV: share the laptop's internet over its Ethernet port (ICS).

TV + network cable = online automatically (DHCP 192.168.137.x) - no menus,
no password on the TV. ICS follows the laptop's *current* upstream, so the
agent re-applies it when the laptop switches Wi-Fi networks.
"""

import sys
from fieldkit import proc as fkproc
import json
import os
import subprocess

NO_WINDOW = 0x08000000
PS1 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ics.ps1")
SUBNET = "192.168.137."


def _run(action, **kw):
    if sys.platform != "win32":
        return {"ok": False, "error": "not-this-platform: Windows only"}
    args = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", PS1, "-Action", action]
    for k, v in kw.items():
        if v:
            args += [f"-{k}", v]
    r = fkproc.run(args, capture_output=True, text=True, timeout=90, creationflags=NO_WINDOW)
    line = next((x for x in reversed(r.stdout.splitlines()) if x.strip().startswith("{")), "")
    try:
        return json.loads(line)
    except ValueError:
        return {"ok": False, "error": (r.stderr or r.stdout).strip()[-400:]}


def _ps_lines(cmd):
    if sys.platform != "win32":
        return {"ok": False, "error": "not-this-platform: Windows only"}
    try:
        r = fkproc.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=90,  # waiter: the loop asks again
                       creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired:
        return []
    return [x.strip() for x in r.stdout.splitlines() if x.strip()]


def ethernet_adapter():
    """(name, status) of the wired port, e.g. ('Ethernet', 'Up'|'Disconnected')."""
    rows = _ps_lines("Get-NetAdapter -Physical | Where-Object { $_.MediaType -eq '802.3' -and "
                     "$_.InterfaceDescription -notmatch 'Bluetooth' } | ForEach-Object { $_.Name + '|' + $_.Status }")
    if not rows:
        return None, None
    n, s = rows[0].split("|", 1)
    return n, s


def upstream_name():
    """Name of the connection that currently carries internet (e.g. the phone's Wi-Fi)."""
    rows = _ps_lines("Get-NetConnectionProfile | Where-Object { $_.IPv4Connectivity -eq 'Internet' } | "
                     "ForEach-Object { $_.InterfaceAlias }")
    return rows[0] if rows else None


def status():
    return _run("status")


def enable():
    eth, _ = ethernet_adapter()
    up = upstream_name()
    if not eth:
        return {"ok": False, "error": "this laptop has no Ethernet port"}
    if not up:
        return {"ok": False, "error": "the laptop has no internet right now"}
    r = _run("enable", Public=up, Private=eth)
    r["upstream"], r["ethernet"] = up, eth
    return r


def disable():
    return _run("disable")


def is_enabled_for_current_upstream():
    st = status()
    up, (eth, _) = upstream_name(), ethernet_adapter()
    roles = {c["name"]: (c["shared"], c["role"]) for c in st.get("connections", [])}
    return roles.get(up) == (True, "public") and roles.get(eth) == (True, "private")


def wired_neighbours():
    """IPs seen on the shared Ethernet subnet (the TV once plugged in)."""
    rows = _ps_lines("Get-NetNeighbor -AddressFamily IPv4 | Where-Object { $_.IPAddress -like '192.168.137.*' "
                     "-and $_.State -ne 'Unreachable' -and $_.LinkLayerAddress -ne 'FF-FF-FF-FF-FF-FF' -and "
                     "$_.LinkLayerAddress -ne '00-00-00-00-00-00' } | ForEach-Object { $_.IPAddress }")
    return [ip for ip in rows if not ip.endswith((".1", ".255"))]
