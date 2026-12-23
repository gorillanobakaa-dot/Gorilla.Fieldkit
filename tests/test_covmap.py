"""covmap (CI-SPEED-PLAN C4.1): the map of test -> files -> lines and the receipt key built on it."""
import json
import subprocess
from pathlib import Path

import pytest
import yaml

from fieldkit.method import covmap

ROOT = Path(__file__).resolve().parents[1]


def test_context_names_become_node_ids():
    assert covmap.parse_context("tests/test_x.py::test_y|run") == "tests/test_x.py::test_y"
    assert covmap.parse_context("tests/test_x.py::TestA::test_y[a-1]|setup") == "tests/test_x.py::TestA::test_y[a-1]"
    assert covmap.parse_context("") == ""
    assert covmap.parse_context("helpers.setup") == ""
    assert covmap.parse_context(r"tests\test_x.py::test_y|run") == "tests/test_x.py::test_y"


def test_ranges_join_neighbours_only():
    assert covmap.ranges([5, 1, 2, 3, 9, 3]) == [[1, 3], [5, 5], [9, 9]]


def test_from_lines_drops_files_outside_the_repo_and_lines_outside_a_test(tmp_path):
    inside, outside = tmp_path / "pkg" / "a.py", tmp_path.parent / "elsewhere.py"
    cm = covmap.from_lines({str(inside): {1: ["tests/test_a.py::test_one|run"], 2: ["tests/test_a.py::test_one|run", ""]},
                            str(outside): {1: ["tests/test_a.py::test_one|run"]}}, tmp_path)
    assert cm["tests"] == {"tests/test_a.py::test_one": {"pkg/a.py": [[1, 2]]}}


def test_merge_unions_lines_and_rejects_a_foreign_schema():
    a = {"schema": 1, "tests": {"t.py::x": {"f.py": [[1, 2]]}}}
    b = {"schema": 1, "tests": {"t.py::x": {"f.py": [[3, 4]], "g.py": [[1, 1]]}, "t.py::y": {"f.py": [[9, 9]]}}}
    assert covmap.merge([a, b])["tests"] == {"t.py::x": {"f.py": [[1, 4]], "g.py": [[1, 1]]},
                                             "t.py::y": {"f.py": [[9, 9]]}}
    with pytest.raises(ValueError):
        covmap.merge([a, {"schema": 2, "tests": {}}])


def test_key_changes_with_a_covered_file_and_never_exists_without_one():
    cm = {"schema": 1, "tests": {"t.py::x": {"a.py": [[1, 1]], "b.py": [[1, 1]]}}}
    blobs = {"a.py": "A1", "b.py": "B1"}
    k1 = covmap.key(cm, "t.py::x", blobs.get)
    assert k1 and k1 == covmap.key(cm, "t.py::x", blobs.get)
    assert covmap.key(cm, "t.py::x", {**blobs, "b.py": "B2"}.get) != k1       # a covered file changed
    assert covmap.key(cm, "t.py::x", {**blobs, "zzz.py": "Z"}.get) == k1      # an uncovered file did not matter
    assert covmap.key(cm, "t.py::x", {"a.py": "A1"}.get) is None              # a covered file is gone
    assert covmap.key(cm, "t.py::unknown", blobs.get) is None                 # the map does not know the test


def test_build_reads_a_real_coverage_database(tmp_path):
    import coverage

    src = tmp_path / "pkg" / "a.py"
    src.parent.mkdir()
    src.write_text("x = 1\n", encoding="utf-8")
    db = tmp_path / ".coverage"
    data = coverage.CoverageData(basename=str(db))
    data.add_lines({str(src): [1]})
    data.set_context("tests/test_a.py::test_one|run")
    data.add_lines({str(src): [1]})
    data.write()
    cm = covmap.build(db, tmp_path)
    assert cm["tests"] == {"tests/test_a.py::test_one": {"pkg/a.py": [[1, 1]]}}


def test_cli_build_merge_show_key(tmp_path, capsys):
    m = tmp_path / "m.json"
    m.write_text(json.dumps({"schema": 1, "tests": {"t.py::x": {"a.py": [[1, 2]]}}}), encoding="utf-8")
    out = tmp_path / "out.json"
    assert covmap.main(["merge", str(m), str(m), str(out)]) == 0
    assert covmap.main(["show", str(out)]) == 0
    assert "1 tests, 1 files" in capsys.readouterr().out
    assert covmap.main(["show", str(out), "--test", "t.py::nope"]) == 3
    assert covmap.main(["merge", str(m), str(out)]) == 2


def _github(monkeypatch, artifacts, maps):
    """A GitHub that lists `artifacts` and serves `maps` {run id: map or None = the download fails}; -> the downloads."""
    asked = []
    monkeypatch.setattr(covmap.fkproc, "check_output", lambda cmd, **kw: json.dumps({"artifacts": artifacts}))

    def download(cmd, **kw):
        run, into = cmd[3], Path(cmd[cmd.index("-D") + 1])
        asked.append(run)
        if maps.get(run) is None:
            raise subprocess.CalledProcessError(1, cmd)
        (into / "covmap.json").write_text(json.dumps(maps[run]), encoding="utf-8")
    monkeypatch.setattr(covmap.fkproc, "check_call", download)
    return asked


def _kept(run, day, expired=False):
    return {"workflow_run": {"id": run}, "created_at": f"2026-12-{day}T03:00:00Z", "expired": expired}


MAP = {"schema": 1, "tests": {"tests/test_a.py::t": {"fieldkit/m.py": [[1, 2]]}}}


def test_fetch_takes_the_newest_map_that_is_kept_and_has_tests(tmp_path, monkeypatch):
    older = {"schema": 1, "tests": {"tests/test_old.py::t": {"fieldkit/m.py": [[1, 1]]}}}
    gone = {"schema": 1, "tests": {"tests/test_gone.py::t": {"fieldkit/m.py": [[1, 1]]}}}
    asked = _github(monkeypatch, [_kept(1, 20), _kept(9, 23, expired=True), _kept(3, 22), _kept(2, 21)],
                    {"9": gone, "3": MAP, "2": older, "1": older})
    out = tmp_path / "covmap.json"
    assert covmap.fetch(out, "o/n") == 1
    assert json.loads(out.read_text(encoding="utf-8")) == MAP and asked == ["3"]      # newest kept; expired never asked


def test_fetch_skips_an_empty_map_a_foreign_one_and_a_failed_download(tmp_path, monkeypatch):
    empty, foreign = {"schema": 1, "tests": {}}, {"schema": 2, "tests": MAP["tests"]}
    asked = _github(monkeypatch, [_kept(5, 23), _kept(4, 22), _kept(3, 21), _kept(2, 20)],
                    {"5": empty, "4": foreign, "3": None, "2": MAP})
    out = tmp_path / "covmap.json"
    assert covmap.fetch(out, "o/n") == 0 and not out.exists()         # three downloads per fetch, then it gives up
    assert asked == ["5", "4", "3"]
    assert covmap.fetch(out, "o/n", tries=4) == 1 and json.loads(out.read_text(encoding="utf-8")) == MAP
    assert not covmap.usable(empty) and not covmap.usable(foreign) and not covmap.usable(None) and covmap.usable(MAP)


def test_cli_fetch_says_when_github_keeps_no_map(tmp_path, monkeypatch, capsys):
    _github(monkeypatch, [], {})
    out = tmp_path / "covmap.json"
    assert covmap.main(["fetch", "--out", str(out)]) == 3 and not out.exists()
    assert "no usable ci-covmap-Linux map" in capsys.readouterr().out
    _github(monkeypatch, [_kept(7, 23)], {"7": MAP})
    assert covmap.main(["fetch", "--out", str(out), "--repo", "o/n"]) == 0 and out.is_file()
    assert "1 tests ->" in capsys.readouterr().out

    def no_answer(cmd, **kw):
        raise subprocess.CalledProcessError(1, cmd)
    monkeypatch.setattr(covmap.fkproc, "check_output", no_answer)     # a 403: said, exit 1, the caller goes on without
    assert covmap.main(["fetch", "--out", str(out)]) == 1


def test_cli_build_refuses_a_database_where_no_test_ran_a_line(tmp_path, capsys):
    import coverage

    src = tmp_path / "a.py"
    src.write_text("x = 1\n", encoding="utf-8")
    db = tmp_path / ".coverage"
    data = coverage.CoverageData(basename=str(db))
    data.add_lines({str(src): [1]})                                   # a line run at import time: no test's name on it
    data.write()
    out = tmp_path / "covmap.json"
    assert covmap.main(["build", str(db), str(out), "--root", str(tmp_path)]) == 3 and not out.exists()
    assert "no map written" in capsys.readouterr().out


def test_the_selection_job_fetches_the_nightly_map_and_the_gate_is_union():
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8"))
    steps = wf["jobs"]["selection"]["steps"]
    fetch = next(s for s in steps if "covmap fetch" in (s.get("run") or ""))
    assert "GH_TOKEN" in fetch["env"] and "|| echo" in fetch["run"].split("covmap fetch", 1)[1]    # no map = a warning
    plan = next(s for s in steps if s.get("id") == "plan")
    assert plan["env"]["FIELDKIT_COVMAP"].endswith("/covmap.json") and steps.index(fetch) < steps.index(plan)
    cfg = yaml.safe_load((ROOT / ".github" / "ci.yaml").read_text(encoding="utf-8"))
    assert cfg["selection_gate"] == "union"            # union only adds tests; coverage alone removes some: the owner's step
    night = yaml.safe_load((ROOT / ".github" / "workflows" / "covmap.yml").read_text(encoding="utf-8"))
    job = night["jobs"]["map"]
    assert job["runs-on"] == "ubuntu-latest" and "strategy" not in job           # the map the selection reads: one, Linux
    upload = next(s for s in job["steps"] if "upload-artifact" in (s.get("uses") or ""))
    assert upload["with"]["name"].replace("${{ runner.os }}", "Linux") == covmap.ARTIFACT
