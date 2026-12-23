"""G18.25 / finding L30: `fieldkit task status` read every session record since the oldest job (115 s measured)."""
from fieldkit.lifecycle import owner_actions, tasks


def test_the_owner_action_count_starts_at_the_newest_jobs_not_the_oldest(monkeypatch):
    seen = []
    monkeypatch.setattr(owner_actions, "count", lambda since, *a, **k: seen.append(since) or [])
    led = {f"T-{i}": {"id": f"T-{i}", "at": f"2026-{1 + i // 28:02d}-{1 + i % 28:02d} 10:00:00"} for i in range(100)}
    tasks.attach_owner_actions(led)
    newest = sorted((t["at"] for t in led.values()), reverse=True)[tasks.ATTACH_NEWEST - 1][:10]
    assert seen == [newest] and seen[0] > "2026-01-01"
