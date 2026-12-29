from fieldkit.lifecycle import needs


def test_artifact_need_is_parsed_and_fetched(tmp_path):
    assert needs.wanted("need: artifact proofs-picked of run 55\nneed: run 3") == [("artifact", "proofs-picked of run 55"), ("run", "3")]
    calls = []

    def run(a):
        calls.append(a)
        return 0, ""
    got = needs.fetch_artifact(tmp_path, "proofs-picked of run 55", run)
    assert calls[0][:5] == ["run", "download", "55", "-n", "proofs-picked"] and got["run"] == "55"
    assert needs.fetch_artifact(tmp_path, "x of run 1", lambda a: (1, "no")) is None
