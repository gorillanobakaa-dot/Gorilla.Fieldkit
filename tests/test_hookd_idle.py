"""G19.521 step 5: the hook server leaves when idle, so it does not stay resident for hours."""
from fieldkit.hookd import server


def test_idle_exit_is_ten_minutes_at_most():
    # Fails on the old 7200 s: an idle server held about 62 MB for two hours after its last hook.
    assert server.IDLE_S <= 600
