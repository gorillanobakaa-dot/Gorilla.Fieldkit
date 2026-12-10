"""G10.4c: every git Fieldkit starts runs without the fsmonitor daemon (fieldkit/core/gitenv.py)."""
import os
import shutil
import subprocess

import pytest

from fieldkit.core import gitenv


def test_adds_the_setting_once_after_existing_entries():
    env = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "user.name", "GIT_CONFIG_VALUE_0": "x"}
    assert gitenv.no_fsmonitor(env) and gitenv.no_fsmonitor(env)
    assert env["GIT_CONFIG_COUNT"] == "2"
    assert (env["GIT_CONFIG_KEY_1"], env["GIT_CONFIG_VALUE_1"]) == ("core.fsmonitor", "false")


def test_the_owner_can_keep_the_daemon_and_a_bad_list_is_left_alone():
    assert not gitenv.no_fsmonitor({"FIELDKIT_GIT_FSMONITOR": "1"})
    bad = {"GIT_CONFIG_COUNT": "x"}
    assert not gitenv.no_fsmonitor(bad) and bad == {"GIT_CONFIG_COUNT": "x"}


def test_an_explicit_true_is_reported_not_overwritten():
    env = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.fsmonitor", "GIT_CONFIG_VALUE_0": "true"}
    assert not gitenv.no_fsmonitor(env) and env["GIT_CONFIG_VALUE_0"] == "true"


def test_importing_fieldkit_sets_it_for_child_git_processes():
    import fieldkit  # noqa: F401  (the import is what installs it)
    if os.environ.get("FIELDKIT_GIT_FSMONITOR") == "1":
        pytest.skip("owner kept the daemon")
    if not shutil.which("git"):
        pytest.skip("no git")
    out = subprocess.run(["git", "config", "--get", "core.fsmonitor"], capture_output=True, text=True)
    assert out.stdout.strip() == "false"
