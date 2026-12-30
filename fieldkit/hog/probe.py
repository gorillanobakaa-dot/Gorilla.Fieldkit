"""The hog's measurements: RAM, commit charge, kernel limits (desktop heap, USER/GDI objects, handles, process count, pagefile thrashing), processes, loaded local models, disks, CPU temperature. Read-only.

Local only: the one network call is Ollama's /api/ps on a loopback address (any other host is refused), and it is
made only when an Ollama process is running. `lms` is run only when an LM Studio process is running, so the watch
never starts LM Studio's service by itself.
"""
import ctypes
import json
import os
import shutil
import struct
import subprocess
from fieldkit import proc as fkproc
import sys
import time
import urllib.parse
from pathlib import Path
from types import SimpleNamespace

import psutil

from ..core import contain
from .registry import ct  # noqa: F401 - one definition, kept light for the tool-call hook

LOOPBACK = {"127.0.0.1", "localhost", "::1", "[::1]"}
LMS_PROC = ("lm studio", "lms", "llmster", "llama-server")


def ram():
    v = psutil.virtual_memory()
    return {"total": v.total, "used": v.total - v.available}


def commit(platform=None):
    platform = platform or sys.platform
    if platform == "win32":
        class PI(ctypes.Structure):
            _fields_ = [("cb", ctypes.c_ulong), ("CommitTotal", ctypes.c_size_t), ("CommitLimit", ctypes.c_size_t),
                        ("CommitPeak", ctypes.c_size_t), ("PhysicalTotal", ctypes.c_size_t),
                        ("PhysicalAvailable", ctypes.c_size_t), ("SystemCache", ctypes.c_size_t),
                        ("KernelTotal", ctypes.c_size_t), ("KernelPaged", ctypes.c_size_t),
                        ("KernelNonpaged", ctypes.c_size_t), ("PageSize", ctypes.c_size_t),
                        ("HandleCount", ctypes.c_ulong), ("ProcessCount", ctypes.c_ulong),
                        ("ThreadCount", ctypes.c_ulong)]
        pi = PI()
        pi.cb = ctypes.sizeof(PI)
        if not ctypes.windll.psapi.GetPerformanceInfo(ctypes.byref(pi), pi.cb):
            return None
        return {"used": pi.CommitTotal * pi.PageSize, "limit": pi.CommitLimit * pi.PageSize}
    if platform.startswith("linux"):
        return parse_meminfo(Path("/proc/meminfo").read_text())
    return None     # macOS has no commit limit to run into; swap is in psutil.swap_memory()


def parse_meminfo(text):
    kv = {}
    for line in text.splitlines():
        k, _, v = line.partition(":")
        if v.strip().endswith("kB"):
            kv[k.strip()] = int(v.split()[0]) * 1024
    if "Committed_AS" not in kv or "CommitLimit" not in kv:
        return None
    return {"used": kv["Committed_AS"], "limit": kv["CommitLimit"]}


_SNAP = {"at": 0.0, "rows": None, "on": False}
SNAP_TTL_S = 20.0


def share(on=True):
    """The scheduled watch pass turns sharing on; every other caller (a start-then-check, a hand run) scans fresh."""
    _SNAP["on"], _SNAP["rows"] = on, None


def kernel_table(pointer=ctypes.sizeof(ctypes.c_void_p)):
    """{pid: {name, create_time, cpu_times, memory_info, num_handles}} of every process on Windows from ONE call; None
    where that call is not to be had (another system, a 32-bit Python, a refusal): the caller asks psutil as before.
    2026-12-24: psutil answers a protected process by reading the kernel's WHOLE table again. For two values of 118
    protected processes that was 236 whole-table reads in one look (0.5 CPU-s on a quiet computer, and it grows with
    the square of what runs: 30-50 CPU-s while eight jobs worked)."""
    if sys.platform != "win32" or pointer != 8:
        return None
    ask = ctypes.WinDLL("ntdll").NtQuerySystemInformation
    ask.argtypes, ask.restype = [ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong)], ctypes.c_ulong
    size, need = 1 << 19, ctypes.c_ulong()
    for _ in range(6):                                    # programs start between two calls: the table may outgrow the room
        buf = ctypes.create_string_buffer(size)
        got = ask(5, buf, size, ctypes.byref(need))       # 5 = SystemProcessInformation
        if got != 0xC0000004:                             # STATUS_INFO_LENGTH_MISMATCH
            break
        size = max(size, need.value) + (1 << 16)
    return None if got else _read_table(buf, need.value)


def _read_table(buf, length):
    """The records of SYSTEM_PROCESS_INFORMATION (64-bit layout), each at the offset the one before it names.
    The kernel itself (0 and 4) has no start time, as psutil says it: `processes` leaves it out."""
    out, at, base = {}, 0, ctypes.addressof(buf)
    while at + 152 <= length:
        step, = struct.unpack_from("<I", buf, at)
        made, user, kernel, chars = struct.unpack_from("<qqqH", buf, at + 32)
        where, = struct.unpack_from("<Q", buf, at + 64)
        pid, = struct.unpack_from("<Q", buf, at + 80)
        handles, = struct.unpack_from("<I", buf, at + 96)
        rss, = struct.unpack_from("<Q", buf, at + 144)
        name = bytes(buf[where - base:where - base + chars]).decode("utf-16-le", "replace") if where else "System Idle Process"
        out[pid] = {"name": name, "create_time": (made - 116444736000000000) / 1e7 if pid > 4 else 0.0, "num_handles": handles,
                    "cpu_times": SimpleNamespace(user=user / 1e7, system=kernel / 1e7), "memory_info": SimpleNamespace(rss=rss)}
        if not step:
            break
        at += step
    return out


def _scan(known, ppids):
    """-> one row per process: what the kernel's table says (`known`), psutil for the rest and where there is none."""
    want = ["pid", "cmdline"] if known is not None else ["pid", "name", "cmdline", "create_time", "memory_info", "cpu_times"]
    want += ["status"] if sys.platform != "win32" else []
    want += ["ppid"] if ppids is None else []
    rows = []
    for p in psutil.process_iter(want):
        i = dict(p.info)
        if any(i["pid"] not in table for table in (known, ppids) if table is not None):
            continue                                      # started after that table was read: the next look has it
        if known is not None:
            i.update(known[i["pid"]])
        if ppids is not None:
            i["ppid"] = ppids[i["pid"]]
        rows.append(i)
    return rows


def table_iter(attrs, ttl=SNAP_TTL_S):
    """psutil.process_iter(attrs) from ONE shared scan: the watch pass asks for the process table seven times (each
    scan 0.5-6 CPU-s on Windows, measured 2026-12-17); every ask within `ttl` s reuses the first. ppid comes from the
    kernel's whole-table map (one call), status only off Windows (zombies; suspended-check costs 1.4 s there)."""
    now = time.monotonic()
    if _SNAP["rows"] is None or not _SNAP["on"] or now - _SNAP["at"] > ttl:
        _SNAP["rows"], _SNAP["at"] = _scan(kernel_table(), contain.parents(psutil)), now
    return [SimpleNamespace(pid=i["pid"], info={k: i.get(k) for k in attrs}) for i in _SNAP["rows"]]


def processes(top=40, keep=()):
    """-> (procs, alive, rows): the `top` biggest by working set plus every (pid, ctime) in `keep`, the whole table's
    (pid, ctime) pairs (the orphan rule checks registry entries against it), and every row with its ppid (the
    pile-up rule groups children by parent; psutil reads it from the kernel on Windows, Linux and macOS alike, the
    same field `ps -o ppid` shows)."""
    rows, alive = [], []
    keep = set(keep)
    for p in table_iter(["name", "memory_info", "create_time", "cpu_times", "ppid", "num_handles"]):
        i = p.info
        if not i.get("create_time"):
            continue
        c = ct(i["create_time"])
        alive.append([p.pid, c])
        mi, cpu = i.get("memory_info"), i.get("cpu_times")
        rows.append({"pid": p.pid, "ppid": i.get("ppid"), "ctime": c, "name": i.get("name") or "?",
                     "rss": mi.rss if mi else 0, "cpu_s": round(cpu.user + cpu.system, 2) if cpu else None,
                     "handles": i.get("num_handles")})
    rows.sort(key=lambda r: -r["rss"])
    procs = rows[:top] + [r for r in rows[top:] if (r["pid"], r["ctime"]) in keep]
    return procs, alive, rows


def running(rows, needles):
    return any(any(n in r["name"].lower() for n in needles) for r in rows)


def lms_path(cfg=None):
    cand = [(cfg or {}).get("lms"), shutil.which("lms")]
    for base in (Path.home() / ".cache" / "lm-studio" / "bin", Path.home() / ".lmstudio" / "bin"):
        cand += [str(base / "lms.exe"), str(base / "lms")]
    return next((c for c in cand if c and Path(c).is_file()), None)


def parse_lms_ps(text):
    """`lms ps --json` -> [{id, key, size, status}]. Field names differ between lms versions; take what is there."""
    data = json.loads(text or "[]")
    if isinstance(data, dict):
        data = data.get("models") or data.get("loaded") or []
    out = []
    for m in data:
        ident = m.get("identifier") or m.get("instanceReference") or m.get("modelKey") or m.get("path")
        if not ident:
            continue
        used = m.get("lastUsedTime")         # ms since the epoch (lms 0.3.x, measured 2026-10-26)
        out.append({"id": ident, "key": m.get("modelKey") or m.get("path"), "size": m.get("sizeBytes") or 0,
                    "status": str(m.get("status") or m.get("state") or "").lower(),
                    "last_used": used / 1000.0 if isinstance(used, (int, float)) and used > 0 else None})
    return out


def lms_activity(lines):
    """-> {last_any, by_model}: the newest server-log line that is real work, overall and per model tag. `lms`'s own
    questions (Client=lms-cli, the LMSAuthenticator lines this watch causes) are not work."""
    from .. import lmstudio
    last_any, by = None, {}
    for raw in lines:
        m = lmstudio.HEAD.match(raw.rstrip("\r\n"))
        if not m or "LMSAuthenticator" in raw or "Client=lms-cli" in raw:
            continue
        t = time.mktime(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S"))
        last_any = max(last_any or 0, t)
        if m.group(3):
            by[m.group(3)] = max(by.get(m.group(3), 0), t)
    return {"last_any": last_any, "by_model": by}


def lms(rows, cfg, run=fkproc.run, logs=None):
    if not running(rows, LMS_PROC):
        return {"ok": True, "models": [], "why": "LM Studio not running"}
    exe = lms_path(cfg)
    if not exe:
        return {"ok": False, "models": [], "why": "LM Studio runs but no lms CLI was found"}
    try:
        r = run([exe, "ps", "--json"], capture_output=True, text=True, timeout=20)
        models = parse_lms_ps(r.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        return {"ok": False, "models": [], "why": f"lms ps failed: {e}"}
    if not models:
        return {"ok": True, "models": [], "why": "no model loaded"}
    from .. import lmstudio
    paths = logs if logs is not None else _recent_logs(lmstudio)
    lines = []
    for p in paths:
        try:
            lines += Path(p).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            pass
    return {"ok": True, "exe": exe, "models": models, "activity": lms_activity(lines),
            "logs": [str(p) for p in paths]}


def _recent_logs(lmstudio, days=2):
    root = Path.home() / ".cache" / "lm-studio" / "server-logs"
    out = []
    for d in range(days):
        out += lmstudio.default_logs(time.strftime("%Y-%m-%d", time.localtime(time.time() - d * 86400)), root)
    return sorted(out, key=lambda p: p.stat().st_mtime)


def loopback(url):
    host = urllib.parse.urlsplit(url).hostname or ""
    if host not in LOOPBACK:
        raise ValueError(f"refused: {url} is not a loopback address (the hog talks to this machine only)")
    return url.rstrip("/")


def ollama(rows, cfg, opener=None):
    if not running(rows, ("ollama",)):
        return {"ok": True, "models": [], "why": "Ollama not running"}
    if opener is None:
        import urllib.request                        # here only: it brings ssl, http and email, 4 MB in every look at the heat
        opener = urllib.request.urlopen
    try:
        with opener(loopback(cfg["ollama_url"]) + "/api/ps", timeout=3) as r:
            data = json.loads(r.read().decode("utf-8"))
    except (OSError, ValueError) as e:
        return {"ok": False, "models": [], "why": f"Ollama /api/ps: {e}"}
    return {"ok": True, "models": [{"name": m.get("name") or m.get("model"), "size": m.get("size") or 0,
                                    "expires_at": m.get("expires_at")} for m in data.get("models") or []]}


def disks(platform=None):
    platform = platform or sys.platform
    out, seen = [], set()
    if platform == "win32":
        paths = [p.mountpoint for p in psutil.disk_partitions(all=False) if "fixed" in (p.opts or "") or not p.opts]
    else:
        paths = ["/", str(Path.home())]
    for path in paths:
        try:
            u = shutil.disk_usage(path)
        except OSError:
            continue
        key = (u.total, u.free)
        if key in seen:
            continue
        seen.add(key)
        out.append({"path": path, "total": u.total, "free": u.free})
    return out


def temp(platform=None):
    if (platform or sys.platform) == "darwin":
        # powermetrics needs root and SMC readers are third-party: say so, never guess (owner, 2026-10-26)
        return {"c": None, "sensor": None, "why": "not readable on macOS without root (powermetrics)"}
    try:
        from ..thermal import sensors
        name, fn, _why = sensors.best(prove=False)
        c = fn() if fn else None
        return {"c": float(c) if c is not None else None, "sensor": name}
    except Exception as e:      # a missing sensor is a fact to report, never a crash of the watch
        return {"c": None, "sensor": None, "why": str(e)[:120]}


def _gui_counts(pids):
    """-> {pid: (gdi, user)} via GetGuiResources. Windows only. A process may hold at most 10,000 of each (Windows
    default quota); past it that program can no longer draw a window or a menu."""
    out = {}
    k32, u32 = ctypes.WinDLL("kernel32"), ctypes.WinDLL("user32")
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    u32.GetGuiResources.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    for pid in pids:
        h = k32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            continue
        try:
            out[pid] = (u32.GetGuiResources(h, 0), u32.GetGuiResources(h, 1))
        finally:
            k32.CloseHandle(h)
    return out


def _paging_rate(seconds=1.0):
    """Pages read from disk per second because RAM ran out (hard faults). High and sustained = pagefile thrashing. None
    when not readable."""
    read = {"win32": _pages_input}.get(sys.platform, _swapped if sys.platform.startswith("linux") else None)
    try:
        return _rate_since_last(seconds, read) if read else None
    except OSError:
        return None


def _pages_input():
    """Windows: the counter behind "\\Memory\\Pages Input/sec" as it stands (PDH raw value): it only grows, up to 2**32."""
    class Raw(ctypes.Structure):
        _fields_ = [("status", ctypes.c_ulong), ("stamp", ctypes.c_ulong * 2), ("first", ctypes.c_longlong),
                    ("second", ctypes.c_longlong), ("multi", ctypes.c_ulong)]
    pdh, q, c, raw = ctypes.WinDLL("pdh"), ctypes.c_void_p(), ctypes.c_void_p(), Raw()
    if pdh.PdhOpenQueryW(None, None, ctypes.byref(q)):
        raise OSError("PDH does not open")
    try:
        if (pdh.PdhAddEnglishCounterW(q, "\\Memory\\Pages Input/sec", None, ctypes.byref(c)) or pdh.PdhCollectQueryData(q)
                or pdh.PdhGetRawCounterValue(c, None, ctypes.byref(raw)) or raw.status > 1):
            raise OSError("PDH does not read the counter")
        return raw.first
    finally:
        pdh.PdhCloseQuery(q)


PAGING_KEEP_S = 600


def _swapped():
    kv = dict(line.split() for line in Path("/proc/vmstat").read_text().splitlines() if line.count(" ") == 1)
    return int(kv.get("pswpin", 0)) + int(kv.get("pswpout", 0))


def _rate_since_last(seconds, read, now=time.time, path=None, wait=time.sleep):
    """Pages per second. The counter only grows, so the previous pass's reading (kept in
    state/hog/paging.json, at most PAGING_KEEP_S old) gives the rate with no 1 s wait. No fresh reading: the wait as before."""
    f = Path(path) if path else _paging_file()
    t, n = now(), read()
    try:
        old = json.loads(f.read_text(encoding="utf-8"))
        dt = t - float(old["t"])
        rate = (n - int(old["n"])) / dt if 1.0 <= dt <= PAGING_KEEP_S and n >= int(old["n"]) else None
    except (OSError, ValueError, KeyError, TypeError):
        rate = None
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"t": t, "n": n}), encoding="utf-8")
    except OSError:
        pass
    if rate is not None:
        return round(rate, 1)
    wait(seconds)
    return round((read() - n) / seconds, 1)


def _paging_file():
    from ..core import settings
    return settings.state_root() / "state" / "hog" / "paging.json"


def _most_handles(rows):
    """The ten processes with the most handles: [[pid, name, n]]; a process is asked only when its row has no count."""
    hs = []
    for r in rows:
        try:
            n = r.get("handles")
            hs.append([r["pid"], r["name"] or "?", psutil.Process(r["pid"]).num_handles() if n is None else n])
        except Exception:   # noqa: BLE001 - protected or gone
            pass
    return sorted(hs, key=lambda r: -r[2])[:10]


def limits(rows=None):
    """Kernel limits that freeze a computer while RAM still looks fine (2026-11-23: 802 terminal windows exhausted the
    desktop heap; nothing could open a window). -> {windows, gui: [[pid, name, gdi, user]], handles: [[pid, name, n]],
    procs, by_name: {name: n}, paging, pagefile_pct}. Every part is optional: a part that cannot be read is absent,
    never guessed. Never raises."""
    out = {}
    try:
        rows = rows if rows is not None else [{"pid": p.info["pid"], "name": p.info["name"]}
                                              for p in table_iter(["pid", "name"])]
        names = {r["pid"]: r["name"] or "?" for r in rows}
        out["procs"] = len(rows)
        by = {}
        for n in names.values():
            by[n.lower()] = by.get(n.lower(), 0) + 1
        out["by_name"] = by
        if sys.platform == "win32":
            from .consoles import window_counts
            out["windows"] = sum(window_counts().values())
            gui = _gui_counts(list(names))
            out["gui"] = sorted(([pid, names[pid], g, u] for pid, (g, u) in gui.items()), key=lambda r: -max(r[2:]))[:10]
            out["handles"] = _most_handles(rows)
        out["pagefile_pct"] = psutil.swap_memory().percent
        out["paging"] = _paging_rate()
    except Exception as e:  # noqa: BLE001 - a part that fails is reported missing, the watch goes on
        out["why"] = str(e)[:120]
    return out


def boot_time():
    try:
        import psutil
        return psutil.boot_time()
    except Exception:
        return None


def gather(cfg, keep=(), with_temp=True, now=None):
    procs, alive, rows = processes(cfg["sample_top"], keep)
    return {"t": now or time.time(), "host": sys.platform, "boot_t": boot_time(), "ram": ram(), "commit": commit(), "procs": procs,
            "alive": alive, "table": [[r["pid"], r["ppid"], r["ctime"], r["name"], r["rss"]] for r in rows],
            "lms": lms(rows, cfg), "ollama": ollama(rows, cfg), "disks": disks(),
            "limits": limits([{k: r[k] for k in ("pid", "name", "handles")} for r in rows]),
            "temp": temp() if with_temp else {"c": None, "sensor": None}}
