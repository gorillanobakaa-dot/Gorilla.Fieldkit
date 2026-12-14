"""Scaling curve of a scanner or hook (memory design-for-extreme-scale, owner: built for peta-scale and a run of months).

    from fieldkit.core import scalecurve
    scalecurve.curve(fn, make, sizes=(1000, 4000, 16000))   -> [(size, seconds)]
    scalecurve.grows_no_faster_than_n_log_n(points)         -> True / False

A scanner that reads every input twice per item (a quadratic) passes at ten files and stalls a machine at ten million.
A test that calls `assert_scales(fn, make)` fails the day someone adds such a loop. Stdlib only; the same on Windows,
Linux and macOS. The bound is loose on purpose (2x slack over n log n, first size to last): it catches a quadratic, not a noisy clock.
"""
import math
import time

SLACK = 2.0
FLOOR_S = 0.005          # below this a timing is noise: it is raised to the floor before comparing


def curve(fn, make, sizes=(1000, 4000, 16000), repeats=3, clock=time.perf_counter):
    """-> [(size, best seconds)] running fn(make(size)); the best of `repeats` is the one least hit by noise.
    `clock`: a test that proves the check can fail passes a counting clock (work done), so a busy runner cannot
    hide the quadratic (main red 2026-12-14, G15.15)."""
    out = []
    for n in sizes:
        data = make(n)
        best = None
        for _ in range(repeats):
            t = clock()
            fn(data)
            took = clock() - t
            best = took if best is None else min(best, took)
        out.append((n, best))
    return out


def grows_no_faster_than_n_log_n(points, slack=SLACK):
    """-> True when the time ratio, first to last size, stays within slack x the n log n ratio of those sizes
    (the whole range, not step by step: one noisy step cannot hide a quadratic)."""
    (n0, t0), (n1, t1) = points[0], points[-1]
    allowed = (n1 * math.log2(n1 + 1)) / (n0 * math.log2(n0 + 1))
    return max(t1, FLOOR_S) / max(t0, FLOOR_S) <= allowed * slack


def assert_scales(fn, make, sizes=(1000, 4000, 16000)):
    pts = curve(fn, make, sizes)
    assert grows_no_faster_than_n_log_n(pts), f"does not scale: {pts} (a loop inside a loop over the input?)"
    return pts
