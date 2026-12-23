"""G18.27 / finding L38: a cache keyed on a file survives two same-size writes inside one clock tick."""
import os

from fieldkit import filesig


def _rewrite_in_one_tick(p, text):
    st = os.stat(p)
    p.write_text(text, encoding="utf-8")
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))     # the same size AND the same time: one tick


def test_a_same_size_rewrite_in_one_tick_changes_the_signature(tmp_path):
    p = tmp_path / "ledger.json"
    p.write_text("aaaa", encoding="utf-8")
    now = os.stat(p).st_mtime_ns + 1_000                   # the file is fresh: racy
    before = filesig.sig(p, now)
    _rewrite_in_one_tick(p, "bbbb")
    assert filesig.sig(p, now) != before


def test_a_settled_file_costs_one_stat(tmp_path):
    p = tmp_path / "old.json"
    p.write_text("aaaa", encoding="utf-8")
    st = os.stat(p)
    s = filesig.sig(p, st.st_mtime_ns + 60 * 10 ** 9)
    assert s == (st.st_size, st.st_mtime_ns)


def test_a_missing_file_is_none(tmp_path):
    assert filesig.sig(tmp_path / "nope") is None


def test_the_models_cache_sees_a_rewrite_inside_one_tick(tmp_path):
    from fieldkit.lifecycle import models
    p = tmp_path / "m.yaml"
    p.write_text("a: 1\n", encoding="utf-8")
    assert models._parsed(p) == {"a": 1}
    _rewrite_in_one_tick(p, "a: 2\n")
    assert models._parsed(p) == {"a": 2}
