"""Triage: every shipped signature parses, known failures are named, new ones are not faked."""
import pytest

from fieldkit.build import triage

MACH_CLANG = """ 0:01.20 checking for the target C compiler...
 0:01.21 E Cannot find the target C compiler
 0:01.22 E configure failed
"""
KERNEL_DEPS = """dpkg-buildpackage: info: source package linux-upstream
dpkg-checkbuilddeps: error: Unmet build dependencies: libdw-dev:native
dpkg-buildpackage: warning: build dependencies/conflicts unsatisfied; aborting
make[2]: *** [scripts/Makefile.package:121: bindeb-pkg] Error 3
"""
KERNEL_CERTS = """  CC      certs/system_keyring.o
make[4]: *** No rule to make target 'debian/canonical-certs.pem', needed by 'certs/x509_certificate_list'.  Stop.
make[3]: *** [scripts/Makefile.build:478: certs] Error 2
"""
NOVEL = """compiling foo
src/thing.c:12:3: error: frobnicator 'zork' exploded unexpectedly
make: *** [all] Error 1
"""
SILENT = "configure...\nbuilding...\n"
AGENT_HIDDEN = "Log file could not be created\n"


@pytest.mark.parametrize("name", triage.available_sets())
def test_every_signature_set_loads(name):
    sigs = triage.load_signatures(name)
    assert sigs and len({s["id"] for s in sigs}) == len(sigs)


def test_sets_exist():
    assert {"firefox-windows", "debian-kernel", "debian-packaging"} <= set(triage.available_sets())


def test_known_firefox_failure():
    r = triage.triage_text(MACH_CLANG, "firefox-windows")
    assert r["verdict"] == "known" and r["matches"][0]["id"] == "clang-cl-missing"
    assert r["matches"][0]["check"] == "clang-cl"


def test_known_kernel_failures():
    ids = {m["id"] for m in triage.triage_text(KERNEL_DEPS, "debian-kernel")["matches"]}
    assert "unmet-build-deps" in ids
    ids = {m["id"] for m in triage.triage_text(KERNEL_CERTS, "debian-kernel")["matches"]}
    assert "debian-certs" in ids


def test_auto_searches_all_sets():
    r = triage.triage_text(KERNEL_CERTS, "auto")
    assert any(m["set"] == "debian-kernel" for m in r["matches"])


def test_runner_cannot_reach_github_is_network_not_code():
    # 2026-12-18 PR 1979: checkout failed with this line and triage said UNRECOGNIZED
    line = ("fatal: unable to access 'https://github.com/o/r/': Failed to connect to github.com port 443 "
            "after 54 ms: Could not connect to server")
    ids = {m["id"] for m in triage.triage_text(line, "auto")["matches"]}
    assert "ci-network-unreachable" in ids


def test_unknown_failure_is_not_faked():
    r = triage.triage_text(NOVEL, "auto")
    assert r["verdict"] == "unrecognised" and r["matches"] == []
    assert "frobnicator" in r["errors"][0]["line"] and "id: CHANGEME" in r["stub"]


def test_silent_log_gets_a_hint():
    r = triage.triage_text(SILENT, "auto")
    assert r["verdict"] == "no-error-lines" and "suppression" in r["hint"]


def test_whole_log_signature_catches_suppressed_output():
    r = triage.triage_text(AGENT_HIDDEN, "firefox-windows")
    assert any(m["id"] == "agent-env-suppression" for m in r["matches"])


def test_extract_errors_dedupes():
    errs = triage.extract_errors("x error: a\nx error: a\ny error: b\n")
    assert [e["line"] for e in errs] == ["x error: a", "y error: b"]


def test_unknown_set_raises():
    with pytest.raises(FileNotFoundError):
        triage.load_signatures("nope")


def test_successful_build_is_not_reported_as_suspicious():
    log = " 3:51.00 W warning: something minor\n 3:51.53 Your build was successful!\n"
    r = triage.triage_text(log, "firefox-windows")
    assert r["verdict"] == "success" and "hint" not in r


def test_harness_halt_reason_is_extracted_not_the_banner():
    log = ("[-] Installer icon: SFX stub carries the upstream icon\n[-]     fix : Run brand_installer_stub.py\n\n"
           "[!!!] FATAL HALT [!!!]\n[!!!] Refusing to start a build that cannot succeed.\n")
    r = triage.triage_text(log, "firefox-windows")
    lines = [e["line"] for e in r["errors"]]
    assert "FATAL HALT" not in " ".join(lines) and lines[0].startswith("Installer icon")
    assert any(m["id"] == "harness-blocker" for m in r["matches"])


AGENT_SHELL_SAMPLES = {
    "shell-heredoc-eof": "bash: line 3: warning: here-document at line 1 delimited by end-of-file (wanted `EOF')",
    "shell-msys-path-to-native": "ls: cannot access '/c/Users/x/file': No such file or directory",
    "py-unicodeescape-path": "SyntaxError: (unicode error) 'unicodeescape' codec can't decode bytes in position 2-3",
    "py-invalid-escape-warning": r"x.py:1: SyntaxWarning: invalid escape sequence '\d'",
    "py-missing-stdlib-import": "NameError: name 'shutil' is not defined",
    "py-script-not-found": r"python.exe: can't open file 'C:\x\y.py': [Errno 2] No such file or directory",
    "git-terminal-auth": "fatal: could not read Username for 'https://github.com': terminal prompts disabled",
    "py-cp1252-charmap": "UnicodeEncodeError: 'charmap' codec can't encode character '\u2192'",
    "pwsh-bash-syntax": "ParserError: Missing file specification after redirection operator. MissingFileSpecification",
    "git-conflict-append-both": "<<<<<<< HEAD",
    'tool-edit-before-read': '<tool_use_error>File has not been read yet. Read it first before writing to it.</tool_use_error>',
    'tool-schema-not-loaded': "InputValidationError: Monitor failed. This tool's schema was not sent to the API",
    'tool-rg-timeout': 'Ripgrep search timed out after 20 seconds.',
    'tool-name-case': '<tool_use_error>Error: No such tool available: bash. Tool names are case-sensitive: call Bash instead.</tool_use_error>',
    'gh-not-logged-in': 'To get started with GitHub CLI, please run:  gh auth login',
    'git-identity-unknown': 'Author identity unknown\n\n*** Please tell me who you are.',
    'agent-subagent-limit': 'Concurrent subagent limit reached. You can run 20 subagents at once.',
    'agent-classifier-stop': 'Interrupted: the response that made this tool call was stopped by a safety classifier while the call was running',
    'router-unknown-fieldkit-command': 'TOOL ROUTER: no such fieldkit command (unknown-fieldkit-command).',
    'router-hard-line': 'HARD LINE 5: re-arming a credential inside a run is not allowed',
    'push-joined-refused': 'HARD LINE 1: the mandate was not asked: it is asked only about ONE plain statement `fieldkit ship push ...`',
    'push-new-branch-new-pr': 'pushed to origin/fix/x. This opened a NEW PR from branch fix/x; the old PR stays unchanged.',
    'win-launcher-pythonw-silent': r'#!C:\Python312\pythonw.exe',
}


@pytest.mark.parametrize("sid", sorted(AGENT_SHELL_SAMPLES))
def test_agent_shell_signature_matches_its_sample(sid):
    assert {s["id"] for s in triage.load_signatures("agent-shell")} == set(AGENT_SHELL_SAMPLES)
    r = triage.triage_text(AGENT_SHELL_SAMPLES[sid] + "\n", "agent-shell")
    assert r["verdict"] == "known" and sid in [m["id"] for m in r["matches"]]


def test_firefox_windows_2026_11_09_failures_are_known():
    r = triage.triage_text("[!!!] FATAL HALT: TPFanControl: idle 58.00 C, under load 41.00-41.00 C - CONSTANT, sensor is not live\n",
                           "firefox-windows")
    assert r["verdict"] == "known" and r["matches"][0]["id"] == "thermal-status-window-stale"
    r = triage.triage_text("In file included from x.cpp:1:\nfatal error: 'algorithm' file not found\n", "firefox-windows")
    assert r["verdict"] == "known" and r["matches"][0]["id"] == "msvc-config-status-stale"


LONG_RUN_SAMPLES = {
    "github-branch-behind-strict": 'gh pr view: {"number": 7, "mergeStateStatus": "BEHIND"}',
    "lmstudio-model-too-big-for-ram": "Error: Model loading was stopped due to insufficient system resources",
    "explorer-killed-by-cleanup": "Faulting application name: explorer.exe, version: 10.0.26100",
}


@pytest.mark.parametrize("sid", sorted(LONG_RUN_SAMPLES))
def test_long_run_2026_12_faults_are_known(sid):
    """2026-12-08..11 (docs/LESSONS-2026-12.md): each was diagnosed by hand once and is never diagnosed again."""
    assert {s["id"] for s in triage.load_signatures("long-run")} == set(LONG_RUN_SAMPLES)
    r = triage.triage_text(LONG_RUN_SAMPLES[sid] + "\n", "long-run")
    assert r["verdict"] == "known" and sid in [m["id"] for m in r["matches"]]


# -- 2026-12-12: a git failure was named "ci-registry-drift" because the registry tests had PASSED in the same log ------
GIT_KILLED = """2026-12-12T10:45:26Z [gw3] [ 50%] PASSED tests/test_cmdtree.py::test_every_command_has_a_short_name
2026-12-12T10:45:27Z tests/test_cmdtree.py::test_every_command_is_reachable_from_fk_what
2026-12-12T10:45:56Z E               subprocess.CalledProcessError: Command '['git', '-C', 'w', 'push', '-q', 'origin', 'main', '--tags']' returned non-zero exit status 15.
"""


def test_a_whole_log_signature_never_matches_a_test_that_passed():
    ids = [m["id"] for m in triage.triage_text(GIT_KILLED, "ci-gates")["matches"]]
    assert "ci-registry-drift" not in ids
    assert "ci-killed-by-another-tests-leftover" in ids


def test_a_registry_test_that_failed_is_still_named_by_the_whole_log():
    log = "FAILED tests/test_cmdtree.py::test_every_command_has_a_short_name - AssertionError\n"
    assert "ci-registry-drift" in [m["id"] for m in triage.triage_text(log, "ci-gates")["matches"]]


# -- 2026-12-12: a leaking test was named "ci-registry-drift" because registry test names stood in the same log --------
LEAK_LOG = """tests/test_cmdtree.py::test_every_command_has_a_short_name FAILED
FAILED tests/test_cmdtree.py::test_every_command_is_reachable_from_fk_what - Failed: LEAK: tests/test_cmdtree.py::test_every_command_is_reachable_from_fk_what added environment variable FIELDKIT_WIDTH (use monkeypatch.setenv)
"""


def test_a_leak_line_is_named_a_leftover_from_a_test_before_registry_drift():
    ids = [m["id"] for m in triage.triage_text(LEAK_LOG, "ci-gates")["matches"]]
    assert ids[0] == "ci-killed-by-another-tests-leftover"


# -- G15.15 (2026-12-14): `gh run view --log-failed` puts "JOB<TAB>STEP<TAB>TIME " before every line -------------------
GH_FAILED = (
    "shard (ubuntu-latest, 13)\tUNKNOWN STEP\t2026-12-14T16:05:58.1Z ci-tests: /usr/bin/python -m pytest -q -n 4 "
    "tests/test_mandate_receive.py tests/test_refusal_say.py tests/test_scale_curve.py\n"
    "shard (ubuntu-latest, 13)\tUNKNOWN STEP\t2026-12-14T16:06:01.2Z tests/test_main_red_causes.py::"
    "test_triage_names_each_cause_from_its_log_line[ci-flaky-who-agent-race-FAILED tests/test_who.py::test_x] \n"
    "shard (ubuntu-latest, 13)\tUNKNOWN STEP\t2026-12-14T16:06:07.1Z FAILED tests/test_scale_curve.py::"
    "test_the_curve_check_catches_a_quadratic_scanner - assert not True\n"
    "shard (ubuntu-latest, 13)\tUNKNOWN STEP\t2026-12-14T16:06:07.2Z ##[error]Process completed with exit code 1.\n"
)


def test_a_gh_failed_log_has_its_error_lines_read():
    r = triage.triage_text(GH_FAILED, "auto")
    assert r["verdict"] == "known" and r["error_count"] >= 2
    assert any(e["line"].startswith("FAILED tests/test_scale_curve.py::") for e in r["errors"])


def test_a_gh_failed_log_is_named_by_the_failed_test_only():
    ids = [m["id"] for m in triage.triage_text(GH_FAILED, "auto")["matches"]]
    assert ids == ["ci-scale-curve-quadratic-selftest-flaky"]


def test_a_started_test_whose_parameter_says_failed_is_no_failure():
    line = "[gw2] [ 50%] tests/test_main_red_causes.py::t[ci-flaky-who-agent-race-FAILED tests/test_who.py::x]"
    assert triage.without_passing_tests(line) == ""
    assert triage.without_passing_tests("tests/test_a.py::t[x] FAILED [ 50%]") != ""


def test_the_echoed_pytest_command_names_no_failure():
    line = "ci-tests: python -m pytest tests/test_mandate_receive.py tests/test_refusal_say.py"
    assert triage.without_passing_tests(line) == ""


def test_the_echoed_list_of_selected_jobs_names_no_failure():
    echo = 'summary\tUNKNOWN STEP\t2026-12-23T05:28:01.1Z   L15_SELECTED: ["e2e-fieldkit-find-darwin","e2e-who-linux"]'
    crash = "FAILED tests/test_career.py::test_render_in_each_new_language[es] - worker 'gw3' crashed"
    assert triage.without_passing_tests(triage.plain_log(echo)) == ""
    assert "ci-e2e-find" not in [m["id"] for m in triage.triage_text(echo + "\n" + crash, "auto")["matches"]]
    # the job's own failing line is still read
    own = "e2e-fieldkit-find-linux: FAIL the search returned nothing"
    assert triage.without_passing_tests(own) == own


def test_plain_log_takes_off_the_gh_prefix_and_the_time():
    assert triage.plain_log("job\tstep\t2026-12-14T16:06:07.1355709Z E  boom\n2026-12-12T10:45:27Z x\n") == "E  boom\nx\n"
