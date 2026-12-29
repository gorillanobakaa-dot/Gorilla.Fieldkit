"""G17.98: the keeper says how much of its job places did work (2026-12-23: 286 of 480 place-minutes, counted by hand)."""
import time

from fieldkit.lifecycle import keeper

NOW = time.mktime(time.strptime("2026-12-23 12:00:00", "%Y-%m-%d %H:%M:%S"))


def job(at, reported="", status="done"):
    return {"at": f"2026-12-23 {at}", "reported": f"2026-12-23 {reported}" if reported else "", "status": status}


def test_place_minutes_are_counted_from_start_to_report_inside_the_window():
    led = {"a": job("10:30:00", "11:00:00"),                 # 30 min
           "b": job("09:30:00", "10:10:00"),                 # began before the window: only 10 min of it count
           "c": job("08:00:00", "09:00:00"),                 # all of it before the window
           "d": job("11:50:00", status="started"),           # holds a place: 10 min up to now
           "e": job("07:00:00", status="started"),           # the ledger still calls it started; it holds no place
           "f": job("11:00:00", status="blocked")}           # never reported: nothing is known, nothing is counted
    assert keeper.place_use(led, NOW, 4, 2.0, live={"d"}) == (50, 480)


def test_more_work_than_places_is_never_reported():
    led = {str(i): job("10:00:00", "12:00:00") for i in range(9)}
    assert keeper.place_use(led, NOW, 4, 2.0, live=set()) == (480, 480)


def test_the_status_line_says_the_share(monkeypatch):
    from fieldkit.lifecycle import routing
    monkeypatch.setattr(routing, "running", lambda led: [])
    line = keeper.place_use_line({"a": job("10:00:00", "11:00:00"), "b": job("11:00:00", "11:36:00")}, NOW, cap=4)
    assert line == "job places used in the last 2 h: 20 % (96 of 480 place-minutes)"


def test_g19_554_step6_the_standing_number_names_the_last_day_and_the_average():
    st = {"place_days": [{"at": 1, "pct": 50, "rows": 3, "used": 240, "offered": 480},
                         {"at": 2, "pct": 90, "rows": 3, "used": 432, "offered": 480}]}
    assert keeper.place_day_line(st) == ("job places, last counted day: 90 % (432 of 480 place-minutes); "
                                         "target 80 %; 2-day average 70 %")


def test_g19_554_step6_says_so_before_the_first_day_is_counted():
    assert "not counted yet" in keeper.place_day_line({})
