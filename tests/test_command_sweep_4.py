"""Every short name of fk with no arguments, part 4 of 4: no message leaves a reader with an open question (E10).
Four files, so that CI spreads them over its machines (tests/test_message_sweep.py checks that nothing is left out)."""
import pytest

from fieldkit.method import tester_path


@pytest.mark.parametrize("shard", [(3, 32), (7, 32), (11, 32), (15, 32), (19, 32), (23, 32), (27, 32), (31, 32)])   # 8 short parts: two long ones at the end wait for one worker
def test_every_short_name_says_what_happened_and_what_to_type(shard):
    res = tester_path.sweep(shard)
    assert not res["offenders"], tester_path.told(res["offenders"])
