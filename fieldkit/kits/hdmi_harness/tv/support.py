"""Samsung support helpers: latest firmware from samsung.com, the TV's version,
and a ready-to-send report for the Samsung Call Centre."""

import os
import re
import time

import requests

from .. import REPORT_DIR
from . import samsung

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/140", "Accept-Language": "en-GB"}
REGION_BY_SUFFIX = {"XXU": "uk", "XXN": "nl", "XZG": "de", "XZT": "it", "XXC": "es", "XZF": "fr", "XXH": "hu"}


def region_for(model):
    for suf, reg in REGION_BY_SUFFIX.items():
        if model.upper().endswith(suf):
            return reg
    return "uk"


def latest_firmware(model):
    """{'version','date','file','url','size_mb'} of the newest USB firmware on samsung.com."""
    url = f"https://www.samsung.com/{region_for(model)}/support/model/{model}/"
    t = requests.get(url, timeout=25, headers=UA).text
    best = None
    for m in re.finditer(r'\{"description":"Upgrade File\(USB type\)[^{}]*?"fileName":"([^"]+)"[^{}]*?'
                         r'"fileModifiedDate":"([^"]+)"[^{}]*?"fileVersion":"([^"]+)"[^{}]*?"fileSize":"([^"]+)"'
                         r'[^{}]*?"downloadUrl":"([^"]+)"', t):
        f, date, ver, size, dl = m.groups()
        if best is None or float(ver) > float(best["version"]):
            best = {"file": f, "date": date, "version": ver, "size_mb": size, "url": dl, "page": url}
    if not best:
        # layout without downloadUrl after the size
        m = re.search(r'"fileName":"(T-[A-Z]+\.zip)","fileModifiedDate":"([^"]+)".*?"fileVersion":"([^"]+)",'
                      r'"fileSize":"([^"]+)"', t)
        if m:
            best = {"file": m.group(1), "date": m.group(2), "version": m.group(3), "size_mb": m.group(4),
                    "url": None, "page": url}
    return best


def tv_software():
    """TV firmware as last reported (the API says 'Unknown'; Self Diagnosis / Software Update screens show it)."""
    return samsung.load_state().get("software_version")


def compare(tv_ver, latest):
    """'up-to-date' | 'update-available' | 'unknown'. Versions like T-NKLBDEUC-1720.7 vs 1720.7."""
    if not tv_ver or not latest:
        return "unknown"
    m = re.search(r"(\d{4}\.\d)", tv_ver)
    if not m:
        return "unknown"
    return "up-to-date" if float(m.group(1)) >= float(latest["version"]) else "update-available"


def support_report(evidence, path=None):
    """Plain-text report for the Samsung Call Centre (English, what they ask for).
    'Already done' lists only steps recorded in state (tv done <step>), never assumed ones."""
    st = samsung.load_state()
    done = ["Reset Network", "Software Update (TV says up to date)"] + st.get("steps_done", [])
    lines = [
        "SAMSUNG TV - WI-FI FAULT REPORT",
        f"Date: {time.strftime('%Y-%m-%d %H:%M')}",
        "",
        f"Model code:       {st.get('model', '?')}",
        f"Software version: {st.get('software_version', '?')}",
        f"Serial number:    {st.get('serial', '?')}",
        f"Wi-Fi Direct MAC: {st.get('p2p_mac', '?')}",
        "",
        "Symptom: the TV lists NO wireless networks at all (several visible 2.4 GHz WPA2 networks within 1-2 m,",
        "incl. a laptop hotspot). It only offers WPS / Add network. Wired LAN works normally.",
        "Self Diagnosis result: \"We've found a problem. Please contact the Samsung Call Centre.\"",
        "",
        "Already done: " + ", ".join(dict.fromkeys(done)) + ".",
        "",
        "Measurements (from a PC next to the TV):",
    ] + [f"  - {e}" for e in evidence] + [
        "",
        "Request: repair/replacement of the Wi-Fi/Bluetooth module (or main board) under warranty/service.",
    ]
    path = path or os.path.join(REPORT_DIR, f"{time.strftime('%Y%m%d_%H%M')}_samsung_wifi_fault_report.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return path, "\n".join(lines)
