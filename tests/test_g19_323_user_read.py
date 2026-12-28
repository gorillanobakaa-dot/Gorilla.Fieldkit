"""G19.323: a failed read of the signed-in user is said as NOT READ, never as "not readable"."""
from fieldkit.github import audit, engine


def test_g19_323_failed_user_read_says_not_read(monkeypatch):
    def api(method, path):
        if path == "user":
            raise engine.GhError("could not resolve host", None)      # the network failed
        raise engine.GhError("Not Found", 404)
    monkeypatch.setattr(engine, "api", api)
    st = {"repo": "o/r", "default": "main", "rulesets": [], "info": {}}
    reader = audit.Reader("o/r", st=st, shared={})
    assert reader.failed == []                                        # the case is there: nothing read yet
    _, label = reader.concurrency({"free": 1, "pro": 2})
    assert "NOT READ" in label                                        # the case is there: the user read failed
    assert any(f.startswith("user:") for f in reader.failed)
