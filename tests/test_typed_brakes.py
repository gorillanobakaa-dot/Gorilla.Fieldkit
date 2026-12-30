"""fk lessons brakes: a new typed number that stops work with no reason beside it is refused."""
from fieldkit.method import brakes


def _tree(tmp_path, body):
    pkg = tmp_path / "fieldkit"
    pkg.mkdir()
    (pkg / "m.py").write_text(body, encoding="utf-8")
    return tmp_path


def test_every_brake_has_a_reason_line(tmp_path):
    root = _tree(tmp_path, "WAIT_S = 30\n# measured 2026-12-27: the slowest start took 12 s\nGAP_S = 3\nX = 5\n")
    rows = brakes.scan(root)
    assert [r["name"] for r in rows] == ["WAIT_S", "GAP_S"]  # the case is there; X is no brake
    assert [r["name"] for r in brakes.new_bare(rows, set())] == ["WAIT_S"]


def test_a_new_bare_number_fails_and_the_baseline_passes_an_old_one(tmp_path):
    rows = brakes.scan(_tree(tmp_path, "AGE_MIN = 10\n"))
    assert brakes.new_bare(rows, set())
    assert not brakes.new_bare(rows, {"fieldkit/m.py:AGE_MIN"})
    assert any(x.startswith("NEW fieldkit/m.py:1 AGE_MIN") for x in brakes.lines(rows, set()))


def test_the_real_tree_has_no_new_bare_brake():
    assert brakes.new_bare(brakes.scan(), brakes.baseline()) == []
