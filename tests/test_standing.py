"""fieldkit/standing.py (G19.521): a program that stands all day loads its own module only and goes on as a new program
after an update. The job list is read one line at a time."""
import json
import os
import subprocess
import sys
import time
import tracemalloc
import types
from pathlib import Path

import pytest

from fieldkit import standing
from fieldkit.core import lowprio
from fieldkit.lifecycle import tasks
from fieldkit.thermal import brake, journal, watch

ROOT = Path(__file__).resolve().parents[1]
HEAVY = ("fieldkit.cli", "yaml", "argparse")


@pytest.mark.parametrize("line, module, rest", [
    ("thermal watch --forever --target 80", "thermal.watch", ["--target", "80"]),
    ("thermal journal", "thermal.journal", []),
    ("peers link relay listen --as x --follow", "peers.link", ["--as", "x", "--follow"]),
    ("zero listen", "zero.listen", []),
    ("ship ci-wait 12 --merged", "method.train", ["12", "--merged"]),
])
def test_a_standing_command_has_its_own_door(line, module, rest):
    got = standing.door(line.split())
    assert (got[0], got[2]) == (module, rest)


@pytest.mark.parametrize("line", ["", "thermal watch --seconds 60", "thermal watch --forever --json", "thermal status",
                                  "zero listen --help", "peers link send x", "ship push --auto", "ship ci-wait 12 --on peer",
                                  "thermal journal --json"])
def test_every_other_command_goes_the_normal_way(line):
    assert standing.door(line.split()) is None
    assert standing.run(line.split()) is None


def test_the_program_that_stands_loads_neither_the_command_table_nor_yaml(tmp_path):
    code = ("import sys; from fieldkit import standing; from fieldkit.thermal import journal; "
            "journal.run = lambda: print(sorted(set(%r) & set(sys.modules)), 'ran') or 1; "
            "print(standing.run(['thermal', 'journal']))" % (HEAVY,))
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert r.stdout.split("\n")[:2] == ["[] ran", "0"], r.stderr


def test_the_priority_lists_are_read_as_the_yaml_reader_reads_them():
    import yaml
    assert lowprio._lists() == yaml.safe_load(lowprio.CFG.read_text(encoding="utf-8"))


def test_old_code_is_a_loaded_file_written_after_the_start(tmp_path):
    f = tmp_path / "m.py"
    f.write_text("")
    os.utime(f, (1000, 1000))
    mods = {"fieldkit.m": types.SimpleNamespace(__file__=str(f)), "other": types.SimpleNamespace(__file__=__file__),
            "fieldkit.gone": types.SimpleNamespace(__file__=str(tmp_path / "gone.py"))}
    assert standing.outdated(900, now=2000, modules=mods)
    assert not standing.outdated(1100, now=2000, modules=mods)
    assert not standing.outdated(900, now=950, modules=mods), "a file time in the future would start it again for ever"


def test_it_starts_the_same_command_again():
    sent = []
    standing.renew(lambda cmd, cwd: sent.append((cmd, cwd)) or 7, ["thermal", "journal"])
    assert sent == [([sys.executable, "-m", "fieldkit", "thermal", "journal"], os.getcwd())]


def test_the_heat_guard_frees_its_lease_before_the_new_one_starts(tmp_path, monkeypatch):
    monkeypatch.setattr(watch, "CODE_EVERY", 2)
    seen = []

    def renew():
        seen.append(brake.machine_alive(tmp_path))
        return 7
    watch.forever(target=80, say=seen.append, sensor=(lambda: 50.0, False), ticks=9, sleep=lambda s: None,
                  folder=tmp_path, outdated=lambda started: True, renew=renew)
    assert seen.count(False) == 1 and True not in seen and "(pid 7)" in seen[-1]
    said = []
    watch.forever(target=80, say=said.append, sensor=(lambda: 50.0, False), ticks=5, sleep=lambda s: None,
                  folder=tmp_path, outdated=lambda started: False, renew=lambda: said.append("RENEWED"))
    assert "RENEWED" not in said


def test_the_heat_journal_goes_on_as_a_new_program(tmp_path):
    new = []
    n = journal.run(tmp_path, read=lambda: None, sleep=lambda s: None, ticks=500, outdated=lambda s: True,
                    renew=lambda: new.append(1))
    assert (n, new) == (120, [1])
    assert journal.run(tmp_path, read=lambda: None, sleep=lambda s: None, ticks=130, outdated=lambda s: False,
                       renew=lambda: new.append(1)) == 130 and new == [1]


def test_the_job_list_is_never_whole_in_memory(tmp_path, monkeypatch):
    f = tmp_path / "tasks.jsonl"
    f.write_text("".join(json.dumps({"id": f"T-{i % 5}", "note": f"{i}" + "x" * 1000}) + "\n" for i in range(3000)),
                 encoding="utf-8")
    os.utime(f, (time.time() - 60,) * 2)
    monkeypatch.setattr(tasks, "ledger_path", lambda: f)
    monkeypatch.setattr(tasks, "_CACHE", {})
    tracemalloc.start()
    try:
        led = tasks.ledger()
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert len(led) == 5 and led["T-4"]["note"].startswith("2999x")
    assert peak < f.stat().st_size / 4, f"{peak} bytes for a file of {f.stat().st_size}"
