"""A plan fitted to the machine: readers, block size, a RAM ceiling and a CPU target, from gorilla-size's machine.json.

HDD: one sequential reader, large blocks (a second reader makes the head run back and forth). SSD/NVMe: parallel
chunks at the measured best thread count. RAM ceiling from free memory (256 MB on a 4 GB machine). CPU near 85-90 %
while `fieldkit guard`'s thermal governor allows (it pauses at 90 C and resumes by itself). Without a profile: one
reader, small ceiling: the safe plan for the oldest laptop.
"""
import json
import os
import sys
import time
from pathlib import Path

MB = 1 << 20


def profile_path():
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
    return base / "gorilla" / "machine.json"


def load_profile(path=None):
    try:
        return json.loads(Path(path or profile_path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def disk_kind(profile):
    text = json.dumps(profile.get("disks", "")).lower()
    if any(k in text for k in ("hdd", "rotational", "spinning")):
        return "hdd"            # one spinning disk anywhere means one reader
    if any(k in text for k in ("nvme", "ssd")):
        return "ssd"
    return "unknown"


def free_ram_mb():
    try:
        import psutil
        return int(psutil.virtual_memory().available / MB)
    except Exception:
        pass
    try:
        for line in open("/proc/meminfo", encoding="ascii"):
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) // 1024
    except OSError:
        pass
    return None


def best_threads(profile):
    """gorilla-size records the fastest thread count per disk; take the smallest across disks (the slowest disk rules)."""
    found = []
    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k in ("best_threads", "threads", "best_readers") and isinstance(v, (int, float)) and v >= 1:
                    found.append(int(v))
                else:
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(profile.get("disks", []))
    return min(found) if found else None


def fit(profile=None, free_mb=None, cpus=None):
    profile = load_profile() if profile is None else profile
    free_mb = free_ram_mb() if free_mb is None else free_mb
    cpus = cpus or os.cpu_count() or 2
    kind = disk_kind(profile)
    ram = (profile.get("machine") or {}).get("ram_gib")
    ceiling = 256 if (ram and ram <= 4.5) or (free_mb is not None and free_mb < 2048) else 1024
    if free_mb is not None:
        ceiling = max(64, min(ceiling, free_mb // 4))      # never more than a quarter of what is free
    if kind == "ssd":
        readers = max(1, min(best_threads(profile) or cpus, cpus, ceiling // 64))
        block, why = 4 * MB, "SSD/NVMe: parallel chunks"
    elif kind == "hdd":
        readers, block, why = 1, 16 * MB, "HDD: one sequential reader, large blocks"
    else:
        readers, block, why = 1, 4 * MB, "disk kind not in the machine profile: one sequential reader"
    block = min(block, max(MB, (ceiling // (readers * 4)) * MB))
    return {"disk": kind, "readers": readers, "block_bytes": block, "ram_ceiling_mb": ceiling, "cpu_target_percent": 85,
            "thermal": "fieldkit guard pauses at 90 C and resumes by itself", "why": why, "free_ram_mb": free_mb}


def memory_speed_mbs(size_mb=32):
    """Copy a buffer and time it: the real memory speed, not a label."""
    a = bytearray(size_mb * MB)
    t = time.perf_counter()
    b = bytes(a)
    dt = max(time.perf_counter() - t, 1e-9)
    del b
    return round(size_mb / dt)


def read_speed_mbs(path, limit_mb=256):
    """Sequential read of an existing file (or its first limit_mb), MB/s."""
    n, t = 0, time.perf_counter()
    with open(path, "rb") as f:
        while n < limit_mb * MB:
            d = f.read(4 * MB)
            if not d:
                break
            n += len(d)
    return round(n / MB / max(time.perf_counter() - t, 1e-9))


def pcie_from_mbs(mbs):
    """The link the disk really gets, from MB/s, not from a lane count (usable MB/s per lane: gen3 ~ 985, gen4 ~ 1970)."""
    for name, lane in (("Gen3", 985), ("Gen4", 1970)):
        for width in (1, 2, 4, 8, 16):
            if mbs <= lane * width * 0.9:
                return f"about x{width} {name} or better"
    return "faster than x16 Gen4: not measurable here"
