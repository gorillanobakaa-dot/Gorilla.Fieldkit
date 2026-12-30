"""The one place a test starts tracemalloc (G19.163): a peak over its limit is measured again, the least counts."""
import tracemalloc


def peak(fn, limit, tries=3):
    """The memory peak of fn, measured again (three times at most) while it is over `limit`; the least one counts.
    tracemalloc counts every thread of the test process, and another thread only ever adds: 2026-12-25 a 240 KB limit
    read 272 KB on a change that touched neither the reader nor the test. A reader that holds the file is over each time."""
    peaks = []
    while len(peaks) < tries and (not peaks or peaks[-1] >= limit):
        tracemalloc.start()
        try:
            fn()
            peaks.append(tracemalloc.get_traced_memory()[1])
        finally:
            tracemalloc.stop()
    return min(peaks)


def held(fn, limit, tries=3):
    """The memory still held by what fn returns, measured again like peak() while it is over `limit`; the least one counts."""
    sizes = []
    while len(sizes) < tries and (not sizes or sizes[-1] >= limit):
        tracemalloc.start()
        try:
            kept = fn()
            sizes.append(tracemalloc.get_traced_memory()[0])
            del kept
        finally:
            tracemalloc.stop()
    return min(sizes)
