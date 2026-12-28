from fieldkit.method import slowpart as sp

T0 = 1_800_000_000


def iso(sec):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(T0 + sec, timezone.utc).isoformat()


def run(name, start, end=None):
    return {"name": name, "started_at": iso(start), "completed_at": iso(end) if end is not None else None}


def test_one_slow_part_is_named_and_finished_ones_are_not():
    checks = [run("a", 0, 300), run("b", 0, 360), run("c", 0, 420), run("part 2 on Windows", 0)]
    assert len(sp.slow_parts(checks, T0 + 1200)) == 1          # case is there: 1200 s > 3 x 360 = 1080
    got = sp.slow_parts(checks, T0 + 1200)[0]
    assert got["name"] == "part 2 on Windows" and got["median_s"] == 360
    assert "slow machine" in sp.wait_line(got) and "second copy" in sp.wait_line(got)
    assert sp.slow_parts(checks, T0 + 1200, factor=3) == sp.slow_parts(checks, T0 + 1200)
    assert sp.slow_parts(checks, T0 + 900) == []                # under 3 x median


def test_too_few_finished_sisters_say_nothing():
    assert sp.slow_parts([run("a", 0, 60), run("b", 0)], T0 + 99999) == []
