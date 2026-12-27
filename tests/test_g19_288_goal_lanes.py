"""G19.288 (W49): the lanes of one goal come from this computer, and the goal file may raise them."""
from fieldkit.autopilot import goal


def test_g19_288_goal_lanes_follow_the_computer_and_the_goal_file():
    assert goal.max_workers({}, cores=2, ram_gb=4) == 1          # a 2010 laptop: one lane
    assert goal.max_workers({}, cores=8, ram_gb=16) == 2         # never above the old number
    assert goal.max_workers({"max_workers": 5}, cores=2, ram_gb=4) == 5   # the goal file raises it
