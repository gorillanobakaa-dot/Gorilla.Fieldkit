"""Fixture refusals never reach the real ledger (2026-11-16: Windows test runs sent them over the cable as LEDGER1)."""
from pathlib import Path

from fieldkit import refusals


def test_record_without_root_writes_to_the_test_folder_not_the_real_state(monkeypatch, tmp_path):
    monkeypatch.setenv("FIELDKIT_REFUSALS_DIR", str(tmp_path))
    real = refusals.state_root(refusals.ROOT) / "state" / refusals.LEDGER
    before = real.read_bytes() if real.is_file() else b""
    refusals.record("ci", "CI red: own failure: tests/test_x.py::test_y (feat/x)", session="t")
    assert "test_x.py::test_y" in (Path(tmp_path) / refusals.LEDGER).read_text(encoding="utf-8")
    assert (real.read_bytes() if real.is_file() else b"") == before


def test_an_explicit_root_still_wins(monkeypatch, tmp_path):
    monkeypatch.setenv("FIELDKIT_REFUSALS_DIR", str(tmp_path / "env"))
    assert refusals.state(tmp_path / "r") != Path(tmp_path / "env")


def _write(root, rows):
    d = refusals.state(root)
    d.mkdir(parents=True, exist_ok=True)
    (d / refusals.LEDGER).write_text("".join(__import__("json").dumps(r) + "\n" for r in rows), encoding="utf-8")


def test_list_hides_fixtures_and_collapses_a_burst(tmp_path):
    """Unhobbling item 5: the 502x fixture row goes, a 496x burst of one refusal counts once per burst."""
    fan = "fan check: the fan control's status has not changed for 9 s: it is not running."
    rows = [{"tool": "guard", "key": refusals.key_of("guard", fan), "text": fan, "t": f"2026-11-14T20:{m:02d}:00"}
            for m in range(0, 50, 2)]                                      # one burst, every 2 minutes
    rows.append({"tool": "guard", "key": refusals.key_of("guard", fan), "text": fan, "t": "2026-11-15T09:00:00"})
    fx = "CI red: own failure: tests/test_x.py::test_y passes on the merge base mmmmmmmmmm"
    rows += [{"tool": "ci", "key": refusals.key_of("ci", fx), "text": fx, "t": "2026-11-14T20:00:00"}] * 5
    _write(tmp_path, rows)
    got = {e["key"]: e["count"] for e in refusals.summary(tmp_path)}
    assert got == {refusals.key_of("guard", fan): 2}


def test_a_test_never_writes_the_real_ledger(monkeypatch):
    monkeypatch.delenv("FIELDKIT_REFUSALS_DIR", raising=False)
    real = refusals.state_root(refusals.ROOT) / "state" / refusals.LEDGER
    before = real.read_bytes() if real.is_file() else b""
    refusals.record("ci", "a refusal from inside a test", session="t")
    assert (real.read_bytes() if real.is_file() else b"") == before


def test_a_faked_ci_result_wakes_no_real_session():
    from fieldkit.method import ci_wake
    real = refusals.state_root(refusals.ROOT) / "state"
    assert real.resolve() not in ci_wake.waits_dir().resolve().parents


def test_an_inbox_item_of_a_test_never_rewrites_the_owners_pages(monkeypatch, tmp_path):
    """2026-12-24: a test's item stood in the owner's real state/INBOX.md as the only thing that waits."""
    from fieldkit import review
    from fieldkit.autopilot import inbox
    monkeypatch.setattr(inbox, "INBOX", tmp_path / "inbox")
    real = review.state_root(review.ROOT) / "state"
    assert real.resolve() not in review.inbox_page_path().resolve().parents
    assert real.resolve() not in review.page_path().resolve().parents
    inbox._refresh()
    assert review.inbox_page_path().is_file()
    assert review.inbox_page_path(tmp_path) == tmp_path / "state" / "INBOX.md"      # a named root still wins


def test_a_tool_a_test_runs_leaves_no_log_in_the_real_state():
    from fieldkit import agent
    from fieldkit.core import settings
    runner = agent._runner()
    real = (settings.state_root() / "state").resolve()
    assert real not in runner.pid_file.resolve().parents
