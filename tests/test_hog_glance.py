"""`hog check` glance: top CPU/RAM, listeners per station, installed copy behind main (fake process data)."""
from fieldkit.hog import glance

L = "python -m fieldkit peers link relay listen --as %s --since 0 --follow"
ROWS = [{"pid": 1, "name": "python.exe", "cmd": L % "claude:a", "cpu": 99.0, "rss": 50 * 2**20},
        {"pid": 2, "name": "python.exe", "cmd": L % "claude:a", "cpu": 98.0, "rss": 50 * 2**20},
        {"pid": 3, "name": "python.exe", "cmd": L % "claude:b", "cpu": 1.0, "rss": 900 * 2**20},
        {"pid": 4, "name": "chrome.exe", "cmd": "chrome", "cpu": 5.0, "rss": 10 * 2**20}]


def test_top_lines_name_fieldkit_command():
    cpu, ram = glance.top_lines(ROWS)
    assert cpu.startswith("top CPU: python.exe 1 peers link relay listen") and "99%" in cpu
    assert ram.startswith("top RAM: python.exe 3") and "900 MB" in ram


def test_duplicate_listeners_flagged():
    assert glance.listeners(ROWS) == {"claude:a": 2, "claude:b": 1}
    assert "DUPLICATES claude:a x2" in glance.listener_line(ROWS)
    assert glance.listener_line(ROWS[2:]).endswith("one each: OK")


def test_installed_behind():
    assert "BEHIND main by 4" in glance.installed_line({"verdict": "BEHIND", "behind": 4})
    assert "OK" in glance.installed_line({"verdict": "OK"})


def test_lines_four():
    assert len(glance.lines(ROWS, {"verdict": "OK"})) == 4
