"""TV Wi-Fi onboarding orchestration (no GUI - the wizard drives this).

Flow:
  1. picture on the TV (so instructions can be shown on it)
  2. analyse the phone hotspot the laptop uses (hidden? WPA3-only? band?)
  3. TV already reachable? -> skip to pairing
  4. start the laptop hotspot 'TV-Laptop' (visible, WPA2, 2.4 GHz), power saving off
  5. wait for the TV to join (new hotspot client answering the Samsung API)
  6. pair (TV shows 'Allow?'), remember IP/MAC
Each step reports through `emit(step, status, text)`.
"""

import time

from .. import config, fix
from ..win import ccd, hotspot, ics, system, wifi
from . import samsung

STEPS = ["picture", "analyse", "already", "hotspot", "join", "pair"]


class Onboarding:
    def __init__(self, emit=None, wait_minutes=15, mode="wired"):
        self.mode = mode                      # "wired" (network cable) | "wifi" (laptop hotspot)
        self.emit = emit or (lambda step, status, text: print(f"[{status}] {step}: {text}"))
        self.cfg = config.load()
        self.wait_s = wait_minutes * 60
        self.cancelled = False
        self.result = {}

    def _e(self, step, status, text):
        self.emit(step, status, text)

    # ------------------------------------------------------------------
    def step_picture(self):
        if not ccd.status()[0]:
            self._e("picture", "fail", "no_tv_cable")
            return False
        if not ccd.status()[1]:
            fix.ensure(self.cfg, log=lambda *_: None, apply_mode=False)
        ok = ccd.status()[1]
        self._e("picture", "ok" if ok else "fail", "tv_picture_ok" if ok else "tv_picture_fail")
        return ok

    def step_analyse(self):
        conn = wifi.current()
        ssid = conn.get("SSID") if conn else None
        if not ssid:
            self._e("analyse", "warn", "laptop_offline")
            self.result["phone"] = None
            return True
        a = wifi.analyze(ssid, conn)
        self.result["phone"] = a
        self._e("analyse", "warn" if a["findings"] else "ok", a)
        return True

    def step_already(self):
        ip = self.cfg.get("tv_ip") or samsung.load_state().get("ip")
        for cand in filter(None, [ip]):
            try:
                samsung.info(cand, timeout=2)
                self.result["tv_ip"] = cand
                self._e("already", "ok", cand)
                return True
            except Exception:
                pass
        self._e("already", "info", "not_yet")
        return False

    def step_hotspot(self):
        if system.is_admin() and hotspot.power_saving():
            try:
                hotspot.disable_power_saving()
            except OSError:
                pass
        r = hotspot.start()
        if r.get("state") != "On" and system.is_admin():
            ics.disable()                  # a manual cable-sharing setup blocks the Mobile Hotspot
            r = hotspot.start()
        ok = r.get("ok") and r.get("state") == "On"
        ssid, pw = hotspot.credentials()
        self.result.update({"ssid": ssid, "password": pw, "hotspot": r})
        self._e("hotspot", "ok" if ok else "fail",
                {"ssid": ssid, "password": pw} if ok else (r.get("error") or r.get("start_message") or "?"))
        return ok

    def _found_tv(self, ip, mac=None):
        try:
            d = samsung.info(ip, timeout=2)
        except Exception:
            return False
        dev = d.get("device", {})
        samsung.save_state({"ip": ip, "mac": dev.get("wifiMac") or mac,
                            "model": dev.get("modelName"), "name": dev.get("name")})
        self.cfg["tv_ip"] = ip
        self.cfg["tv_link"] = self.mode
        if self.mode == "wifi":
            self.cfg["hotspot_for_tv"] = True     # agent keeps this network up from now on
        config.save(self.cfg)
        self.result.update({"tv_ip": ip, "tv_model": dev.get("modelName")})
        self._e("join", "ok", {"ip": ip, "model": dev.get("modelName")})
        return True

    # ---------------- wired (network cable): nothing to do on the TV
    def step_share(self):
        if hotspot.status().get("state") == "On":
            hotspot.stop()                 # ICS serves one private network at a time
        r = ics.enable()
        self._e("hotspot", "ok" if r.get("ok") else "fail",
                {"wired": True} if r.get("ok") else r.get("error", "?"))
        return bool(r.get("ok"))

    def step_join_wired(self):
        import concurrent.futures as cf
        end = time.time() + self.wait_s
        while time.time() < end and not self.cancelled:
            eth, st = ics.ethernet_adapter()
            self._e("join", "wait", {"clients": 1 if st == "Up" else 0, "left_s": int(end - time.time()),
                                     "cable": st == "Up"})
            if st == "Up":
                ips = ics.wired_neighbours() or [f"{ics.SUBNET}{i}" for i in range(2, 255)]
                with cf.ThreadPoolExecutor(64) as ex:
                    hits = [ip for ip, ok in ex.map(lambda ip: (ip, samsung._port_open(ip, 8001, 0.3)), ips) if ok]
                for ip in hits:
                    if self._found_tv(ip):
                        return True
            time.sleep(4)
        self._e("join", "fail", "timeout" if not self.cancelled else "cancelled")
        return False

    def step_join(self):
        """Wait for a hotspot client that answers the Samsung TV API."""
        end = time.time() + self.wait_s
        checked = {}
        while time.time() < end and not self.cancelled:
            st = hotspot.status()
            if st.get("ok") and st.get("state") != "On":
                # Windows stops the hotspot when the laptop's own Wi-Fi changes network -
                # that is what happened on 2026-09-25. Turn it straight back on.
                r = hotspot.start()
                self._e("hotspot", "ok" if r.get("state") == "On" else "fail",
                        {"ssid": r.get("ssid"), "password": hotspot.credentials()[1], "restarted": True})
                st = r
            clients = st.get("clients") or []
            self._e("join", "wait", {"clients": len(clients), "left_s": int(end - time.time())})
            for c in clients:
                mac = c.get("mac")
                if not mac or checked.get(mac, 0) > time.time():
                    continue
                ip = hotspot.client_ip(mac)
                if not ip:
                    continue
                if self._found_tv(ip, mac):
                    return True
                checked[mac] = time.time() + 10   # not a TV (yet) - re-check later
            time.sleep(3)
        self._e("join", "fail", "timeout" if not self.cancelled else "cancelled")
        return False

    def step_pair(self):
        ip = self.result.get("tv_ip")
        self._e("pair", "wait", ip)
        try:
            ok = samsung.pair(ip)
        except Exception as ex:
            self._e("pair", "fail", repr(ex)[:200])
            return False
        self._e("pair", "ok" if ok else "fail", ip)
        return ok

    # ------------------------------------------------------------------
    def run(self):
        if not self.step_picture():
            return False
        if self.mode == "wifi":
            self.step_analyse()
        else:
            self._e("analyse", "info", "wired_no_phone_check")
        if not self.step_already():
            if self.mode == "wired":
                if not self.step_share() or not self.step_join_wired():
                    return False
            else:
                if not self.step_hotspot() or not self.step_join():
                    return False
        return self.step_pair()
