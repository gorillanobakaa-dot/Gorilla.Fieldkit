"""G19.323: a GitHub read that failed is said as "not read", and a cut listing says it is cut."""
from fieldkit.github import engine, ghcache


def test_g19_323_a_failed_read_is_reported_as_not_read(monkeypatch):
    def api(method, path):
        if "branches?" in path:
            raise engine.GhError("could not resolve host", None)      # the network failed
        if "contents/LICENSE" in path:
            raise engine.GhError("Not Found", 404)                    # GitHub said: nothing there
        return {"default_branch": "main"} if path.endswith("/o/r") else []
    monkeypatch.setattr(engine, "api", api)
    failed = []
    assert engine._try("GET", "x/branches?a", failed=failed) is None
    assert engine._try("GET", "x/contents/LICENSE", failed=failed) is None
    assert failed == ["x/branches?a: could not resolve host"]         # the case is there: only the network error counts
    st = engine.read_state("o/r")
    assert any("branches" in f for f in st["not_read"]) and any("NOT READ" in n for n in st["notes"])
    assert not any("LICENSE" in f for f in st["not_read"])


def test_g19_323_a_cut_cache_listing_says_partial():
    class Gh:
        def json(self, *a):
            return {"actions_caches": [{"id": 1, "key": "k", "size_in_bytes": 5}] * 100}, ""
    got = ghcache.read(Gh(), "o/r")
    assert isinstance(got, ghcache.Cut) and len(got) == 2000
    s = ghcache.summary(got)
    assert s["partial"] == "first 2000 read" and "PARTIAL" in ghcache.render("o/r", s)
    assert ghcache.summary([])["partial"] == ""
