"""Optional HDMI-CEC backend.

Laptop GPUs (Intel/NVIDIA/AMD) do not implement CEC on their HDMI ports, so
CEC needs a USB-CEC adapter (Pulse-Eight) and libCEC's `cec-client`. When that
is installed, this module lets the harness power the TV on and switch it to
the laptop's input over the cable itself - no network needed.
"""

from fieldkit import proc as fkproc
import os
import shutil
import subprocess

CANDIDATES = [r"C:\Program Files (x86)\Pulse-Eight\USB-CEC Adapter\cec-client.exe",
              r"C:\Program Files\Pulse-Eight\USB-CEC Adapter\cec-client.exe"]


def client():
    return shutil.which("cec-client") or next((p for p in CANDIDATES if os.path.isfile(p)), None)


def available():
    return client() is not None


def _run(cmd, timeout=15):
    exe = client()
    if not exe:
        return False, "libCEC / USB-CEC adapter not installed"
    r = fkproc.run([exe, "-s", "-d", "1"], input=cmd + "\n", capture_output=True,
                       text=True, timeout=timeout)
    return r.returncode == 0, r.stdout.strip()


def power_on():
    return _run("on 0")


def make_active_source():
    return _run("as")


def power_status():
    return _run("pow 0")
