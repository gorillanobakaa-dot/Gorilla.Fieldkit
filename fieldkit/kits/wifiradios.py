"""wifiradios: every wifi radio on this computer, what it REALLY is, what it can do, which one carries the hotspot, and what each one hears.

WHY THIS EXISTS
Windows names a USB radio after the generic inbox driver, so a long-range adapter with an external antenna reads
like a cheap dongle. The device itself says who made it only in two places a person never looks: the USB
vendor/product id and the first three bytes of the MAC address.

WHAT IT DOES (Windows, standard library only, PowerShell and netsh underneath)
  check     every wifi radio, enabled or not: Windows' name, the real identity
            (maker from the MAC OUI, chipset from the USB id or PCI id, the
            product when the two together are a known one), bands and streams
            the chipset really has (the generic driver claims 5 GHz for a
            2.4 GHz-only chip), whether it can make a hotspot, its driver and
            its age, its link and signal now, and WHICH RADIO CARRIES THE
            HOTSPOT: Windows' Wi-Fi Direct virtual adapters are children of
            one physical device in Plug and Play, and that parent is the one.
            Ends with VERDICT and NEXT. Exit 0 = a radio is up; 2 = something
            to do; 3 = the tool could not run.
  scan      what each radio hears right now: networks, strongest, channels in
            use, per band. A long-range radio hears more and further; this is
            the evidence, measured, not assumed.
  prefer R  make the hotspot land on radio R by switching the OTHER wifi
            radios off (Windows' Mobile Hotspot picks its own radio and offers
            no choice; this is the only deterministic way). Needs admin: shows
            the exact command, then opens one elevated PowerShell for it.
            Reversible with restore.
  restore   switch every wifi radio back on (= enable with no name).
  enable [R]  switch R (or every off radio) on, whichever way it is off: a radio disabled as an adapter
            ("Disabled": Enable-NetAdapter) or as a device in Device Manager ("Not Present", CM_PROB_DISABLED:
            Enable-PnpDevice). One UAC prompt through the elevate kit; the result is read back from Windows.
  disable R   switch R off (Disable-NetAdapter), same path.
  join [R] [--profile P]  join a network Windows ALREADY has a profile for (the saved one heard strongest, or P);
            never handles a password. Then: fieldkit kit nettriage check.
  doctor    what this machine has for the tool.
  --json    machine output for check and scan.
  Linux (1.2.0, unproven on a real box): check, enable, disable, join, doctor through /sys/class/net,
  /sys/class/rfkill, rfkill, nmcli; root only through pkexec; a hardware kill switch is refused, never forced.

    python wifiradios.py                 check
    python wifiradios.py scan
    python wifiradios.py prefer "Wi-Fi 2"
    python wifiradios.py restore

Nothing here changes the machine except prefer and restore, which say what
they are about to do first and ask Windows for admin in the open.
"""
from __future__ import annotations

from fieldkit import proc as fkproc

import argparse
import json
import re
import subprocess
import sys
from dataclasses import asdict, dataclass, field

VERSION = "1.2.0"

# ---------------------------------------------------------------- what things are

# USB vendor:product -> (chipset, bands, streams, note). Only chips seen in the
# field or in the ALFA / TP-Link / Panda catalogues; an unknown id is reported
# as unknown, never guessed.
USB_CHIPS = {
    "148F:3070": ("Ralink RT3070", "2.4 GHz", "1x1", "802.11n, 150 Mbit/s; the chip in most high-power 2.4 GHz long-range adapters"),
    "148F:3072": ("Ralink RT3072", "2.4 GHz", "2x2", "802.11n, 300 Mbit/s"),
    "148F:5370": ("Ralink RT5370", "2.4 GHz", "1x1", "802.11n, 150 Mbit/s; small low-power dongle"),
    "148F:5372": ("Ralink RT5372", "2.4 GHz", "2x2", "802.11n, 300 Mbit/s"),
    "148F:3572": ("Ralink RT3572", "2.4 + 5 GHz", "2x2", "802.11n dual band"),
    "148F:7601": ("MediaTek MT7601U", "2.4 GHz", "1x1", "802.11n, 150 Mbit/s; tiny dongle"),
    "0E8D:7610": ("MediaTek MT7610U", "2.4 + 5 GHz", "1x1", "802.11ac, 433 Mbit/s"),
    "0E8D:7612": ("MediaTek MT7612U", "2.4 + 5 GHz", "2x2", "802.11ac, 867 Mbit/s"),
    "0CF3:9271": ("Atheros AR9271", "2.4 GHz", "1x1", "802.11n, 150 Mbit/s; the chip in the AWUS036NHA"),
    "0BDA:8187": ("Realtek RTL8187", "2.4 GHz", "1x1", "802.11g, 54 Mbit/s; the old AWUS036H"),
    "0BDA:8176": ("Realtek RTL8188CUS", "2.4 GHz", "1x1", "802.11n, 150 Mbit/s; nano dongle"),
    "0BDA:8178": ("Realtek RTL8192CU", "2.4 GHz", "2x2", "802.11n, 300 Mbit/s"),
    "0BDA:8812": ("Realtek RTL8812AU", "2.4 + 5 GHz", "2x2", "802.11ac, 867 Mbit/s; the AWUS036ACH / AC1200 class"),
    "0BDA:8813": ("Realtek RTL8814AU", "2.4 + 5 GHz", "4x4", "802.11ac, 1733 Mbit/s"),
    "0BDA:B812": ("Realtek RTL8812BU", "2.4 + 5 GHz", "2x2", "802.11ac, 867 Mbit/s"),
    "0BDA:C811": ("Realtek RTL8821CU", "2.4 + 5 GHz", "1x1", "802.11ac, 433 Mbit/s"),
    "0BDA:F192": ("Realtek RTL8188FTV", "2.4 GHz", "1x1", "802.11n, 150 Mbit/s"),
    "2357:010C": ("Realtek RTL8192EU (TP-Link TL-WN823N v2)", "2.4 GHz", "2x2", "802.11n, 300 Mbit/s"),
    "2357:0115": ("Realtek RTL8812AU (TP-Link Archer T4U)", "2.4 + 5 GHz", "2x2", "802.11ac"),
}

# PCI vendor:device -> (chipset, bands, streams, note), for the built-in card.
PCI_CHIPS = {
    "8086:51F0": ("Intel Wi-Fi 6 AX201", "2.4 + 5 GHz", "2x2", "802.11ax, 160 MHz; built-in"),
    "8086:A0F0": ("Intel Wi-Fi 6 AX201", "2.4 + 5 GHz", "2x2", "802.11ax; built-in"),
    "8086:2723": ("Intel Wi-Fi 6 AX200", "2.4 + 5 GHz", "2x2", "802.11ax; built-in"),
    "8086:2725": ("Intel Wi-Fi 6E AX210", "2.4 + 5 + 6 GHz", "2x2", "802.11ax; built-in"),
    "8086:7AF0": ("Intel Wi-Fi 6E AX211", "2.4 + 5 + 6 GHz", "2x2", "802.11ax; built-in"),
    "8086:51F1": ("Intel Wi-Fi 6E AX211", "2.4 + 5 + 6 GHz", "2x2", "802.11ax; built-in"),
    "8086:24FD": ("Intel Wireless-AC 8265", "2.4 + 5 GHz", "2x2", "802.11ac; built-in"),
    "8086:095A": ("Intel Wireless-AC 7265", "2.4 + 5 GHz", "2x2", "802.11ac; built-in"),
    "168C:0032": ("Qualcomm Atheros AR9485", "2.4 GHz", "1x1", "802.11n; built-in"),
    "10EC:8821": ("Realtek RTL8821AE", "2.4 + 5 GHz", "1x1", "802.11ac; built-in"),
    "10EC:C821": ("Realtek RTL8821CE", "2.4 + 5 GHz", "1x1", "802.11ac; built-in"),
    "10EC:B822": ("Realtek RTL8822BE", "2.4 + 5 GHz", "2x2", "802.11ac; built-in"),
    "14C3:7961": ("MediaTek MT7921", "2.4 + 5 + 6 GHz", "2x2", "802.11ax; built-in"),
}

# The first three bytes of the MAC address: who made the radio, which the
# driver's name never says.
OUI = {
    "00:C0:CA": "ALFA Network",
    "00:25:22": "ASRock",
    "00:0C:43": "Ralink (reference design)",
    "00:E0:4C": "Realtek (reference design)",
    "50:C7:BF": "TP-Link",
    "C4:E9:84": "TP-Link",
    "E8:DE:27": "TP-Link",
    "30:B5:C2": "TP-Link",
    "00:1F:1F": "Edimax",
    "80:1F:02": "Edimax",
    "9C:EF:D5": "Panda Wireless",
    "7C:DD:90": "Shenzhen Ogemray",
    "E8:4E:06": "Edup",
    "00:13:EF": "Kingjon",
    "8C:88:2B": "Intel",
    "A4:BB:6D": "Dell",
}

# Maker + chipset -> the product, with what the product is for. Only pairs
# that identify one product; anything else stays "maker + chipset".
PRODUCTS = {
    ("ALFA Network", "Ralink RT3070"): ("ALFA AWUS036NH", "long range", "high-power (1 W class) 2.4 GHz adapter with an external RP-SMA antenna (5 dBi supplied, a panel or a bigger omni fits). One stream, 150 Mbit/s at best, 2.4 GHz only: slower than a built-in Wi-Fi 6 card up close, much further out in the open."),
    ("ALFA Network", "Atheros AR9271"): ("ALFA AWUS036NHA", "long range", "high-power 2.4 GHz adapter with an external antenna; one stream, 150 Mbit/s, 2.4 GHz only."),
    ("ALFA Network", "Realtek RTL8187"): ("ALFA AWUS036H", "long range", "the old high-power 802.11g adapter: 54 Mbit/s, 2.4 GHz only, external antenna."),
    ("ALFA Network", "Realtek RTL8812AU"): ("ALFA AWUS036ACH", "long range, dual band", "high-power 802.11ac adapter with two external antennas, 2.4 and 5 GHz."),
    ("ALFA Network", "MediaTek MT7612U"): ("ALFA AWUS036ACM", "dual band", "802.11ac adapter with two external antennas, 2.4 and 5 GHz, in-kernel drivers everywhere."),
    ("ALFA Network", "Realtek RTL8814AU"): ("ALFA AWUS1900", "long range, dual band", "four-antenna 802.11ac adapter."),
    ("Panda Wireless", "Ralink RT5372"): ("Panda PAU06", "small", "300 Mbit/s 2.4 GHz adapter with one external antenna."),
}


@dataclass
class Radio:
    name: str                      # Windows' name: "Wi-Fi 2"
    windows_says: str              # InterfaceDescription
    status: str                    # Up, Disconnected, Disabled, Not Present
    mac: str = ""
    pnp: str = ""
    bus: str = ""                  # USB or PCI
    hw_id: str = ""                # VID:PID or VEN:DEV
    maker: str = ""                # from the OUI
    chipset: str = ""
    bands: str = ""
    streams: str = ""
    chip_note: str = ""
    product: str = ""
    product_kind: str = ""         # "long range", "built-in", ...
    product_note: str = ""
    driver: str = ""
    driver_date: str = ""
    driver_provider: str = ""
    hotspot_capable: str = ""      # from netsh show drivers: Hosted network supported
    driver_claims_bands: str = ""  # what the driver report says (may overclaim)
    link: str = ""                 # connected SSID, band, channel, rates, signal
    carries_hotspot: bool = False
    virtual_children: list = field(default_factory=list)
    identity_confidence: str = ""  # "product", "chipset", "driver only"
    rfkill: str = ""               # Linux: the rfkill index of this radio's phy

    def identity(self) -> str:
        if self.product and self.product != self.chipset:
            return f"{self.product} ({self.chipset})"
        if self.product:
            return self.product
        if self.chipset and self.maker:
            return f"{self.maker} radio, {self.chipset}"
        if self.chipset:
            return self.chipset
        return self.windows_says


# ---------------------------------------------------------------- reading the machine

def ps(script: str, timeout: int = 60) -> str:
    """One PowerShell call, text out. The tool fails loudly when PowerShell is missing."""
    if sys.platform != "win32":
        return ""
    r = fkproc.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return r.stdout


# "netsh wlan show networks" prints the LAST scan Windows did, which can be
# minutes old; a connected radio scans rarely. Five "scans" six seconds apart
# came back byte-identical on 2026-10-12 after an antenna swap. So a scan is
# asked for in so many words, through the WinRT WiFiAdapter.ScanAsync the
# hub's own hotspot code already drives, and only then is the list read.
PS_RESCAN = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Devices.WiFi.WiFiAdapter, Windows.Devices.WiFi, ContentType = WindowsRuntime]
$ops = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 }
$opGeneric = $ops | Where-Object { $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
$actPlain  = $ops | Where-Object { $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction' } | Select-Object -First 1
$t = $opGeneric.MakeGenericMethod([System.Collections.Generic.IReadOnlyList[Windows.Devices.WiFi.WiFiAdapter]]).Invoke($null, @([Windows.Devices.WiFi.WiFiAdapter]::FindAllAdaptersAsync()))
$t.Wait(10000) | Out-Null
$n = 0; $when = ''
foreach ($a in $t.Result) { $s = $actPlain.Invoke($null, @($a.ScanAsync())); $s.Wait(15000) | Out-Null; $n++; $when = [string]$a.NetworkReport.Timestamp }
"rescanned $n radio(s), listened at $when"
"""


def rescan() -> str:
    """Ask every wifi radio to listen again, now. Returns 'rescanned N' or the error."""
    try:
        out = ps(PS_RESCAN, timeout=60).strip()
        return out or "rescan: no answer"
    except Exception as e:  # PowerShell missing, WinRT missing (Server Core)
        return f"rescan failed: {e}"


def netsh(*args: str, timeout: int = 60) -> str:
    if sys.platform != "win32":
        return ""
    r = fkproc.run(["netsh", "wlan", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return r.stdout


PS_ADAPTERS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$out = @()
foreach ($a in Get-NetAdapter -IncludeHidden) {
  if ($a.InterfaceDescription -notmatch 'Wi-Fi|Wireless|802\.11|WLAN') { continue }
  $o = [ordered]@{ Name=$a.Name; Description=$a.InterfaceDescription; Status=[string]$a.Status; Mac=$a.MacAddress;
    PnP=$a.PnPDeviceID; Driver=$a.DriverFileName; DriverDate=[string]$a.DriverDate; DriverProvider=$a.DriverProvider; DriverVersion=$a.DriverVersion;
    Parent='' }
  if ($a.PnPDeviceID) { $o.Parent = (Get-PnpDeviceProperty -InstanceId $a.PnPDeviceID -KeyName DEVPKEY_Device_Parent).Data }
  $out += [pscustomobject]$o
}
$out | ConvertTo-Json -Depth 3
"""


def read_adapters() -> list[dict]:
    text = ps(PS_ADAPTERS)
    return parse_adapters_json(text)


def parse_adapters_json(text: str) -> list[dict]:
    text = text.strip()
    if not text:
        return []
    data = json.loads(text)
    if isinstance(data, dict):
        data = [data]
    return data


# ---------------------------------------------------------------- understanding it

def hw_id_of(pnp: str) -> tuple[str, str]:
    """('USB', '148F:3070') or ('PCI', '8086:51F0') or ('', '')."""
    m = re.search(r"USB\\VID_([0-9A-F]{4})&PID_([0-9A-F]{4})", pnp or "", re.I)
    if m:
        return "USB", f"{m.group(1).upper()}:{m.group(2).upper()}"
    m = re.search(r"PCI\\VEN_([0-9A-F]{4})&DEV_([0-9A-F]{4})", pnp or "", re.I)
    if m:
        return "PCI", f"{m.group(1).upper()}:{m.group(2).upper()}"
    return "", ""


def maker_of(mac: str) -> str:
    oui = (mac or "").upper().replace("-", ":")[:8]
    return OUI.get(oui, "")


def identify(r: Radio) -> Radio:
    r.bus, r.hw_id = hw_id_of(r.pnp)
    r.maker = maker_of(r.mac)
    table = USB_CHIPS if r.bus == "USB" else PCI_CHIPS if r.bus == "PCI" else {}
    hit = table.get(r.hw_id)
    if hit:
        r.chipset, r.bands, r.streams, r.chip_note = hit
    if r.bus == "PCI" and r.chipset:
        r.product, r.product_kind, r.product_note = r.chipset, "built-in", "the laptop's own card"
        if not r.maker:
            r.maker = r.chipset.split()[0]
    prod = PRODUCTS.get((r.maker, r.chipset))
    if prod:
        r.product, r.product_kind, r.product_note = prod
    r.identity_confidence = "product" if r.product else "chipset" if r.chipset else "driver only"
    return r


def build_radios(adapters: list[dict]) -> list[Radio]:
    """Physical radios, with Windows' Wi-Fi Direct virtual adapters folded under their parent."""
    physical: dict[str, Radio] = {}
    virtual: list[dict] = []
    for a in adapters:
        pnp = a.get("PnP") or ""
        if "vwifimp" in pnp.lower() or "Virtual" in (a.get("Description") or ""):
            virtual.append(a)
            continue
        r = Radio(name=a.get("Name") or "", windows_says=a.get("Description") or "", status=a.get("Status") or "",
                  mac=a.get("Mac") or "", pnp=pnp, driver=a.get("Driver") or "",
                  driver_date=(a.get("DriverDate") or "")[:10], driver_provider=a.get("DriverProvider") or "")
        physical[pnp.upper()] = identify(r)
    for v in virtual:
        parent = (v.get("Parent") or "").upper()
        if parent in physical:
            physical[parent].virtual_children.append(v.get("Name") or "")
            physical[parent].carries_hotspot = True
    return list(physical.values())


def parse_netsh_drivers(text: str) -> dict[str, dict]:
    """Per interface: hosted network support, radio types, driver date, bands the driver claims."""
    out: dict[str, dict] = {}
    cur = None
    for line in text.splitlines():
        s = line.strip()
        m = re.match(r"Interface name:\s*(.+)$", s)
        if m:
            cur = m.group(1).strip()
            out[cur] = {"bands": []}
            continue
        if cur is None:
            continue
        for key, label in (("hosted", "Hosted network supported"), ("radio_types", "Radio types supported"),
                           ("date", "Date"), ("driver", "Driver"), ("provider", "Provider")):
            if s.startswith(label):
                out[cur][key] = s.split(":", 1)[1].strip()
        m = re.match(r"(2\.4|5|6) GHz", s)
        if m:
            out[cur]["bands"].append(m.group(1) + " GHz")
    return out


def parse_netsh_interfaces(text: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    cur = None
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("Name") and ":" in s and not s.startswith("Network"):
            cur = s.split(":", 1)[1].strip()
            out[cur] = {}
            continue
        if cur is None or ":" not in s:
            continue
        k, v = s.split(":", 1)
        out[cur][k.strip()] = v.strip()
    return out


def parse_netsh_networks(text: str) -> list[dict]:
    """[{ssid, bssid, signal, radio, band, channel}] for one interface's scan."""
    nets: list[dict] = []
    ssid = None
    cur = None
    auth = ""
    for line in text.splitlines():
        s = line.strip()
        m = re.match(r"SSID \d+\s*:\s*(.*)$", s)
        if m:
            ssid = m.group(1).strip() or "(hidden)"
            cur, auth = None, ""             # the lines that follow belong to THIS network, not the last BSSID read
            continue
        m = re.match(r"BSSID \d+\s*:\s*(.+)$", s)
        if m:
            cur = {"ssid": ssid, "bssid": m.group(1).strip(), "signal": 0, "radio": "", "band": "", "channel": 0,
                   "auth": auth}
            nets.append(cur)
            continue
        if ":" not in s:
            continue
        # the key is matched WHOLE: a Wi-Fi 7 hub's "Bss Load" block prints "Channel Utilization: 2 (0 %)", which a
        # startswith("Channel") read as channel 20 (2026-10-22, a network whose name held punctuation)
        key, val = (x.strip() for x in s.split(":", 1))
        if key == "Authentication":
            auth = val
            continue
        if cur is None:
            continue
        if key == "Signal":
            cur["signal"] = int(re.sub(r"\D", "", val) or 0)
        elif key == "Radio type":
            cur["radio"] = val
        elif key == "Band":
            cur["band"] = val
        elif key == "Channel":
            cur["channel"] = int(re.sub(r"\D", "", val) or 0)
    return nets


def scan_summary(nets: list[dict]) -> dict:
    ssids = {n["ssid"] for n in nets}
    by_band: dict[str, int] = {}
    chans: dict[int, int] = {}
    for n in nets:
        by_band[n["band"]] = by_band.get(n["band"], 0) + 1
        chans[n["channel"]] = chans.get(n["channel"], 0) + 1
    strongest = sorted(nets, key=lambda n: -n["signal"])[:3]
    weakest = sorted(nets, key=lambda n: n["signal"])[:3]
    return {"networks": len(ssids), "access_points": len(nets), "by_band": by_band,
            "busiest_channels": sorted(chans.items(), key=lambda kv: -kv[1])[:3],
            "strongest": strongest, "weakest": weakest}


def enrich_from_netsh(radios: list[Radio], drivers: dict, interfaces: dict) -> None:
    for r in radios:
        d = drivers.get(r.name, {})
        r.hotspot_capable = d.get("hosted", "")
        r.driver_claims_bands = " + ".join(d.get("bands", []))
        i = interfaces.get(r.name, {})
        if i.get("State") == "connected":
            r.link = (f"{i.get('SSID', '?')}, {i.get('Band', '?')} channel {i.get('Channel', '?')}, {i.get('Radio type', '?')}, "
                      f"signal {i.get('Signal', '?')}, tx {i.get('Transmit rate (Mbps)', '?')} / rx {i.get('Receive rate (Mbps)', '?')} Mbit/s")
        elif i:
            r.link = i.get("State", "")


# ---------------------------------------------------------------- the verdict

def verdict(radios: list[Radio]) -> tuple[str, list[str], int]:
    """(VERDICT line, NEXT lines, exit code)."""
    up = [r for r in radios if r.status == "Up"]
    off = [r for r in radios if r.status in ("Disabled", "Not Present")]
    carrier = [r for r in radios if r.carries_hotspot]
    long_range = [r for r in radios if "long range" in r.product_kind]
    builtin = [r for r in radios if r.product_kind == "built-in"]
    nxt: list[str] = []
    if not radios:
        return "NO WIFI RADIO FOUND", ["plug one in, or check Device Manager"], 2
    if carrier:
        c = carrier[0]
        v = f"THE HOTSPOT RUNS ON {c.name}: {c.identity()}"
        if "long range" in c.product_kind:
            v += " (the long-range radio)"
    elif up:
        v = f"UP: {', '.join(f'{r.name} = {r.identity()}' for r in up)}; no hotspot adapter yet (none made until the net starts)"
    else:
        v = "NO WIFI RADIO IS UP"
    for r in radios:
        if r.identity_confidence == "driver only":
            nxt.append(f"{r.name}: unknown radio ({r.windows_says}, {r.bus} {r.hw_id}, MAC {r.mac}); add it to the tables once identified")
        if r.bands and r.driver_claims_bands and "5 GHz" in r.driver_claims_bands and "5 GHz" not in r.bands:
            nxt.append(f"{r.name}: the generic driver claims 5 GHz; the {r.chipset} has no 5 GHz radio. Believe the chip.")
        if r.driver_provider == "Microsoft" and r.bus == "USB" and r.driver_date and r.driver_date < "2015":
            nxt.append(f"{r.name}: running on Windows' generic {r.driver} driver dated {r.driver_date}; the maker's driver is newer, but the generic one is what works without an installer")
    if long_range and builtin:
        lr, bi = long_range[0], builtin[0]
        if bi.status == "Up" and not lr.carries_hotspot and lr.status == "Up":
            nxt.append(f"both radios are up; Windows chose its own. For range: python wifiradios.py prefer \"{lr.name}\"  (switches {bi.name} off until restore)")
        if bi.status == "Disabled" and lr.carries_hotspot:
            nxt.append(f"{bi.name} ({bi.identity()}) is switched off, which is why the hotspot sits on the long-range radio. python wifiradios.py restore  puts it back when the net is over")
    code = 0 if up else 2
    return v, nxt, code


# ---------------------------------------------------------------- commands

def check(as_json: bool) -> int:
    adapters = read_adapters()
    radios = build_radios(adapters)
    drivers = parse_netsh_drivers(netsh("show", "drivers"))
    interfaces = parse_netsh_interfaces(netsh("show", "interfaces"))
    enrich_from_netsh(radios, drivers, interfaces)
    v, nxt, code = verdict(radios)
    if as_json:
        print(json.dumps({"radios": [asdict(r) for r in radios], "verdict": v, "next": nxt, "exit": code}, indent=2))
        return code
    print(f"wifiradios {VERSION}\n")
    for r in radios:
        print(f"{r.name}  [{r.status}]")
        print(f"  Windows says      {r.windows_says}")
        print(f"  it is             {r.identity()}  ({r.identity_confidence})")
        if r.product_note:
            print(f"                    {r.product_note}")
        if r.chipset:
            print(f"  radio             {r.bands}, {r.streams} streams; {r.chip_note}")
        print(f"  maker (MAC)       {r.maker or 'unknown OUI'}  {r.mac}")
        print(f"  bus / id          {r.bus} {r.hw_id}")
        print(f"  driver            {r.driver} {r.driver_date} ({r.driver_provider})")
        if r.hotspot_capable:
            print(f"  can make hotspot  {r.hotspot_capable}; driver claims bands: {r.driver_claims_bands or '?'}")
        if r.link:
            print(f"  now               {r.link}")
        if r.carries_hotspot:
            print(f"  HOTSPOT           carried by this radio ({', '.join(r.virtual_children)})")
        print()
    print("VERDICT  " + v)
    for n in nxt:
        print("NEXT     " + n)
    return code


def scan(as_json: bool) -> int:
    adapters = read_adapters()
    radios = [r for r in build_radios(adapters) if r.status == "Up"]
    if not radios:
        print("no wifi radio is up to scan with")
        return 2
    report = {"rescan": rescan()}
    for r in radios:
        nets = parse_netsh_networks(netsh("show", "networks", "mode=bssid", f"interface={r.name}"))
        report[r.name] = {"identity": r.identity(), "summary": scan_summary(nets), "all": nets}
    if as_json:
        print(json.dumps(report, indent=2))
        return 0
    print(report["rescan"])
    for name, rep in report.items():
        if name == "rescan":
            continue
        s = rep["summary"]
        print(f"{name}  ({rep['identity']})")
        print(f"  hears {s['networks']} networks, {s['access_points']} access points; by band {s['by_band']}")
        print(f"  busiest channels  {', '.join(f'{c} ({n})' for c, n in s['busiest_channels'])}")
        print("  strongest         " + "; ".join(f"{n['ssid']} {n['signal']}% ch{n['channel']}" for n in s["strongest"]))
        print("  faintest          " + "; ".join(f"{n['ssid']} {n['signal']}% ch{n['channel']}" for n in s["weakest"]))
        print()
    return 0


def prefer(name: str) -> int:
    adapters = read_adapters()
    radios = build_radios(adapters)
    keep = [r for r in radios if r.name == name]
    if not keep:
        print(f"no wifi radio called {name!r}; radios: {', '.join(r.name for r in radios)}")
        return 2
    others = [r.name for r in radios if r.name != name and r.status != "Not Present"]
    if not others:
        print(f"{name} is the only wifi radio; nothing to switch off")
        return 0
    cmd = "; ".join(f"Disable-NetAdapter -Name '{o}' -Confirm:$false" for o in others)
    print(f"About to switch OFF {', '.join(others)} so Windows' hotspot lands on {name} ({keep[0].identity()}).")
    print("Command (one admin window opens for it):\n  " + cmd)
    print("Back with: python wifiradios.py restore")
    plans = {o: [f"Disable-NetAdapter -Name '{o}' -Confirm:$false"] for o in others}
    rc, log = run_elevated(switch_script(plans, False))
    print("\n".join(l for l in log.splitlines() if "WIFIRADIOS:" in l) or log[-300:])
    return 0 if rc == 0 and "WIFIRADIOS: FAILED" not in log else 3


def restore() -> int:
    """Every wifi radio back on: the same path as enable (2026-10-22: restore used Enable-NetAdapter only and so
    reported a device-disabled AX201 - status "Not Present", CM_PROB_DISABLED - as already on)."""
    return enable(None)


# ---------------------------------------------------------------- switching radios on and off (Windows)
# Radios are switched on and off the same way on Linux and on
# windows". The AX201 had been disabled IN DEVICE MANAGER for the antenna measurements: Get-NetAdapter then shows it
# as "Not Present", and only Enable-PnpDevice brings it back; a radio disabled as an adapter ("Disabled") comes back
# with Enable-NetAdapter. Admin goes through the elevate kit (one UAC click, transcript, a marker waited for), and
# the result is read back from the machine, never assumed.

ELEVATE = None                               # local/kits/Elevate/elevate.py, found when needed (nothing runs on load)
RESULTS = None                               # <this kit>/results
ON_STATES = ("Up", "Disconnected")           # the radio is on (Disconnected = on, not joined to a network)


def _paths():
    from pathlib import Path as _P
    here = _P(__file__).resolve().parent
    own = here.parent / "Elevate" / "elevate.py"                  # the owner's kit folder; else the one Fieldkit ships
    return (_P(ELEVATE) if ELEVATE else own if own.is_file() else here / "elevate.py",
            _P(RESULTS) if RESULTS else here / "results")


def plan_switch(radio: Radio, on: bool) -> list[str]:
    """The PowerShell lines that switch one radio on or off, chosen by HOW it is off. [] = nothing to do."""
    q = "'" + radio.name.replace("'", "''") + "'"
    pnp = "'" + radio.pnp.replace("'", "''") + "'"
    if on:
        if radio.status in ON_STATES:
            return []
        if radio.status == "Not Present":           # the device itself is disabled (Device Manager)
            return [f"Enable-PnpDevice -InstanceId {pnp} -Confirm:$false"]
        return [f"Enable-NetAdapter -Name {q} -Confirm:$false"]
    if radio.status in ("Disabled", "Not Present"):
        return []
    return [f"Disable-NetAdapter -Name {q} -Confirm:$false"]


def switch_script(lines_by_radio: dict[str, list[str]], on: bool) -> str:
    """The elevated script: each radio's lines, a verdict line per radio, fail closed."""
    out = ["$ErrorActionPreference = 'Stop'"]
    word = "ENABLED" if on else "DISABLED"
    for name, lines in lines_by_radio.items():
        body = "; ".join(lines)
        out.append(f"try {{ {body}; Write-Host 'WIFIRADIOS: {word} {name}' }} catch {{ Write-Host \"WIFIRADIOS: FAILED {name}: $_\" }}")
    return "\n".join(out) + "\n"


def run_elevated(script_text: str, run=fkproc.run, timeout_min: float = 10) -> tuple[int, str]:
    """Write the script, start it through the elevate kit (one UAC prompt), wait for its transcript. -> (rc, log)."""
    import time as _t
    elevate_py, results = _paths()
    results.mkdir(exist_ok=True)
    stamp = _t.strftime("%Y%m%d-%H%M%S")
    sp, log = results / f"switch-{stamp}.ps1", results / f"switch-{stamp}.log"
    sp.write_text(script_text, encoding="utf-8-sig")
    if not elevate_py.is_file():
        return 3, f"the elevate kit is missing ({elevate_py})"
    r = run([sys.executable, str(elevate_py), "run", str(sp), "--log", str(log), "--close"], capture_output=True, text=True)
    if r.returncode != 0:
        return 2, (r.stdout + r.stderr).strip()
    w = run([sys.executable, str(elevate_py), "wait", str(log), "--marker", "ELEVATE: script finished",
             "--timeout", str(timeout_min)], capture_output=True, text=True)
    text = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else (w.stdout or "")
    return (0 if w.returncode == 0 else 3), text


def wait_status(names: list[str], want_on: bool, read=None, seconds: int = 60, sleep=None) -> dict[str, str]:
    """Read the radios again until each named one is on (or off), or the time is up. -> {name: status}."""
    import time as _t
    read = read or (lambda: build_radios(read_adapters()))
    sleep = sleep or _t.sleep
    deadline = _t.time() + seconds
    while True:
        now = {r.name: r.status for r in read()}
        done = all((now.get(n) in ON_STATES) == want_on for n in names)
        if done or _t.time() >= deadline:
            return now
        sleep(3)


def switch(names, on: bool, run=fkproc.run, read=None, sleep=None) -> int:
    radios = read() if read else build_radios(read_adapters())
    if names:
        missing = [n for n in names if n not in {r.name for r in radios}]
        if missing:
            print(f"no wifi radio called {', '.join(missing)}; radios: {', '.join(r.name for r in radios)}")
            return 2
        radios = [r for r in radios if r.name in names]
    plans = {r.name: plan_switch(r, on) for r in radios}
    plans = {n: p for n, p in plans.items() if p}
    if not plans:
        print(f"VERDICT  NOTHING TO DO: {', '.join(f'{r.name} {r.status}' for r in radios)}")
        return 0
    print(f"About to switch {'ON' if on else 'OFF'}: {', '.join(plans)} (one admin prompt: Yes on the UAC dialog)")
    for n, p in plans.items():
        print(f"  {n}: {'; '.join(p)}")
    rc, log = run_elevated(switch_script(plans, on), run=run)
    failed = [l for l in log.splitlines() if "WIFIRADIOS: FAILED" in l]
    for l in failed:
        print("  " + l.strip())
    if rc != 0 and not failed:
        print(f"VERDICT  FAILED: the admin step did not finish ({log[-300:]})")
        return 3
    now = wait_status(list(plans), on, read=read, sleep=sleep)
    bad = [n for n in plans if (now.get(n) in ON_STATES) != on]
    if bad or failed:
        print(f"VERDICT  FAILED: {', '.join(f'{n} is {now.get(n)}' for n in bad) or 'see the lines above'}")
        return 3
    print(f"VERDICT  {'ON' if on else 'OFF'}: " + ", ".join(f"{n} {now[n]}" for n in plans))
    if on:
        print("NEXT     python wifiradios.py join   (a saved network; then: fieldkit kit nettriage check)")
    return 0


def enable(name=None, **kw) -> int:
    return switch([name] if name else None, True, **kw)


def disable(name, **kw) -> int:
    return switch([name], False, **kw)


# ---------------------------------------------------------------- joining a SAVED network (Windows)
# A password is never handled here: only a profile Windows already holds is used; without one, a person joins once
# in Windows' own Wi-Fi menu and Windows keeps the key.

def parse_profiles(text: str) -> list[str]:
    return [m.group(1).strip() for m in re.finditer(r"All User Profile\s*:\s*(.+)", text)]


def choose_profile(saved: list[str], visible: list[dict], want: str | None = None) -> tuple[str | None, str]:
    """-> (profile, why). The named one if saved; else the saved network heard strongest; else None."""
    if want:
        return (want, "named") if want in saved else (None, f"no saved profile called {want!r} (saved: {', '.join(saved) or 'none'})")
    heard = {}
    for n in visible:
        heard[n.get("ssid")] = max(heard.get(n.get("ssid"), 0), int(n.get("signal") or 0))
    cands = sorted((p for p in saved if p in heard), key=lambda p: -heard[p])
    if cands:
        return cands[0], f"saved and heard at {heard[cands[0]]}%"
    return None, ("no saved network is in range" if saved else
                  "no saved Wi-Fi profile on this machine: join once in Windows' Wi-Fi menu (Windows keeps the password)")


def join(radio_name=None, profile=None, run_netsh=None, read=None, sleep=None, seconds=40) -> int:
    import time as _t
    run_netsh = run_netsh or netsh
    radios = [r for r in (read() if read else build_radios(read_adapters())) if r.status in ON_STATES]
    if radio_name:
        radios = [r for r in radios if r.name == radio_name]
    if not radios:
        print("VERDICT  NO RADIO ON: python wifiradios.py enable first")
        return 2
    r = radios[0]
    visible = parse_netsh_networks(run_netsh("show", "networks", "mode=bssid", f"interface={r.name}"))
    prof, why = choose_profile(parse_profiles(run_netsh("show", "profiles")), visible, profile)
    if not prof:
        print(f"VERDICT  NOT JOINED: {why}")
        return 2
    print(f"joining {prof!r} on {r.name} ({why})")
    run_netsh("connect", f"name={prof}", f"interface={r.name}")
    sleep = sleep or _t.sleep
    deadline = _t.time() + seconds
    while True:
        st = parse_netsh_interfaces(run_netsh("show", "interfaces")).get(r.name, {})
        if (st.get("State") or "").lower() == "connected":
            print(f"VERDICT  JOINED {prof!r} on {r.name}: signal {st.get('Signal', '?')}")
            print("NEXT     fieldkit kit nettriage check   (internet over this radio, before anything moves the Ethernet cable)")
            return 0
        if _t.time() >= deadline:
            print(f"VERDICT  NOT JOINED: {r.name} is {st.get('State') or 'not connected'} after {seconds} s")
            return 3
        sleep(3)


# ---------------------------------------------------------------- ensure: the whole operation, one command
# Lessons from real use:
# will allow the harness and any SLM to carry out this simple operation". The struggles, each now a step:
#   the radio was off as a DEVICE ("Not Present"), not as an adapter        -> step 1 enables either way
#   the strongest SAVED network was a different router than expected        -> the network is named, never guessed
#   network names may be only punctuation                                   -> names are compared whole, exactly
#   a join from Windows' menu waits for the password with no error           -> step 3 reads the WLAN log and says so
#   "connected" is not "the right router": Windows moved the route itself  -> step 6 checks the default route's
#                                                                              gateway MAC against the expected one
# One VERDICT line and one NEXT line; exit 0 only when every step held.

def norm_mac(m: str) -> str:
    return (m or "").lower().replace("-", ":").strip()


def ensure_decide(f: dict) -> tuple[int, str, str]:
    """facts -> (exit, VERDICT, NEXT). Pure: the order of the checks IS the procedure."""
    ssid, radio = f["ssid"], f.get("radio") or "the wifi radio"
    if f.get("radio_status") not in ON_STATES:
        return 3, f"RADIO OFF: {radio} is {f.get('radio_status')}", f"python wifiradios.py enable {radio} (one UAC click)"
    if not f.get("heard"):
        near = ", ".join(repr(s) for s in (f.get("nearby") or [])[:6]) or "nothing"
        return 2, f"NOT IN RANGE: {ssid!r} is not heard (heard: {near})", "is the router's Wi-Fi on? closer? then run again"
    if not f.get("saved"):
        if f.get("pending_since"):
            return 2, (f"WAITING FOR THE PASSWORD: a join to {ssid!r} started {f['pending_since']} in Windows' Wi-Fi "
                       "menu and has not finished"), "a person types the password there (Windows keeps it); then run again"
        return 2, f"NO SAVED PROFILE for {ssid!r}", ("a person joins it once in Windows' Wi-Fi menu (the password stays "
                                                    "with Windows; this tool never handles one); then run again")
    if f.get("connected_ssid") != ssid:
        return 3, f"NOT CONNECTED to {ssid!r} (the radio is on {f.get('connected_ssid')!r})", "run again; if it repeats: python wifiradios.py join " + radio + f" --profile {ssid!r}"
    if not f.get("internet"):
        return 3, f"NO INTERNET: connected to {ssid!r}, but nothing gets out over it", "fieldkit kit nettriage check (the router's own status)"
    want = norm_mac(f.get("expect_gateway_mac") or "")
    gw_mac = norm_mac(f.get("route_gateway_mac"))
    if gw_mac in ("", "00:00:00:00:00:00") and want:
        return 3, (f"GATEWAY UNKNOWN: the route leaves via {f.get('route_iface')} to {f.get('route_gateway')}, whose "
                   "MAC could not be read (no live neighbor entry)"), "run again; if it repeats: fieldkit kit nettriage check"
    if want and not gw_mac.startswith(want):
        return 3, (f"WRONG ROUTE: internet leaves via {f.get('route_iface')} to {f.get('route_gateway')} "
                   f"({gw_mac or 'unknown MAC'}), not the router {want}*"), \
            f"fieldkit kit nettriage demote {f.get('route_iface')} (admin), or disconnect that network; then run again"
    where = f"{f.get('route_iface')} -> {f.get('route_gateway')} ({gw_mac or '?'})"
    return 0, f"OK: {radio} on {ssid!r}; internet leaves via {where}" + (" = the expected router" if want else ""), "nothing"


PS_ROUTE = r"""
$ErrorActionPreference = 'SilentlyContinue'
$r = Find-NetRoute -RemoteIPAddress 1.1.1.1 | Where-Object { $_.NextHop } | Select-Object -First 1
$o = [ordered]@{ iface = [string]$r.InterfaceAlias; gateway = [string]$r.NextHop; mac = '' }
# the neighbor entry on THE ROUTE'S OWN interface, a live one: after the Ethernet cable moved (2026-10-22) Windows kept
# a stale 00-00-00-00-00-00 entry for the same gateway on Ethernet, and the first entry read was that one
if ($r.NextHop) {
  Test-Connection -ComputerName $r.NextHop -Count 1 -Quiet | Out-Null
  $n = Get-NetNeighbor -IPAddress $r.NextHop -InterfaceIndex $r.InterfaceIndex |
       Where-Object { $_.LinkLayerAddress -and $_.LinkLayerAddress -notmatch '^(00-){5}00$' } | Select-Object -First 1
  $o.mac = [string]$n.LinkLayerAddress
}
$o | ConvertTo-Json
"""

PS_PENDING = r"""
$ErrorActionPreference = 'SilentlyContinue'
Get-WinEvent -LogName 'Microsoft-Windows-WLAN-AutoConfig/Operational' -MaxEvents 200 |
  Where-Object { $_.TimeCreated -gt (Get-Date).AddMinutes(-30) -and $_.Id -in 8000,8001,8002 } |
  ForEach-Object { [ordered]@{ id = $_.Id; at = $_.TimeCreated.ToString('HH:mm:ss');
    ssid = (($_.Message -split "`n" | Where-Object { $_ -match '^\s*SSID:' } | Select-Object -First 1) -replace '^\s*SSID:\s*', '').Trim();
    noprofile = [bool]($_.Message -match 'without a profile') } } | ConvertTo-Json
"""


def pending_join(events: list[dict], ssid: str) -> str | None:
    """The time of a menu join to SSID ("without a profile") with no later success or failure, newest first."""
    for e in events:                                   # Get-WinEvent: newest first
        if e.get("ssid") != ssid:
            continue
        if e.get("id") in (8001, 8002):
            return None
        if e.get("id") == 8000 and e.get("noprofile"):
            return e.get("at")
    return None


def _json(text: str):
    text = (text or "").strip()
    if not text:
        return []
    d = json.loads(text)
    return d if isinstance(d, list) else [d]


def windows_facts(ssid: str, radio_name: str | None, expect_mac: str | None, enable_first: bool = True) -> dict:
    import socket
    radios = build_radios(read_adapters())
    r = next((x for x in radios if x.name == radio_name), None) if radio_name else \
        next((x for x in radios if x.product_kind == "built-in"), radios[0] if radios else None)
    f = {"ssid": ssid, "radio": r.name if r else radio_name, "radio_status": r.status if r else "missing",
         "expect_gateway_mac": expect_mac}
    if r and r.status not in ON_STATES and enable_first:
        print(f"STEP 1  {r.name} is {r.status}: switching it on")
        if enable(r.name) == 0:
            f["radio_status"] = "Disconnected"
    if f["radio_status"] not in ON_STATES:
        return f
    print(f"STEP 1  radio {f['radio']} is on")
    rescan()
    nets = parse_netsh_networks(netsh("show", "networks", "mode=bssid", f"interface={f['radio']}"))
    f["heard"] = [n["bssid"] for n in nets if n["ssid"] == ssid]
    f["nearby"] = sorted({n["ssid"] for n in nets}, key=lambda s: -max(x["signal"] for x in nets if x["ssid"] == s))
    print(f"STEP 2  {ssid!r} heard: {len(f['heard'])} access point(s) {', '.join(f['heard'])}")
    f["saved"] = ssid in parse_profiles(netsh("show", "profiles"))
    if not f["saved"]:
        f["pending_since"] = pending_join(_json(ps(PS_PENDING)), ssid)
        return f
    print(f"STEP 3  a saved profile for {ssid!r} exists")
    st = parse_netsh_interfaces(netsh("show", "interfaces")).get(f["radio"], {})
    if st.get("State") != "connected" or st.get("SSID") != ssid:
        print(f"STEP 4  joining {ssid!r}")
        join(f["radio"], ssid)
        st = parse_netsh_interfaces(netsh("show", "interfaces")).get(f["radio"], {})
    f["connected_ssid"] = st.get("SSID") if st.get("State") == "connected" else None
    print(f"STEP 4  {f['radio']} connected to {f['connected_ssid']!r}")
    try:
        socket.create_connection(("1.1.1.1", 443), timeout=5).close()
        f["internet"] = True
    except OSError:
        f["internet"] = False
    print(f"STEP 5  internet: {'yes' if f['internet'] else 'NO'}")
    route = (_json(ps(PS_ROUTE)) or [{}])[0]
    f.update(route_iface=route.get("iface"), route_gateway=route.get("gateway"), route_gateway_mac=route.get("mac"))
    print(f"STEP 6  default route: {f['route_iface']} -> {f['route_gateway']} ({norm_mac(f['route_gateway_mac'])})")
    return f


def linux_facts(ssid: str, radio_name: str | None, expect_mac: str | None, run=fkproc.run) -> dict:
    import socket
    radios = linux_radios()
    r = next((x for x in radios if x.name == radio_name), radios[0] if radios else None)
    f = {"ssid": ssid, "radio": r.name if r else radio_name, "radio_status": r.status if r else "missing",
         "expect_gateway_mac": expect_mac}
    if r and r.status not in ON_STATES and r.status != "Hard blocked":
        print(f"STEP 1  {r.name} is {r.status}: switching it on")
        if linux_switch([r.name], True, run=run) == 0:
            f["radio_status"] = "Disconnected"
    if f["radio_status"] not in ON_STATES:
        return f
    out = lambda a: run(a, capture_output=True, text=True).stdout
    rows = [nmcli_fields(l) for l in out(["nmcli", "-t", "-f", "SSID,SIGNAL,BSSID", "device", "wifi", "list", "--rescan", "yes"]).splitlines() if l]
    f["heard"] = [x[2] for x in rows if len(x) >= 3 and x[0] == ssid]
    f["nearby"] = [x[0] for x in rows if x]
    conns = [nmcli_fields(l) for l in out(["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show"]).splitlines() if l]
    f["saved"] = any(c[0] == ssid and len(c) > 1 and c[1] == "802-11-wireless" for c in conns)
    if not f["saved"]:
        return f
    act = [nmcli_fields(l) for l in out(["nmcli", "-t", "-f", "NAME,DEVICE", "connection", "show", "--active"]).splitlines() if l]
    if not any(a[0] == ssid for a in act):
        linux_join(f["radio"], ssid, run=run)
        act = [nmcli_fields(l) for l in out(["nmcli", "-t", "-f", "NAME,DEVICE", "connection", "show", "--active"]).splitlines() if l]
    f["connected_ssid"] = ssid if any(a[0] == ssid for a in act) else None
    try:
        socket.create_connection(("1.1.1.1", 443), timeout=5).close()
        f["internet"] = True
    except OSError:
        f["internet"] = False
    m = re.search(r"via (\S+) dev (\S+)", out(["ip", "route", "get", "1.1.1.1"]))
    if m:
        f["route_gateway"], f["route_iface"] = m.group(1), m.group(2)
        n = re.search(r"lladdr (\S+)", out(["ip", "neigh", "show", m.group(1)]))
        f["route_gateway_mac"] = n.group(1) if n else ""
    return f


def ensure(ssid: str, radio_name=None, expect_mac=None, as_json=False) -> int:
    f = linux_facts(ssid, radio_name, expect_mac) if sys.platform.startswith("linux") else \
        windows_facts(ssid, radio_name, expect_mac)
    code, v, nxt = ensure_decide(f)
    if as_json:
        print(json.dumps({"facts": f, "verdict": v, "next": nxt, "exit": code}, indent=2))
    print(f"VERDICT  {v}\nNEXT     {nxt}")
    return code


def doctor() -> int:
    import shutil
    if sys.platform == "win32":
        rows = [("powershell", bool(shutil.which("powershell"))), ("netsh", bool(shutil.which("netsh"))),
                ("elevate kit", _paths()[0].is_file())]
    else:
        rows = [(t, bool(shutil.which(t))) for t in ("rfkill", "nmcli", "ip", "pkexec")] + \
               [("/sys/class/net", linux_sys().joinpath("class", "net").is_dir())]
    for n, ok in rows:
        print(f"  [{'ok' if ok else 'MISSING'}] {n}")
    bad = [n for n, ok in rows if not ok]
    print("DOCTOR  " + ("OK" if not bad else "MISSING: " + ", ".join(bad)))
    return 0 if not bad else 2


# ---------------------------------------------------------------- Linux
# Same verbs, the Linux way: radios from /sys/class/net/*/wireless (bus ids from the device's uevent, so the same
# tables identify them), the kill switch from /sys/class/rfkill (soft = software, hard = a physical switch nobody
# but a person can flip), NetworkManager (nmcli) for the radio switch and saved connections. Root only through
# pkexec (one password prompt, the Linux UAC), shown first. Never a password for a network: only
# connections NetworkManager already holds. UNPROVEN on a real Linux box as of 2026-10-22 (tests on a fake sysfs).

def linux_sys():
    import os as _os
    from pathlib import Path as _P
    return _P(_os.environ.get("WIFIRADIOS_SYSFS") or "/sys")


def linux_radios(sysfs=None) -> list[Radio]:
    from pathlib import Path as _P
    root = _P(sysfs) if sysfs else linux_sys()
    out = []
    net = root / "class" / "net"
    rfk = {}
    for k in sorted((root / "class" / "rfkill").glob("rfkill*")) if (root / "class" / "rfkill").is_dir() else []:
        rd = lambda f: (k / f).read_text().strip() if (k / f).is_file() else ""
        if rd("type") == "wlan":
            rfk[rd("name")] = {"idx": k.name.replace("rfkill", ""), "soft": rd("soft") == "1", "hard": rd("hard") == "1"}
    for d in sorted(net.iterdir()) if net.is_dir() else []:
        if not (d / "wireless").is_dir() and not (d / "phy80211").exists():
            continue
        rd = lambda f: (d / f).read_text().strip() if (d / f).is_file() else ""
        uevent = (d / "device" / "uevent").read_text() if (d / "device" / "uevent").is_file() else ""
        pnp = ""
        m = re.search(r"PRODUCT=([0-9a-f]+)/([0-9a-f]+)/", uevent, re.I)
        if m:
            pnp = f"USB\\VID_{int(m.group(1), 16):04X}&PID_{int(m.group(2), 16):04X}"
        m = re.search(r"PCI_ID=([0-9A-F]{4}):([0-9A-F]{4})", uevent, re.I)
        if m:
            pnp = f"PCI\\VEN_{m.group(1).upper()}&DEV_{m.group(2).upper()}"
        drv = re.search(r"DRIVER=(\S+)", uevent)
        phy = (d / "phy80211" / "name").read_text().strip() if (d / "phy80211" / "name").is_file() else ""
        kill = rfk.get(phy, {})
        state = rd("operstate")
        status = ("Hard blocked" if kill.get("hard") else "Disabled" if kill.get("soft") else
                  "Up" if state == "up" else "Disconnected" if state in ("dormant", "down", "unknown") else state)
        r = Radio(name=d.name, windows_says=d.name, status=status, mac=rd("address").upper().replace(":", "-"),
                  pnp=pnp, driver=drv.group(1) if drv else "", driver_date="", driver_provider="linux")
        r.rfkill = kill.get("idx", "")
        out.append(identify(r))
    return out


def linux_plan(radio: Radio, on: bool) -> tuple[list[list[str]], str]:
    """-> (commands, refusal). Unblock / block the kill switch, then NetworkManager's radio switch."""
    if on and radio.status == "Hard blocked":
        return [], f"{radio.name}: the HARDWARE switch is off (rfkill hard block): only a person can flip it"
    if on:
        cmds = [["rfkill", "unblock", radio.rfkill]] if radio.rfkill and radio.status == "Disabled" else []
        return cmds + [["nmcli", "radio", "wifi", "on"]], ""
    return [["nmcli", "device", "disconnect", radio.name], ["rfkill", "block", radio.rfkill or "wifi"]], ""


def linux_switch(names, on: bool, run=fkproc.run, radios=None) -> int:
    radios = radios if radios is not None else linux_radios()
    if names:
        radios = [r for r in radios if r.name in names]
    if not radios:
        print("VERDICT  NO WIFI RADIO FOUND")
        return 2
    for r in radios:
        cmds, refusal = linux_plan(r, on)
        if refusal:
            print(f"VERDICT  REFUSED: {refusal}")
            return 2
        for c in cmds:
            res = run(c, capture_output=True, text=True)
            if res.returncode != 0 and ("not permitted" in (res.stderr or "").lower() or "denied" in (res.stderr or "").lower()):
                print(f"  {' '.join(c)}: needs root; asking once through pkexec")
                res = run(["pkexec", *c], capture_output=True, text=True)
            if res.returncode != 0:
                print(f"VERDICT  FAILED: {' '.join(c)}: {(res.stderr or res.stdout).strip()[:200]}")
                return 3
    print(f"VERDICT  {'ON' if on else 'OFF'}: {', '.join(r.name for r in radios)}")
    return 0


def nmcli_fields(line: str) -> list[str]:
    """One `nmcli -t` line -> its fields. nmcli escapes ':' as '\\:' and '\\' as '\\\\' inside a value, so a
    network called "a:b" arrives as "a\\:b" (network names may be made of
    punctuation; a plain split(':') cut them into pieces)."""
    out, cur, i = [], [], 0
    while i < len(line):
        c = line[i]
        if c == "\\" and i + 1 < len(line):
            cur.append(line[i + 1])
            i += 2
            continue
        if c == ":":
            out.append("".join(cur))
            cur = []
        else:
            cur.append(c)
        i += 1
    out.append("".join(cur))
    return out


def linux_join(radio_name=None, profile=None, run=fkproc.run) -> int:
    rows = [nmcli_fields(l) for l in run(["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show"],
                                         capture_output=True, text=True).stdout.splitlines() if l]
    saved = [r[0] for r in rows if len(r) >= 2 and r[1] == "802-11-wireless"]
    visible = []
    for l in run(["nmcli", "-t", "-f", "SSID,SIGNAL", "device", "wifi", "list"], capture_output=True, text=True).stdout.splitlines():
        f = nmcli_fields(l) if l else []
        if len(f) >= 2:
            visible.append({"ssid": f[0], "signal": int(f[1]) if f[1].isdigit() else 0})
    prof, why = choose_profile(saved, visible, profile)
    if not prof:
        print(f"VERDICT  NOT JOINED: {why.replace('Windows', 'NetworkManager')}")
        return 2
    args = ["nmcli", "connection", "up", prof] + (["ifname", radio_name] if radio_name else [])
    res = run(args, capture_output=True, text=True)
    if res.returncode != 0:
        print(f"VERDICT  NOT JOINED: {(res.stderr or res.stdout).strip()[:200]}")
        return 3
    print(f"VERDICT  JOINED {prof!r} ({why})\nNEXT     fieldkit kit nettriage check")
    return 0


def linux_check(as_json: bool) -> int:
    radios = linux_radios()
    if as_json:
        print(json.dumps({"radios": [asdict(r) for r in radios]}, indent=2))
    for r in radios:
        print(f"{r.name}  [{r.status}]  {r.identity()}  driver {r.driver}  MAC {r.mac}  rfkill {r.rfkill or '-'}")
    up = [r for r in radios if r.status in ON_STATES]
    print("VERDICT  " + (f"ON: {', '.join(r.name for r in up)}" if up else "NO WIFI RADIO IS UP" if radios else "NO WIFI RADIO FOUND"))
    return 0 if up else 2


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", nargs="?", default="check",
                    choices=["check", "scan", "prefer", "restore", "enable", "disable", "join", "doctor", "ensure"])
    ap.add_argument("name", nargs="?", help="the radio (Windows' name, e.g. \"Wi-Fi 2\"; Linux: wlan0)")
    ap.add_argument("--profile", help="join: the saved network to join (default: the saved one heard strongest)")
    ap.add_argument("--ssid", help="ensure: the network, by its exact name")
    ap.add_argument("--expect-gateway-mac", help="ensure: the router's MAC (or its first bytes) the internet must leave through")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--version", action="version", version=VERSION)
    a = ap.parse_args(argv)
    if a.command == "doctor":
        return doctor()
    if a.command == "ensure":
        if not a.ssid:
            print("ensure needs --ssid NAME (exact; quote punctuation: --ssid \":(\")")
            return 2
        return ensure(a.ssid, a.name, a.expect_gateway_mac, a.json)
    if sys.platform.startswith("linux"):
        if a.command == "check":
            return linux_check(a.json)
        if a.command in ("enable", "restore"):
            return linux_switch([a.name] if a.name else None, True)
        if a.command == "disable":
            return linux_switch([a.name], False) if a.name else 2
        if a.command == "join":
            return linux_join(a.name, a.profile)
        print(f"{a.command}: Windows only (the hotspot carrier and netsh scan); on Linux: check, enable, disable, join")
        return 3
    if sys.platform != "win32":
        print("wifiradios runs on Windows and Linux; not this platform")
        return 3
    try:
        if a.command == "check":
            return check(a.json)
        if a.command == "scan":
            return scan(a.json)
        if a.command == "prefer":
            if not a.name:
                print("prefer needs the radio's name, e.g. prefer \"Wi-Fi 2\"")
                return 2
            return prefer(a.name)
        if a.command == "enable":
            return enable(a.name)
        if a.command == "disable":
            if not a.name:
                print("disable needs the radio's name")
                return 2
            return disable(a.name)
        if a.command == "join":
            return join(a.name, a.profile)
        return restore()
    except FileNotFoundError as e:
        print(f"cannot run: {e}")
        return 3


if __name__ == "__main__":
    sys.exit(main())
