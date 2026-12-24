"""The one Desktop button: 'Connect TV'.

Connects the laptop to the TV over HDMI in EXTEND, fixing whatever is in the way
(stuck NVIDIA driver, TV still booting, wrong topology), makes sure the background
agent is installed and running, checks the picture stays, runs the quick health
tests into a report - and closes by itself when all is well.
"""

import threading
import time
import tkinter as tk

from .. import agent, config, fix, hwtests, install, report
from ..win import ccd, system
from .wizard import ACCENT, BAD, BG, DIM, FG, OK, dpi_aware

T = {
    "title": "Connect TV",
    "start": "Connecting the laptop to the TV…",
    "wait_tv": "Waiting for the TV on the HDMI cable…\nCheck: the TV is on and the HDMI cable is plugged in.",
    "booting": "The TV is starting up… waiting a little longer.",
    "fixing": "Repairing the link (restarting the graphics driver)…",
    "checking": "Checking the picture stays on the TV…",
    "agent": "Checking automatic reconnection is running…",
    "tests": "Running the safety checks…",
    "ok": "✓  Done. The TV is connected.",
    "ok_sub": "Extended screen, {w}x{h}, {hz} Hz.  This window closes by itself.",
    "no_tv": "I cannot see the TV on the HDMI cable.",
    "no_tv_sub": "1. Switch the TV on.\n2. Check the HDMI cable at both ends.\n3. Press \"Try again\".",
    "fail": "It did not work this time.",
    "fail_sub": "Unplug the HDMI cable from the laptop, wait 5 seconds, plug it back in and press \"Try again\".",
    "retry": "Try again", "close": "Close",
}


class Connect:
    def __init__(self):
        dpi_aware()
        self.root = tk.Tk()
        self.root.title(T["title"])
        self.root.configure(bg=BG)
        self.root.geometry("760x380+120+120")
        self.root.attributes("-topmost", True)
        self.head = tk.Label(self.root, text=T["start"], fg=FG, bg=BG, font=("Segoe UI", 22, "bold"),
                             wraplength=700, justify="center")
        self.head.pack(pady=(50, 16))
        self.sub = tk.Label(self.root, text="", fg=DIM, bg=BG, font=("Segoe UI", 15), wraplength=700,
                            justify="center")
        self.sub.pack(pady=8)
        self.bar = tk.Frame(self.root, bg=BG)
        self.bar.pack(side="bottom", pady=26)
        self.retry_btn = tk.Button(self.bar, text=T["retry"], font=("Segoe UI", 16, "bold"), bg=ACCENT,
                                   fg="#08131F", relief="flat", padx=30, pady=8, command=self.start)
        tk.Button(self.bar, text=T["close"], font=("Segoe UI", 13), bg="#2A323C", fg=FG, relief="flat",
                  padx=20, pady=8, command=self.root.destroy).pack(side="right", padx=8)
        self.root.after(200, self.start)

    def say(self, head, sub="", color=FG):
        self.root.after(0, lambda: (self.head.configure(text=head, fg=color), self.sub.configure(text=sub)))

    def start(self):
        self.retry_btn.pack_forget()
        threading.Thread(target=self.work, daemon=True).start()

    def done(self, ok):
        def ui():
            if ok:
                self.root.after(5000, self.root.destroy)
            else:
                self.retry_btn.pack(side="left", padx=8)
        self.root.after(0, ui)

    def work(self):
        cfg = config.load()
        agent.pause(180)
        try:
            ok = self._connect(cfg)
        except Exception as ex:
            ok = False
            fix.run_log(f"connect crashed: {ex!r}")
            self.say(T["fail"], T["fail_sub"], BAD)
        finally:
            agent.resume()
        self.done(ok)

    def _connect(self, cfg):
        log = fix.run_log
        log("=== one-click connect ===")
        self.say(T["start"])
        if not system.wait_until(lambda: ccd.status()[0], 3):
            self.say(T["wait_tv"])
            if not system.wait_until(lambda: ccd.status()[0], 60, 1):
                self.say(T["no_tv"], T["no_tv_sub"], BAD)
                log("no TV on HDMI")
                return False
            self.say(T["booting"])
            time.sleep(8)                         # lesson: a TV that just appeared is still booting
        if not ccd.status()[1]:
            self.say(T["fixing"])
        r = fix.ensure(cfg, log=log, apply_mode=False, manual=True)
        log(f"ensure: {r}")
        if not r["ok"]:
            time.sleep(5)                         # one more round: TV may have been mid-boot
            r = fix.ensure(cfg, log=log, apply_mode=False, manual=True)
            log(f"ensure (2nd): {r}")
        if not r["ok"]:
            self.say(T["fail"], T["fail_sub"], BAD)
            return False
        self.say(T["checking"])
        stable, d = fix.hold(8, cfg["topology"])
        log(f"hold: {d}")
        if not stable:
            r = fix.ensure(cfg, log=log, apply_mode=False, manual=True)
            stable, d = fix.hold(8, cfg["topology"])
            log(f"hold (2nd): {d}")
            if not stable:
                self.say(T["fail"], T["fail_sub"], BAD)
                return False
        self.say(T["agent"])
        install.ensure_installed(log)
        self.say(T["tests"])
        res = hwtests.run("quick", cfg, log=log, only={"H01", "H02", "H04", "H05", "H06"})
        report.save("connect_quick", res)
        s = ccd.tv_signal()
        if not s:                                     # no picture mode to read: not "connected, None x None"
            log("no TV signal could be read")
            self.say(T["fail"], T["fail_sub"], BAD)
            return False
        self.say(T["ok"], T["ok_sub"].format(w=s.get("w"), h=s.get("h"), hz=round(s.get("hz", 0))), OK)
        return True

    def run(self):
        self.root.mainloop()


def main():
    Connect().run()
