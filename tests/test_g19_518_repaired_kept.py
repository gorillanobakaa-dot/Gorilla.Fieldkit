"""G19.518 step 7: the pull request a repair job was started for is read once when it is MERGED, not every round."""
from fieldkit.lifecycle import jobtruth


def test_g19_518_merged_repaired_request_is_asked_once(tmp_path, monkeypatch):
    monkeypatch.setattr(jobtruth, "_merged_path", lambda: tmp_path / "merged.json")
    calls = []

    def gh(args):
        calls.append(args)
        return {"url": "https://github.com/o/r/pull/7", "state": "MERGED", "number": 7, "headRefOid": "h"}
    monkeypatch.setattr(jobtruth, "_gh", gh)
    for _ in range(5):
        repo, row = jobtruth._the_repaired(7, ["o/r"], {})
        assert repo == "o/r" and row["state"] == "MERGED"
    assert len(calls) == 1
