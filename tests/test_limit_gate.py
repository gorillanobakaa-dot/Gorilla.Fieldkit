"""The gate against a fixed time limit that gives up on working code (owner 2026-12-21: old laptops, slow networks)."""
from fieldkit import limit_gate


def test_a_new_fixed_timeout_is_refused():
    assert limit_gate.scan_lines([(5, "    out = subprocess.run(cmd, timeout=30)")]) == [(5, "out = subprocess.run(cmd, timeout=30)")]
    assert limit_gate.scan_lines([(1, "DEADLINE = 1; wait(deadline=180)")])


def test_a_waiter_with_its_reason_and_a_name_are_allowed():
    assert limit_gate.scan_lines([(1, "proc.wait(timeout=1)  # waiter: one poll tick of a progress loop")]) == []
    assert limit_gate.scan_lines([(1, "proc.wait(timeout=tick)")]) == []
    assert limit_gate.scan_lines([(1, "x = 1  # timeout=30 in a comment is not code")]) == []


def test_a_limit_on_standing_still_is_no_clock_but_a_comment_does_not_make_it_one():
    assert limit_gate.scan_lines([(1, "proc.run(cmd, timeout=1800, moving=True)")]) == []
    assert limit_gate.scan_lines([(1, "proc.run(cmd, timeout=1800)  # moving=True")])
    assert limit_gate.scan_lines([(1, "proc.run(cmd, timeout=1800, moving=False)")])


def test_only_lines_the_change_adds_in_scope_are_read(tmp_path, monkeypatch):
    diff = "\n".join(["+++ b/fieldkit/x.py", "@@ -1,0 +7,2 @@", "+a = run(timeout=30)", "+b = 2",
                      "+++ b/tests/test_x.py", "@@ -1,0 +1 @@", "+c = run(timeout=30)"])

    class Done:
        stdout = diff
    monkeypatch.setattr(limit_gate.fkproc, "run", lambda *a, **k: Done)
    lines = limit_gate.added_lines("origin/main")
    assert lines == {"fieldkit/x.py": [(7, "a = run(timeout=30)"), (8, "b = 2")]}   # tests are not in scope


def test_the_gate_exits_3_with_the_fix(tmp_path, capsys):
    f = tmp_path / "x.py"
    f.write_text("run(cmd, timeout=180)\n", encoding="utf-8")
    assert limit_gate.main(["--text", str(f)]) == 3
    out = capsys.readouterr().out
    assert "no progress" in out and "# waiter" in out
