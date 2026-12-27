"""Network triage for a laptop with more than one way out (cable, wifi, hotspot).

WHY THIS EXISTS
A cable into a router with no working line can get a lower route metric than a working phone hotspot, so every
packet goes into the dead router and the good link sits idle. Finding that takes a dozen hand-typed PowerShell
commands. This tool does the whole investigation in one deterministic pass and prints
the one or two things to do next.

WHAT IT DOES
  check     adapters, addresses, default routes and their metrics, which route
            wins, a per-interface internet test (TCP bound to each interface's
            own address, so the test leaves by THAT interface and no other),
            gateway reachability, DNS, the router's web page and - when the
            router is one it knows - the router's own status (SIM, signal,
            WAN port). Ends with a VERDICT and a NEXT line. Exit 0 = internet
            works by the route Windows uses; 2 = a problem was found; 3 = the
            tool itself could not run (not Windows, PowerShell missing).
  router    only the router part, for a router at another address.
  events    link up/down events from the Windows System log (default 6 h).
  demote    give one interface a HIGH metric (default 100) so another wins
            the default route while both are plugged in. Needs admin: shows the
            exact command, then opens one elevated PowerShell for it.
  restore   put that interface back on Windows' automatic metric.

Standard library only. Windows only (PowerShell cmdlets, ping, arp, Get-WinEvent).

    python nettriage.py                    full check, human output
    python nettriage.py check --json       same, machine-readable
    python nettriage.py demote Ethernet    cable stays plugged in, wifi wins
    python nettriage.py restore Ethernet   back to Windows' own choice
    python nettriage.py router 192.168.1.1

Nothing here changes the machine except `demote` and `restore`, and both say
so before they do it.
"""

from __future__ import annotations

from fieldkit import proc as fkproc
import argparse
import ctypes
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field, asdict

VERSION = "1.2.0"
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
PROBES = [("1.1.1.1", 443), ("9.9.9.9", 443), ("8.8.8.8", 53)]
PROBE_NAME = "www.ee.co.uk"

# Routers this tool can ask directly. Each entry: a page fingerprint and the
# unauthenticated status paths it serves. Add a router here, not in the logic.
KNOWN_ROUTERS = {
    "ee-smart-5g-hub": {
        "match": ["smart5g.hub", "mbbstatus", "GetLTEStatus"],
        "label": "EE Smart 5G Hub (mobile broadband)",
        "paths": {
            "lte": "cgi-bin/GetLTEStatus",
            "internet": "cgi-bin/GetStatusInternet",
            "wanport": "cgi-bin/GetWanportStatus",
        },
    },
    # ARRIS TG2492 family (Virgin Media Hub 3).
    # getRouterStatus and walk?oids= answer without login; snmpGet does not.
    "virgin-hub3": {
        "match": ["skins/lgi/", "getrouterstatus", "mib.js"],
        "label": "Virgin Media Hub 3 (ARRIS TG2492, DOCSIS cable)",
        "paths": {
            "status": "getRouterStatus",
            "cm": "walk?oids=1.3.6.1.4.1.4491.2.1.20.1.1.1;",
            "prelogin": "getPreLoginData",
        },
    },
}

# DOCS-IF3-MIB docsIf3CmStatusValue (CableLabs). 12/13 = online.
DOCSIS_CM_STATE = {1: "other", 2: "not ready", 3: "not synchronised (no downstream lock)", 4: "PHY synchronised",
                   5: "upstream parameters acquired", 6: "ranging complete", 7: "DHCPv4 complete", 8: "DHCPv6 complete",
                   9: "time of day established", 10: "security established", 11: "config file downloaded",
                   12: "registration complete (online)", 13: "operational (online)", 14: "ACCESS DENIED by the network",
                   15: "EAE in progress", 16: "DHCPv4 in progress", 17: "DHCPv6 in progress", 18: "registration in progress",
                   19: "BPI init", 20: "forwarding disabled", 21: "DS topology resolution", 22: "ranging in progress",
                   23: "RF mute all"}
DOCSIS_VERSION = {1: "1.0", 2: "1.1", 3: "2.0", 4: "3.0", 5: "3.1"}
# Standard DOCS-IF-MIB / DOCS-IF3-MIB / DOCS-CABLE-DEVICE-MIB column prefixes.
OID_DS = "1.3.6.1.2.1.10.127.1.1.1.1"        # .1 id .2 freq Hz .4 modulation .6 power tenth-dBmV
OID_US = "1.3.6.1.2.1.10.127.1.1.2.1"        # .1 id .2 freq Hz
OID_SIGQ = "1.3.6.1.2.1.10.127.1.1.4.1"      # .3 corrected .4 uncorrectable .5 SNR tenth-dB
OID_US3 = "1.3.6.1.4.1.4491.2.1.20.1.2.1"    # .1 tx power tenth-dBmV .2 T3 timeouts .3 T4 timeouts
OID_EVENTS = "1.3.6.1.2.1.69.1.5.8.1"        # .2 first .3 last .4 count .5 level .7 text
OID_DOCSIS_VER = "1.3.6.1.2.1.10.127.1.1.5.0"
OID_CM_STATE = "1.3.6.1.4.1.4491.2.1.20.1.1.1.1."
# Working thresholds used by Virgin Media's own support forum and DOCSIS field practice.
DS_POWER_OK = (-7.0, 10.0)      # dBmV
DS_SNR_MIN = 33.0               # dB for 256-QAM
US_POWER_OK = (35.0, 49.0)      # dBmV; above ~50 the modem is shouting to be heard = noisy/faulty upstream
# Vendors this tool can NAME from the login page, without decoding their status.
# Each gives the label, where a human finds the WAN/SIM state on that box, and
# a few status paths worth knocking on (reported with HTTP code only: a hint,
# not a decoder). "verified" says whether a real device was measured; False
# means the entry comes from public documentation and may be out of date.
VENDOR_HINTS = [
    {"match": ["smart5g.hub", "mbbstatus"], "label": "EE Smart 5G Hub",
     "hint": "login page shows SIM/signal before login; decoded above", "try": [], "verified": True},
    {"match": ["bt smart hub", "bthomehub", "home hub", "bthub"], "label": "BT Smart Hub / Home Hub",
     "hint": "Advanced settings > Technical log, or the first page's broadband status light",
     "try": ["nonAuth/wan_conn.xml", "cgi/cgi_basicMyDevice.js"], "verified": False},
    {"match": ["virgin media", "hub 3", "hub 4", "hub 5", "superhub", "arris", "skins/lgi/", "sagemcom f@st 3896"],
     "label": "Virgin Media Hub", "hint": "Router status > Network status (DOCSIS downstream/upstream lock)",
     "try": ["getRouterStatus", "rest/v1/cablemodem/state_"], "verified": True},   # getRouterStatus answers SNMP OIDs unauthenticated
    {"match": ["sky hub", "sky broadband", "sky q hub", "sky.com"], "label": "Sky Hub",
     "hint": "Maintenance > Router status; WAN light on the box", "try": ["sky_router_status.html"], "verified": False},
    {"match": ["talktalk", "sagemcom", "plusnet hub"], "label": "Sagemcom-based ISP hub (TalkTalk/Plusnet/others)",
     "hint": "Dashboard > Internet; WAN light", "try": ["api/v1/"], "verified": False},
    {"match": ["vodafone", "thg3000", "ultra hub"], "label": "Vodafone hub",
     "hint": "Status > Internet", "try": [], "verified": False},
    {"match": ["huawei", "mobilewifi", "mobile wifi", "hilink", "b535", "b818", "h122", "h138", "cpe pro"],
     "label": "Huawei HiLink router (mobile or fixed)",
     "hint": "the first page shows signal bars and SIM state; API under /api/",
     "try": ["api/monitoring/status", "api/device/information", "api/net/current-plmn"], "verified": False},
    {"match": ["zte", "mf28", "mf286", "mf289", "mc801", "mc888", "mu5001", "ztemobile", "mini web server 1.0 zte"],
     "label": "ZTE mobile router", "hint": "first page: network/SIM status; API at /goform/goform_get_cmd_process",
     "try": ["goform/goform_get_cmd_process?isTest=false&cmd=modem_main_state%2Csignalbar%2Cnetwork_type%2Cppp_status&multi_data=1"],
     "verified": False},
    {"match": ["three", "3 broadband", "nr5103", "nr7101", "zyxel"], "label": "Zyxel mobile/fixed router (Three and others)",
     "hint": "Status page shows SIM, signal and WAN", "try": ["cgi-bin/DAL?oid=cellwan_status"], "verified": False},
    {"match": ["tp-link", "tplink", "archer", "deco", "tether"], "label": "TP-Link router",
     "hint": "Basic > Network map > Internet; mobile models show SIM on the first page", "try": [], "verified": False},
    {"match": ["netgear", "nighthawk", "orbi", "routerlogin"], "label": "Netgear router",
     "hint": "Advanced > Internet port status", "try": ["currentsetting.htm"], "verified": False},
    {"match": ["asus", "asuswrt", "rt-ax", "rt-ac", "zenwifi"], "label": "ASUS router",
     "hint": "Network map > Internet status", "try": [], "verified": False},
    {"match": ["fritz!box", "fritzbox", "avm"], "label": "AVM FRITZ!Box",
     "hint": "Overview > Connections", "try": ["jason_boxinfo.xml"], "verified": False},
    {"match": ["mikrotik", "routeros", "webfig"], "label": "MikroTik RouterOS",
     "hint": "WebFig > Interfaces / IP > DHCP Client", "try": [], "verified": False},
    {"match": ["openwrt", "luci"], "label": "OpenWrt (LuCI)",
     "hint": "Status > Overview > Network", "try": ["cgi-bin/luci"], "verified": False},
    {"match": ["unifi", "ubiquiti", "udm", "edgerouter"], "label": "Ubiquiti gateway",
     "hint": "controller app, not the gateway page", "try": [], "verified": False},
    {"match": ["draytek", "vigor"], "label": "DrayTek Vigor", "hint": "Online status > Physical connection", "try": [], "verified": False},
    {"match": ["d-link", "dlink", "dir-"], "label": "D-Link router", "hint": "Status > Internet", "try": [], "verified": False},
    {"match": ["teltonika", "rut9", "rut2", "rutx"], "label": "Teltonika RUT",
     "hint": "Status > Network > Mobile", "try": ["api/"], "verified": False},
    {"match": ["eero"], "label": "Amazon eero", "hint": "phone app only", "try": [], "verified": False},
    {"match": ["google wifi", "nest wifi", "onhub"], "label": "Google/Nest Wifi", "hint": "Google Home app only", "try": [], "verified": False},
    {"match": ["starlink"], "label": "Starlink router", "hint": "Starlink app; dish status at 192.168.100.1", "try": [], "verified": False},
    {"match": ["android", "hotspot", "tethering"], "label": "phone hotspot", "hint": "the phone's own mobile data", "try": [], "verified": False},
]
# Words that mark a mobile (SIM) router of any make, for the generic verdict.
MOBILE_WORDS = ["sim", "puk", "apn", "signal", "lte", "4g", "5g", "imei", "mobile broadband", "cellular"]

# From the hub's own login page: const sim_status_arr = [...]
EE_SIM_STATE = {0: "unknown SIM", 1: "connected", 2: "connected", 3: "SIM PIN required",
                4: "SIM PUK required", 5: "NO SIM", 6: "SIM error", 7: "invalid SIM",
                8: "SIM locked", 9: "SIM permanently blocked"}


# ----------------------------------------------------------------- plumbing --

def ps(script: str, timeout: int = 40) -> str:
    """Run one PowerShell expression and return its stdout (empty on failure)."""
    if sys.platform != "win32":
        return ""
    try:
        r = fkproc.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, creationflags=NO_WINDOW)
        return r.stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def ps_json(script: str, timeout: int = 40):
    out = ps(f"[Console]::OutputEncoding=[Text.Encoding]::UTF8; {script} | ConvertTo-Json -Depth 4 -Compress", timeout)
    out = out.strip()
    if not out:
        return []
    try:
        data = json.loads(out)
    except json.JSONDecodeError:
        return []
    return data if isinstance(data, list) else [data]


def run(args: list[str], timeout: int = 20) -> str:
    try:
        r = fkproc.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, creationflags=NO_WINDOW)
        return r.stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


# ------------------------------------------------------------------ gather --

@dataclass
class Iface:
    index: int
    alias: str
    description: str = ""
    status: str = ""             # Up / Disconnected / Disabled / Not Present
    speed: str = ""
    mac: str = ""
    ipv4: str = ""
    ipv4_origin: str = ""        # Dhcp / Manual
    ipv4_state: str = ""         # Preferred / Deprecated / Tentative
    gateway: str = ""
    metric: int | None = None
    automatic_metric: bool | None = None
    dhcp: bool | None = None
    dns: list[str] = field(default_factory=list)
    has_default_route: bool = False
    gateway_ping_ms: int | None = None
    gateway_mac: str = ""
    internet: bool | None = None       # TCP out of THIS interface
    internet_detail: str = ""
    dns_ok: bool | None = None


def adapters() -> list[Iface]:
    rows = ps_json("Get-NetAdapter | Select ifIndex,Name,InterfaceDescription,Status,LinkSpeed,MacAddress")
    out = []
    for r in rows:
        out.append(Iface(index=int(r.get("ifIndex") or 0), alias=r.get("Name") or "",
                         description=r.get("InterfaceDescription") or "", status=r.get("Status") or "",
                         speed=r.get("LinkSpeed") or "", mac=r.get("MacAddress") or ""))
    return out


def fill_ip(ifaces: list[Iface]) -> None:
    by = {i.index: i for i in ifaces}
    for r in ps_json("Get-NetIPAddress -AddressFamily IPv4 | Select InterfaceIndex,IPAddress,@{n='PrefixOrigin';e={$_.PrefixOrigin.ToString()}},@{n='AddressState';e={$_.AddressState.ToString()}}"):
        i = by.get(int(r.get("InterfaceIndex") or -1))
        if i and not str(r.get("IPAddress", "")).startswith(("127.", "169.254.")):
            i.ipv4, i.ipv4_origin, i.ipv4_state = r.get("IPAddress", ""), str(r.get("PrefixOrigin", "")), str(r.get("AddressState", ""))
    for r in ps_json("Get-NetIPInterface -AddressFamily IPv4 | Select InterfaceIndex,InterfaceMetric,AutomaticMetric,Dhcp"):
        i = by.get(int(r.get("InterfaceIndex") or -1))
        if i:
            i.metric = r.get("InterfaceMetric")
            i.automatic_metric = str(r.get("AutomaticMetric")) in ("1", "Enabled", "True")
            i.dhcp = str(r.get("Dhcp")) in ("1", "Enabled", "True")
    for r in ps_json("Get-NetRoute -DestinationPrefix 0.0.0.0/0 -ErrorAction SilentlyContinue | Select ifIndex,NextHop"):
        i = by.get(int(r.get("ifIndex") or -1))
        if i:
            i.has_default_route, i.gateway = True, r.get("NextHop", "")
    for r in ps_json("Get-DnsClientServerAddress -AddressFamily IPv4 | Select InterfaceIndex,ServerAddresses"):
        i = by.get(int(r.get("InterfaceIndex") or -1))
        if i:
            s = r.get("ServerAddresses") or []
            i.dns = s if isinstance(s, list) else [s]


def ping(host: str, source: str = "", count: int = 1, wait_ms: int = 1500) -> int | None:
    args = ["ping", "-n", str(count), "-w", str(wait_ms)]
    if source:
        args += ["-S", source]
    out = run(args + [host], timeout=10)
    m = re.search(r"time[=<](\d+)ms", out)
    if m and "unreachable" not in out:
        return int(m.group(1))
    return None


def arp_mac(ip: str) -> str:
    m = re.search(re.escape(ip) + r"\s+([0-9a-f]{2}(?:-[0-9a-f]{2}){5})", run(["arp", "-a", ip]), re.I)
    return m.group(1) if m else ""


def tcp_from(source_ip: str, host: str, port: int, timeout: float = 3.0) -> bool:
    """Open a TCP connection with the socket bound to source_ip. Windows picks the
    route for the interface that owns that address, so this is a per-interface test."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.bind((source_ip, 0))
        s.connect((host, port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def dns_from(source_ip: str, server: str, name: str = PROBE_NAME, timeout: float = 3.0) -> bool:
    """One A query over UDP, bound to source_ip. True when an answer comes back
    with rcode 0 and at least one answer record."""
    labels = b"".join(bytes([len(p)]) + p.encode() for p in name.split("."))
    q = b"\x12\x34\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00" + labels + b"\x00\x00\x01\x00\x01"
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    try:
        s.bind((source_ip, 0))
        s.sendto(q, (server, 53))
        data, _ = s.recvfrom(512)
    except OSError:
        return False
    finally:
        s.close()
    return dns_answer_is_real(data, server)


def dns_answer_is_real(data: bytes, server: str) -> bool:
    """rcode 0, at least one A record, and that record is a public address. A
    router with a wildcard local zone (the EE hub answers every name with
    itself) is a DNS failure dressed as success."""
    if len(data) < 12 or data[:2] != b"\x12\x34" or (data[3] & 0x0F) != 0:
        return False
    qd, an = int.from_bytes(data[4:6], "big"), int.from_bytes(data[6:8], "big")
    if an == 0:
        return False
    pos = 12
    for _ in range(qd):                           # skip the question section
        while pos < len(data) and 0 < data[pos] < 0xC0:
            pos += data[pos] + 1
        pos += 1 if pos < len(data) and data[pos] == 0 else 2
        pos += 4
    for _ in range(an):
        if pos >= len(data):
            return False
        pos += 2 if data[pos] >= 0xC0 else 1    # owner name: pointer, or inline root
        if pos + 10 > len(data):
            return False
        rtype = int.from_bytes(data[pos:pos + 2], "big")
        rdlen = int.from_bytes(data[pos + 8:pos + 10], "big")
        rdata = data[pos + 10:pos + 10 + rdlen]
        pos += 10 + rdlen
        if rtype == 1 and rdlen == 4:
            ip = ".".join(str(b) for b in rdata)
            if ip != server and not is_private(ip):
                return True
    return False


def is_private(ip: str) -> bool:
    a = [int(x) for x in ip.split(".")]
    return (a[0] in (0, 10, 127) or (a[0] == 172 and 16 <= a[1] <= 31)
            or (a[0] == 192 and a[1] == 168) or (a[0] == 169 and a[1] == 254))


def test_interface(i: Iface) -> None:
    if not i.ipv4 or i.status != "Up":
        return
    if i.gateway:
        i.gateway_ping_ms = ping(i.gateway, source=i.ipv4)
        i.gateway_mac = arp_mac(i.gateway)
    hits = [f"{h}:{p}" for h, p in PROBES if tcp_from(i.ipv4, h, p)]
    i.internet = bool(hits)
    i.internet_detail = ", ".join(hits) if hits else "no TCP connection left by this interface"
    if i.dns:
        i.dns_ok = any(dns_from(i.ipv4, d) for d in i.dns[:2])


def link_events(hours: float = 6) -> list[dict]:
    script = (f"Get-WinEvent -FilterHashtable @{{LogName='System'; StartTime=(Get-Date).AddHours(-{hours})}} "
              "-ErrorAction SilentlyContinue | Where-Object { $_.ProviderName -match 'e1d|e1i|e1r|e2f|rt640|rtwlan|Netwtw|Netwsw|"
              "Microsoft-Windows-Dhcp-Client|Microsoft-Windows-NetworkProfile|Microsoft-Windows-WLAN-AutoConfig' } "
              "| Select @{n='t';e={$_.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss')}},@{n='src';e={$_.ProviderName}},Id,"
              "@{n='msg';e={($_.Message -replace '\\s+',' ').Substring(0,[Math]::Min(140,($_.Message -replace '\\s+',' ').Length))}}")
    return ps_json(script, timeout=60)


# ------------------------------------------------------------------- router --

def http_get(url: str, timeout: float = 6.0) -> tuple[int, dict, str]:
    """GET without following redirects; self-signed router certificates accepted
    (fingerprinting a box on the LAN, not trusting it)."""
    import ssl
    ctx = ssl.create_default_context()
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
    req = urllib.request.Request(url, headers={"User-Agent": "nettriage/" + VERSION, "Accept": "*/*"})
    opener = urllib.request.build_opener(_NoRedirect(), urllib.request.HTTPSHandler(context=ctx))
    try:
        with opener.open(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read(300_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), ""
    except (urllib.error.URLError, OSError, ValueError):
        return 0, {}, ""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch_front_page(ip: str) -> tuple[str, int, dict, str]:
    """Try http, follow one redirect (to https or a login path), then https. Returns (base_url, code, headers, body)."""
    for base in (f"http://{ip}/", f"https://{ip}/"):
        code, headers, body = http_get(base)
        if code in (301, 302, 303, 307, 308) and headers.get("Location"):
            loc = headers["Location"]
            if loc.startswith("/"):
                loc = base.rstrip("/") + loc
            code2, headers2, body2 = http_get(loc)
            if code2:
                b = loc.split("/", 3)
                return "/".join(b[:3]) + "/", code2, {**headers2, "Redirected-From": base}, body2
        if code:
            return base, code, headers, body
    return f"http://{ip}/", 0, {}, ""


def fingerprint(title: str, server: str, body: str) -> tuple[dict | None, bool]:
    """(vendor entry or None, looks like a mobile/SIM router)."""
    hay = " ".join([title, server, body]).lower()
    vendor = next((v for v in VENDOR_HINTS if any(k in hay for k in v["match"])), None)
    mobile = sum(1 for w in MOBILE_WORDS if re.search(r"\b" + re.escape(w) + r"\b", hay)) >= 3
    return vendor, mobile


def probe_router(ip: str) -> dict:
    """Web page, fingerprint, and the router's own status when the router is known."""
    res: dict = {"ip": ip, "http": 0, "title": "", "server": "", "url": "", "kind": "", "label": "",
                 "vendor": "", "vendor_hint": "", "vendor_verified": None, "mobile": False,
                 "knocked": {}, "status": {}, "findings": []}
    if not ip:
        return res
    base, code, headers, body = fetch_front_page(ip)
    res["http"], res["url"] = code, base
    res["server"] = headers.get("Server", "")
    m = re.search(r"<title>(.*?)</title>", body, re.S | re.I)
    res["title"] = re.sub(r"\s+", " ", m.group(1)).strip() if m else ""
    res["clock"] = headers.get("Date", "")
    text = body.lower()
    for kind, spec in KNOWN_ROUTERS.items():
        if any(k.lower() in text for k in spec["match"]):
            res["kind"], res["label"] = kind, spec["label"]
            for name, path in spec["paths"].items():
                c, _, b = http_get(base + path)
                try:
                    res["status"][name] = json.loads(b) if c == 200 and b.strip() else {"http": c}
                except json.JSONDecodeError:
                    res["status"][name] = {"http": c, "raw": b[:200]}
            break
    vendor, res["mobile"] = fingerprint(res["title"], res["server"], body)
    if vendor:
        res["vendor"], res["vendor_hint"], res["vendor_verified"] = vendor["label"], vendor["hint"], vendor["verified"]
        if not res["kind"]:
            for path in vendor["try"]:
                c, h, b = http_get(base + path)
                res["knocked"][path] = {"http": c, "type": h.get("Content-Type", "").split(";")[0], "bytes": len(b),
                                        "peek": re.sub(r"\s+", " ", b)[:160]}
    if res["kind"] == "ee-smart-5g-hub":
        res["findings"] += ee_hub_findings(res["status"])
    elif res["kind"] == "virgin-hub3":
        res["findings"] += virgin_hub_findings(res["status"])
    if code:
        res["findings"] += generic_findings(res)
    return res


def generic_findings(res: dict) -> list[str]:
    """What can be said about a router from its page alone. The vendor/mobile
    lines are skipped for a router this tool decodes properly."""
    f = []
    if res["kind"]:
        pass
    elif res["vendor"]:
        f.append(f"looks like a {res['vendor']}" + ("" if res["vendor_verified"] else " (fingerprint from documentation, not measured)"))
        f.append(f"where to look on its page: {res['vendor_hint']}")
    elif res["title"] or res["server"]:
        f.append("make unknown to this tool: open its page and read the WAN/broadband/internet status")
    if res["mobile"] and not res["kind"]:
        f.append("its page talks about SIM/signal: a MOBILE router; no internet usually means SIM missing, PIN-locked, not activated, or no signal")
    answered = {p: k for p, k in res["knocked"].items() if k["http"] == 200 and k["bytes"]}
    for p, k in answered.items():
        f.append(f"status path answers without login: {p} ({k['type'] or 'no type'}, {k['bytes']} B): {k['peek'][:100]}")
    if res["knocked"] and not answered:
        f.append("its usual status paths need a login (" + ", ".join(f"{p}={k['http']}" for p, k in res["knocked"].items()) + ")")
    try:
        import email.utils
        if res.get("clock"):
            t = email.utils.parsedate_to_datetime(res["clock"])
            if abs((t.astimezone(dt_utc()) - dt_now()).days) > 30:
                f.append(f"router clock is {res['clock']}: it has never reached a time server, so it has never been online since boot")
    except (TypeError, ValueError, IndexError):
        pass
    return f


def dt_utc():
    import datetime as _dt
    return _dt.timezone.utc


def dt_now():
    import datetime as _dt
    return _dt.datetime.now(_dt.timezone.utc)


def ee_hub_findings(status: dict) -> list[str]:
    f = []
    lte = status.get("lte") or {}
    inet = status.get("internet") or {}
    wan = status.get("wanport") or {}
    if not (lte or inet):
        return ["hub recognised but its status endpoints did not answer"]
    try:
        sim = int(str(inet.get("SIMState", lte.get("SIMState", "0"))))
    except ValueError:
        sim = 0
    conn = str(inet.get("Enable_DataConn", lte.get("Enable_DataConn", "0"))) == "1"
    op = inet.get("operator") or lte.get("operator") or ""
    rsrp = inet.get("RSRP_4G") or ""
    f.append(f"SIM state {sim}: {EE_SIM_STATE.get(sim, 'unknown code')}")
    if sim == 5:
        f.append("ROUTER HAS NO SIM: power off, seat the EE SIM in its slot until it clicks, power on, wait 3 min")
    elif sim == 3:
        f.append("SIM wants its PIN: enter it on the hub's login page (http://%s/)" % "192.168.1.1")
    elif sim in (4, 8, 9):
        f.append("SIM is blocked or locked: this needs EE, not the laptop")
    if sim in (1, 2) and not conn:
        f.append(f"SIM present but no data session (operator '{op}'): APN/plan not active yet, or no EE signal here")
    if sim in (1, 2) and conn:
        f.append(f"mobile data up via {op}, {inet.get('net_type', '')} band {inet.get('Band', '')}")
    if rsrp and rsrp not in ("0", ""):
        try:
            v = int(rsrp)
            grade = "good" if v > -90 else "fair" if v > -100 else "weak" if v > -110 else "very weak"
            f.append(f"4G signal RSRP {v} dBm ({grade})" + ("; move the hub towards a window or upstairs" if v <= -100 else ""))
        except ValueError:
            pass
    if str(wan.get("IsWanEnable", "")) == "0":
        f.append("Ethernet WAN port disabled on the hub (normal for mobile-only use)")
    return f


def _table(status: dict, prefix: str) -> dict[str, dict[int, str]]:
    """Rows of an SNMP table from a flat {oid: value} dict: {index: {column: value}}."""
    out: dict[str, dict[int, str]] = {}
    for k, v in status.items():
        if k.startswith(prefix + "."):
            col, _, idx = k[len(prefix) + 1:].partition(".")
            if col.isdigit():
                out.setdefault(idx, {})[int(col)] = str(v)
    return out


def _num(s, scale=1.0):
    try:
        return float(s) / scale
    except (TypeError, ValueError):
        return None


def virgin_hub_findings(status: dict) -> list[str]:
    """Decode a Virgin Media Hub 3 from getRouterStatus (+ walk, + getPreLoginData)."""
    f = []
    st = status.get("status") or {}
    cm = status.get("cm") or {}
    pre = status.get("prelogin") or {}
    if not isinstance(st, dict) or not any(k.startswith("1.3.6.1") for k in st):
        return ["hub recognised but getRouterStatus did not answer (HTTP %s)" % (st.get("http") if isinstance(st, dict) else "?")]
    # modem state
    state = None
    for k, v in (cm if isinstance(cm, dict) else {}).items():
        if k.startswith(OID_CM_STATE):
            state = int(v) if str(v).isdigit() else None
    if state is not None:
        f.append(f"cable modem state {state}: {DOCSIS_CM_STATE.get(state, 'unknown code')}")
        if state == 3:
            f.append("NO DOWNSTREAM LOCK: coax unplugged/loose, wrong wall socket, or an area fault")
        elif state == 14:
            f.append("ACCESS DENIED: account not activated or barred; this is a Virgin Media call, not a laptop problem")
        elif state < 12:
            f.append("modem still coming up (or stuck): give it 5 min, then power-cycle once; if it stays here, area fault or line")
    ver = _num(st.get(OID_DOCSIS_VER))
    if ver:
        f.append(f"DOCSIS {DOCSIS_VERSION.get(int(ver), '?')}")
    # downstream
    ds, sq = _table(st, OID_DS), _table(st, OID_SIGQ)
    if ds:
        powers = [p for p in (_num(r.get(6), 10) for r in ds.values()) if p is not None]
        snrs = [s for s in (_num(r.get(5), 10) for r in sq.values()) if s is not None]
        uncorr = sum(int(_num(r.get(4)) or 0) for r in sq.values())
        corr = sum(int(_num(r.get(3)) or 0) for r in sq.values())
        line = f"downstream {len(ds)} channels"
        if powers:
            line += f", power {min(powers):+.1f}..{max(powers):+.1f} dBmV"
        if snrs:
            line += f", SNR {min(snrs):.1f}..{max(snrs):.1f} dB"
        line += f", errors corrected {corr}, uncorrectable {uncorr}"
        f.append(line)
        if powers and (min(powers) < DS_POWER_OK[0] or max(powers) > DS_POWER_OK[1]):
            f.append(f"downstream power outside {DS_POWER_OK[0]:+.0f}..{DS_POWER_OK[1]:+.0f} dBmV: attenuator/splitter/loose F-connector or a line fault")
        if snrs and min(snrs) < DS_SNR_MIN:
            f.append(f"downstream SNR below {DS_SNR_MIN:.0f} dB on at least one channel: noise on the line")
        if uncorr > 10_000:
            f.append("uncorrectable errors are high since the last boot: noise on the line; some packets are lost")
    # upstream
    us, us3 = _table(st, OID_US), _table(st, OID_US3)
    if us or us3:
        tx = [p for p in (_num(r.get(1), 10) for r in us3.values()) if p is not None]
        t3 = sum(int(_num(r.get(2)) or 0) for r in us3.values())
        t4 = sum(int(_num(r.get(3)) or 0) for r in us3.values())
        line = f"upstream {len(us) or len(us3)} channels"
        if tx:
            line += f", tx power {min(tx):.1f}..{max(tx):.1f} dBmV"
        line += f", T3 timeouts {t3}, T4 timeouts {t4}"
        f.append(line)
        if tx and max(tx) > US_POWER_OK[1]:
            f.append(f"upstream power above {US_POWER_OK[1]:.0f} dBmV: the modem is shouting; upstream path is lossy or noisy (classic Virgin fault)")
        if tx and min(tx) < US_POWER_OK[0]:
            f.append(f"upstream power below {US_POWER_OK[0]:.0f} dBmV: unusual, check for an amplifier feeding the hub")
        if t4:
            f.append("T4 timeouts: the modem lost the network completely at least once since boot")
    # event log
    ev = _table(st, OID_EVENTS)
    if ev:
        rows = sorted(ev.values(), key=lambda r: r.get(1, "0"))
        texts = [r.get(7, "") for r in rows]
        t3n = sum("T3 time-out" in t for t in texts)
        sync = sum("Loss of Sync" in t for t in texts)
        partial = sum("Partial Service" in t for t in texts)
        t4n = sum("T4 time-out" in t for t in texts)
        denied = sum("Registration" in t and ("Reject" in t or "fail" in t.lower()) for t in texts)
        last = rows[-1]
        f.append(f"event log {len(rows)} entries: T3 timeouts {t3n}, loss of sync {sync}, partial service {partial}, T4 {t4n}; "
                 f"last: {last.get(2, '')} {last.get(7, '').split(';')[0]}")
        if t3n + sync + partial >= 3:
            f.append("repeated ranging/sync/partial-service events: a line or area fault; check Virgin's service status for the postcode, then book an engineer. Nothing on the laptop fixes this")
        if denied:
            f.append("registration rejected by the network: account/provisioning, call Virgin")
    if isinstance(pre, dict) and pre.get("firstInstall") == "1":
        f.append("hub flag firstInstall=1: its setup wizard has not been marked done (harmless if internet works)")
    return f


# ------------------------------------------------------------------ verdict --

def verdict(ifaces: list[Iface], router: dict | None, routers: dict | None = None) -> tuple[int, list[str], list[str]]:
    """Pure decision logic over gathered facts. Returns (exit_code, verdict lines, next lines)."""
    v, nxt = [], []
    up = [i for i in ifaces if i.status == "Up" and i.ipv4]
    with_route = [i for i in up if i.has_default_route and i.metric is not None]
    if not up:
        v.append("no interface is up with an address: nothing is plugged in or joined")
        nxt.append("plug the cable in, or join a wifi network, then run this again")
        return 2, v, nxt
    winner = min(with_route, key=lambda i: i.metric) if with_route else None
    if winner is None:
        v.append("no interface has a default route: DHCP gave no gateway")
        for i in up:
            if i.dhcp and not i.gateway:
                nxt.append(f"'{i.alias}' got {i.ipv4} but no gateway: router's DHCP is half-configured, or this is a static-only LAN")
        return 2, v, nxt
    v.append(f"Windows sends internet traffic out of '{winner.alias}' (metric {winner.metric}, gateway {winner.gateway})")
    others = [i for i in with_route if i is not winner]
    for i in with_route:
        state = "has internet" if i.internet else "NO internet" if i.internet is False else "untested"
        gw = (f"gateway answers {i.gateway_ping_ms} ms" if i.gateway_ping_ms is not None else "gateway does not answer ping")
        v.append(f"  {i.alias}: {state}; {gw}; DNS {'ok' if i.dns_ok else 'FAIL' if i.dns_ok is False else '-'}; metric {i.metric}")
    if winner.internet:
        if winner.dns_ok is False:
            v.append("DNS through the winning interface fails although TCP works")
            nxt.append(f"set a DNS server on '{winner.alias}' (its router's DNS is not resolving), or check the router's own DNS")
            return 2, v, nxt
        for i in others:                           # not blocking, but say it
            if i.internet is False:
                v.append(f"also: '{i.alias}' has no internet of its own (not used for traffic, so no harm)")
        for gw, r in (routers or {}).items():
            if winner.gateway != gw and r.get("findings"):
                nxt += [f"note, router {gw} ({r.get('label')}): {x}" for x in r["findings"]]
        return 0, v, nxt
    # the winner has no internet
    good = [i for i in others if i.internet]
    if good:
        g = good[0]
        v.append(f"WRONG WINNER: '{winner.alias}' has no internet but '{g.alias}' does; Windows picked by link speed")
        nxt.append(f"python nettriage.py demote \"{winner.alias}\"   (metric 100 > {g.metric}: '{g.alias}' wins, cable can stay in)")
    else:
        v.append(f"'{winner.alias}' has no internet and nothing else does either")
    if winner.gateway_ping_ms is None:
        nxt.append(f"gateway {winner.gateway} does not answer: router off, wrong cable/port, or router still booting")
    elif router and router.get("http") == 0:
        nxt.append(f"gateway answers ping but serves no web page: router still booting, or a switch, not a router, at {winner.gateway}")
    if winner.ipv4_state == "Deprecated":
        nxt.append(f"'{winner.alias}' holds a stale lease {winner.ipv4}: the link dropped; replug or `ipconfig /renew`")
    if router and router.get("findings"):
        nxt += [f"router ({router.get('label') or 'unknown kind'}): {x}" for x in router["findings"]]
    elif router and router.get("http") and not router.get("kind"):
        nxt.append(f"router page is up (HTTP {router['http']}, title '{router.get('title', '')}') but this tool does not know it: open http://{winner.gateway}/ and read its WAN/broadband status")
    return 2, v, nxt


# ------------------------------------------------------------------ actions --

def elevate_and_run(ps_cmd: str, why: str) -> int:
    print(why)
    print("This needs administrator rights. The exact PowerShell that will run, elevated:")
    print("    " + ps_cmd)
    if is_admin():
        out = ps(ps_cmd)
        print(out.strip())
        return 0
    from fieldkit.core.adminask import may_ask_admin
    if not may_ask_admin():
        print("no person at a terminal: administrator rights are not asked for; nothing was run")
        return 3
    try:
        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", "powershell.exe",
                                                 f"-NoProfile -NoExit -Command \"{ps_cmd}\"", None, 1)
    except Exception as e:  # pragma: no cover
        print("could not open an elevated PowerShell:", e)
        return 3
    if rc <= 32:
        print("UAC prompt declined or failed (code %d). Nothing changed." % rc)
        return 2
    print("Elevated PowerShell opened; accept the UAC prompt. It stays open so you can read the result.")
    return 0


def find_iface(name_or_index: str) -> Iface | None:
    for i in adapters():
        if str(i.index) == name_or_index or i.alias.lower() == name_or_index.lower():
            return i
    return None


def cmd_demote(args) -> int:
    i = find_iface(args.interface)
    if not i:
        print(f"no adapter called '{args.interface}'. Adapters: " + ", ".join(a.alias for a in adapters()))
        return 2
    cmd = (f"Set-NetIPInterface -InterfaceIndex {i.index} -AddressFamily IPv4 -InterfaceMetric {args.metric}; "
           f"Set-NetIPInterface -InterfaceIndex {i.index} -AddressFamily IPv6 -InterfaceMetric {args.metric} -ErrorAction SilentlyContinue; "
           f"Get-NetIPInterface -AddressFamily IPv4 | Where-Object {{$_.ConnectionState -eq 'Connected' -or $_.InterfaceIndex -eq {i.index}}} "
           f"| Sort-Object InterfaceMetric | Format-Table InterfaceAlias,InterfaceMetric,AutomaticMetric,ConnectionState -AutoSize")
    return elevate_and_run(cmd, f"Giving '{i.alias}' (ifIndex {i.index}) metric {args.metric} so a lower-metric interface wins the default route.")


def cmd_restore(args) -> int:
    i = find_iface(args.interface)
    if not i:
        print(f"no adapter called '{args.interface}'")
        return 2
    cmd = (f"Set-NetIPInterface -InterfaceIndex {i.index} -AddressFamily IPv4 -AutomaticMetric Enabled; "
           f"Set-NetIPInterface -InterfaceIndex {i.index} -AddressFamily IPv6 -AutomaticMetric Enabled -ErrorAction SilentlyContinue; "
           f"Get-NetIPInterface -InterfaceIndex {i.index} | Format-Table InterfaceAlias,AddressFamily,InterfaceMetric,AutomaticMetric -AutoSize")
    return elevate_and_run(cmd, f"Returning '{i.alias}' (ifIndex {i.index}) to Windows' automatic metric.")


# ------------------------------------------------------------------- report --

def gather(hours: float, want_events: bool = True) -> dict:
    ifaces = adapters()
    fill_ip(ifaces)
    for i in ifaces:
        test_interface(i)
    with_route = [i for i in ifaces if i.status == "Up" and i.has_default_route and i.metric is not None]
    winner = min(with_route, key=lambda i: i.metric) if with_route else None
    routers = {}
    for i in with_route:                       # every live gateway, not only the winner
        if i.gateway and i.gateway not in routers:
            routers[i.gateway] = probe_router(i.gateway)
    router = routers.get(winner.gateway) if winner else None
    code, v, nxt = verdict(ifaces, router, routers)
    return {"version": VERSION, "time": time.strftime("%Y-%m-%d %H:%M:%S"), "admin": is_admin(),
            "interfaces": [asdict(i) for i in ifaces], "routers": routers,
            "events": link_events(hours) if want_events else [], "verdict": v, "next": nxt, "exit": code}


def print_report(rep: dict) -> None:
    print(f"nettriage {rep['version']}  {rep['time']}  admin={'yes' if rep['admin'] else 'no'}")
    print("\nINTERFACES (present ones only)")
    for i in rep["interfaces"]:
        if i["status"] == "Not Present":
            continue
        line = f"  [{i['index']:>2}] {i['alias']:<18} {i['status']:<13} {i['speed']:<9}"
        if i["ipv4"]:
            line += f" {i['ipv4']:<15} {i['ipv4_origin']:<6} {i['ipv4_state']:<10}"
            if i["has_default_route"]:
                line += f" gw {i['gateway']} metric {i['metric']}{'' if i['automatic_metric'] else ' (pinned)'}"
        print(line)
        if i["internet"] is not None:
            print(f"       internet: {'YES ' + i['internet_detail'] if i['internet'] else 'NO - ' + i['internet_detail']}"
                  f"; gateway ping {i['gateway_ping_ms'] if i['gateway_ping_ms'] is not None else 'none'}"
                  f"{' mac ' + i['gateway_mac'] if i['gateway_mac'] else ''}; DNS {i['dns_ok']} via {', '.join(i['dns'][:2]) or '-'}")
    for gw, r in rep["routers"].items():
        print(f"\nROUTER {gw}: HTTP {r['http'] or 'no answer'}"
              + (f", title '{r['title']}'" if r.get("title") else "")
              + (f", server '{r['server']}'" if r.get("server") else "")
              + (f", kind {r['label']}" if r.get("label") else f", vendor {r['vendor']} (named, not decoded)" if r.get("vendor") else ", kind unknown to this tool")
              + (", mobile router" if r.get("mobile") and not r.get("kind") else "")
              + (f", router clock {r['clock']}" if r.get("clock") else ""))
        for f in r.get("findings", []):
            print("    " + f)
    if rep["events"]:
        print(f"\nLINK EVENTS ({len(rep['events'])})")
        for e in rep["events"][:25]:
            print(f"  {e.get('t')}  {str(e.get('src'))[:28]:<28} {e.get('Id'):>5}  {e.get('msg')}")
    print("\nVERDICT")
    for l in rep["verdict"]:
        print("  " + l)
    blocking = [n for n in rep["next"] if not n.startswith("note,")]
    print("\nNEXT" if blocking else "\nNEXT: nothing; internet works by the route Windows uses."
          + ("  Notes follow." if rep["next"] else ""))
    for n in rep["next"]:
        print("  " + n)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=VERSION)
    sub = p.add_subparsers(dest="cmd")
    c = sub.add_parser("check", help="full triage (default)")
    c.add_argument("--json", action="store_true")
    c.add_argument("--hours", type=float, default=6, help="how far back to read link events")
    c.add_argument("--no-events", action="store_true", help="skip the event log (faster)")
    r = sub.add_parser("router", help="probe one router")
    r.add_argument("ip")
    r.add_argument("--json", action="store_true")
    e = sub.add_parser("events", help="link up/down events")
    e.add_argument("--hours", type=float, default=6)
    d = sub.add_parser("demote", help="pin an interface to a high metric")
    d.add_argument("interface", help="adapter name or ifIndex, e.g. Ethernet")
    d.add_argument("--metric", type=int, default=100)
    s = sub.add_parser("restore", help="back to the automatic metric")
    s.add_argument("interface")
    a = p.parse_args(argv)
    if os.name != "nt":
        print("nettriage runs on Windows only (PowerShell cmdlets).")
        return 3
    if a.cmd in (None, "check"):
        hours = getattr(a, "hours", 6)
        rep = gather(hours, want_events=not getattr(a, "no_events", False))
        if getattr(a, "json", False):
            print(json.dumps(rep, indent=1))
        else:
            print_report(rep)
        return rep["exit"]
    if a.cmd == "router":
        rr = probe_router(a.ip)
        if a.json:
            print(json.dumps(rr, indent=1))
        else:
            print(f"ROUTER {a.ip}: HTTP {rr['http'] or 'no answer'} at {rr['url']}, title '{rr['title']}', server '{rr['server']}', "
                  f"kind {rr['label'] or 'not decoded'}, vendor {rr['vendor'] or 'unknown'}{', mobile' if rr['mobile'] else ''}")
            for f in rr["findings"]:
                print("  " + f)
            if rr["status"]:
                raw = json.dumps(rr["status"], indent=1)
                print(raw if len(raw) < 3000 else f"(raw status {len(raw)} chars; use --json to see it)")
        return 0 if rr["http"] else 2
    if a.cmd == "events":
        for ev in link_events(a.hours):
            print(f"{ev.get('t')}  {ev.get('src')}  {ev.get('Id')}  {ev.get('msg')}")
        return 0
    if a.cmd == "demote":
        return cmd_demote(a)
    if a.cmd == "restore":
        return cmd_restore(a)
    return 2


if __name__ == "__main__":
    sys.exit(main())
