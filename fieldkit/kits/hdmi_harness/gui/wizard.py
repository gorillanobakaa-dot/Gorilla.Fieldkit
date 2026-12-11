"""'Connect the TV to the internet' - calm, one-choice-at-a-time wizard.

Laptop window: two big choices (network cable = nothing to do on the TV, or
Wi-Fi), then a checklist that ticks itself.
TV window:     full screen on the TV (through the HDMI cable) telling the
               person exactly what to do - and what to ignore (WPS, WPA-PSK...).
"""

import ctypes
import queue
import threading
import tkinter as tk

from ..tv.onboard import Onboarding
from ..win import ccd

BG, FG, DIM, OK, WARN, BAD, ACCENT, CARD = ("#101418", "#F2F2F2", "#9AA4AE", "#5CD18A", "#F2C94C",
                                            "#FF7B72", "#6CB6FF", "#1E2630")

T = {
    "title": "Connect the TV to the internet",
    "intro": ("Choose how to connect the TV.\n\n"
              "Nothing can break. You can close this at any time."),
    "wired_btn": "🔌  With a network cable\n(simplest - nothing to do on the TV)",
    "wifi_btn": "📶  Without a cable (Wi-Fi)\n(a password has to be typed with the remote)",
    "close": "Close", "retry": "Try again", "done_btn": "Done",
    "steps": {
        "picture": "The laptop's picture reaches the TV",
        "analyse": "Checking the phone's network",
        "already": "Is the TV already connected?",
        "hotspot": "Preparing the connection on the laptop",
        "join": "Waiting for the TV",
        "pair": "Linking laptop and TV",
    },
    "no_tv_cable": "The laptop cannot see the TV on the HDMI cable. Check: the TV is on, the HDMI cable is plugged in.",
    "tv_picture_ok": "The laptop's picture reaches the TV. Carrying on.",
    "tv_picture_fail": "The TV is on the cable but gets no picture. Use 'Connect the TV now' from the menu.",
    "laptop_offline": "The laptop is not connected to the internet. The TV will be linked, but without internet.",
    "wired_no_phone_check": "With a cable, the phone's settings do not matter.",
    "phone_ok": "The phone's network is fine.",
    "phone_bad": "Why the TV cannot see the phone's network:",
    "not_yet": "Not yet. Carrying on.",
    "share_ok": "The laptop is sharing its internet through the network port.",
    "hotspot_ok": "The network \"{ssid}\" is on.",
    "hotspot_restarted": "The network \"{ssid}\" had stopped (the laptop changed networks). It has been restarted.",
    "hotspot_fail": "Could not prepare the connection: {err}",
    "join_wait_wired": "Plug in the network cable: one end in the laptop, the other in the back of the TV (LAN).\n"
                       "Cable detected: {cable}.   Waiting {m} more min.",
    "join_wait": "Look at the TV and follow the steps there.\nWaiting {m} more min.  (devices connected: {n})",
    "join_ok": "The TV is connected!  ({model}, {ip})",
    "join_fail": "The TV did not connect in time. You can try again, no rush.",
    "pair_wait": "A question appears on the TV. Press the MIDDLE button (OK) on the remote, on \"Allow\".",
    "pair_ok": "Done! The laptop can now control the TV.",
    "pair_fail": "The link was not made (perhaps Allow was not pressed). You can try again.",
    "all_done": "Everything is done.\nThe TV has internet through the laptop.\nNext time it works by itself.",
    "yes": "yes", "no": "not yet",
    # TV cards
    "tv_head_wired": "Plug in the network cable",
    "tv_wired": [
        "One end in the laptop (the network socket, next to the USB ports).",
        "The other end in the back of the TV, in the  LAN  socket.",
        "That is all. Nothing to press on the TV.",
    ],
    "tv_head": "Connect to Wi-Fi - 3 steps",
    "tv_steps": [
        "1.  Remote:  HOME  →  ⚙ Settings  →  All Settings  →  Connection  →  Network",
        "2.  Open Network Settings  →  Wireless  →  choose  TV-Laptop  from the list",
        "3.  Type the password below (digits only)  →  Done",
    ],
    "tv_ignore": ("If you see  WPS,  WPA-PSK,  \"Add Network\"  or  \"Security Type\":  press  ↩ BACK.  "
                  "You do not need them."),
    "tv_net": "Network:", "tv_pass": "Password:",
    "tv_hint": "Take your time - I am waiting.",
    "tv_connected": "Connected!  You can put the remote down.",
    "tv_allow": "\"Allow?\" appears on the screen.  Press the MIDDLE button on the remote.",
}


def dpi_aware():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def tv_rect():
    """(x, y, w, h) of the TV in desktop pixels, or None."""
    try:
        for p, modes in ccd.active_external_paths():
            i = p.sourceInfo.modeInfoIdx
            if i == ccd.MODE_IDX_INVALID or i >= len(modes):
                continue
            m = modes[i].u.sourceMode
            return m.position.x, m.position.y, m.width, m.height
    except OSError:
        pass
    return None


class TVCard:
    def __init__(self, root):
        self.win = None
        self.root = root
        self.status = None

    def _open(self):
        self.close()
        r = tv_rect()
        if not r:
            return None
        x, y, w, h = r
        self.win = tk.Toplevel(self.root)
        self.win.overrideredirect(True)
        self.win.geometry(f"{w}x{h}+{x}+{y}")
        self.win.configure(bg=BG)
        self.win.attributes("-topmost", True)
        s = h / 1080
        return lambda size, bold=False, fam="Segoe UI": (fam, int(size * s), "bold" if bold else "normal"), s

    def show_wired(self):
        o = self._open()
        if not o:
            return
        f, s = o
        tk.Label(self.win, text=T["tv_head_wired"], fg=FG, bg=BG, font=f(60, True)).pack(pady=(int(110 * s), int(50 * s)))
        for line in T["tv_wired"]:
            tk.Label(self.win, text=line, fg=FG, bg=BG, font=f(36)).pack(pady=int(14 * s))
        self.status = tk.Label(self.win, text=T["tv_hint"], fg=DIM, bg=BG, font=f(30))
        self.status.pack(pady=int(70 * s))

    def show_wifi(self, ssid, password):
        o = self._open()
        if not o:
            return
        f, s = o
        tk.Label(self.win, text=T["tv_head"], fg=FG, bg=BG, font=f(48, True)).pack(pady=(int(40 * s), int(24 * s)))
        for line in T["tv_steps"]:
            tk.Label(self.win, text=line, fg=FG, bg=BG, font=f(29), anchor="w").pack(pady=int(8 * s))
        cred = tk.Frame(self.win, bg=CARD, padx=int(60 * s), pady=int(24 * s))
        cred.pack(pady=int(30 * s))
        pw = " ".join(password[i:i + 4] for i in range(0, len(password), 4))
        tk.Label(cred, text=T["tv_net"], fg=DIM, bg=CARD, font=f(30)).grid(row=0, column=0, sticky="e", padx=20)
        tk.Label(cred, text=ssid, fg=ACCENT, bg=CARD, font=f(64, True)).grid(row=0, column=1, sticky="w")
        tk.Label(cred, text=T["tv_pass"], fg=DIM, bg=CARD, font=f(30)).grid(row=1, column=0, sticky="e", padx=20)
        tk.Label(cred, text=pw, fg=OK, bg=CARD, font=f(72, True, "Consolas")).grid(row=1, column=1, sticky="w")
        tk.Label(self.win, text=T["tv_ignore"], fg=WARN, bg=BG, font=f(26), wraplength=int(1700 * s)).pack(pady=int(8 * s))
        self.status = tk.Label(self.win, text=T["tv_hint"], fg=DIM, bg=BG, font=f(24))
        self.status.pack(pady=int(8 * s))

    def say(self, text, color=FG):
        if self.win and self.status:
            self.status.configure(text=text, fg=color)

    def close(self):
        if self.win:
            self.win.destroy()
            self.win = None


class Wizard:
    def __init__(self):
        dpi_aware()
        self.root = tk.Tk()
        self.root.title(T["title"])
        self.root.configure(bg=BG)
        self.root.geometry("1000x760+60+40")
        self.q = queue.Queue()
        self.card = TVCard(self.root)
        self.flow = None
        self.mode = None
        f = ("Segoe UI", 15)
        tk.Label(self.root, text=T["title"], fg=FG, bg=BG, font=("Segoe UI", 24, "bold")).pack(pady=(24, 10))
        self.msg = tk.Label(self.root, text=T["intro"], fg=FG, bg=BG, font=f, justify="left", wraplength=920)
        self.msg.pack(padx=30, pady=10, anchor="w")
        self.choice = tk.Frame(self.root, bg=BG)
        self.choice.pack(pady=10)
        for mode, key, color in (("wired", "wired_btn", ACCENT), ("wifi", "wifi_btn", "#2A323C")):
            tk.Button(self.choice, text=T[key], font=("Segoe UI", 16, "bold"), bg=color,
                      fg="#08131F" if color == ACCENT else FG, relief="flat", padx=30, pady=16, width=40,
                      command=lambda m=mode: self.start(m)).pack(pady=8)
        self.lst = tk.Frame(self.root, bg=BG)
        self.rows = {}
        for k, v in T["steps"].items():
            row = tk.Frame(self.lst, bg=BG)
            row.pack(fill="x", pady=3)
            mark = tk.Label(row, text="○", fg=DIM, bg=BG, font=("Segoe UI", 16), width=2)
            mark.pack(side="left")
            tk.Label(row, text=v, fg=DIM, bg=BG, font=f).pack(side="left")
            self.rows[k] = mark
        self.detail = tk.Label(self.root, text="", fg=DIM, bg=BG, font=("Segoe UI", 13), justify="left",
                               wraplength=920)
        bar = tk.Frame(self.root, bg=BG)
        bar.pack(side="bottom", pady=24)
        self.btn = tk.Button(bar, text=T["retry"], font=("Segoe UI", 18, "bold"), bg=ACCENT, fg="#08131F",
                             relief="flat", padx=40, pady=10, command=lambda: self.start(self.mode))
        tk.Button(bar, text=T["close"], font=("Segoe UI", 14), bg="#2A323C", fg=FG, relief="flat",
                  padx=24, pady=10, command=self.quit).pack(side="right", padx=10)
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.root.after(200, self.pump)

    # -------------------------------------------------- flow in a thread
    def start(self, mode):
        self.mode = mode
        self.choice.pack_forget()
        self.btn.pack_forget()
        self.lst.pack(padx=40, pady=10, fill="x")
        self.detail.pack(padx=30, pady=8, anchor="w")
        for m in self.rows.values():
            m.configure(text="○", fg=DIM)
        self.flow = Onboarding(emit=lambda *a: self.q.put(a), mode=mode)
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        ok = False
        try:
            ok = self.flow.run()
        except Exception as ex:
            self.q.put(("error", "fail", repr(ex)))
        self.q.put(("_end", "ok" if ok else "fail", None))

    def mark(self, step, status):
        sym = {"ok": ("✓", OK), "warn": ("!", WARN), "fail": ("✗", BAD), "wait": ("…", ACCENT),
               "info": ("–", DIM)}[status]
        if step in self.rows:
            self.rows[step].configure(text=sym[0], fg=sym[1])

    def pump(self):
        try:
            while True:
                self.handle(*self.q.get_nowait())
        except queue.Empty:
            pass
        self.root.after(200, self.pump)

    def handle(self, step, status, data):
        if step == "_end":
            if status == "ok":
                self.btn.configure(text=T["done_btn"], command=self.quit)
                self.msg.configure(text=T["all_done"], fg=OK)
                self.card.say(T["tv_connected"], OK)
                self.root.after(6000, self.card.close)
            else:
                self.btn.configure(text=T["retry"], command=lambda: self.start(self.mode))
            self.btn.pack(side="left", padx=10)
            return
        self.mark(step, status)
        text = ""
        if step == "analyse" and isinstance(data, dict):
            text = (T["phone_bad"] + "\n" + "\n".join(f"  • {f[1]}\n     → {f[2]}" for f in data["findings"])
                    if data["findings"] else T["phone_ok"])
        elif step == "hotspot":
            if status == "ok" and isinstance(data, dict) and data.get("wired"):
                text = T["share_ok"]
                self.card.show_wired()
            elif status == "ok":
                text = T["hotspot_restarted" if data.get("restarted") else "hotspot_ok"].format(**data)
                if not self.card.win:
                    self.card.show_wifi(data["ssid"], data["password"])
            else:
                text = T["hotspot_fail"].format(err=data)
        elif step == "join":
            if status == "wait":
                if self.mode == "wired":
                    text = T["join_wait_wired"].format(cable=T["yes"] if data.get("cable") else T["no"],
                                                       m=max(1, data["left_s"] // 60))
                else:
                    text = T["join_wait"].format(m=max(1, data["left_s"] // 60), n=data["clients"])
            elif status == "ok":
                text = T["join_ok"].format(**data)
                self.card.say(T["tv_connected"], OK)
            else:
                text = T["join_fail"]
        elif step == "pair":
            text = {"wait": T["pair_wait"], "ok": T["pair_ok"], "fail": T["pair_fail"]}[status]
            if status == "wait":
                self.card.say(T["tv_allow"], WARN)
        elif isinstance(data, str) and data in T:
            text = T[data]
        elif data:
            text = str(data)
        if text:
            if step == "analyse":
                self.detail.configure(text=text)
            else:
                self.msg.configure(text=text, fg=BAD if status == "fail" else FG)

    def quit(self):
        if self.flow:
            self.flow.cancelled = True
        self.card.close()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def main(mode=None):
    w = Wizard()
    if mode in ("wifi", "wired"):
        w.root.after(300, lambda: w.start(mode))   # skip the choice screen
    w.run()
