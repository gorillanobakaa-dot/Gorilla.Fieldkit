"""G19.533: a red main names the failed machine's saved record, so a refused run log does not hide the failed test."""
from fieldkit.method import mainred

RED = {"state": "red", "pending": False, "first_red": "cf7445d05", "last_green": "b8b42af09", "newest_red": "cf7445d05",
       "url": "https://github.com/o/r/actions/runs/52420735364", "newest_url": "https://github.com/o/r/actions/runs/52420735364",
       "newest_attempt": 1, "merges": []}


def test_g19_533_each_failed_test_machine_has_its_saved_record_named():
    jobs = ["shard (ubuntu-latest, 4)", "test (ubuntu-latest)", "shard (windows-latest, 12)", "e2e", "shard (plan9, 1)"]
    assert mainred.records_of(jobs) == ["test-pass-Linux-4-attempt-1", "test-pass-Windows-12-attempt-1"]
    assert mainred.records_of(["shard (ubuntu-latest, 4)"], 2) == ["test-pass-Linux-4-attempt-2"]
    assert mainred.records_of(None) == [] and mainred.records_of(["test (ubuntu-latest)"]) == []


def test_g19_533_a_red_main_says_how_to_name_the_failed_test_without_the_log():
    r = dict(RED, failed_jobs=["shard (ubuntu-latest, 4)", "shard (windows-latest, 12)", "test (ubuntu-latest)"])
    line = mainred._record_line(r)
    assert len(line) == 1
    assert "gh run download 52420735364 -n test-pass-Linux-4-attempt-1 -D FOLDER" in line[0]
    assert "other failed machines: test-pass-Windows-12-attempt-1" in line[0]
    assert "never ask for the log twice" in line[0]
    assert line[0] in mainred.describe(r)


def test_g19_533_no_record_line_without_a_failed_test_machine_or_a_run():
    assert mainred._record_line(dict(RED, failed_jobs=["e2e"])) == []
    assert mainred._record_line(dict(RED, failed_jobs=None)) == []
    assert mainred._record_line(dict(RED, newest_url="", failed_jobs=["shard (ubuntu-latest, 4)"])) == []
    one = mainred._record_line(dict(RED, failed_jobs=["shard (ubuntu-latest, 4)"]))
    assert "other failed machines" not in one[0]


def test_g19_535_a_red_main_names_the_kept_output_of_the_failed_jobs_first():
    r = dict(RED, failed_jobs=["e2e (windows-latest)"])
    line = mainred._kept_line(r)
    assert len(line) == 1 and "gh run download 52420735364 --pattern 'output-*'" in line[0]
    assert "run log second" in line[0] and line[0] in mainred.describe(r)
    assert mainred._kept_line(dict(RED, failed_jobs=[])) == []
    assert mainred._kept_line(dict(RED, failed_jobs=["e2e"], newest_url="")) == []
