"""G19.535: every job that runs tests keeps what it printed as a file, also after a failure (owner, inbox 761)."""
import importlib.util
import subprocess
import sys
from pathlib import Path

from fieldkit.method import mistakes, workflowgates

ROOT = Path(__file__).resolve().parent.parent
DATA = {"step": "./keep", "runs": [".github/e2e/"], "own_step": {"w.yml/own": "has its own"}}
RUN = {"run": "python .github/e2e/x.py"}
KEEP = {"if": "always()", "uses": "./keep"}


def _load(name, folder):
    sys.path.insert(0, str(folder))
    spec = importlib.util.spec_from_file_location(name, folder / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


keep = _load("keep_output", ROOT / ".github" / "e2e")
ci_e2e = _load("ci_e2e", ROOT / ".github")


def test_every_test_job_and_script_of_the_real_workflows_keeps_its_output():
    assert workflowgates.output_gate(ROOT) is None


def test_a_test_job_without_the_saving_step_is_named_and_one_that_saves_only_on_success_too():
    jobs = {"bare": {"steps": [RUN]}, "good": {"steps": [RUN, KEEP]}, "own": {"steps": [RUN]},
            "success-only": {"steps": [RUN, {**KEEP, "if": "success()"}]}, "no-test": {"steps": [{"run": "echo"}]}}
    assert workflowgates.unkept_output("w.yml", jobs, DATA) == [
        "w.yml/bare: runs tests and saves no output after a failure",
        "w.yml/success-only: runs tests and saves no output after a failure"]


def test_a_script_that_does_not_write_its_output_is_named(tmp_path):
    folder = tmp_path / ".github" / "e2e"
    folder.mkdir(parents=True)
    (folder / "a.py").write_text("import keep_output  # noqa\n", encoding="utf-8")
    (folder / "b.py").write_text("print(1)\n", encoding="utf-8")
    text = "run: python .github/e2e/a.py\nrun: python .github/e2e/b.py\nrun: python .github/e2e/gone.py\n"
    assert workflowgates.unkept_scripts(tmp_path, [text]) == [".github/e2e/b.py: no `import keep_output`"]


def test_the_file_is_asked_for_only_by_a_script_of_the_folder_started_by_name_and_not_twice(tmp_path):
    here = tmp_path / "e2e"
    here.mkdir()
    script = str(here / "x.py")
    hub = {"GITHUB_ACTIONS": "true", "RUNNER_TEMP": str(tmp_path / "t")}
    assert keep.target([script], hub, here, pid=7) == tmp_path / "t" / "fieldkit-output" / "x-7.log"
    assert keep.target([script], {"FIELDKIT_KEEP_OUTPUT": str(tmp_path / "mine")}, here, pid=7) == tmp_path / "mine" / "x-7.log"
    assert keep.target([script], {}, here) is None                                    # a person at home: as before
    assert keep.target([script], {**hub, keep.MARK: "1"}, here) is None               # already the child
    assert keep.target([str(tmp_path / "pytest.py")], hub, here) is None              # imported by another program
    assert keep.target([""], hub, here) is None


def test_a_failing_script_leaves_every_line_and_its_exit_code_and_both_streams_stay_apart(tmp_path):
    (tmp_path / "keep_output.py").write_bytes((ROOT / ".github" / "e2e" / "keep_output.py").read_bytes())
    (tmp_path / "x.py").write_text("import keep_output  # noqa\nimport sys\nprint('said', sys.argv[1])\n"
                                   "print('warned', file=sys.stderr)\nassert False, 'broke here'\n", encoding="utf-8")
    done = subprocess.run([sys.executable, str(tmp_path / "x.py"), "--flag"], capture_output=True, text=True,
                          env={**__import__("os").environ, "FIELDKIT_KEEP_OUTPUT": str(tmp_path / "out"), keep.MARK: ""})
    kept = [f.read_text(encoding="utf-8") for f in (tmp_path / "out").glob("x-*.log")]
    assert done.returncode == 1 and "said --flag" in done.stdout and "warned" in done.stderr and "warned" not in done.stdout
    assert len(kept) == 1 and all(w in kept[0] for w in ("said --flag", "warned", "broke here", "exit code 1"))


def test_a_job_with_the_saving_step_still_shares_a_machine():
    job = {"if": ci_e2e.CONDITION.format(name="x"), "runs-on": "ubuntu-latest", "steps": [
        {"uses": "actions/checkout@abc"}, {"uses": "actions/setup-python@abc", "with": {"python-version": "3.12"}},
        {"uses": "./.github/actions/pip-cache"}, {"run": 'python -m pip install -e ".[test]"'}, {"run": "python .github/e2e/x.py"}]}
    plain = ci_e2e.packable("x", job)
    assert plain and ci_e2e.packable("x", {**job, "steps": job["steps"] + [
        {"if": "always()", "uses": ci_e2e.KEEP, "with": {"tag": "e2e-x-0"}}]}) == plain
    assert ci_e2e.packable("x", {**job, "steps": job["steps"] + [{"uses": ci_e2e.KEEP}]}) is None   # not always(): not the shape


def test_the_mistakes_library_is_checked_before_the_push(tmp_path):
    assert mistakes.entries_gate(ROOT) == ""
    f = tmp_path / "fieldkit" / "method" / "mistakes.yaml"
    f.parent.mkdir(parents=True)
    f.write_text("entries:\n  - id: no-area\n    seen: ['2026-12-29 x']\n    what_happened: 'y'\n", encoding="utf-8")
    assert "no-area: id must be dotted" in mistakes.entries_gate(tmp_path)
    assert mistakes.entries_gate(tmp_path / "nothing") == ""
