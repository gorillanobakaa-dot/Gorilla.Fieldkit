"""Samsung Tizen TV client (LAN).

2016+ Samsung TVs run Tizen (not Android - no ADB). Control goes over the
TV's remote-control API: REST info on :8001, WebSocket remote on :8001/:8002
(first connection must be accepted on the TV; the token is stored).

Works only when the TV and the laptop are on the same network.
"""

import concurrent.futures as cf
import ipaddress
import json
import os
import re
import socket
import time

import requests

from .. import STATE_DIR

STATE = os.path.join(STATE_DIR, "tv.json")
TOKEN = os.path.join(STATE_DIR, "tv_token.txt")
APP_NAME = "HDMIHarness"

USEFUL_KEYS = ["KEY_SOURCE", "KEY_HDMI", "KEY_HDMI1", "KEY_HDMI2", "KEY_HDMI3", "KEY_HDMI4",
               "KEY_HOME", "KEY_MENU", "KEY_POWER", "KEY_RETURN", "KEY_ENTER", "KEY_UP",
               "KEY_DOWN", "KEY_LEFT", "KEY_RIGHT", "KEY_VOLUP", "KEY_VOLDOWN", "KEY_MUTE"]


def load_state():
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(d):
    s = load_state()
    s.update(d)
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(s, f, indent=1)


def local_networks():
    """IPv4 /24 networks of the active interfaces."""
    nets = set()
    try:
        import psutil
        for name, addrs in psutil.net_if_addrs().items():
            st = psutil.net_if_stats().get(name)
            if not st or not st.isup:
                continue
            for a in addrs:
                if a.family == socket.AF_INET and not a.address.startswith(("127.", "169.254.")):
                    nets.add(ipaddress.ip_network(f"{a.address}/{a.netmask or '255.255.255.0'}",
                                                  strict=False))
    except Exception:
        pass
    return [n for n in nets if n.num_addresses <= 1024]


def ssdp(timeout=4):
    """Samsung devices answering SSDP: {ip: server-string}."""
    msg = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\n"
           "MX: 2\r\nST: ssdp:all\r\n\r\n").encode()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.settimeout(0.5)
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    found = {}
    try:
        for _ in range(2):
            s.sendto(msg, ("239.255.255.250", 1900))
        end = time.time() + timeout
        while time.time() < end:
            try:
                data, addr = s.recvfrom(65507)
            except socket.timeout:
                continue
            txt = data.decode(errors="ignore")
            if re.search(r"samsung|tizen", txt, re.I):
                srv = re.search(r"(?im)^server:\s*(.*)$", txt)
                found[addr[0]] = srv.group(1).strip() if srv else "samsung"
    finally:
        s.close()
    return found


def _port_open(ip, port, t=0.4):
    s = socket.socket()
    s.settimeout(t)
    try:
        return s.connect_ex((str(ip), port)) == 0
    finally:
        s.close()


def scan(networks=None):
    """IPs with the Samsung remote API port open."""
    hosts = [ip for n in (networks or local_networks()) for ip in n.hosts()]
    with cf.ThreadPoolExecutor(128) as ex:
        res = ex.map(lambda ip: (str(ip), _port_open(ip, 8001)), hosts)
    return [ip for ip, ok in res if ok]


def info(ip, timeout=3):
    """REST device info (model, OS, power state, MAC, resolution...)."""
    r = requests.get(f"http://{ip}:8001/api/v2/", timeout=timeout)
    r.raise_for_status()
    return r.json()


def discover(log=print):
    """Find the TV: cached IP, SSDP, then subnet scan. Returns (ip, info) or (None, reason)."""
    st = load_state()
    tried = []
    if st.get("ip"):
        tried.append(st["ip"])
        try:
            return st["ip"], info(st["ip"])
        except Exception:
            pass
    cands = list(ssdp().keys())
    if not cands:
        nets = local_networks()
        log(f"  TV: SSDP silent, scanning {', '.join(map(str, nets)) or 'no network'} for :8001 ...")
        cands = scan(nets)
    for ip in cands:
        if ip in tried:
            continue
        try:
            d = info(ip)
        except Exception:
            continue
        dev = d.get("device", {})
        save_state({"ip": ip, "mac": dev.get("wifiMac"), "model": dev.get("modelName"),
                    "name": dev.get("name")})
        return ip, d
    return None, "TV not found on the network (is it connected to the same Wi-Fi as the laptop?)"


def _ws(ip):
    from samsungtvws import SamsungTVWS
    return SamsungTVWS(host=ip, port=8002, token_file=TOKEN, name=APP_NAME, timeout=8)


def pair(ip):
    """Open the remote channel without pressing any key: the TV asks
    'Allow HDMIHarness?' once; accepting it stores the token."""
    tv = _ws(ip)
    try:
        tv.open()
    finally:
        tv.close()
    return os.path.isfile(TOKEN)


def send_key(ip, key, times=1):
    """First call shows 'Allow HDMIHarness?' on the TV - accept it once."""
    tv = _ws(ip)
    for _ in range(times):
        tv.send_key(key)
        time.sleep(0.4)
    tv.close()


def upnp_caps(ip):
    """ProductCap from the TV's DLNA renderer: year, Wi-Fi Direct MAC, serial..."""
    try:
        t = requests.get(f"http://{ip}:9197/dmr", timeout=3).text
    except Exception:
        return {}
    m = re.search(r"<sec:ProductCap>([^<]*)<", t)
    caps = {}
    for part in (m.group(1).split(",") if m else []):
        k, _, v = part.partition("=")
        caps[k.strip()] = v.strip() or True
    return caps


def wifi_radio_on_air(ip=None, seconds=20):
    """Is the TV's Wi-Fi chip transmitting? Uses its Wi-Fi Direct (screen mirroring)
    address; answers 'hardware alive' vs 'dead' even when the TV lists no networks."""
    from ..win import p2p
    mac = load_state().get("p2p_mac")
    if not mac and ip:
        mac = upnp_caps(ip).get("ScreenMirroringP2PMAC")
        if mac:
            save_state({"p2p_mac": mac})
    if not mac:
        return None, "Wi-Fi Direct address unknown (TV must be reachable once)"
    ok, d = p2p.is_on_air(mac, seconds)
    return ok, d


def reboot(ip):
    """Hold POWER ~5 s: Samsung TVs restart (re-initialises the Wi-Fi module)."""
    tv = _ws(ip)
    try:
        tv.hold_key("KEY_POWER", 5)
    finally:
        tv.close()


def apps(ip):
    tv = _ws(ip)
    try:
        return tv.app_list()
    finally:
        tv.close()


def open_browser(ip, url):
    tv = _ws(ip)
    try:
        tv.open_browser(url)
    finally:
        tv.close()


def wake_on_lan(mac=None, ip=None):
    """Magic packet (TV must have 'Power On with Mobile' / network standby enabled)."""
    mac = mac or load_state().get("mac")
    if not mac:
        return False, "no MAC known yet - the TV must be found online once first"
    b = bytes.fromhex(mac.replace(":", "").replace("-", ""))
    pkt = b"\xff" * 6 + b * 16
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    for target in {"255.255.255.255", ip} - {None}:
        for port in (9, 7):
            s.sendto(pkt, (target, port))
    s.close()
    return True, f"magic packet sent to {mac}"
