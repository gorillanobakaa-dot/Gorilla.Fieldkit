import sys

import pytest

from fieldkit.method import restrace


def test_line_roundtrips_and_ranks_growth():
    a = {"handles": 100, "gdi": 5, "user": 3}
    text = "\n".join([
        restrace.line("t::small", a, {"handles": 102, "gdi": 5, "user": 3}),
        restrace.line("t::leaky", a, {"handles": 400, "gdi": 5, "user": 9}),
        "noise",
    ])
    assert restrace.worst(text) == [("t::leaky", 300), ("t::small", 2)]
    assert restrace.worst(text, "user") == [("t::leaky", 6)]


def test_enabled_only_when_set():
    assert not restrace.enabled({})
    assert restrace.enabled({restrace.ENV: "1"})


def test_append_flushes_a_readable_line(tmp_path):
    path = tmp_path / restrace.FILE
    restrace.append(path, "t::x", {"handles": 1}, {"handles": 4})
    assert "RESTRACE t::x handles=4(+3)" in path.read_text(encoding="utf-8")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows counters")
def test_sample_counts_this_process_on_windows():
    got = restrace.sample()
    assert got["handles"] > 0 and got["sys_procs"] > 1
    handles = [open(__file__, "rb") for _ in range(50)]
    try:
        assert restrace.sample()["handles"] >= got["handles"] + 50
    finally:
        for h in handles:
            h.close()


@pytest.mark.skipif(sys.platform == "win32", reason="off Windows nothing is counted")
def test_sample_is_empty_off_windows():
    assert restrace.sample() == {}
