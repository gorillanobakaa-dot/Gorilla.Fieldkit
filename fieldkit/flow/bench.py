"""Speed proof: synthetic logs made at test time (never committed), read through the incremental reader.

`flow bench --mb 1024` writes the log in a scratch folder, reads it, and reports time, MB/s and the RAM peak. Python
allocations are traced (tracemalloc) so the peak is the same number on every system; the OS peak is added where known.
"""
import os
import shutil
import tempfile
import time
import tracemalloc
from pathlib import Path

from . import incremental

LINE = (b'{"type":"assistant","ts":"2026-12-21T10:00:00Z","msg":"promise: I will fix the build, '
        b'error: cargo build failed exit 101"}\n')


def make_log(path, mb):
    """Stream `mb` MB of JSONL; memory stays one block."""
    chunk = LINE * (((1 << 20) // len(LINE)) + 1)
    left = mb << 20
    with open(path, "wb") as f:
        while left > 0:
            f.write(chunk[:min(len(chunk), left)])
            left -= len(chunk)


def free_disk_mb(folder):
    return shutil.disk_usage(folder).free >> 20


def largest_that_fits(folder, wanted_mb, margin=0.1):
    room = int(free_disk_mb(folder) * (1 - margin))
    return min(wanted_mb, room), room


def read_once(path, block=incremental.BLOCK):
    """Count the lines holding 'error:' with constant memory; returns (lines, seconds, python_peak_mb)."""
    n = [0]
    tail = [b""]
    def handle(_p, data):
        data = tail[0] + data
        cut = data.rfind(b"\n") + 1
        n[0] += data[:cut].count(b"error:")
        tail[0] = data[cut:]
    tracemalloc.start()
    t = time.perf_counter()
    incremental.scan([path], str(Path(path).with_suffix(".idx")), handle, block)
    dt = time.perf_counter() - t
    peak = tracemalloc.get_traced_memory()[1] / (1 << 20)
    tracemalloc.stop()
    return n[0], dt, peak


def curve(sizes_mb, folder=None, block=incremental.BLOCK):
    """One row per size: {mb, seconds, mbs, peak_mb, hits}. The log is deleted after each size."""
    rows = []
    d = Path(folder or tempfile.mkdtemp(prefix="fk-flow-bench-"))
    d.mkdir(parents=True, exist_ok=True)
    try:
        for mb in sizes_mb:
            p = d / f"synthetic-{mb}.jsonl"
            make_log(p, mb)
            hits, dt, peak = read_once(p, block)
            rows.append({"mb": mb, "seconds": round(dt, 3), "mbs": round(mb / max(dt, 1e-9)), "peak_mb": round(peak, 2),
                         "hits": hits})
            for q in (p, p.with_suffix(".idx")):
                try:
                    os.remove(q)
                except OSError:
                    pass
    finally:
        shutil.rmtree(d, ignore_errors=True)
    return rows


def is_flat_and_linear(rows, ram_slack_mb=8.0, hits_tolerance=0.02):
    """Linear: work found grows with size (exact, not timed). Flat: RAM peak of the largest within slack of the smallest."""
    if len(rows) < 2:
        return False
    a, z = rows[0], rows[-1]
    ratio = z["mb"] / a["mb"]
    linear = abs(z["hits"] / max(a["hits"], 1) - ratio) <= ratio * hits_tolerance
    flat = z["peak_mb"] <= a["peak_mb"] + ram_slack_mb
    return linear and flat
