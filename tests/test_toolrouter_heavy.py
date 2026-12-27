"""Heavy work outside the thermal guard is refused on Windows (2026-10-27: the laptop lost power at ~04:14 while a
session ran a full suite and a mutate at once, both unguarded). Owner: "guard obligatoriu prin tool router"."""
import pytest

from fieldkit.autopilot import toolrouter as tr


@pytest.mark.parametrize("cmd", [
    "python -m pytest -q",
    "python -m pytest -q tests",
    "cd /c/x && .venv/Scripts/python.exe -m pytest -q -p no:cacheprovider tests/",
    "pytest tests/test_a.py tests/test_b.py tests/test_c.py tests/test_d.py",
    "python -m pytest -n 8 tests/test_a.py",
    "fieldkit mutate tests/x_mutations.yaml",
    "python -m fieldkit mutate --all",
    "fieldkit admit suite",
    "cargo build --release",
    "cargo +nightly test",
    "go test -count=1 ./...",
    "cd opencode && go build ./cmd/opencode",
    "npm run build",
    "npx vite build",
    "cmake --build build -j 8",
    "make -j4",
    "FOO=1 go test ./internal/...",
    "timeout 600 go test ./...",
    "bash -c 'cargo build'",
    "fieldkit admit -- python -m pytest -q tests",
])
def test_heavy_commands_are_refused_on_windows(cmd):
    assert tr.heavy_refusal(cmd, platform="win32") is tr.HEAVY_GUARD


@pytest.mark.parametrize("cmd", [
    "python -m pytest -q tests/test_toolrouter_heavy.py",
    "python -m pytest tests/test_a.py::test_one -k fast",
    "pytest tests/test_a.py tests/test_b.py tests/test_c.py",
    "python -m pytest -q -p no:cacheprovider --basetemp t tests/test_a.py",
    "fieldkit guard -- python -m pytest -q tests",
    "python -m fieldkit guard -- cargo build --release",
    "fieldkit guard -- fieldkit mutate tests/x.yaml",
    "fieldkit task start brief.md --on peer",
    "cargo build --release && ssh vaio ls",
    "ssh vaio 'cd fk && python -m pytest -q'",
    "go version",
    "cargo --version",
    "git status && git log -1",
    "echo cargo build is heavy",
    "grep -n 'go test' notes.md",
    'grep -n "telemetry\\|mutate\\|go test\\|cargo" COMMON.md',
    "echo 'then go test ./... in CI' >> notes.md",
    "cargo build --release  # toolrouter-ok: none, just a test of the override (a test runner is never opened by it: test_toolrouter_local_tests)",
])
def test_light_guarded_or_remote_commands_pass(cmd):
    r = tr.route(cmd) if "toolrouter-ok" in cmd else tr.heavy_refusal(cmd, platform="win32")
    assert r is None, cmd


def test_linux_and_macos_are_not_judged():
    for p in ("linux", "darwin"):
        assert tr.heavy_refusal("python -m pytest -q", platform=p) is None


def test_a_commit_or_a_small_append_is_never_heavy(tmp_path):
    fk = tmp_path / "Fieldkit"
    (fk / "hooks").mkdir(parents=True)
    (fk / "fieldkit").mkdir()
    (fk / "hooks" / "pre-commit").write_text("#!/bin/sh\n")
    for cmd in ('git commit -m "x"', f'git -C "{fk}" commit -m x', f'cd "{fk}" && git commit -m x',
                "printf 'a: 1\\n' >> ci-gates.yaml && git commit -q -m x"):
        assert tr.heavy_refusal(cmd, cwd=str(fk), platform="win32") is None, cmd


def test_the_hook_route_refuses_heavy_work_on_windows(monkeypatch):
    monkeypatch.setattr(tr.sys, "platform", "win32")
    assert tr.route("cargo build --release")["route"] == "heavy-work-outside-the-guard"


def test_a_goal_criterion_on_windows_runs_under_the_guard(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from fieldkit.autopilot import goal
    from fieldkit.core import contain
    seen = {}

    def fake(shell, **kw):
        seen["shell"] = shell
        return SimpleNamespace(out="", err="", rc=0, status="ok", killed=[], leftovers=[], why="")
    monkeypatch.setattr(contain, "run", fake)
    from fieldkit.thermal import buildguard
    status = tmp_path / "status.txt"
    status.write_text("mode=5")
    monkeypatch.setattr(buildguard, "STATUS", status)
    monkeypatch.setattr(goal.os, "name", "nt")
    monkeypatch.delenv("FIELDKIT_ADMITTED", raising=False)
    assert goal.run_check({"id": "c", "run": "go test ./x"}, str(tmp_path))["verdict"] == "PASS"
    assert seen["shell"][1:5] == ["-m", "fieldkit", "guard", "--"] and seen["shell"][5] == "powershell"
    monkeypatch.setenv("FIELDKIT_ADMITTED", "1")                     # inside a guard already: no second one
    goal.run_check({"id": "c", "run": "go test ./x"}, str(tmp_path))
    assert seen["shell"][0] == "powershell"
    status.unlink()                                                  # no fan control (CI, the VAIO): bare
    monkeypatch.delenv("FIELDKIT_ADMITTED")
    goal.run_check({"id": "c", "run": "go test ./x"}, str(tmp_path))
    assert seen["shell"][0] == "powershell"


def test_the_refusal_names_the_guarded_form():
    m = tr.message(tr.HEAVY_GUARD)
    assert "fieldkit guard --" in m and len(m.splitlines()) == 2


@pytest.mark.parametrize("cmd", [
    "grep -n -- pytest tests/x.py",
    "rg -n -e pytest -- cargo build",
    "git grep -n -- go test",
    "cat log | grep -- pytest",
])
def test_fix5_the_words_of_a_search_are_its_pattern(cmd):
    assert tr.heavy_refusal(cmd, platform="win32") is None


@pytest.mark.parametrize("cmd", [
    "grep -n x f; pytest",
    "grep -n x f && python -m pytest tests",
    "pytest | grep -- passed",
    "grep -n x f | xargs -- cargo build",
])
def test_fix5_heavy_work_next_to_a_search_is_still_refused(cmd):
    assert tr.heavy_refusal(cmd, platform="win32") is not None


# -- P18 stage 3b (2026-11-03): the guard prefix is applied by the hook instead of a refusal
@pytest.fixture
def win(monkeypatch):
    monkeypatch.setattr(tr.sys, "platform", "win32")
    # a test runner is refused outright unless the owner asked for a local run (TESTS ONCE, 2026-11-15); these cases
    # are that owner-asked run on the Windows laptop, which must still go under the guard
    monkeypatch.setenv(tr.LOCAL_TESTS_ENV, "1")


@pytest.mark.parametrize("cmd, fixed", [
    ("python -m pytest -q tests", "python -m fieldkit guard -- python -m pytest -q tests"),
    ("cd /c/x && go test ./...", "cd /c/x && python -m fieldkit guard -- go test ./..."),
    ("cargo build --release 2>&1", "python -m fieldkit guard -- cargo build --release 2>&1"),
    ('git commit -m "a; b"', None),            # not a fieldkit checkout here: not heavy, so nothing to fix
    # relapse audit 2026-12-21: a chain loses no turn, only its heavy statement is guarded
    ("git status && go test ./a", "git status && python -m fieldkit guard -- go test ./a"),
    ("cargo build | tee log.txt", "python -m fieldkit guard -- cargo build | tee log.txt"),
    ("cd /c/x; cargo test 2>&1 | tail -3; git log -1",
     "cd /c/x; python -m fieldkit guard -- cargo test 2>&1 | tail -3; git log -1"),
    ('go test ./a && echo "done; ok" && go vet ./b',
     'python -m fieldkit guard -- go test ./a && echo "done; ok" && python -m fieldkit guard -- go vet ./b'),
])
def test_guard_rewrite_prefixes_one_heavy_statement(win, cmd, fixed):
    got = tr.rewrite(cmd, cwd=".")
    assert (got[0] if got else None) == fixed or fixed is None


@pytest.mark.parametrize("cmd", [
    "FOO=1 go test ./...",                     # the prefix would turn the variable into the program
    "make -j4 &",                              # background
    "make -j4 & echo started",                 # background, then more
    "echo x | xargs cargo build",              # the heavy part is after a pipe
    "if true; then go test ./...; fi",         # inside a compound command
    "go test ./a && FOO=1 go test ./b",        # a VAR=value prefix in a chain
    "git commit -F - <<'EOF'\nmsg\nEOF",      # a heredoc: the prefix would move its stdin
    "cat > a <<EOF\n$(date)\nEOF\ngo test ./a",  # the shell reads this text: where it ends is not looked at
    "cat > a <<'E' && go test ./a\nx\nE",      # the heavy part stands on the line of the here-document
    "go test ./a\\\n && go vet",              # a backslash outside quotes: the split would be a guess
    'go test "./a',                            # an unclosed quote
    "go test ./... # toolrouter-ok: measured on purpose",
    "python -m fieldkit guard -- go test ./...",
])
def test_guard_rewrite_leaves_what_it_cannot_do_safely(win, cmd):
    assert tr.guard_rewrite(cmd) is None


def test_a_heavy_statement_after_a_written_file_is_guarded(win):
    """2026-12-24: 9 of 16 heavy lines refused in a day wrote a small file first, then ran the heavy program."""
    note = "cat > a.py <<'E'\nprint('go test; cargo build')\n# it's a note\nE\n"
    assert tr.guard_rewrite(note + "go test ./a | tail -3") == note + tr.GUARD_PREFIX + "go test ./a | tail -3"
    two = note + "python - <<'P'\nx = 1\nP\n"
    assert tr.guard_rewrite(two + "go vet ./b; git log -1") == two + tr.GUARD_PREFIX + "go vet ./b; git log -1"


def test_a_windows_path_in_a_chain_keeps_the_rest_of_the_command(win, tmp_path):
    """Main red 2026-12-21: a backslash in `cd C:\\x` made the split give up, and the old answer lost the 2>&1."""
    cmd = "cd C:\\Users\\me\\Gorilla.Web && cargo build --release 2>&1"
    assert tr.guard_rewrite(cmd, str(tmp_path)) == (
        "cd C:\\Users\\me\\Gorilla.Web && " + tr.GUARD_PREFIX + "cargo build --release 2>&1")
    assert tr.guard_rewrite("echo a\\;b && cargo build", str(tmp_path)) == "echo a\\;b && " + tr.GUARD_PREFIX + "cargo build"


def test_the_hook_allows_with_the_guarded_command(win, capsys):
    import io
    import json
    call = {"tool_name": "Bash", "tool_input": {"command": "python -m pytest -q", "description": "d"}}
    tr.hook(io.StringIO(json.dumps(call)))
    out = json.loads(capsys.readouterr().out)["hookSpecificOutput"]
    assert out["permissionDecision"] == "allow"
    assert out["updatedInput"] == {"command": "python -m fieldkit guard -- python -m pytest -q", "description": "d"}
    # the same command in PowerShell is not rewritten (the prefix is a Bash-tool fix): still refused
    call["tool_name"] = "PowerShell"
    tr.hook(io.StringIO(json.dumps(call)))
    assert json.loads(capsys.readouterr().out)["hookSpecificOutput"]["permissionDecision"] == "deny"


# relapse audit 2026-12-21: words that only look like heavy work are not heavy work
@pytest.mark.parametrize("cmd", [
    "python -m fieldkit mutate --help | grep -i plan",
    "cargo test -h",
    "python -c \"import re; print(re.findall(r'pytest|cargo test', open('f').read()))\"",
])
def test_help_and_python_text_are_not_heavy(cmd):
    assert tr.heavy_refusal(cmd, platform="win32") is None


@pytest.mark.parametrize("cmd", [
    "python -c \"import pytest; pytest.main(['tests'])\"",
    "bash -c 'cargo build --release'",
    "python -m fieldkit mutate --plan x.yaml -- python -m pytest -q tests/test_a.py",
])
def test_a_real_run_inside_python_or_a_shell_is_still_heavy(cmd):
    assert tr.heavy_refusal(cmd, platform="win32") is not None


@pytest.mark.parametrize("cmd", [
    "echo x | cargo build",                    # a heavy statement after a pipe is fed by the pipe: no prefix
    "go test ./a <<'EOF'\nx\nEOF",             # a heavy statement with a heredoc: its stdin stays where it is
])
def test_g17_107_pipe_and_heredoc_heavy_statements_are_not_prefixed(win, cmd):
    assert tr.guard_rewrite(cmd) is None


def test_g19_258_unreadable_mode_is_default_not_a_stop(monkeypatch):
    from fieldkit.autopilot import toolrouter
    from fieldkit.lifecycle import sessionmode

    def boom(call):
        raise OSError("mode file locked")
    monkeypatch.setattr(sessionmode, "spawn_refusal", boom)
    explore = {"tool_name": "Agent", "tool_input": {"subagent_type": "Explore", "model": "haiku"}}
    other = {"tool_name": "Agent", "tool_input": {"subagent_type": "general-purpose", "model": "sonnet"}}
    assert toolrouter._mode_spawn(explore) is None
    text = str(toolrouter._mode_spawn(other))
    assert "default" in text and "--uses N" in text


def test_g19_258_standing_worker_choice_passes_an_agent_call(monkeypatch):
    from fieldkit.autopilot import toolrouter
    from fieldkit.lifecycle import modelpolicy
    monkeypatch.setattr(modelpolicy, "worker_choice", lambda: {"model": "claude-opus-5-5"})
    monkeypatch.setattr(modelpolicy, "canonical", lambda m: "opus-5-5" if "opus" in str(m) else str(m))
    ok = {"tool_name": "Agent", "tool_input": {"model": "opus", "prompt": "do it"}}
    assert toolrouter._model_guard(ok) is None
    monkeypatch.setattr(modelpolicy, "worker_choice", lambda: {"model": "claude-sonnet-5-5"})
    assert toolrouter._model_guard(ok) == toolrouter.MODEL_WHY
