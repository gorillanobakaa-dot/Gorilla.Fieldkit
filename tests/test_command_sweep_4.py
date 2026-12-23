"""Every short name of fk with no arguments, part 4 of 4: no message leaves a reader with an open question (E10).
Four files, so that CI spreads them over its machines (tests/test_message_sweep.py checks that nothing is left out)."""
import pytest

from fieldkit.method import tester_path


@pytest.mark.parametrize("shard", [(3, 16), (7, 16), (11, 16), (15, 16)])
def test_every_short_name_says_what_happened_and_what_to_type(shard):
    res = tester_path.sweep(shard)
    assert not res["offenders"], tester_path.told(res["offenders"])
