"""G19.518: the computer is measured once, sorted into a class, and every session is told how far to push it."""
import json

import pytest

from fieldkit.core import machine
from fieldkit.lifecycle import routing, watch

PAR = {"use_percent": {"modern": 80, "old": 50}}
L15 = {"threads": 12, "cores": 10, "ram_gib": 63.7, "ram_type": "DDR4", "disks": ["nvme"]}


@pytest.mark.parametrize("name,prof,klass,percent", [
    ("the laptop of 2026-12-28", L15, "modern", 80),
    ("a 2011 laptop: two cores, 4 GB, a spinning disk", {"threads": 2, "ram_gib": 3.8, "disks": ["hdd"]}, "old", 50),
    ("one spinning disk beside an SSD is enough", dict(L15, disks=["ssd", "hdd"]), "old", 50),
    ("four threads on an SSD with 16 GB", dict(L15, threads=4, ram_gib=15.8, disks=["ssd"]), "old", 50),
    ("4 GB with eight threads", dict(L15, threads=8, ram_gib=3.9), "old", 50),
    ("a disk nobody could read is the slowest", dict(L15, disks=["unknown"]), "old", 50),
    ("no disk list at all", {"threads": 12, "ram_gib": 64}, "old", 50),
])
def test_the_weakest_part_decides_the_class_and_the_share(name, prof, klass, percent):
    assert machine.klass(prof) == klass and machine.share(prof, PAR) == percent, name


@pytest.mark.parametrize("media,bus,spindle,kind", [
    ("HDD", "SATA", 5400, "hdd"), ("3", "11", 7200, "hdd"), ("Unspecified", "SATA", 5400, "hdd"),
    ("SSD", "NVMe", 0, "nvme"), ("4", "17", None, "nvme"), ("SSD", "SATA", 0, "ssd"), ("Unspecified", "USB", None, "unknown"),
])
def test_a_disk_is_named_from_what_the_system_says(media, bus, spindle, kind):
    assert machine.disk_kind(media, bus, spindle) == kind


def test_the_profile_is_measured_once_and_saved(tmp_path):
    calls, where = [], tmp_path / "state" / "machine.json"
    def once():
        calls.append(1)
        return dict(L15)
    assert machine.profile(where, measure=once) == L15 and machine.profile(where, measure=once) == L15
    assert calls == [1] and json.loads(where.read_text(encoding="utf-8"))["disks"] == ["nvme"]


def test_a_reader_that_fails_gives_an_unknown_disk_never_a_guess():
    prof = machine.measure("win32", readers={"win32": lambda: 1 / 0})
    assert prof["disks"] == ["unknown"] and prof["ram_type"] == "unknown" and machine.klass(prof) == "old"
    assert machine.measure("sunos5", readers={})["disks"] == ["unknown"]


def test_linux_reads_the_disk_kind_from_files_and_starts_no_program(tmp_path):
    for name, spin in (("sda", "1"), ("nvme0n1", "0"), ("sdb", "0"), ("loop0", "0")):
        (tmp_path / name / "queue").mkdir(parents=True)
        (tmp_path / name / "queue" / "rotational").write_text(spin + "\n", encoding="ascii")
    assert machine._linux(str(tmp_path)) == (["nvme", "hdd", "ssd"], "unknown")


def test_the_sentence_says_what_the_computer_is_and_how_far_to_push_it():
    line = machine.line(L15, PAR)
    assert line == ("THIS COMPUTER: 12 processor threads, 63.7 GiB memory (DDR4), NVMe disk: modern class, use at most "
                    "80 % of it; past that line new work waits")
    old = machine.line({"threads": 2, "ram_gib": 3.8, "ram_type": "unknown", "disks": ["hdd"]}, PAR)
    assert "2 processor threads, 3.8 GiB memory, spinning disk: old class, use at most 50 %" in old


def test_every_session_gets_the_sentence_beside_the_job_places(monkeypatch):
    monkeypatch.setattr(machine, "profile", lambda: dict(L15))
    words = watch.machine_words()
    assert words.startswith(" | THIS COMPUTER: 12 processor threads") and "use at most 80 %" in words
    monkeypatch.setattr(machine, "profile", lambda: 1 / 0)
    assert watch.machine_words() == ""                       # a hook informs, it never fails


def test_the_settings_file_carries_the_owner_s_80_and_a_lower_line_for_an_old_computer():
    use = routing.load()["parallel"]["use_percent"]
    assert use["modern"] == 80 and use["old"] < use["modern"]


def test_g19_521_an_old_computer_is_full_by_megabytes_and_programs_not_only_by_share():
    par = {"use_percent": {"modern": 80, "old": 50}, "old_absolute": {"free_mb_floor": 700, "programs_max": 120}}
    m = {"klass": "old", "ram_gb": 64.0, "free_gb": 0.5, "cpu": 1, "programs": 50}
    assert "MB of memory is free" in routing.full_now(m, par)          # 99 % free by share, 500 MB in fact
    assert "programs are alive" in routing.full_now(dict(m, free_gb=50.0, programs=300), par)
    assert routing.full_now(dict(m, free_gb=50.0), par) == ""
    assert routing.full_now(dict(m, klass="modern", programs=300, free_gb=50.0), par) == ""


@pytest.mark.parametrize("name,year", [
    ("Intel(R) Core(TM)2 Duo CPU P8600 @ 2.40GHz", 2008), ("Intel(R) Core(TM) i3 CPU i3-380M", 2010),
    ("Intel(R) Core(TM) i7-2600 CPU @ 3.40GHz", 2011), ("Intel(R) Core(TM) i7-8550U CPU", 2017),
    ("Intel(R) Core(TM) i7-10710U CPU", 2019), ("Intel(R) Core(TM) i7-1065G7 CPU", 2019),
    ("12th Gen Intel(R) Core(TM) i7-1255U", 2021), ("AMD Ryzen 5 3500U", None), ("", None), (None, None)])
def test_the_year_of_a_processor_is_read_from_its_number_and_never_guessed(name, year):
    assert machine.cpu_year(name) == year


def test_an_old_processor_or_a_very_slow_disk_makes_the_old_class():
    assert machine.klass(dict(L15, cpu_year=2011)) == "old" and machine.klass(dict(L15, cpu_year=2013)) == "modern"
    assert machine.klass(dict(L15, disk_mb_s=25)) == "old" and machine.klass(dict(L15, disk_mb_s=500)) == "modern"
    assert machine.klass(dict(L15, cpu_year=None, disk_mb_s=None)) == "modern"        # not read is not old


@pytest.mark.parametrize("disk,mem,want", [
    ("Solid State:   Yes\n Protocol:  PCI-Express", "Type: LPDDR4X", (["nvme"], "LPDDR4X")),
    ("Protocol: SATA\n Solid State:  Yes", "Type: DDR3", (["ssd"], "DDR3")),
    ("Protocol: SATA\n Solid State:  No", "Type: DDR2", (["hdd"], "DDR2")), ("", "", (["unknown"], "unknown"))])
def test_a_mac_says_its_disk_and_memory(monkeypatch, disk, mem, want):
    from types import SimpleNamespace
    from fieldkit import proc
    monkeypatch.setattr(proc, "run", lambda argv, **kw: SimpleNamespace(stdout=disk if argv[0] == "diskutil" else mem))
    assert machine._darwin() == want


def test_the_disk_is_timed_and_leaves_no_file(tmp_path):
    assert machine.disk_speed(tmp_path, mib=1, rounds=1) > 0 and list(tmp_path.iterdir()) == []


def test_a_profile_saved_before_the_processor_was_read_is_measured_once_more(tmp_path):
    where, new = tmp_path / "m.json", dict(L15, at="now", cpu="x")
    where.write_text(json.dumps(dict(L15, at="2026-12-28")), encoding="utf-8")
    assert machine.profile(where, measure=lambda: new) == new
    assert machine.profile(where, measure=lambda: 1 / 0) == new


def test_the_line_falls_with_the_heat_and_never_below_the_pause_line_temperature():
    par = {"use_percent": {"modern": 80}, "heat_falls_from_c": 80}
    at = lambda t: routing.use_line({"klass": "modern", "temp_c": t, "hot": 90.0}, par)  # noqa: E731
    assert [at(None), at(70), at(80), at(85), at(90), at(99)] == [80, 80, 80, 60, 40, 40]
    hot = {"klass": "modern", "temp_c": 85, "hot": 90.0, "cpu": 65, "ram_gb": 64, "free_gb": 60}
    assert "65 % in use" in routing.full_now(hot, par) and routing.full_now(dict(hot, temp_c=75), par) == ""
    assert routing.use_line({"klass": "strange", "temp_c": 85, "hot": 90.0}, par) is None


def test_a_busy_disk_holds_a_new_job_on_an_old_computer_only():
    from types import SimpleNamespace as C
    assert routing.disk_busy(C(busy_time=0), C(busy_time=450), 0.5) == 90
    assert routing.disk_busy(C(read_time=0, write_time=0), C(read_time=400, write_time=900), 0.5) == 100
    assert routing.disk_busy(None, None, 0.5) is None
    par = routing.load()["parallel"]
    m = {"klass": "old", "ram_gb": 4, "free_gb": 3, "cpu": 5, "programs": 50, "disk": 95}
    assert routing.full_now(m, par) == "the disk is 95 % busy" and routing.full_now(dict(m, disk=None), par) == ""
    assert routing.full_now(dict(m, klass="modern"), par) == ""


def test_the_command_shows_the_profile_and_measures_it_anew(monkeypatch, capsys):
    from fieldkit.peers import machine as tags
    saved = dict(L15, cpu="12th Gen", cpu_year=2021, disk_mb_s=500, at="yesterday")
    monkeypatch.setattr(machine, "profile", lambda: saved)
    monkeypatch.setattr(machine, "again", lambda: dict(saved, at="today"))
    assert tags.main(["show"]) == 0
    said = capsys.readouterr().out
    assert said.startswith("THIS COMPUTER") and "about 2021" in said and "500 MB a second" in said and "yesterday" in said
    assert tags.main(["again"]) == 0 and "measured: today" in capsys.readouterr().out
