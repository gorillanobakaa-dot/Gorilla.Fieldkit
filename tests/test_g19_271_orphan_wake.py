import os

from fieldkit.method import ci_wake


def test_g19_271_a_ci_result_with_no_live_waiter_becomes_a_keeper_finding(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_CIWAIT_DIR", str(tmp_path))
    (tmp_path / "wake").mkdir()
    (tmp_path / "handed").mkdir()
    wake = tmp_path / "wake" / "s1.txt"
    wake.write_text("CI #41 finished: RED - tests. NEXT: repair\n", encoding="utf-8")
    handed = tmp_path / "handed" / "pr-42.json"
    handed.write_text("{}", encoding="utf-8")
    for f in (wake, handed):
        os.utime(f, (1000, 1000))
    assert ci_wake.orphans(now=1000 + 60) == []                       # young: a live session may still take them
    found = ci_wake.orphans(now=1000 + 7200, state_fn=lambda n: "OPEN")
    assert [p for p, _ in found] == [41, 42] and "RED" in found[0][1]
    assert ci_wake.orphans(now=1000 + 7200, state_fn=lambda n: "MERGED") == []      # G19.132: a finished request owes no result
    assert [p for p, _ in ci_wake.orphans(now=1000 + 7200, state_fn=lambda n: "OPEN" if n == 41 else "ENDED")] == [41]
    assert [p for p, _ in ci_wake.orphans(now=1000 + 7200)] == [41, 42]              # not known: said, never dropped
    seen = []
    assert ci_wake.report(found, add=lambda *a: seen.append(a)) == 2
    assert seen[0][3] == "github"
