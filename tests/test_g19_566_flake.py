"""G19.566 step 3: a test that failed and then passed in two bundles of one day is said to Zero once, by name."""
import subprocess

import pytest

from fieldkit.method import batch


@pytest.fixture
def repo(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    return tmp_path


def _log(*tests):
    return [f"FAILED {t} - assert 0" for t in tests]


T = "tests/test_zero_command.py::test_the_whole_hook_process_measured_and_loads_no_yaml"


def test_a_flake_in_two_bundles_is_told_once_by_name(repo):
    said = []
    tell = lambda text: said.append(text) or True
    assert batch.flake_seen(repo, 100, _log(T), [], tell=tell, today="2026-12-29") == []
    assert said == []                                   # one bundle: nothing to say yet
    assert batch.flake_seen(repo, 101, _log(T), [], tell=tell, today="2026-12-29") == [T]
    assert len(said) == 1 and T in said[0] and "#100" in said[0] and "#101" in said[0]
    assert batch.flake_seen(repo, 102, _log(T), [], tell=tell, today="2026-12-29") == []
    assert len(said) == 1                               # told once


def test_a_test_red_on_both_runs_is_no_flake_and_another_day_starts_again(repo):
    said = []
    tell = lambda text: said.append(text) or True
    batch.flake_seen(repo, 1, _log(T), _log(T), tell=tell, today="2026-12-29")
    batch.flake_seen(repo, 2, _log(T), _log(T), tell=tell, today="2026-12-29")
    assert said == []
    batch.flake_seen(repo, 3, _log(T), [], tell=tell, today="2026-12-29")
    assert batch.flake_seen(repo, 4, _log(T), [], tell=tell, today="2026-12-30") == []
    assert said == []
