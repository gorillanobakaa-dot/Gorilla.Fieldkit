"""Wi-Fi analysis from the laptop's radio: what the TV would see of a network.

Reasons a TV does not list a network, all detectable from the laptop:
  * hidden SSID (beacons carry an empty name)
  * WPA3-only (SAE) security - many TVs (incl. 2022 Samsung) only do WPA2
  * 6 GHz band, or 5 GHz DFS channels, or 2.4 GHz channels 12-14 (region)
  * SSID with emoji / non-ASCII characters
"""

import sys
from fieldkit import proc as fkproc
import re
import subprocess

NO_WINDOW = 0x08000000
DFS_5GHZ = set(range(52, 145))


def _netsh(*args):
    if sys.platform != "win32":
        return ""
    r = fkproc.run(["netsh", "wlan", *args], capture_output=True, text=True,
                       creationflags=NO_WINDOW, encoding="utf-8", errors="replace")
    return r.stdout


def parse_interfaces(text):
    out, cur = [], None
    for line in text.splitlines():
        m = re.match(r"^\s{4}(\S[^:]*?)\s*:\s(.*)$", line)
        if not m:
            continue
        k, v = m.group(1).strip(), m.group(2).strip()
        if k == "Name":
            cur = {}
            out.append(cur)
        if cur is not None:
            cur[k] = v
    return out


def parse_networks(text):
    """netsh wlan show networks mode=bssid -> list of dicts (one per BSSID)."""
    nets, ssid, sec, bss = [], None, {}, None
    for line in text.splitlines():
        m = re.match(r"^SSID \d+ :\s?(.*)$", line)
        if m:
            ssid, sec, bss = m.group(1).strip(), {}, None
            continue
        m = re.match(r"^\s+BSSID \d+\s*:\s*(\S+)", line)
        if m and ssid is not None:
            bss = {"ssid": ssid, "bssid": m.group(1).lower(), **sec}
            nets.append(bss)
            continue
        m = re.match(r"^\s+([A-Za-z][^:]*?)\s*:\s(.*)$", line)
        if not m or ssid is None:
            continue
        k, v = m.group(1).strip(), m.group(2).strip()
        if bss is None:
            sec[k] = v
        else:
            bss[k] = v
    # SSIDs listed without any BSSID (known profile, not currently beaconing by name)
    return nets


def listed_without_bssid(text):
    names, cur, has = [], None, False
    for line in text.splitlines() + ["SSID 0 : __end__"]:
        m = re.match(r"^SSID \d+ :\s?(.*)$", line)
        if m:
            if cur and not has:
                names.append(cur)
            cur, has = m.group(1).strip(), False
        elif re.match(r"^\s+BSSID \d+", line):
            has = True
    return names


def interfaces():
    return parse_interfaces(_netsh("show", "interfaces"))


def scan():
    text = _netsh("show", "networks", "mode=bssid")
    return parse_networks(text), text


def current():
    for i in interfaces():
        if i.get("State", "").lower() == "connected":
            return i
    return None


def band_of(channel, band_text=""):
    b = band_text.replace(" ", "").lower()
    if "6ghz" in b:
        return "6"
    if "5ghz" in b:
        return "5"
    if "2.4ghz" in b:
        return "2.4"
    try:
        c = int(channel)
    except (TypeError, ValueError):
        return "?"
    return "2.4" if c <= 14 else "5"


def analyze(ssid, conn=None, nets=None, raw=None):
    """Findings for network `ssid` as a TV would experience it.
    Returns dict(visible_by_name, findings=[(severity, text_en, fix_en)], facts)."""
    if nets is None:
        nets, raw = scan()
    conn = conn if conn is not None else current()
    facts = {}
    mine = [n for n in nets if n["ssid"] == ssid]
    hidden = []
    if conn and conn.get("SSID") == ssid:
        bssid = conn.get("AP BSSID", "").lower()
        facts.update({"bssid": bssid, "band": conn.get("Band"), "channel": conn.get("Channel"),
                      "auth": conn.get("Authentication"), "akm": conn.get("Connected Akm-cipher"),
                      "radio": conn.get("Radio type"), "signal": conn.get("Signal")})
        hidden = [n for n in nets if n["bssid"] == bssid and n["ssid"] == ""]
    elif mine:
        n = mine[0]
        facts.update({"bssid": n["bssid"], "band": n.get("Band"), "channel": n.get("Channel"),
                      "auth": n.get("Authentication"), "radio": n.get("Radio type"), "signal": n.get("Signal")})
    findings = []
    visible = bool(mine)
    if hidden:
        visible = False
        findings.append(("FAIL", "The network is HIDDEN: its radio broadcasts an empty name, so a TV "
                                 "scanning for networks never shows it.",
                         "On the phone: Hotspot settings -> turn OFF 'Hidden network' / 'Hide my device'."))
    elif not mine and not facts:
        findings.append(("FAIL", "The laptop does not see this network at all right now.",
                         "Turn the phone hotspot on and keep the phone near the TV."))
    auth = (facts.get("auth") or "").lower()
    akm = (facts.get("akm") or "").lower()
    if ("wpa3" in auth and "wpa2" not in auth) or "00-0f-ac:08" in akm:
        findings.append(("FAIL", "Security is WPA3-only (SAE). Many TVs, including 2022 Samsung models, only "
                                 "support WPA2 and do not list WPA3-only networks.",
                         "On the phone: Hotspot -> Security -> 'WPA2-Personal' (or 'WPA2/WPA3')."))
    band = band_of(facts.get("channel"), facts.get("band") or "")
    ch = facts.get("channel")
    try:
        chn = int(ch)
    except (TypeError, ValueError):
        chn = None
    if band == "6":
        findings.append(("FAIL", "The network is on 6 GHz. This TV cannot use 6 GHz.",
                         "On the phone: Hotspot -> Band -> 2.4 GHz."))
    elif band == "5" and chn in DFS_5GHZ:
        findings.append(("WARN", f"5 GHz channel {chn} is a radar (DFS) channel many TVs skip.",
                         "Use 2.4 GHz or a 5 GHz channel 36-48."))
    elif band == "5":
        findings.append(("WARN", "5 GHz only - some TVs/regions miss it.", "Prefer 2.4 GHz for the TV."))
    elif band == "2.4" and chn and chn > 11:
        findings.append(("FAIL", f"2.4 GHz channel {chn}: TVs set to some regions only scan 1-11.",
                         "Let the phone pick another channel (toggle the hotspot)."))
    if any(ord(ch_) > 127 for ch_ in ssid):
        findings.append(("WARN", "The network name has emoji/special characters - some TVs hide it.",
                         "Rename the hotspot using only letters and digits."))
    findings = [f for f in findings if f]
    return {"ssid": ssid, "visible_by_name": visible, "facts": facts, "findings": findings}


def tv_friendly(nets):
    """Networks a typical TV can join: named, WPA2 (or open), 2.4 GHz or non-DFS 5 GHz."""
    ok = []
    for n in nets:
        if not n["ssid"]:
            continue
        auth = n.get("Authentication", "").lower()
        if "wpa3" in auth and "wpa2" not in auth:
            continue
        b = band_of(n.get("Channel"), n.get("Band", ""))
        if b == "6":
            continue
        ok.append(n)
    return ok
