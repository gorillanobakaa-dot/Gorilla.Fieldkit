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
