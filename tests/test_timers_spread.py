"""2026-12-25, after a logon on the owner's laptop: the weekly scorecard ran (a logon trigger on a weekly task), read
2.4 GB of logs with 0.6 GB of memory, and every Fieldkit timer started in the same second of every fifth minute.
The timers now start apart, a rare job is never started by a logon, a boot or a load, and the scorecard keeps the
fields it reads, packed. Proof plan: tests/timers_spread_mutations.yaml."""
import datetime as dt
import json
import os
import time

import pytest

from fieldkit.hog import install as hog_install
from fieldkit.lifecycle import keeper, scorecard, scorecard_cost
from fieldkit.thermal import keeper as thermal
from fieldkit.zero import schedule

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")

WIN = dict(python=r"C:\py\python.exe", root=r"C:\fk", user=r"PC\someone")


def start_of(xml):
    return xml.split("<StartBoundary>")[1].split("</StartBoundary>")[0]


def test_each_timer_starts_at_a_second_of_its_own():
    starts = [start_of(schedule.task_xml(**WIN, every=job["every"], job=job))
              for job in (schedule.NET, schedule.WATCH, keeper.JOB, scorecard.JOB)]
    starts += [start_of(hog_install.task_xml(**WIN)), start_of(thermal.task_xml(**WIN))]
    assert len(set(starts)) == len(starts), starts
    assert "2026-01-01T00:00:00" not in starts
    five = {schedule.offset_s(name, 5) for name in (schedule.WATCH["task"], keeper.JOB["task"], hog_install.TASK, thermal.TASK)}
    assert len(five) == 4 and all(0 <= s < 300 for s in five)                    # inside their own five minutes
    assert schedule.offset_s("Fieldkit keeper", 5) == schedule.offset_s("Fieldkit keeper", 5)   # the same on every computer
    assert 0 <= schedule.offset_s(scorecard.JOB["task"], scorecard.WEEK_MIN) < 3600


def test_the_linux_timers_do_not_fire_in_the_same_second():
    for timer in (schedule.systemd_units("py", "/r", every=5, job=keeper.JOB)[1], hog_install.systemd_units("py", "/r")[1]):
        assert "RandomizedDelaySec=60\nFixedRandomDelay=true\n" in timer and "Persistent=true" in timer


def test_a_weekly_job_is_never_started_by_a_logon_a_boot_or_a_load():
    weekly, often = scorecard.JOB, schedule.NET
    assert weekly["every"] >= schedule.LONG_MIN > often["every"]
    x = schedule.task_xml(**WIN, every=weekly["every"], job=weekly)
    assert "LogonTrigger" not in x and "<StartWhenAvailable>true</StartWhenAvailable>" in x     # a missed week still runs
    timer = schedule.systemd_units("py", "/r", every=weekly["every"], job=weekly)[1]
    assert "OnBootSec" not in timer and "OnCalendar=weekly" in timer and "Persistent=true" in timer
    assert "<key>RunAtLoad</key><false/>" in schedule.launchd_plist("py", "/r", every=weekly["every"], job=weekly)
    x = schedule.task_xml(**WIN, every=often["every"], job=often)                # a frequent job still starts after a logon,
    delay = int(x.split("<Delay>PT")[1].split("S</Delay>")[0])                   # two to six minutes later
    assert "<LogonTrigger>" in x and 120 <= delay < 360
    assert "OnBootSec=3min" in schedule.systemd_units("py", "/r", every=often["every"], job=often)[1]
    assert "<key>RunAtLoad</key><true/>" in schedule.launchd_plist("py", "/r", every=often["every"], job=often)


def test_the_timers_run_is_due_once_a_week(tmp_path):
    now = dt.datetime.now(dt.timezone.utc)
    report = tmp_path / scorecard.OUT_NAME
    assert scorecard.due(report, now)                                            # no report yet
    report.write_text("x", encoding="utf-8")
    assert not scorecard.due(report, now)                                        # written just now
    old = time.time() - 6 * 86400
    os.utime(report, (old, old))
    assert not scorecard.due(report, now)                                        # six days: not yet
    old = time.time() - 7 * 86400
    os.utime(report, (old, old))
    assert scorecard.due(report, now)


def test_the_scheduled_run_ends_at_once_on_a_young_report_and_is_counted_when_it_runs(tmp_path, monkeypatch, capsys):
    ran, noted = [], []

    class Meter:
        @staticmethod
        def note_loop(name):
            noted.append(name)

    monkeypatch.setattr(scorecard, "run", lambda a, today, life, out: ran.append(str(out)) or 0)
    monkeypatch.setattr(scorecard, "background", lambda: Meter)
    assert scorecard.JOB["args"][-1] == "--scheduled"
    assert scorecard.main(["--scheduled", "--out", str(tmp_path)]) == 0          # no report: it runs, low and counted
    assert ran == [str(tmp_path)] and noted == [scorecard.LOOP]
    (tmp_path / scorecard.OUT_NAME).write_text("x", encoding="utf-8")
    assert scorecard.main(["--scheduled", "--out", str(tmp_path)]) == 0          # a young report: nothing is read
    assert len(ran) == 1 and len(noted) == 1 and "under a week old" in capsys.readouterr().out
    assert scorecard.main(["--out", str(tmp_path)]) == 0                         # asked by a person: it runs, not as a loop
    assert len(ran) == 2 and len(noted) == 1


def transcript(path, n):
    """n assistant lines; each message is written twice (as the agents do) with the fields a usage record really has."""
    with open(path, "w", encoding="utf-8") as f:
        for i in range(n):
            usage = {"input_tokens": i, "output_tokens": 7 + i, "cache_read_input_tokens": 1000 + i,
                     "cache_creation_input_tokens": 30, "cache_creation": {"ephemeral_5m_input_tokens": 10,
                                                                             "ephemeral_1h_input_tokens": 20},
                     "speed": "fast" if i % 2 else "standard", "service_tier": "standard", "inference_geo": "not_available",
                     "server_tool_use": {"web_search_requests": 0, "web_fetch_requests": 0}, "iterations": [{"n": i}] * 4}
            for part in range(2):
                f.write(json.dumps({"type": "assistant", "timestamp": f"2026-12-01T10:{i % 60:02d}:00Z", "uuid": f"u{i}-{part}",
                                    "isSidechain": i % 5 == 0, "message": {"id": f"msg_{i:06d}", "model": "claude-sonnet-5-5",
                                                                           "usage": dict(usage, output_tokens=7 + i + part),
                                                                           "content": [{"type": "text", "text": "x" * 200}]}}) + "\n")


def test_the_scorecard_keeps_the_usage_fields_packed_and_loses_none(tmp_path):
    f = tmp_path / "s.jsonl"
    transcript(f, 2000)
    s = scorecard.read_transcript(str(f))
    assert isinstance(s["usage_rows"], bytes) and len(s["usage_rows"]) < 2000 * 40    # 4,000 records, under 40 bytes a message
    rows = list(scorecard.usage_rows(s["usage_rows"]))
    assert len(rows) == 4000 and set(rows[0]["message"]["usage"]) == set(scorecard.USAGE_KEYS)
    packed = scorecard_cost.messages(scorecard, str(f), s["usage_rows"])
    assert packed == scorecard_cost.messages(scorecard, str(f)) and len(packed) == 2000     # the same as a second full read
    assert packed["msg_000001"]["fast"] and packed["msg_000005"]["side"]
    assert packed["msg_000003"]["tok"] == {"input": 3, "output": 11, "cache_read": 1003, "cache_write_5m": 10,
                                           "cache_write_1h": 20}


def test_a_runs_table_is_built_when_asked_and_not_kept(tmp_path):
    f = tmp_path / "s.jsonl"
    transcript(f, 3)
    s = scorecard.read_transcript(str(f))
    run = scorecard_cost.claude_runs(scorecard, [s], {})[0]
    assert len(scorecard_cost.messages_of(scorecard, run)) == 3 and run["msgs"] is None
    assert scorecard_cost.messages_of(scorecard, dict(run, msgs={"a": 1})) == {"a": 1}       # another agent's ready table


ADAPTER = {"time": "timestamp", "tokens": {"record": "turn", "model": "model", "input": "in", "output": "out"}}


def test_another_agents_log_is_read_line_by_line_and_a_torn_one_gives_no_tokens(tmp_path, monkeypatch):
    f = tmp_path / "log.jsonl"
    line = json.dumps({"type": "turn", "timestamp": "2026-12-01T10:00:00Z", "model": "gpt-9", "in": 5, "out": 7})
    f.write_text(line + "\n" + line + "\n", encoding="utf-8")
    monkeypatch.setattr(scorecard.Path, "read_bytes", lambda self: pytest.fail("the whole file was read as one text"))
    run = scorecard_cost.jsonl_run(scorecard, "codex", ADAPTER, str(f))
    assert len(run["msgs"]) == 2 and run["model"] == "gpt-9"

    def torn(path):
        yield line
        raise OSError("the file ends in the middle")

    monkeypatch.setattr(scorecard, "_lines_of", torn)
    assert scorecard_cost.jsonl_run(scorecard, "codex", ADAPTER, str(f))["msgs"] == {}       # no tokens, not a guess


def test_a_second_run_opens_no_unchanged_log_and_a_changed_one_or_another_reader_is_read_again(tmp_path, monkeypatch):
    """G19.128: a finished session's log never changes; its result is kept by path, size and time changed."""
    f, g = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    transcript(f, 5)
    transcript(g, 5)
    monkeypatch.setenv("FIELDKIT_SCORECARD_CACHE", str(tmp_path / "kept" / "reads.sqlite"))
    opened = []
    real = scorecard.read_transcript
    monkeypatch.setattr(scorecard, "read_transcript", lambda p: opened.append(str(p)) or real(p))
    since = scorecard.dt.datetime(2020, 1, 1, tzinfo=scorecard.dt.timezone.utc)
    first = scorecard.read_transcripts([str(f), str(g)], since)
    assert len(opened) == 2
    second = scorecard.read_transcripts([str(f), str(g)], since)
    assert len(opened) == 2, "an unchanged log is not opened again"
    assert [(a["id"], a["at"], a["models"], a["branches"], a["prs"], a["usage_rows"]) for a in second] == \
           [(a["id"], a["at"], a["models"], a["branches"], a["prs"], a["usage_rows"]) for a in first]
    transcript(g, 6)                                                       # one log changed: only it is read again
    scorecard.read_transcripts([str(f), str(g)], since)
    assert opened[2:] == [str(g)]
    monkeypatch.setattr(scorecard, "reader_version", lambda: "another reader")   # another version's result is not trusted
    scorecard.read_transcripts([str(f), str(g)], since)
    assert len(opened) == 5
