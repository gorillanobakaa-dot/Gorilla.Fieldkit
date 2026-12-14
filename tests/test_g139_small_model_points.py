"""G13.9: small-model open points. F2 `| head` chains, Q16 `size find --depth`, F20 a STOP writes the report."""
import pytest

from fieldkit.autopilot import say, goal, hardlines, inbox, runbook
from fieldkit.desk import size


def test_f2_pipe_to_head_stays_outside_the_guard():
    assert say.heavy_command("cd X; cargo check 2>&1 | head -20") == f"cd X; {say.FK} guard -- cargo check | head -20"
    assert say.heavy_command("cargo test | tail") == f"{say.FK} guard -- cargo test | tail"


def test_f2_other_pipes_still_have_no_faithful_command():
    assert say.heavy_command("cargo build | tee x") is None
    assert say.heavy_command("cargo build | sh") is None


@pytest.mark.parametrize("flag", [["--depth", "1"], ["--depth=1"], ["--maxdepth", "1"], ["--max-depth", "1"]])
def test_q16_depth_spellings_list_one_level(tmp_path, capsys, flag):
    (tmp_path / "top.txt").write_text("x", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "deep.txt").write_text("x", encoding="utf-8")
    assert size.main(["find", str(tmp_path), *flag]) == 0
    out = capsys.readouterr().out
    assert "top.txt" in out and "deep.txt" not in out


def test_f20_a_stop_file_writes_the_report(tmp_path, monkeypatch):
    st = tmp_path / "ap"
    st.mkdir()
    monkeypatch.setattr(hardlines, "STATE", st)
    monkeypatch.setattr(hardlines, "STOP_FILE", st / "STOP")
    monkeypatch.setattr(inbox, "INBOX", st / "inbox")
    monkeypatch.setattr(goal, "GOALS", tmp_path / "goals")
    monkeypatch.setattr(runbook, "JOBS", tmp_path / "jobs")
    monkeypatch.setenv("FIELDKIT_AUTOPILOT_STATE", str(st))
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "coord"))
    goal.new({"id": "g1", "objective": "o", "cwd": str(tmp_path), "criteria": [{"id": "c1", "run": "exit 1"}]})
    goal.stop("g1")
    out = goal.step("g1") if hasattr(goal, "step") else None
    assert (goal.gdir("g1") / "REPORT.md").is_file(), out
