"""fk gh findings (P59): each roadblock rule fires on the shape that cost us, and stays quiet on the fixed shape."""
import textwrap

from fieldkit.github import findings as ghfind


def ids(text):
    return {i for i, _ in ghfind.check_text("w.yml", textwrap.dedent(text))}


BAD = """
on:
  push:
  pull_request:
jobs:
  a:
    runs-on: ubuntu-latest
    strategy: {matrix: {s: [1, 2]}}
    steps:
      - uses: actions/checkout@v4
        with: {fetch-depth: 0}
      - run: cargo install cargo-deny
      - run: base=full
"""
GOOD = """
on:
  push:
    branches: [main]
  pull_request:
concurrency: {group: g, cancel-in-progress: true}
jobs:
  a:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    strategy: {matrix: {s: [1, 2]}}
    steps:
      - uses: actions/checkout@v4
      - run: pytest
"""


def test_bad_workflow_hits_every_rule():
    assert ids(BAD) == {"push-and-pull-request-twice", "no-concurrency", "job-without-timeout",
                        "full-depth-in-matrix", "tool-built-every-run", "full-suite-on-main-push"}


def test_fixed_workflow_is_quiet():
    assert ids(GOOD.replace("pytest", "pytest base=none")) == set()


def test_bare_on_list_and_reusable_job_do_not_crash():
    assert ids("on: [push]\njobs:\n  x:\n    uses: ./.github/workflows/y.yml\n") == {"no-concurrency"}


def test_every_check_names_a_finding_and_data_loads():
    rows = ghfind.load()
    named = {r["check"] for r in rows if r.get("check") not in (None, "none")}
    for r in rows:
        if r.get("check"):
            assert r["what"] and r["cost"] and r["fix"]
    assert {i for i, _ in ghfind.check_text("w", BAD)} <= named


def test_check_dir_exit_codes(tmp_path):
    wf = tmp_path / ".github" / "workflows"
    wf.mkdir(parents=True)
    (wf / "a.yml").write_text(GOOD, encoding="utf-8")
    assert ghfind.main(["--check", str(tmp_path)]) == 0
    (wf / "b.yml").write_text(BAD, encoding="utf-8")
    assert ghfind.main(["--check", str(tmp_path)]) == 3
    import pytest
    with pytest.raises(SystemExit) as e:
        ghfind.main(["bogus"])
    assert e.value.code == 2
