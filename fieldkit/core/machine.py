"""What this computer is, measured once, and how much of it Fieldkit may use (G19.518, owner 2026-12-28).

The owner: "Fieldkit was supposed to scan the target host and create a profile of its capabilities ... and based on
that profile you know precisely how much you can push." Until that day only cores, memory and heat were read; nothing
read the disk, nothing was saved, and no AI session was told what laptop it stands on.

`profile()` reads the saved profile or measures it once (first start) and saves it. `klass()` sorts the machine: a
spinning disk, four threads or fewer, or 4 GiB or less is "old". `share()` is the part of the machine Fieldkit may use
(routing.yaml parallel.use_percent: 80 on a modern laptop by the owner's word, less on an old one). `line()` is the one
plain sentence every AI session and every person gets. The live load (processor, memory, heat now) is NOT here: it
is read fresh at every job start by lifecycle/routing.py, because it changes by the second.
"""
import json
import os
import sys
import time
from pathlib import Path

OLD_THREADS, OLD_RAM_GIB = 4, 4.5          # a 2010-2012 laptop: two cores with or without threads, 4 GB (VISION 7)


def path():
    from ..flow import plan
    return plan.profile_path().with_name("fieldkit-machine.json")


def _windows():
    """-> (disks, ram_type). The disk kind comes from Windows itself with no program started and no administrator
    right (seek_penalty); the memory generation from ONE PowerShell start, once in the computer's life."""
    from .. import proc
    r = proc.run(["powershell", "-NoProfile", "-Command",
                  "(Get-CimInstance Win32_PhysicalMemory|Select-Object -First 1).SMBIOSMemoryType"],
                 capture_output=True, text=True)
    mem = (r.stdout or "").strip()
    return [seek_penalty(os.environ.get("SystemDrive", "C:"))], RAM_TYPES.get(int(mem) if mem.isdigit() else None, "unknown")


def seek_penalty(drive):
    """-> "hdd" | "nvme" | "ssd" | "unknown" for the disk under `drive` ("C:"): Windows' own answer to "does a seek
    cost time" (IOCTL_STORAGE_QUERY_PROPERTY, the question the defragmenter asks) and the bus the disk hangs on.
    2026-12-28: Get-PhysicalDisk answered nothing on the owner's laptop without administrator rights."""
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                              wintypes.DWORD, wintypes.HANDLE]
    h = k.CreateFileW("\\\\.\\" + drive, 0, 3, None, 3, 0, None)
    if h in (None, wintypes.HANDLE(-1).value):
        return "unknown"
    try:
        def ask(prop, size):
            query, out, got = (ctypes.c_ulong * 3)(prop, 0, 0), ctypes.create_string_buffer(size), wintypes.DWORD(0)
            ok = k.DeviceIoControl(wintypes.HANDLE(h), 0x2D1400, query, ctypes.sizeof(query), out, size,
                                   ctypes.byref(got), None)
            return out.raw if ok else None
        seek, dev = ask(7, 12), ask(0, 1024)
        if seek is None:
            return "unknown"
        if seek[8]:
            return "hdd"
        return "nvme" if dev is not None and int.from_bytes(dev[28:32], "little") == 17 else "ssd"
    finally:
        k.CloseHandle(wintypes.HANDLE(h))


RAM_TYPES = {20: "DDR", 21: "DDR2", 22: "DDR2", 24: "DDR3", 26: "DDR4", 34: "DDR5"}      # SMBIOS memory type numbers


def disk_kind(media, bus, spindle=None):
    """-> "hdd" | "nvme" | "ssd" | "unknown" from the words and numbers a system gives about one disk. Windows names
    MediaType as a word or a number (3 = HDD, 4 = SSD) and BusType 17 = NVMe; a spindle speed above 1 is a spinning disk."""
    media, bus = media.lower(), bus.lower()
    if media in ("hdd", "3") or (isinstance(spindle, (int, float)) and 1 < spindle < 0xFFFFFFFF):
        return "hdd"
    if "nvme" in bus or bus == "17":
        return "nvme"
    return "ssd" if media in ("ssd", "4") else "unknown"


def _linux(root="/sys/block"):
    """-> (disks, ram_type): /sys/block/NAME/queue/rotational, no program started; the memory type needs root there."""
    disks = []
    for d in sorted(Path(root).glob("*")):
        if d.name.startswith(("loop", "ram", "zram", "dm-", "sr")):
            continue
        try:
            spinning = (d / "queue" / "rotational").read_text(encoding="ascii").strip() == "1"
        except OSError:
            continue
        disks.append("hdd" if spinning else "nvme" if d.name.startswith("nvme") else "ssd")
    return disks, "unknown"


def measure(platform=None, readers=None):
    """-> the profile, measured now. A part that cannot be read is "unknown" or absent, never a guess; a machine whose
    disk is unknown is treated as the slowest by klass()."""
    import psutil
    platform = platform or sys.platform
    read = (readers or {"win32": _windows, "linux": _linux}).get(platform)
    try:
        disks, ram_type = read() if read else ([], "unknown")
    except Exception:  # noqa: BLE001 - no reading is an unknown disk, which klass() treats as the slowest
        disks, ram_type = [], "unknown"
    return {"at": time.strftime("%Y-%m-%d %H:%M"), "threads": psutil.cpu_count() or 1,
            "cores": psutil.cpu_count(logical=False) or 1, "ram_gib": round(psutil.virtual_memory().total / 2 ** 30, 1),
            "ram_type": ram_type, "disks": disks or ["unknown"], "system": platform}


def profile(where=None, measure=measure):
    """The saved profile; measured and saved at the first call on this computer (first start). `fieldkit machine
    --again` measures anew after a disk or memory change."""
    p = Path(where or path())
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    prof = measure()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(prof, indent=1), encoding="utf-8")
        from . import heldfile
        heldfile.replace_quiet(tmp, p)
    except OSError:
        pass                                  # a profile that cannot be saved is measured again next time
    return prof


def klass(prof):
    """-> "old" | "modern". Old: a spinning or unknown disk, four threads or fewer, or 4 GiB or less: the 2010-2012
    laptop the project is for. One of them is enough: the weakest part rules."""
    disks = prof.get("disks") or ["unknown"]
    slow = any(d in ("hdd", "unknown") for d in disks)
    small = int(prof.get("threads") or 1) <= OLD_THREADS or float(prof.get("ram_gib") or 0) <= OLD_RAM_GIB
    return "old" if slow or small else "modern"


def share(prof, par):
    """-> the percent of processor and memory Fieldkit may fill on this machine (routing.yaml parallel.use_percent)."""
    return float((par.get("use_percent") or {}).get(klass(prof), 80))


def line(prof, par):
    """One plain sentence for a person and for every AI session: what the computer is and how far to push it."""
    disks = " + ".join(sorted(set(prof.get("disks") or ["unknown"])))
    words = {"hdd": "spinning disk", "ssd": "SSD", "nvme": "NVMe disk", "unknown": "disk of unknown kind"}
    for k, v in words.items():
        disks = disks.replace(k, v)
    ram = f"{prof.get('ram_gib')} GiB memory" + (f" ({prof['ram_type']})" if prof.get("ram_type") not in (None, "unknown") else "")
    return (f"THIS COMPUTER: {prof.get('threads')} processor threads, {ram}, {disks}: {klass(prof)} class, "
            f"use at most {share(prof, par):.0f} % of it; past that line new work waits")
