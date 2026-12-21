"""P39: `fieldkit models menu --live-run` proves each installed agent really answers, kept per computer."""
import json
from types import SimpleNamespace

from fieldkit.lifecycle import choice


def _data():
    return {"live_prompt": "Reply OK.", "agents": {
        "good": {"run_cmd": ["-p", "{prompt}"]},
        "bad": {"run_cmd": ["-p", "{prompt}"]},
        "norun": {},
        "gone": {"run_cmd": ["-p", "{prompt}"]}}}


def test_live_run_records_pass_fail_and_reasons(tmp_path, monkeypatch):
    monkeypatch.setattr(choice, "_state", lambda n: tmp_path / n)
    rows = [{"agent": "good", "installed": True, "path": "good.exe"},
            {"agent": "bad", "installed": True, "path": "bad.exe"},
            {"agent": "norun", "installed": True, "path": "n.exe"},
            {"agent": "gone", "installed": False, "path": None}]
    calls = []

    def run(argv, **kw):
        calls.append(argv)
        if argv[0] == "good.exe":
            return SimpleNamespace(returncode=0, stdout="OK\n", stderr="")
        return SimpleNamespace(returncode=1, stdout="", stderr="not logged in")

    res = choice.live_run(rows=rows, data=_data(), run=run, now=100)
    assert res["good"]["result"] == "PASS"
    assert res["bad"]["result"] == "FAIL" and "not logged in" in res["bad"]["why"]
    assert res["norun"]["result"] == "not run"
    assert res["gone"]["result"] == "not installed"
    assert calls == [["good.exe", "-p", "Reply OK."], ["bad.exe", "-p", "Reply OK."]]
    kept = json.loads((tmp_path / "choice-live.json").read_text(encoding="utf-8"))
    assert kept["good"]["result"] == "PASS" and kept["good"]["at"] == 100


def test_live_run_hung_agent_is_a_fail_not_a_crash(tmp_path, monkeypatch):
    monkeypatch.setattr(choice, "_state", lambda n: tmp_path / n)

    def run(argv, **kw):
        raise TimeoutError("120 s")

    res = choice.live_run(rows=[{"agent": "good", "installed": True, "path": "g"}], data=_data(), run=run, now=1)
    assert res["good"]["result"] == "FAIL" and "TimeoutError" in res["good"]["why"]


def test_every_run_cmd_in_choice_yaml_carries_the_prompt():
    for name, a in (choice.load().get("agents") or {}).items():
        if a.get("run_cmd"):
            assert any("{prompt}" in str(x) for x in a["run_cmd"]), name
