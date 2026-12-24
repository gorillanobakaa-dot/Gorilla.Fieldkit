"""What a console window looks like on this Windows machine, for four ways to start a program."""
import ctypes
import subprocess
import sys
import time

import psutil

from fieldkit.hog import flash

u, k = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
CHILD = ("import ctypes,time;k,u=ctypes.windll.kernel32,ctypes.windll.user32;h=k.GetConsoleWindow();"
         "print('window',h,'visible',u.IsWindowVisible(h),flush=True);time.sleep(3)")
RAW = "import subprocess, sys; subprocess.run([sys.executable, '-c', sys.argv[1]])"


def windows():
    out, proto = [], ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)

    def one(h, _):
        name, pid = ctypes.create_unicode_buffer(80), ctypes.c_ulong()
        u.GetClassNameW(ctypes.c_void_p(h), name, 80)
        u.GetWindowThreadProcessId(ctypes.c_void_p(h), ctypes.byref(pid))
        if "onsole" in name.value or "CASCADIA" in name.value:
            out.append((name.value, pid.value, bool(u.IsWindowVisible(ctypes.c_void_p(h)))))
        return 1
    u.EnumWindows(proto(one), 0)
    return out




def look(name, env):
    """One raw start below a detached program, looked at for 6 s."""
    p = subprocess.Popen([sys.executable, "-c", RAW, CHILD.replace("sleep(3)", "sleep(6)")], creationflags=8, env=env,
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True)
    out, end = [], time.monotonic() + 5
    while time.monotonic() < end:
        now = windows()
        if not out or now != out[-1][1]:
            out.append((round(5 - (end - time.monotonic()), 2), now))
        time.sleep(0.05)
    kids = psutil.Process(p.pid).children(recursive=True)
    print(f"== {name}: tree {[p.pid, *(c.pid for c in kids)]}\n  windows {out}\n  guard sees {flash.visible()}")
    print("  chains", {pid: [r["pid"] for r in flash.chain(pid)] for pid in flash.visible().values()})
    print("  child:", p.communicate(timeout=60)[0].strip())
