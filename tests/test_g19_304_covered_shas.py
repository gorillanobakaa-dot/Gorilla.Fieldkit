"""G19.304 W132: a merge replaced in the queue is named by the run that covers it; one nothing covers is reported."""
from fieldkit.method import train


def test_g19_304_a_replaced_merge_is_covered_by_the_newer_run_and_the_last_one_is_not():
    runs = [{"status": "completed", "conclusion": "success", "headSha": "ccc1111", "databaseId": 9},
            {"status": "completed", "conclusion": "cancelled", "headSha": "ddd2222", "databaseId": 10}]
    got = train.covering_run(["aaa0000", "bbb1111", "ccc1111", "ddd2222"], runs)
    assert got["aaa0000"] == got["bbb1111"] == got["ccc1111"] == 9
    assert got["ddd2222"] is None
