"""Background auto-connect agent.

Why not a Windows service: services run in Session 0 and cannot change the
user's display topology. The agent runs elevated in the user's session
(Task Scheduler, at logon) and reacts to events instead of polling hard:
  * WM_DEVICECHANGE for the monitor device interface (cable in/out, TV on/off)
  * WM_DISPLAYCHANGE (mode/topology changed by Windows, the user or a driver)
  * a slow safety poll (config agent_poll_seconds)
On any event it waits for things to settle (debounce) and runs the repair
engine. Driver restarts are rate-limited by the repair engine.
"""

import os
import time
import traceback

from . import LOG_DIR, STATE_DIR, config, fix
from .win import ccd

LOG = os.path.join(LOG_DIR, "agent.log")
PAUSE = os.path.join(STATE_DIR, "agent.pause")   # contains an expiry epoch; used by the test suite


def pause(seconds):
    with open(PAUSE, "w") as f:
        f.write(str(time.time() + seconds))


def resume():
    try:
        os.remove(PAUSE)
    except OSError:
        pass


def paused():
    try:
        with open(PAUSE) as f:
            return time.time() < float(f.read().strip())
    except (OSError, ValueError):
        return False
GUID_DEVINTERFACE_MONITOR = "{E6F07B5F-EE97-4A90-B076-33F57BF4EAA7}"


def alog(msg):
    try:
        if os.path.isfile(LOG) and os.path.getsize(LOG) > 500_000:
            os.replace(LOG, LOG + ".1")
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}\n")
    except OSError:
        pass


class Agent:
    def __init__(self):
        self.cfg = config.load()
        self.dirty_at = time.time()          # evaluate once at start
        self.last_poll = 0.0
        self.retry_at = 0.0
        self.last_state = None
        self.hwnd = None
        self.connected_since = float("inf")

    # ---------------- window + notifications
    def _create_window(self):
        import win32api
        import win32con
        import win32gui
        import win32gui_struct

        wc = win32gui.WNDCLASS()
        wc.lpszClassName = "HDMIHarnessAgent"
        wc.hInstance = win32api.GetModuleHandle(None)
        wc.lpfnWndProc = self._wndproc
        win32gui.RegisterClass(wc)
        # A real (hidden) top-level window: message-only windows don't get WM_DISPLAYCHANGE
        self.hwnd = win32gui.CreateWindow(wc.lpszClassName, "HDMI Harness Agent", 0, 0, 0, 0, 0,
                                          0, 0, wc.hInstance, None)
        filt = win32gui_struct.PackDEV_BROADCAST_DEVICEINTERFACE(GUID_DEVINTERFACE_MONITOR)
        win32gui.RegisterDeviceNotification(self.hwnd, filt, win32con.DEVICE_NOTIFY_WINDOW_HANDLE)

    def _wndproc(self, hwnd, msg, wp, lp):
        import win32con
        import win32gui
        if msg == win32con.WM_DEVICECHANGE:
            if wp in (0x8000, 0x8004, 0x0007):   # arrival, removal, devnodes changed
                self._event({0x8000: "monitor arrived", 0x8004: "monitor removed"}.get(wp, "devices changed"))
            return True
        if msg == win32con.WM_DISPLAYCHANGE:
            self._event("display change")
            return 0
        return win32gui.DefWindowProc(hwnd, msg, wp, lp)

    def _event(self, what):
        alog(f"event: {what}")
        self.dirty_at = time.time() + 2.0      # debounce: let Windows finish

    # ---------------- logic
    def _state(self):
        c, a = ccd.status()
        return (c, a, ccd.topology() if a else None)

    def keep_hotspot(self):
        """While the TV is on HDMI and it once joined TV-Laptop, keep the hotspot on
        (Windows drops it whenever the laptop switches Wi-Fi networks)."""
        if not self.cfg.get("hotspot_for_tv") or time.time() < getattr(self, "hs_next", 0):
            return
        # 15 s: the laptop hops between the two phone networks and Windows drops the
        # hotspot on every hop - the TV must never look at a list without TV-Laptop for long
        self.hs_next = time.time() + 15
        from .win import hotspot
        st = hotspot.status()
        if st.get("ok") and st.get("state") != "On":
            r = hotspot.start()
            alog(f"hotspot was {st.get('state')} -> start: {r.get('state')} {r.get('error') or ''}")

    def cable_cleanup(self):
        """Network cable is optional: sharing is only switched ON by a person (wizard/menu).
        When the cable is gone, put the Ethernet port back to normal so the laptop works
        on an ordinary wired network later (ICS would pin it to 192.168.137.1)."""
        if time.time() < getattr(self, "eth_next", 0):
            return
        self.eth_next = time.time() + 60
        from .win import ics
        _, st = ics.ethernet_adapter()
        if st == "Up":
            self.eth_down_since = None
            return
        self.eth_down_since = getattr(self, "eth_down_since", None) or time.time()
        if time.time() - self.eth_down_since < 300:
            return                         # a TV reboot also drops the link - wait 5 min
        s = ics.status()
        if any(c.get("shared") for c in s.get("connections", [])):
            r = ics.disable()
            alog(f"network cable gone for 5 min -> cable sharing switched off: {r.get('ok')}")

    def evaluate(self, reason):
        self.cfg = config.load()   # pick up changes made by the wizard / CLI
        st = self._state()
        if not st[0]:
            self.connected_since = float("inf")
        elif self.connected_since == float("inf"):
            self.connected_since = time.time()
        try:
            self.cable_cleanup()
            if st[0]:
                self.keep_hotspot()
        except Exception as ex:
            alog(f"network-link check failed: {ex!r}")
        if st != self.last_state:
            alog(f"state: connected={st[0]} active={st[1]} topology={st[2]} ({reason})")
            self.last_state = st
        connected, active, topo = st
        if not connected or time.time() < self.retry_at or paused():
            return
        want = self.cfg["topology"]
        need = (not active) or (self.cfg["agent_enforce_topology"] and want != "leave" and topo != want)
        if not need:
            return
        # A TV that is booting / running self-diagnosis flaps its hot-plug line; restarting
        # the GPU driver then only burns the hourly budget (seen 2026-09-25 10:12-10:21).
        steady = time.time() - self.connected_since >= 20
        alog(f"repair: active={active} topology={topo} wanted={want} tv_steady={steady}")
        r = fix.ensure(self.cfg, log=alog, interactive=False, apply_mode=not active, allow_restart=steady)
        alog(f"repair result: {r}")
        if r["ok"] and (want == "leave" or ccd.topology() == want):
            self.retry_at = 0.0
        elif not steady:
            self.retry_at = self.connected_since + 21
            alog("repair incomplete - retry once the TV has been steady for 20 s")
        else:
            self.retry_at = time.time() + 60
            alog("repair incomplete - next attempt in 60 s")
        self.last_state = self._state()

    def run(self):
        import win32event
        import win32gui
        alog(f"agent start (pid {os.getpid()}, config {self.cfg})")
        try:
            self._create_window()
            alog("hot-plug notifications registered")
        except Exception as ex:
            alog(f"notifications unavailable ({ex!r}) - poll only")
        poll = max(2, int(self.cfg["agent_poll_seconds"]))
        while True:
            try:
                if self.hwnd:
                    win32event.MsgWaitForMultipleObjects([], False, 500, win32event.QS_ALLINPUT)
                    win32gui.PumpWaitingMessages()
                else:
                    time.sleep(0.5)
                now = time.time()
                if self.dirty_at and now >= self.dirty_at:
                    self.dirty_at = 0
                    self.evaluate("event")
                elif now - self.last_poll >= poll:
                    self.last_poll = now
                    self.evaluate("poll")
            except Exception:
                alog("error: " + traceback.format_exc(limit=3).replace("\n", " | "))
                time.sleep(5)


def main():
    Agent().run()
