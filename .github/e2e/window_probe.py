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


hidden = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=0)
for name, args, kw in (("detached, child raw", ["-c", RAW, CHILD], {"creationflags": 8}),
                       ("new console", ["-c", CHILD], {"creationflags": 16}),
                       ("new console, hidden", ["-c", CHILD], {"creationflags": 16, "startupinfo": hidden}),
                       ("no window", ["-c", CHILD], {"creationflags": 0x08000000})):
    p = subprocess.Popen([sys.executable, *args], stdout=subprocess.PIPE, text=True, stdin=subprocess.DEVNULL, **kw)
    time.sleep(1.5)
    tree = [p.pid, *(c.pid for c in psutil.Process(p.pid).children(recursive=True))]
    hosts = [" ".join(c.cmdline()) for c in psutil.Process(p.pid).children(recursive=True) if "conhost" in c.name().lower()]
    print(f"== {name}\n  tree {tree}\n  windows {windows()}\n  guard sees {flash.visible()}\n  conhost {hosts}")
    print("  child:", p.communicate(timeout=30)[0].strip())
