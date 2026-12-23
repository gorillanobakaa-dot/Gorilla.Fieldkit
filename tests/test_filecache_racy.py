"""G18.27 (L38): two writes of the same size in one clock tick must not be read as one (the class, not one test)."""
import os

from fieldkit.core import filecache


def test_a_fresh_rewrite_of_the_same_size_is_read_again(tmp_path):
    filecache.clear()
    f = tmp_path / "a.txt"
    f.write_text("aaaa", encoding="utf-8")
    assert filecache.load(f, str) == "aaaa"
    st = f.stat()
    f.write_text("bbbb", encoding="utf-8")
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))        # the same tick, the same size
    assert filecache.load(f, str) == "bbbb"


def test_an_old_file_is_cached(tmp_path):
    filecache.clear()
    f = tmp_path / "b.txt"
    f.write_text("x", encoding="utf-8")
    os.utime(f, (1_000_000, 1_000_000))
    calls = []
    filecache.load(f, lambda t: calls.append(1) or t)
    filecache.load(f, lambda t: calls.append(1) or t)
    assert len(calls) == 1
