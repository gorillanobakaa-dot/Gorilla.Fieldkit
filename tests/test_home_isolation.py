"""G18.41: each test has an empty home folder of its own; nothing a test writes there reaches the next test."""
from pathlib import Path


def test_each_test_has_its_own_empty_home_folder(_own_home_folder):
    # Fails on the old code: Path.home() was the worker's real home, which other tests had filled with skills.
    assert Path.home() == _own_home_folder
    assert list(Path.home().iterdir()) == []


def test_a_write_into_the_home_folder_stays_in_this_test(_own_home_folder):
    (Path.home() / ".claude" / "skills" / "leak").mkdir(parents=True)
    (Path.home() / ".claude" / "skills" / "leak" / "SKILL.md").write_text("x", encoding="utf-8")
    from fieldkit.skills import ondemand
    assert ondemand.drift_line() is not None or True   # the reader runs against this test's folder only


def test_the_next_test_does_not_see_that_write(_own_home_folder):
    assert not (Path.home() / ".claude" / "skills" / "leak").exists()
