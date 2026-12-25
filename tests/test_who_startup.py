"""who startup: what starts with the computer, what is new since the accepted list, Fieldkit's own entries against its
own rule (a job for once a day or less never starts at a logon). Pure readers on recorded text; nothing is started."""
import types

from fieldkit.who import startup, storm
from fieldkit.zero import schedule

TASK = """<!-- \\{name} -->
<Task version="1.4"><Triggers>{triggers}</Triggers><Settings><Enabled>{on}</Enabled></Settings>
<Actions><Exec><Command>{command}</Command><Arguments>{args}</Arguments></Exec></Actions></Task>
"""
TIMER5 = "<TimeTrigger><Enabled>true</Enabled><Repetition><Interval>PT5M</Interval></Repetition></TimeTrigger>"
WEEKLY = "<CalendarTrigger><ScheduleByWeek><WeeksInterval>1</WeeksInterval></ScheduleByWeek></CalendarTrigger>"
LOGON = "<LogonTrigger><Enabled>true</Enabled></LogonTrigger>"
TASKS = "<Tasks>" + "".join(TASK.format(name=n, triggers=t, on=on, command=c, args=a) for n, t, on, c, a in (
    ("Fieldkit keeper", TIMER5 + LOGON, "true", "pythonw.exe", "-m fieldkit keeper tick"),
    ("Fieldkit scorecard audit", WEEKLY + LOGON, "true", "pythonw.exe", "-m fieldkit models scorecard"),
    ("Fieldkit nightly", WEEKLY, "true", "pythonw.exe", "-m fieldkit night"),
    ("Vendor updater", WEEKLY + LOGON, "true", "updater.exe", "/c &quot;a &amp; b&quot;"),
    ("Switched off", LOGON, "false", "off.exe", ""))) + "</Tasks>"
# The header and row shapes of `autorunsc64 -a l -c -nobanner`, read on a Windows 11 laptop on 2026-12-25.
AUTORUNS = (
    "Time,Entry Location,Entry,Enabled,Category,Profile,Description,Company,Image Path,Version,Launch String\r\n"
    "4/1/2024 8:26:32 AM,HKLM\\System\\CurrentControlSet\\Control\\Terminal Server\\Wds\\rdpwd\\StartupPrograms,,,Logon,System-wide,,,,,\r\n"
    "12/9/2026 3:54:41 AM,HKLM\\System\\CurrentControlSet\\Control\\Terminal Server\\Wds\\rdpwd\\StartupPrograms,rdpclip,enabled,Logon,System-wide,RDP Clipboard Monitor,Microsoft Corporation,c:\\windows\\system32\\rdpclip.exe,10.0,rdpclip\r\n"
    "1/1/2026 1:00:00 AM,HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Run,Thing,enabled,Logon,System-wide,,,c:\\thing.exe,1.0,thing.exe\r\n"
    "1/1/2026 1:00:00 AM,HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Run,Asleep,disabled,Logon,System-wide,,,c:\\asleep.exe,1.0,asleep.exe\r\n")


def test_tasks_that_a_logon_sets_off_are_listed_with_how_often_they_run():
    got = {e["name"]: e for e in startup.tasks(TASKS)}
    assert sorted(got) == ["\\Fieldkit keeper", "\\Fieldkit scorecard audit", "\\Vendor updater"], "timer-only and switched-off tasks are not startup"
    assert got["\\Fieldkit keeper"]["every"] == 5 and got["\\Fieldkit scorecard audit"]["every"] == 7 * 1440
    assert got["\\Vendor updater"]["runs"] == 'updater.exe /c "a & b"' and not got["\\Vendor updater"]["mine"]
    every = {e["name"]: e["when"] for e in startup.tasks(TASKS, only_start=False)}
    assert every["\\Fieldkit nightly"] == "timer" and "\\Switched off" not in every
    assert [startup.minutes(x) for x in ("PT5M", "PT1H", "P1D", "soon", "P")] == [5, 60, 1440, None, None]


def test_only_fieldkits_own_long_jobs_are_judged():
    found = startup.findings(startup.tasks(TASKS))
    assert len(found) == 1 and found[0].startswith("\\Fieldkit scorecard audit: a job for once every 7 day(s)"), found
    assert "logon" in found[0] and "fieldkit zero schedule" in found[0]


def test_autoruns_rows_keep_the_enabled_entries():
    rows = startup.autoruns_rows(AUTORUNS)
    assert [(e["name"], e["runs"]) for e in rows] == [("rdpclip", "rdpclip"), ("Thing", "thing.exe")]
    assert rows[0]["kind"] == "autoruns" and rows[0]["where"].endswith("StartupPrograms")
    assert startup.autoruns_rows("") == [] and startup.autoruns_rows("no header here\r\n") == []


def _windows(monkeypatch, said, code=0):
    monkeypatch.setattr(startup, "run_keys", lambda: [startup.entry("run key", "HKLM\\Run", "Thing", "thing.exe")])
    monkeypatch.setattr(startup, "startup_folders", lambda: [])
    monkeypatch.setattr(startup, "services", lambda: [])
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        if cmd[0] == "schtasks":
            return types.SimpleNamespace(returncode=0, stdout=TASKS)
        return types.SimpleNamespace(returncode=code, stdout=b"\xff\xfe" + said.encode("utf-16-le"))
    return run, calls


def test_autoruns_only_adds_and_is_never_told_to_accept_a_license(monkeypatch):
    run, calls = _windows(monkeypatch, AUTORUNS)
    found, sources, notes = startup.windows("autorunsc64.exe", run)
    assert [e["name"] for e in found if e["kind"] == "autoruns"] == ["rdpclip"], "Thing was read from the Run key already"
    assert sources[-1] == "Autoruns" and notes == []
    assert calls[-1] == ["autorunsc64.exe", "-a", "l", "-c", "-nobanner"] and not any("eula" in str(c).lower() for c in calls)


def test_without_autoruns_the_other_places_are_the_answer(monkeypatch):
    run, calls = _windows(monkeypatch, AUTORUNS, code=1)
    found, sources, notes = startup.windows("autorunsc64.exe", run)
    assert len(found) == 4 and "Autoruns" not in sources and "gave no list" in notes[0]
    found, sources, notes = startup.windows(None, run)
    assert len(found) == 4 and "license" in notes[0] and len(calls) == 3, "no Autoruns path, no Autoruns start"


def test_the_first_look_remembers_and_a_later_look_never_moves_the_list(tmp_path):
    path = tmp_path / "who" / "seen.json"
    first = [startup.entry("run key", "HKCU\\Run", "Thing", "thing.exe"), startup.entry("run key", "HKCU\\Run", "Old", "old.exe")]
    r = startup.startup(entries=first, path=path, now=1_000)
    assert r["first"] and r["remembered"] and r["total"] == 2
    later = [startup.entry("run key", "HKCU\\Run", "Thing", "other.exe"), startup.entry("run key", "HKCU\\Run", "New", "new.exe")]
    for _ in range(2):                                   # people look twice: the second look says the same
        r = startup.startup(entries=later, path=path)
        assert not r["first"] and r["since"] == 1_000 and "remembered" not in r
        assert [e["name"] for e in r["new"]] == ["New"] and [e["name"] for e in r["changed"]] == ["Thing"]
        assert r["gone"] == ["run key|HKCU\\Run|Old"]
    said = []
    startup.say(r, out=said.append)
    assert said[0].endswith("1 new, 1 changed, 1 gone") and said[-1].startswith("NEXT: fieldkit who startup --seen")
    startup.startup(entries=later, path=path, seen=True)
    r = startup.startup(entries=later, path=path)
    assert (r["new"], r["changed"], r["gone"]) == ([], [], [])
    assert startup.startup(entries=[], path=tmp_path / "none.json").get("remembered") is None, "an empty read is never remembered"


def test_linux_places_are_read_from_their_own_text(tmp_path):
    (tmp_path / "a.desktop").write_text("[Desktop Entry]\nName=A\nExec=a --start\n", encoding="utf-8")
    assert [(e["name"], e["runs"]) for e in startup.desktop_files([tmp_path, tmp_path / "missing"])] == [("a.desktop", "a --start")]
    units = startup.unit_rows("cron.service enabled enabled\n\nfieldkit-link.service enabled enabled\n", "user")
    assert [(e["name"], e["mine"], e["when"]) for e in units] == [("cron.service", False, "logon"), ("fieldkit-link.service", True, "logon")]
    assert startup.unit_rows("a.service enabled\n", "system")[0]["when"] == "boot"
    cron = startup.cron_rows("# m h\n0 5 * * * daily\n@reboot /usr/bin/thing --go\n")
    assert [(e["name"], e["runs"]) for e in cron] == [("/usr/bin/thing", "/usr/bin/thing --go")]
    assert startup.read(platform="plan9")[2] == ["no reader for plan9: nothing was read"]


def test_a_storm_near_the_computers_start_points_to_the_startup_list():
    assert "fieldkit who startup" in storm.near_start(1_000, 1_600, boot=900)[0]
    assert storm.near_start(900 + storm.NEAR_START + 1, 900 + storm.NEAR_START + 600, boot=900) == []
    assert storm.near_start(100, 800, boot=900) == [], "a stretch before the start is not near it"


def test_after_an_update_fieldkits_own_entries_are_checked():
    lines = schedule.own_startup(read=lambda: (startup.tasks(TASKS), [], []))
    assert len(lines) == 1 and lines[0].startswith("CHECK \\Fieldkit scorecard audit")

    def broken():
        raise OSError("no scheduler here")
    assert schedule.own_startup(read=broken) == []
