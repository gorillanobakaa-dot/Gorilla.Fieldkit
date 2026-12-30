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
import re
import sys
import time
from pathlib import Path

OLD_THREADS, OLD_RAM_GIB = 4, 4.5          # a 2010-2012 laptop: two cores with or without threads, 4 GB (VISION 7)
OLD_YEAR = 2012                            # a processor of that year or before, however many threads it has
# 40 because a disk that writes fewer megabytes a second is as slow as a spinning one (eMMC, USB); not measured here
SLOW_MB_S = 40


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


def _darwin():
    """-> (disks, ram_type) of a Mac: `diskutil info /` and `system_profiler SPMemoryDataType`, once in its life."""
    from .. import proc
    disk = proc.run(["diskutil", "info", "/"], capture_output=True, text=True).stdout or ""
    mem = proc.run(["system_profiler", "SPMemoryDataType"], capture_output=True, text=True).stdout or ""
    solid = re.search(r"Solid State:\s*(Yes|No)", disk)
    bus = re.search(r"Protocol:\s*(.+)", disk)
    fast = bool(bus and re.search(r"PCI|Apple Fabric|NVMe", bus[1]))
    kind = "unknown" if not solid else "hdd" if solid[1] == "No" else "nvme" if fast else "ssd"
    ram = re.search(r"Type:\s*(LPDDR\d\w*|DDR\d?)", mem)
    return [kind], ram[1] if ram else "unknown"


def cpu_name(platform=None):
    """-> the processor's own name, or "" when the system does not say it."""
    platform = platform or sys.platform
    try:
        if platform == "win32":
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                return str(winreg.QueryValueEx(k, "ProcessorNameString")[0]).strip()
        if platform == "darwin":
            import ctypes
            out, size = ctypes.create_string_buffer(256), ctypes.c_size_t(256)
            bad = ctypes.CDLL(None).sysctlbyname(b"machdep.cpu.brand_string", out, ctypes.byref(size), None, 0)
            return "" if bad else out.value.decode("ascii", "replace").strip()
        said = re.search(r"^model name\s*:\s*(.+)$", Path("/proc/cpuinfo").read_text(encoding="utf-8"), re.M)
        return said[1].strip() if said else ""
    except (OSError, ImportError, AttributeError):
        return ""


CORE_YEARS = (2010, 2011, 2012, 2013, 2015, 2015, 2017, 2017, 2018, 2019, 2020, 2021, 2022, 2023)   # Intel Core 1st to 14th


def cpu_year(name):
    """-> the year of an Intel Core processor from its number (i5-2410M is the 2nd: 2011), 2008 for a Core 2, else
    None: another maker's number is never guessed at."""
    if re.search(r"Core\(?(TM)?\)?\s?2\b", name or ""):
        return 2008
    m = re.search(r"\bi[3579]-(\d{3,5})", name or "")
    if not m:
        return None
    digits = m[1]
    two = len(digits) == 5 or (len(digits) == 4 and digits[0] == "1")          # i7-10710U, i7-1065G7
    gen = 1 if len(digits) == 3 else int(digits[:2] if two else digits[0])
    return CORE_YEARS[gen - 1] if 1 <= gen <= len(CORE_YEARS) else None


def disk_speed(folder, mib=8, rounds=3):
    """-> MB a second this disk writes, the best of a few short rounds (a busy moment is not the disk), or None."""
    import tempfile
    block, best = os.urandom(1 << 20), 0.0
    try:
        Path(folder).mkdir(parents=True, exist_ok=True)
        for _ in range(rounds):
            with tempfile.TemporaryFile(dir=folder) as f:
                t0 = time.perf_counter()
                for _ in range(mib):
                    f.write(block)
                f.flush()
                os.fsync(f.fileno())
                best = max(best, mib * 1.048576 / max(time.perf_counter() - t0, 1e-6))
    except OSError:
        return None
    return round(best) or None


def measure(platform=None, readers=None):
    """-> the profile, measured now. A part that cannot be read is "unknown" or absent, never a guess; a machine whose
    disk is unknown is treated as the slowest by klass()."""
    import psutil
    platform = platform or sys.platform
    read = (readers or {"win32": _windows, "linux": _linux, "darwin": _darwin}).get(platform)
    try:
        disks, ram_type = read() if read else ([], "unknown")
    except Exception:  # noqa: BLE001 - no reading is an unknown disk, which klass() treats as the slowest
        disks, ram_type = [], "unknown"
    cpu = cpu_name(platform)
    return {"cpu": cpu, "cpu_year": cpu_year(cpu), "disk_mb_s": disk_speed(path().parent), "at": time.strftime("%Y-%m-%d %H:%M"), "threads": psutil.cpu_count() or 1,
            "cores": psutil.cpu_count(logical=False) or 1, "ram_gib": round(psutil.virtual_memory().total / 2 ** 30, 1),
            "ram_type": ram_type, "disks": disks or ["unknown"], "system": platform}


def profile(where=None, measure=measure):
    """The saved profile; measured and saved at the first call on this computer (first start). `fieldkit machine
    again` measures anew after a disk or memory change; one saved before the processor was read is measured once more."""
    p = Path(where or path())
    try:
        saved = json.loads(p.read_text(encoding="utf-8"))
        if "at" not in saved or "cpu" in saved:
            return saved
    except (OSError, ValueError):
        pass
    return again(p, measure)


def again(where=None, measure=measure):
    """Measure this computer now and save the answer. -> the profile."""
    p, prof = Path(where or path()), measure()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(prof, indent=1), encoding="utf-8")
        from . import heldfile
        heldfile.replace_quiet(tmp, p)
    except OSError:
        pass                                  # a profile that cannot be saved is measured again next time
    return prof


def _slow_part(prof):
    """True when the processor is of OLD_YEAR or before, or the disk writes under SLOW_MB_S; not read is not slow."""
    year, speed = prof.get("cpu_year"), prof.get("disk_mb_s")
    return bool(year and year <= OLD_YEAR) or bool(speed and speed < SLOW_MB_S)


def klass(prof):
    """-> "old" | "modern". Old: a spinning, unknown or very slow disk, four threads or fewer, 4 GiB or less, or a
    processor of 2012 or before: the laptop the project is for. One of them is enough: the weakest part rules."""
    disks = prof.get("disks") or ["unknown"]
    slow = any([_slow_part(prof), *(d in ("hdd", "unknown") for d in disks)])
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


def report(prof, par):
    """The lines of `fieldkit machine show`: the sentence, what was measured and when."""
    year = f" (about {prof['cpu_year']})" if prof.get("cpu_year") else ""
    speed = f"writes {prof['disk_mb_s']} MB a second" if prof.get("disk_mb_s") else "speed not measured"
    return [line(prof, par), f"processor: {prof.get('cpu') or 'name not read'}{year}", f"disk: {speed}",
            f"measured: {prof.get('at', 'unknown')}",
            "NEXT: fieldkit machine again   (after a new disk or more memory)"]
