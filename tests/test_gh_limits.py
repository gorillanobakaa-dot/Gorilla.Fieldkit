"""P59: the GitHub runner limit has ONE source (fieldkit/github/limits.yaml); a typed count anywhere else fails here."""
from datetime import date
from pathlib import Path

import yaml

from fieldkit.github import limits, ghnow
from fieldkit.method import ciplan

ROOT = Path(__file__).resolve().parents[1]


EMPTY = {"date": None, "method": None, "runs": [], "per_os": {"linux": None, "windows": None, "macos": None}, "total": None}


def _cfg(**over):
    c = limits.load()
    c["measured"] = dict(EMPTY)      # each test starts unmeasured, whatever the real file holds today
    c.update(over)
    return c


def test_working_is_floor_of_use_pct_of_the_limit_used():
    c = {"use_pct": 85, "observed": {"per_os": {"linux": 21, "windows": 20, "macos": 5}, "total": 37}, "measured": {}}
    assert limits.absolute(c) == {"linux": 21, "windows": 20, "macos": 5, "total": 37}
    assert limits.working(c) == {"linux": 17, "windows": 17, "macos": 4, "total": 31}


def test_a_measurement_beats_what_was_seen():
    c = {"use_pct": 85, "observed": {"per_os": {"linux": 21, "windows": 20, "macos": 5}, "total": 37},
         "measured": {"date": "2026-12-14", "per_os": {"linux": 40, "windows": 20, "macos": 5}, "total": 45}}
    assert limits.absolute(c)["linux"] == 40 and limits.absolute(c)["total"] == 45 and limits.working(c)["total"] == 38


def test_peak_concurrency_counts_the_same_second_per_os_and_in_all():
    jobs = [{"os": "linux", "start": 0, "end": 10}, {"os": "linux", "start": 5, "end": 15},
            {"os": "windows", "start": 6, "end": 8}, {"os": "linux", "start": 10, "end": 12}]
    others = [{"os": "linux", "start": 0, "end": 100}]
    r = limits.peak_concurrency(jobs, others)
    assert (r["linux"], r["windows"], r["macos"], r["total"]) == (2, 1, 0, 3)     # an end at 10 frees before a start at 10
    assert r["others_at_peak"] == 1 and r["account_total"] == 4


def test_jobs_from_api_and_probe_lines():
    rows = [{"name": "linux (1)", "started_at": "2026-12-13T10:00:00Z", "completed_at": "2026-12-13T10:08:00Z"},
            {"name": "windows (1)", "started_at": "2026-12-13T10:00:01Z", "completed_at": "2026-12-13T10:08:00Z"},
            {"name": "plan", "started_at": "2026-12-13T09:59:00Z", "completed_at": "2026-12-13T09:59:05Z"},
            {"name": "macos (1)", "started_at": None, "completed_at": None}]
    assert [j["os"] for j in limits.jobs_from_api(rows)] == ["linux", "windows"]
    got = limits.parse_probe_lines("PROBE os=linux n=3 start=100 cpus=4 mem_kb=16000\nPROBE os=linux n=3 end=900")
    assert got == [{"os": "linux", "n": 3, "start": 100, "cpus": 4, "mem_kb": 16000, "end": 900}]


def test_record_keeps_the_best_peak_and_the_run_url(tmp_path):
    p = tmp_path / "limits.yaml"
    c = limits.load()
    c["measured"] = dict(EMPTY)
    p.write_text(yaml.safe_dump(c, sort_keys=False), encoding="utf-8")
    limits.record({"linux": 30, "windows": 20, "macos": 5, "account_total": 45, "run": "https://x/1"}, p, date(2026, 12, 14))
    limits.record({"linux": 12, "windows": 25, "macos": 0, "account_total": 33, "run": "https://x/2"}, p, date(2026, 12, 14))
    m = limits.load(p)["measured"]
    assert m["per_os"] == {"linux": 30, "windows": 25, "macos": 5} and m["total"] == 45 and m["runs"] == ["https://x/1", "https://x/2"]


def test_warnings_unmeasured_old_and_peak_above_working():
    assert any("never measured" in w for w in limits.warnings(_cfg()))
    old = _cfg(measured={"date": "2026-01-01", "per_os": {}, "total": None})
    assert any("days ago" in w for w in limits.warnings(old, today=date(2026, 12, 13)))
    fresh = _cfg(measured={"date": "2026-12-10", "per_os": {}, "total": None})
    assert limits.warnings(fresh, today=date(2026, 12, 13)) == []
    assert any("above the working limit" in w for w in limits.warnings(fresh, peak_seen=99, today=date(2026, 12, 13)))


def test_the_table_and_the_command(capsys):
    out = limits.render()
    assert "WORKING (85 %)" in out and "LIMIT used" in out and "docs.github.com" in out
    printed = (limits.main([]), capsys.readouterr().out)
    assert printed[0] == 0
    assert ("fk gh limits --measure" in printed[1]) != limits.is_measured(), "NEXT asks for the probe only while unmeasured"


def test_every_reader_takes_its_number_from_the_one_file():
    w, a = limits.working(), limits.absolute()
    assert ghnow.config()["limits"] == {k: a[k] for k in ("linux", "windows", "macos")}
    assert ghnow.config()["account_total"] == a["total"]
    assert ciplan.load_config(ROOT / ".github/ci.yaml")["slots"]["account_limit"] == w["total"]


def test_no_other_file_types_a_runner_count():
    def load(rel):
        return yaml.safe_load((ROOT / rel).read_text(encoding="utf-8")) or {}
    assert "limits" not in load("fieldkit/github/ghnow.yaml")
    assert "account_total" not in load("fieldkit/github/ghnow.yaml")
    assert not {"free_slots", "pro_slots"} & set(load("fieldkit/github/ghnow.yaml")["speed"])
    assert "account_limit" not in load(".github/ci.yaml")["slots"]
    assert not ciplan.slot_problems(ciplan.load_config(ROOT / ".github/ci.yaml"))        # the shared budgets fit the working limit


def test_a_failed_github_answer_is_no_measurement(monkeypatch, capsys):
    import subprocess
    from fieldkit import proc
    monkeypatch.setattr(proc, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1, "", "HTTP 401"))
    monkeypatch.setattr(limits, "record", lambda *a, **k: 1 / 0)
    assert limits.main(["--collect", "o/r", "1"]) == 1
    assert "nothing was measured" in capsys.readouterr().out


# "Don't be a cunt" (docs/DONT-BE-A-CUNT.md). From 2026-12-24 to 27 the test audit ran on 10 machines of the 34 measured: a
# model typed `max-parallel: 10` into its workflow, and the test above looked into three named files only.
def test_no_workflow_types_a_machine_count_without_its_paper():
    assert limits.without_paper(ROOT) == [], "a typed max-parallel: hand the number down from limits.yaml, or write its paper under brakes:"
    for brake in limits.load()["brakes"]:
        assert (brake["file"], brake["value"]) in limits.typed_caps(ROOT), f"a paper for a cap that is gone: {brake}"


def test_a_typed_cap_is_found_and_a_handed_down_one_is_not(tmp_path):
    flows = tmp_path / ".github" / "workflows"
    flows.mkdir(parents=True)
    (flows / "a.yml").write_text("jobs:\n  x:\n    strategy:\n      max-parallel: 10      # leave some for the others\n"
                                 "  y:\n    strategy:\n      max-parallel: ${{ fromJSON(needs.pick.outputs.machines) }}\n"
                                 "  z:\n    strategy:\n      max-parallel: ${{ github.event_name == 'push' && 6 || 16 }}\n", encoding="utf-8")
    assert limits.typed_caps(tmp_path) == [(".github/workflows/a.yml", "10"), (".github/workflows/a.yml", "${{ github.event_name == 'push' && 6 || 16 }}")]
    paper = {"file": ".github/workflows/a.yml", "value": "10", "set_by": "the owner", "set_on": "2026-12-27", "measured": "a probe run"}
    assert limits.without_paper(tmp_path, {"brakes": [paper]}) == [(".github/workflows/a.yml", "${{ github.event_name == 'push' && 6 || 16 }}")]
    assert (".github/workflows/a.yml", "10") in limits.without_paper(tmp_path, {"brakes": [dict(paper, measured=" ")]})     # no measurement, no paper
    assert (".github/workflows/a.yml", "10") in limits.without_paper(tmp_path, {"brakes": [dict(paper, set_by="")]})


def test_the_test_audit_takes_its_machines_from_the_one_file():
    import importlib.util
    spec = importlib.util.spec_from_file_location("ci_proofs_for_limits", ROOT / ".github" / "ci_proofs.py")
    proofs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(proofs)
    assert proofs.machines() == limits.working()["total"]
    assert proofs.machines("use_pct: 50\nobserved:\n  total: 40\nmeasured:\n  total: null\n") == 20       # not measured: the most seen live
    assert proofs.machines("use_pct: 85\nobserved:\n  total: 20\nmeasured:\n  date: x\n  total: 40\n") == 34
    flow = yaml.safe_load((ROOT / ".github" / "workflows" / "proofs.yml").read_text(encoding="utf-8"))
    assert flow["jobs"]["prove"]["strategy"]["max-parallel"] == "${{ fromJSON(needs.pick.outputs.machines) }}"
    assert flow["jobs"]["pick"]["outputs"]["machines"] == "${{ steps.pick.outputs.machines }}"
