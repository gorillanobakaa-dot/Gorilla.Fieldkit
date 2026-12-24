"""Every short name of fk with no arguments, part 3 of 4: no message leaves a reader with an open question (E10).
Four files, so that CI spreads them over its machines (tests/test_message_sweep.py checks that nothing is left out)."""
import pytest

from fieldkit.method import tester_path


@pytest.mark.parametrize("shard", [(2, 32), (6, 32), (10, 32), (14, 32), (18, 32), (22, 32), (26, 32), (30, 32)])   # 8 short parts: two long ones at the end wait for one worker
def test_every_short_name_says_what_happened_and_what_to_type(shard):
    res = tester_path.sweep(shard)
    assert not res["offenders"], tester_path.told(res["offenders"])
