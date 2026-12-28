"""G19.288 W51: the floor of GitHub reads left is measured from the limit and the reset, not one typed 100."""
import time

import pytest

from fieldkit.github import ghcore


def test_g19_288_the_floor_follows_the_limit_and_the_reset():
    far = 1_000_000
    assert ghcore.floor_for({"core_limit": 5000, "reset": far}, now=0) == 100
    assert ghcore.floor_for({"core_limit": 1000, "reset": far}, now=0) == 20      # a small limit keeps its share
    assert ghcore.floor_for({"core_limit": 5000, "reset": 30}, now=0) == 0        # refills within a minute


def test_g19_288_a_small_limit_is_not_stopped_by_the_typed_100():
    r0 = {"core_remaining": 50, "core_limit": 1000, "reset": time.time() + 3600}
    ghcore.guard(r0)                                                              # 50 >= 20: no stop
    with pytest.raises(ghcore.Stop):
        ghcore.guard({**r0, "core_remaining": 10})
