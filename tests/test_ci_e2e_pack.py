"""e2e packs (2026-12-22): on a whole run, e2e jobs that are one install line and ONE script share a machine.
What must hold: no job ever falls out, a packed script runs exactly the command its job names, a red script neither
stops the next nor passes, and each script has its own HOME and temp folder."""
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def _load(name):
    sys.path.insert(0, str(ROOT / ".github"))
    spec = importlib.util.spec_from_file_location(name, ROOT / ".github" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


e2e = _load("ci_e2e")
runner = _load("ci_e2e_run")


def _job(key, **over):
    job = {"if": e2e.CONDITION.format(name=key), "runs-on": "ubuntu-latest", "timeout-minutes": 10,
           "steps": [{"uses": "actions/checkout@abc"}, {"uses": "actions/setup-python@abc", "with": {"python-version": "3.12"}},
                     {"run": 'python -m pip install -e ".[test]"'}, {"run": "python .github/e2e/x.py"}]}
    job.update(over)
    return job


def test_a_whole_run_runs_every_e2e_job_exactly_once_alone_or_in_a_pack(monkeypatch, tmp_path):
    """The comparison Zero asked for, kept as a test: the names a whole run starts equal the names in the two workflow
    files. A new e2e job is in one of the two lists or this fails; it can never silently fall out."""
    monkeypatch.chdir(ROOT)
    out = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    e2e.main("full")
    got = dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").splitlines())
    rows = json.loads(got["e2e_pack"])
    riding = [j for row in rows for j in row["jobs"].split(",")]
    assert len(riding) == len(set(riding))                                   # no job rides twice
    for wf in e2e.WORKFLOWS:
        every = set(e2e.workflow_jobs(wf))
        alone = set(json.loads(got[wf]))
        packed = {j.split("/", 1)[1] for j in riding if j.startswith(wf + "/")}
        assert alone | packed == every, sorted(every - alone - packed)
        assert not alone & packed
        assert "*" not in alone                                              # named one by one: a pack and '*' would run a job twice
    assert len(riding) >= 100 and len(rows) * 4 <= len(riding)               # it really saves machines (198 jobs had this shape)


def test_a_pull_request_that_changes_the_pack_code_runs_the_packs_and_no_job_twice(monkeypatch, tmp_path):
    """PR 2368 (2026-12-22) changed .github/ci_e2e_run.py and its own run started no pack ("PACK_SELECTED: []"): the
    repair of the runner had no proof before the merge. The proof of the pack code is the packs."""
    monkeypatch.chdir(ROOT)
    out = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    for paths, want in (([".github/ci_e2e_run.py"], True), ([".github/ci_e2e.py", ".github/e2e/tidy.py"], True),
                        (["fieldkit/cli.py", ".github/e2e/tidy.py"], False), (None, False)):
        out.write_text("", encoding="utf-8")
        monkeypatch.setattr(e2e, "changed", lambda base, paths=paths: paths)
        e2e.main("a" * 40)
        got = dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").splitlines())
        rows = json.loads(got["e2e_pack"])
        assert bool(rows) is want, paths
        riding = {j for row in rows for j in row["jobs"].split(",")}
        assert not want or len(riding) >= 100
        for wf in e2e.WORKFLOWS:
            assert not {f"{wf}/{j}" for j in json.loads(got[wf])} & riding, paths      # alone or in a pack, never both


def test_a_packed_job_gets_its_own_system_install_line_checkout_depth_and_command(monkeypatch):
    monkeypatch.chdir(ROOT)
    rows, packed = e2e.packs()
    assert len({r["id"] for r in rows}) == len(rows)
    for row in rows:
        assert row["jobs"].count(",") + 1 <= e2e.per_pack()
        for label in row["jobs"].split(","):
            wf, name = label.split("/", 1)
            job = e2e.workflow_jobs(wf)[name]
            shape = e2e.packable(name, job)
            assert shape and name in packed[wf]
            assert (shape["os"], shape["install"], shape["depth"]) == (row["os"], row["install"], row["depth"])
            assert shape["run"] == str([s for s in job["steps"] if "run" in s][-1]["run"]).strip()   # G19.535: the saving step comes last
            assert row["os"] == job["runs-on"] and ("linux" in row["id"]) == (row["os"] == "ubuntu-latest")


@pytest.mark.parametrize("change", [
    {"needs": "snapshot"}, {"env": {"A": "1"}}, {"strategy": {"matrix": {"os": ["ubuntu-latest"]}}},
    {"runs-on": "macos-latest"}, {"runs-on": "${{ matrix.os }}"}, {"if": "github.event_name == 'schedule'"},
    {"steps": _job("x")["steps"] + [{"run": "python .github/e2e/y.py"}]},
    {"steps": _job("x")["steps"][:3] + [{"run": "python .github/e2e/x.py && echo ok"}]},
    {"steps": _job("x")["steps"][:3] + [{"run": "python .github/e2e/x.py", "env": {"A": "1"}}]},
    {"steps": _job("x")["steps"][:3] + [{"run": "python .github/e2e/x.py", "shell": "bash"}]},
    {"steps": _job("x")["steps"][:3] + [{"run": "python -m fieldkit doctor"}]},
    {"steps": _job("x")["steps"][:2] + [{"run": "python -m pip install -e . mitmproxy"}, {"run": "python .github/e2e/x.py"}]},
    {"steps": [{"uses": "actions/checkout@abc", "with": {"fetch-depth": 0, "fetch-tags": True}}] + _job("x")["steps"][1:]},
    {"steps": [_job("x")["steps"][0], {"uses": "actions/setup-python@abc", "with": {"python-version": "3.x"}}] + _job("x")["steps"][2:]},
])
def test_a_job_with_anything_extra_keeps_its_own_machine(change):
    assert e2e.packable("x", _job("x")) == {"os": "ubuntu-latest", "install": ".[test]", "depth": 1, "run": "python .github/e2e/x.py"}
    assert e2e.packable("x", _job("x", **change)) is None


def test_a_name_two_workflows_share_is_never_packed(monkeypatch):
    monkeypatch.setattr(e2e, "workflow_jobs", lambda wf: {"same": _job("same"), wf + "-own": _job(wf + "-own")})
    rows, packed = e2e.packs(size=12)
    assert packed == {"e2e": {"e2e-own"}, "e2e_l15": {"e2e_l15-own"}}
    assert [r["jobs"] for r in rows] == ["e2e/e2e-own,e2e_l15/e2e_l15-own"]


def test_a_red_script_does_not_stop_the_next_and_turns_the_pack_red(tmp_path):
    seen, said = [], []
    rcs = iter([0, 3, 0])

    def call(argv, env):
        seen.append((argv[1:], env["HOME"], env["TMP"]))
        return next(rcs)

    jobs = [("e2e/a", "python .github/e2e/a.py", "e2e / a"), ("e2e/b", "python .github/e2e/b.py --flag x", "e2e / B shown"),
            ("e2e_l15/c", "python .github/e2e/c.py", "e2e-l15 / c")]
    rows = runner.run_pack(jobs, tmp_path, call=call, tidy=lambda: [], out=said.append)
    assert [r["rc"] for r in rows] == [0, 3, 0] and [r["job"] for r in rows] == ["e2e/a", "e2e/b", "e2e_l15/c"]
    assert [s[0] for s in seen] == [[".github/e2e/a.py"], [".github/e2e/b.py", "--flag", "x"], [".github/e2e/c.py"]]
    assert len({s[1] for s in seen}) == 3 and len({s[2] for s in seen}) == 3          # own HOME and own temp folder each
    assert all(Path(s[1]).is_dir() and Path(s[2]).is_dir() for s in seen)
    assert any(line.startswith("::error title=e2e e2e/b failed::FAILED-E2E [e2e / B shown] exit 3") for line in said)
    from fieldkit.method import strikes
    assert strikes.failed_e2e(said) == {"e2e / B shown"}                 # a red pack log gives the script, by its own check name
    text = runner.summary(rows)
    assert "3 script(s), 2 passed, 1 failed" in text and "| e2e/b | FAIL exit 3 |" in text and "| e2e_l15/c | PASS |" in text


def test_main_is_red_when_one_script_is_red_and_green_only_when_all_pass(monkeypatch, tmp_path):
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setattr(runner, "resolve", lambda names: ([(n, "python .github/e2e/a.py", n) for n in names], []))
    for rcs, want in (([0, 1], 1), ([0, 0], 0)):
        it = iter(rcs)
        monkeypatch.setattr(runner, "run_pack", lambda jobs, root, it=it: [{"job": j[0], "rc": next(it), "seconds": 1.0, "left": []} for j in jobs])
        assert runner.main(["x", "e2e/a,e2e/b"]) == want


def test_a_job_that_is_not_packable_is_refused_before_anything_runs(monkeypatch, capsys):
    jobs = {"plain": _job("plain", name="Plain shown"), "rust": _job("rust", needs="snapshot"),
            "win": _job("win", **{"runs-on": "windows-latest"})}
    found, refused = runner.resolve(["e2e/plain", "e2e/rust", "e2e/gone", "nowhere/plain", "e2e/win"], jobs_of=lambda wf: jobs,
                                    here="ubuntu-latest")
    assert found == [("e2e/plain", "python .github/e2e/x.py", "e2e / Plain shown")]
    assert [r.split(":")[0] for r in refused] == ["e2e/rust", "e2e/gone", "nowhere/plain", "e2e/win"]
    monkeypatch.setattr(runner, "resolve", lambda names: ([], ["e2e/rust: not a packable e2e job (it keeps its own machine)"]))
    monkeypatch.setattr(runner, "run_pack", lambda *a, **k: pytest.fail("nothing may run after a refusal"))
    assert runner.main(["x", "e2e/rust"]) == 2 and "REFUSED" in capsys.readouterr().out
    assert runner.main(["x"]) == 2


def test_each_script_gets_a_fresh_home_and_temp_and_keeps_the_rest_of_the_environment(tmp_path):
    env = runner.own_env(tmp_path / "01", {"PATH": "p", "HOME": "/old", "TMP": "/oldtmp", "XDG_CONFIG_HOME": "/old/.config", "KEEP": "1"})
    assert env["PATH"] == "p" and env["KEEP"] == "1" and "XDG_CONFIG_HOME" not in env
    assert env["HOME"] == str(tmp_path / "01" / "home") and env["TMP"] == env["TEMP"] == env["TMPDIR"] == str(tmp_path / "01" / "tmp")
    if os.name == "nt":
        assert env["USERPROFILE"] == env["HOME"] and env["LOCALAPPDATA"].startswith(env["HOME"])


def test_a_fresh_home_does_not_hide_the_rust_toolchain_of_the_machine(tmp_path):
    """Run 51051233796: fieldkit-find, gorilla-audit and tidy were green alone and red in a pack (no default cargo)."""
    env = runner.own_env(tmp_path / "01", {"PATH": "p", "HOME": "/srv/box"})
    assert Path(env["RUSTUP_HOME"]) == Path("/srv/box/.rustup") and Path(env["CARGO_HOME"]) == Path("/srv/box/.cargo")
    assert env["HOME"] == str(tmp_path / "01" / "home")
    win = runner.own_env(tmp_path / "02", {"USERPROFILE": "D:/box", "HOME": "/c/other"})
    assert Path(win["RUSTUP_HOME"]) == Path("D:/box/.rustup")
    kept = runner.own_env(tmp_path / "03", {"HOME": "/srv/box", "RUSTUP_HOME": "/opt/rustup", "CARGO_HOME": "/opt/cargo"})
    assert kept["RUSTUP_HOME"] == "/opt/rustup" and kept["CARGO_HOME"] == "/opt/cargo"       # the machine's own setting wins


def test_the_checkout_is_put_back_after_a_script_and_ignored_files_stay():
    ran = []

    def run(cmd, **kw):
        ran.append(cmd)
        return type("R", (), {"stdout": " M fieldkit/cli.py\n?? conv.md\n" if cmd[1] == "status" else ""})()

    assert runner.put_back(run) == [" M fieldkit/cli.py", "?? conv.md"]
    assert ran[1] == ["git", "checkout", "--quiet", "--", "."] and ran[2] == ["git", "clean", "-fdq"]     # never -x
    ran.clear()
    assert runner.put_back(lambda cmd, **kw: (ran.append(cmd), type("R", (), {"stdout": ""})())[1]) == [] and len(ran) == 1


def test_the_workflow_runs_the_packs_and_both_required_statuses_wait_for_them():
    wf = yaml.safe_load((ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8"))["jobs"]
    pack, gate = wf["e2e-pack"], wf["test"]
    assert pack["strategy"]["fail-fast"] is False and "fromJSON(needs.selection.outputs.e2e_pack)" in pack["strategy"]["matrix"]["include"]
    assert pack["runs-on"] == "${{ matrix.os }}" and pack["steps"][0]["with"] == {"fetch-depth": "${{ matrix.depth }}"}
    assert pack["steps"][2] == {"uses": "./.github/actions/pip-cache"}       # the cache step comes before the install
    assert pack["steps"][3]["run"] == 'python -m pip install -e "${{ matrix.install }}"'
    assert pack["steps"][4]["run"] == 'python .github/ci_e2e_run.py "${{ matrix.jobs }}"'
    assert "needs.selection.outputs.e2e_pack != '[]'" in pack["if"]
    assert wf["selection"]["outputs"]["e2e_pack"] == "${{ steps.plan.outputs.e2e_pack }}"
    assert "e2e-pack" in gate["needs"]
    run = gate["steps"][0]["run"]
    assert 'test -n "$PACK_SELECTED" && test "$PACK_RESULT" = success || exit 1' in run       # failure, cancelled, skipped: red
    assert 'test "$PACK_RESULT" = skipped || exit 1' in run                                   # no pack planned: it must not have run
    for job in ("e2e-pack", "shard-windows-latest", "shard-ubuntu-latest"):                   # no cap on how many at once (owner, 2026-12-27)
        assert "max-parallel" not in wf[job]["strategy"], job
        assert wf[job]["strategy"]["matrix"], job


def test_a_red_pack_is_blamed_by_script_name_never_by_the_machine_it_shared():
    """Readers that say whose red it is (fk mainred, ci-wait, the keeper) compared check names. A pack's check name is a
    machine: two different scripts of one pack must not read as the same failure, and a script red on main in a pack is
    the same failure as that script red alone on a pull request."""
    from fieldkit.method import strikes

    pack = {"e2e-pack (linux-test-shallow-2)", "test (ubuntu-latest)"}
    main_log = ["x", "FAILED-E2E [e2e / e2e-ci-linux] exit 1 after 3 s: python .github/e2e/ci.py"]
    assert strikes.checks_by_script(pack, main_log) == {"e2e / e2e-ci-linux", "test (ubuntu-latest)"}
    assert strikes.checks_by_script(pack, ["no names"]) == pack                       # unknown stays unknown
    # a pull request runs the script alone and fails it; main failed the same script inside a pack: main's red
    assert strikes.mains_failure(["no test ids"], main_log, {"e2e / e2e-ci-linux", "test (ubuntu-latest)"}, pack)
    # another script of the same pack on main: the branch's own red
    other = ["FAILED-E2E [e2e / e2e-queue-linux] exit 1"]
    assert not strikes.mains_failure(["no test ids"], other, {"e2e / e2e-ci-linux", "test (ubuntu-latest)"}, pack)
    # two whole runs, the same pack red by two different scripts: not the same failure
    assert not strikes.mains_failure(main_log, other, pack, pack)
    assert strikes.mains_failure(main_log, main_log + other, pack, pack)


RUN_7 = json.dumps([{"id": 7, "workflow_id": 1, "run_number": 1, "conclusion": "failure"}])


def test_a_run_github_calls_cancelled_is_read_and_re_run_and_a_replaced_run_is_not():
    """Run 51398499851 (a batch of 31, 2026-12-23): one job reached its time limit, GitHub called the run "cancelled",
    and the train read no log and re-ran nothing, because it asked only for "failure"."""
    from fieldkit.method import train

    runs = [{"id": 9, "workflow_id": 1, "run_number": 5, "conclusion": "cancelled"},      # the newest run of the tests
            {"id": 8, "workflow_id": 1, "run_number": 4, "conclusion": "cancelled"},      # replaced by run 9: nobody's red
            {"id": 6, "workflow_id": 2, "run_number": 2, "conclusion": "success"}]
    asked = []

    class GH(train.GH):
        def __init__(self):
            self.slug = "o/r"

        def _gh(self, *args, timeout=120):
            asked.append(args)
            return (0, json.dumps(runs), "") if args[0] == "api" else (0, "FAILED tests/test_a.py::test_one - worker crashed\n", "")

    gh = GH()
    assert gh.rerun_failed("abc") == (True, [9], "")
    assert [a[2] for a in asked if a[:2] == ("run", "rerun")] == ["9"]
    out = gh.failed_log("abc")
    assert "FAILED tests/test_a.py::test_one - worker crashed" in out
    assert [line for line in out if line.startswith("-- run")] == ["-- run 9 (GitHub says cancelled: a job stopped by its time limit ends a run so)"]


def test_the_failed_log_keeps_a_red_packed_script_that_the_tail_cut_off():
    from fieldkit.method import train

    log = "\n".join(["FAILED-E2E [e2e / e2e-ci-linux] exit 1"] + [f"line {i}" for i in range(40)])

    class GH(train.GH):
        def __init__(self):
            self.slug = "o/r"

        def _gh(self, *args, timeout=120):
            return (0, RUN_7, "") if args[0] == "api" else (0, log, "")

    assert "FAILED-E2E [e2e / e2e-ci-linux]" in GH().failed_log("abc", lines=5)


def test_a_run_whose_whole_log_cannot_be_fetched_is_read_one_failed_job_at_a_time():
    """Run 51051233796 (318 jobs): `gh run view --log-failed` ended with a stream error; ci-wait said "(log unreadable)"
    and the red was unproven, though each failed job's own log named the red script."""
    from fieldkit.method import strikes, train

    asked = []

    class GH(train.GH):
        def __init__(self):
            self.slug = "o/r"

        def _gh(self, *args, timeout=120):
            asked.append(args)
            if args[0] == "run":
                return 1, "", "failed to get run log: stream error: stream ID 1; CANCEL; received from peer"
            if "head_sha=abc" in args[1]:
                return 0, RUN_7, ""
            if "/runs/7/jobs" in args[2]:
                return 0, "[11]\n[12, 13]", ""                   # two pages of failed job ids; the log of 13 fails
            if args[1] == "--allow-escape-sequences" and args[2].endswith("/jobs/11/logs"):
                return 0, "2026-12-22T12:10:45Z \x1b[31mFAILED-E2E [e2e-l15 / e2e-tidy-linux] exit 1\x1b[0m\n" + "x\n" * 40, ""
            if args[1] == "--allow-escape-sequences" and args[2].endswith("/jobs/12/logs"):
                return 0, "FAILED tests/test_a.py::test_one - assert 1 == 2\n" + "y\n" * 40, ""
            return 1, "", "the response contains terminal escape sequences; pass --allow-escape-sequences"

    out = GH().failed_log("abc", lines=5)
    assert "(log unreadable)" not in out
    assert any("1 more failed job(s) of run 7 not read: 13" in line for line in out)      # named, never dropped
    assert strikes.failed_e2e(out) == {"e2e-l15 / e2e-tidy-linux"} and strikes.failed_tests(out) == {"tests/test_a.py::test_one"}

    class Dead(GH):
        def _gh(self, *args, timeout=120):
            return (0, RUN_7, "") if args[0] == "api" and "head_sha" in args[1] else (1, "", "no")

    assert Dead().failed_log("abc") == ["-- run 7", "(log unreadable)"]          # nothing readable: still said, never guessed


def test_the_runner_planner_reads_the_same_config_file_without_refusing_the_pack_key():
    """Run 51046247066: `fieldkit ci plan` refused .github/ci.yaml ("unknown key 'e2e_pack'"), so nothing ran at all."""
    from fieldkit.method import ciplan

    config = ciplan.load_config(str(ROOT / ".github" / "ci.yaml"))
    assert config["e2e_pack"]["per_pack"] == e2e.per_pack()



SHALLOW = ("programs", "software", "link_inbox", "brevity", "fk_queue", "hub", "roundup", "override", "timers",
           "costguard", "mandate_inbox", "zero_chain", "zero_anchor")


def test_scripts_that_read_no_git_history_check_out_one_commit():
    """G18.58: these e2e scripts run only local verbs and never read git history, so their jobs check out one commit
    (fetch-depth 0 copied the whole history 26 times per whole run and kept them in the slower 'history' packs)."""
    jobs = e2e.workflow_jobs("e2e-l15")
    seen = 0
    for name, job in jobs.items():
        runs = " ".join(str(s.get("run", "")) for s in job.get("steps") or [])
        if any(f".github/e2e/{s}.py" in runs.split() for s in SHALLOW):
            seen += 1
            out = job["steps"][0]
            assert str((out.get("with") or {}).get("fetch-depth", 1)) != "0", name
            assert (e2e.packable(name, job) or {"depth": 1})["depth"] == 1, name      # packed: in a shallow pack
    assert seen == 2 * len(SHALLOW)


def test_g19_530_only_the_fetch_check_sees_the_job_pass(tmp_path, monkeypatch):
    """Owner, inbox 751: the pack step holds GH_TOKEN so the fetch check can read the release list after GitHub
    refused a read without a pass (main red 2026-12-28 21:20). No other script of the pack may see it."""
    have = {"PATH": "p", "HOME": "/old", "GH_TOKEN": "made-up"}
    assert runner.pack_env(tmp_path / "01", "python .github/e2e/auditbin_fetch.py", have)["GH_TOKEN"] == "made-up"
    other = runner.pack_env(tmp_path / "02", "python .github/e2e/lessons.py", have)
    assert "GH_TOKEN" not in other and other["PATH"] == "p"
    assert runner.PASS_FOR == ("auditbin_fetch.py",)
    monkeypatch.setenv("GH_TOKEN", "made-up")        # the step holds the pass: the pack must still keep it from this script
    seen = {}
    runner.run_pack([("a", "python .github/e2e/lessons.py", "e2e / a")], tmp_path,
                    call=lambda argv, env: seen.update(env) or 0, tidy=lambda: [], out=lambda s: None)
    assert seen and "GH_TOKEN" not in seen
