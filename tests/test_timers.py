"""L2: no timer kills, cancels or takes over on time alone (fieldkit/lifecycle/timers.py)."""
import textwrap

import yaml

from fieldkit.lifecycle import timers


def test_the_real_tree_passes():
    assert timers.check() == []


def test_the_doc_is_what_the_inventory_writes():
    assert timers.DOC.read_text(encoding="utf-8").replace("\r\n", "\n") == timers.render()


def _tree(tmp_path, body):
    root = tmp_path / "fieldkit"
    root.mkdir()
    (root / "m.py").write_text(textwrap.dedent(body), encoding="utf-8")
    return root


def _inv(tmp_path, rows):
    p = tmp_path / "inv.yaml"
    p.write_text(yaml.safe_dump({"timers": rows}), encoding="utf-8")
    return p


def test_a_new_kill_on_idle_time_with_no_row_fails(tmp_path):      # mutation: new code kills on elapsed time
    root = _tree(tmp_path, """
        import time
        def reap(p, since):
            if time.time() - since > 1800:
                p.kill()
    """)
    out = timers.check(root, _inv(tmp_path, []))
    assert len(out) == 1 and "m.py:reap" in out[0] and "reads a clock" in out[0]


def test_a_cancel_verb_fails_even_without_a_clock(tmp_path):
    root = _tree(tmp_path, """
        def rerun(g, i):
            g._gh("run", "cancel", str(i))
    """)
    assert "m.py:rerun" in timers.check(root, _inv(tmp_path, []))[0]


def test_a_row_with_basis_time_or_no_reason_fails(tmp_path):        # mutation: a row that admits time alone
    root = _tree(tmp_path, "def f():\n    pass\n")
    row = {"where": "fieldkit/m.py:f", "acts_on": "x", "trigger": "older than 30 min", "basis": "time",
           "reason": "just because it is old"}
    assert "not allowed" in timers.check(root, _inv(tmp_path, [row]))[0]
    row = dict(row, basis="proof", reason="")
    assert "reason" in timers.check(root, _inv(tmp_path, [row]))[0]


def test_a_row_with_proof_and_a_reason_passes(tmp_path):
    root = _tree(tmp_path, """
        import time
        def reap(p, since):
            if p.is_gone() and time.time() - since > 5:
                p.kill()
    """)
    row = {"where": "fieldkit/m.py:reap", "acts_on": "a process", "trigger": "its process is gone", "basis": "proof",
           "reason": "only after the owner process is proven dead"}
    assert timers.check(root, _inv(tmp_path, [row])) == []


def test_silence_from_another_computer_never_drops_a_lease():
    from fieldkit.lifecycle import joblease
    rec = {"job": "T", "pid": 7, "host": "OTHER-PC", "since": 0, "beat": 0, "wall": 60}
    assert joblease.live(rec, 10 ** 7, alive=lambda p: False)[0]


def test_check_names_a_page_that_lost_step_with_the_inventory(tmp_path, monkeypatch, capsys):
    page = tmp_path / "TIMERS.md"
    monkeypatch.setattr(timers, "DOC", page)
    assert timers.main(["check"]) != 0 and "fieldkit timers write" in capsys.readouterr().out     # no page at all
    page.write_text(timers.render() + "x", encoding="utf-8")
    assert timers.main(["check"]) != 0
    page.write_text(timers.render(), encoding="utf-8")
    assert timers.stale_doc() == []


def test_the_page_is_written_with_the_line_ends_git_holds(tmp_path, monkeypatch, capsys):
    """2026-12-25: `timers write` on Windows wrote CRLF; git showed the page as changed with no changed line, and the
    installed copy said its update was refused."""
    monkeypatch.setattr(timers, "DOC", tmp_path / "LONG-HORIZON-TIMERS.md")
    assert timers.main(["write"]) == 0
    assert b"\r\n" not in timers.DOC.read_bytes() and timers.stale_doc() == []
