"""Speed proof: synthetic logs made at test time (never committed), read through the incremental reader.

`flow bench --mb 1024` writes the log in a scratch folder, reads it, and reports time, MB/s and the RAM peak. Python
allocations are traced (tracemalloc) so the peak is the same number on every system. Tracing slows Python down, so the time is taken in a first read without it.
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


def _count(path, block):
    """The lines of one full read that hold 'error:', the last one too when it has no line end."""
    n, tail = 0, b""

    def handle(_p, data):
        nonlocal n, tail
        data = tail + data
        cut = data.rfind(b"\n") + 1
        n += data[:cut].count(b"error:")
        tail = data[cut:]
    index = Path(path).with_suffix(".idx")
    index.unlink(missing_ok=True)                    # an index of an earlier read would skip what it has seen
    incremental.scan([path], str(index), handle, block)
    return n + tail.count(b"error:")


def read_once(path, block=incremental.BLOCK):
    """Count the lines holding 'error:' with constant memory; returns (lines, seconds, python_peak_mb)."""
    t = time.perf_counter()
    hits = _count(path, block)
    dt = time.perf_counter() - t
    tracemalloc.start()
    _count(path, block)
    peak = tracemalloc.get_traced_memory()[1] / (1 << 20)
    tracemalloc.stop()
    return hits, dt, peak


def verdict(rows):
    """-> (words, exit code). One size draws no line: nothing is claimed about it."""
    if len(rows) < 2:
        return "NOT CHECKED (it takes two sizes)", 0
    ok = is_flat_and_linear(rows)
    return str(ok), 0 if ok else 3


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
