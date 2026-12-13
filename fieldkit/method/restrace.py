"""Per-test handle and desktop-heap trace for Windows CI shards (plan G10.4 d).

Why: some Windows shards freeze (the runner stops answering, the job is cancelled, no run log is kept); the lead is
that something exhausts handles or the desktop heap (0xC0000142). With FIELDKIT_RESOURCE_TRACE=1 tests/conftest.py
appends one line per test to `fieldkit-pytest-restrace.log` next to the shard log (the workflow uploads
`fieldkit-pytest-*.log` with `if: always()`), flushed at once, so the last line names the test that was running and what
the process and the machine held. `worst()` ranks the tests by growth. Linux and macOS: every number is None and
nothing is written.
"""
import os
import sys

ENV = "FIELDKIT_RESOURCE_TRACE"
FILE = "fieldkit-pytest-restrace.log"
KEYS = ("handles", "gdi", "user", "sys_handles", "sys_procs", "sys_threads")


def enabled(env=None):
    return (os.environ if env is None else env).get(ENV) == "1"


def sample():
    """-> {handles, gdi, user (this process), sys_handles, sys_procs, sys_threads (the machine)}; {} off Windows."""
    if sys.platform != "win32":
        return {}
    import ctypes
    from ctypes import wintypes

    out = {}
    k32, u32, ps = ctypes.WinDLL("kernel32"), ctypes.WinDLL("user32"), ctypes.WinDLL("psapi")
    k32.GetCurrentProcess.restype = ctypes.c_void_p
    me = k32.GetCurrentProcess()
    count = wintypes.DWORD()
    k32.GetProcessHandleCount.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
    if k32.GetProcessHandleCount(me, ctypes.byref(count)):
        out["handles"] = count.value
    u32.GetGuiResources.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    out["gdi"], out["user"] = u32.GetGuiResources(me, 0), u32.GetGuiResources(me, 1)

    class Perf(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD)] + [(n, ctypes.c_size_t) for n in (
            "CommitTotal", "CommitLimit", "CommitPeak", "PhysicalTotal", "PhysicalAvailable", "SystemCache",
            "KernelTotal", "KernelPaged", "KernelNonpaged", "PageSize")] + [
            (n, wintypes.DWORD) for n in ("HandleCount", "ProcessCount", "ThreadCount")]

    perf = Perf()
    perf.cb = ctypes.sizeof(perf)
    if ps.GetPerformanceInfo(ctypes.byref(perf), perf.cb):
        out["sys_handles"], out["sys_procs"], out["sys_threads"] = perf.HandleCount, perf.ProcessCount, perf.ThreadCount
    return out


def line(nodeid, before, after):
    """One log line: the test, what it held after, and the change over the test."""
    parts = [f"{k}={after[k]}({after[k] - before.get(k, after[k]):+d})" for k in KEYS if k in after]
    return f"RESTRACE {nodeid} " + " ".join(parts)


def parse(text):
    """-> [(nodeid, {key: (value, delta)})] from a restrace log."""
    rows = []
    for raw in text.splitlines():
        if not raw.startswith("RESTRACE "):
            continue
        node, _, rest = raw[9:].partition(" ")
        vals = {}
        for tok in rest.split():
            key, _, val = tok.partition("=")
            num, _, delta = val.partition("(")
            try:
                vals[key] = (int(num), int(delta.rstrip(")")))
            except ValueError:
                continue
        rows.append((node, vals))
    return rows


def worst(text, key="handles", top=10):
    """-> the `top` tests that grew `key` most, biggest first: [(nodeid, delta)]."""
    ranked = sorted(((n, v[key][1]) for n, v in parse(text) if key in v), key=lambda r: -r[1])
    return [r for r in ranked[:top] if r[1] > 0]


def append(path, nodeid, before, after):
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(line(nodeid, before, after) + "\n")
        handle.flush()
