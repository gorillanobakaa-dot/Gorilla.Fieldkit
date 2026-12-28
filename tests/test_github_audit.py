"""fieldkit github audit: a repo with GitHub's defaults against the speed profile, unknown settings, honest limits."""
import yaml

from fieldkit.github import audit, engine
from fieldkit.github.engine import GhError

REPO = "me/proj"


class Fake:
    def __init__(self, **info):
        self.info = {"full_name": REPO, "default_branch": "main", "private": True, "allow_auto_merge": False,
                     "delete_branch_on_merge": False, "permissions": {"admin": True},
                     "security_and_analysis": {"secret_scanning": {"status": "enabled"},
                                               "secret_scanning_push_protection": {"status": "enabled"}}}
        self.info.update(info)
        self.rulesets, self.extra = [], {}

    def ruleset(self, rules):
        self.rulesets.append({"id": 1, "name": "x", "target": "branch", "enforcement": "active", "bypass_actors": [],
                              "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}}, "rules": rules})

    def __call__(self, method, path, body=None):
        p = path.split("?")[0]
        if p == f"repos/{REPO}":
            return self.info
        if p == f"repos/{REPO}/rulesets":
            return [{"id": r["id"]} for r in self.rulesets]
        if p == f"repos/{REPO}/rulesets/1":
            return self.rulesets[0]
        if p in self.extra:
            return self.extra[p]
        if p.endswith("/check-runs"):
            return {"check_runs": []}
        if p in (f"repos/{REPO}/branches", f"repos/{REPO}/pulls"):
            return []
        raise GhError("HTTP 404 Not Found", 404)


def _run(fake, monkeypatch, profile="long-horizon"):
    monkeypatch.setattr(engine, "api", fake)
    return audit.audit_repo(REPO, profile)


def test_yaml_every_entry_complete():
    d = audit.speed()
    for sid, e in d["settings"].items():
        assert e["source"].startswith("https://docs.github.com/"), sid
        assert {"cost", "person", "unattended", "cap", "effect"} <= set(e["verdict"]), sid
        assert e["verdict"]["cost"] in audit._COST_ORDER, sid
        assert e["title"] and e["effect"] and "wanted" in e and "read" in e, sid
    for sid in ("secret_scanning", "push_protection", "block_force_push", "block_deletion"):
        assert d["settings"][sid]["hard"] and all(v is True for v in d["settings"][sid]["wanted"].values())


def test_defaults_plus_long_horizon_give_the_change_list(monkeypatch):
    f = Fake()
    f.ruleset([{"type": "pull_request", "parameters": {"required_approving_review_count": 1,
                                                       "require_code_owner_review": True,
                                                       "required_review_thread_resolution": True}},
               {"type": "required_status_checks", "parameters": {
                   "strict_required_status_checks_policy": True,
                   "required_status_checks": [{"context": "test"}]}},
               {"type": "required_signatures"}])
    r = _run(f, monkeypatch)
    ids = {g["id"] for g in r["gaps"]}
    assert {"checks_up_to_date", "approvals", "code_owner_review", "resolve_conversations", "signed_commits",
            "auto_merge", "delete_branch_on_merge", "block_force_push", "block_deletion"} <= ids
    assert "secret_scanning" not in ids
    assert r["merges_per_day_now"] == 0 and "approvals" in r["capped_by"]
    assert r["merges_per_day_profile"] == int(1440 // r["ci_minutes"]) * 20
    assert "approvals" in r["needs_person"]
    text = audit.render(r)
    assert "Source: https://docs.github.com" in text
    assert "not a measurement" in text and "fk gh speed" in text      # F7: a ceiling is never printed as the answer


def test_serial_cap_only(monkeypatch):
    f = Fake(allow_auto_merge=True, delete_branch_on_merge=True, allow_update_branch=True)
    f.ruleset([{"type": "pull_request", "parameters": {}}, {"type": "deletion"}, {"type": "non_fast_forward"},
               {"type": "required_status_checks", "parameters": {"strict_required_status_checks_policy": True,
                                                                 "required_status_checks": [{"context": "t"}]}}])
    r = _run(f, monkeypatch)
    assert r["capped_by"] == ["checks_up_to_date"]
    assert r["merges_per_day_now"] == 144 and r["merges_per_day_profile"] == 2880


def test_unknown_setting_is_listed(monkeypatch):
    f = Fake(allow_auto_merge=True, allow_teleport_merge=True)
    f.ruleset([{"type": "brand_new_rule", "parameters": {"x": 1}}])
    f.info["security_and_analysis"]["secret_scanning_quantum"] = {"status": "enabled"}
    f.extra[f"repos/{REPO}/actions/permissions"] = {"enabled": True, "turbo_runners": True}
    r = _run(f, monkeypatch)
    names = " ".join(u["what"] for u in r["unknown"])
    for w in ("allow_teleport_merge", "brand_new_rule", "secret_scanning_quantum", "turbo_runners"):
        assert w in names
    assert "unknown: analyze" in audit.render(r)


def test_hard_line_turned_off_is_flagged_never_wanted_off(monkeypatch):
    f = Fake()
    f.info["security_and_analysis"]["secret_scanning"]["status"] = "disabled"
    r = _run(f, monkeypatch)
    g = next(g for g in r["gaps"] if g["id"] == "secret_scanning")
    assert g["hard"] and g["wanted"] is True


def test_cache_nearly_full_is_reported(monkeypatch):
    f = Fake()
    f.extra[f"repos/{REPO}/actions/cache/usage"] = {"active_caches_size_in_bytes": 10_000_000_000}
    r = _run(f, monkeypatch)
    assert any(g["id"] == "actions_cache" for g in r["gaps"])


def test_measured_ci_minutes(monkeypatch):
    f = Fake()
    f.extra[f"repos/{REPO}/actions/runs"] = {"workflow_runs": [
        {"run_started_at": "2026-12-01T10:00:00Z", "updated_at": "2026-12-01T10:30:00Z"}]}
    r = _run(f, monkeypatch)
    assert r["ci_minutes"] == 30 and "measured" in r["ci_how"]


def test_speed_yaml_parses():
    assert yaml.safe_load(open(engine.HERE / "speed.yaml", encoding="utf-8"))["settings"]


def test_signed_in_user_is_asked_once_per_run():
    calls = []

    def fake(method, path, body=None):
        calls.append(path)
        return {"login": "me", "plan": {"name": "pro"}}
    shared = {}
    import pytest
    mp = pytest.MonkeyPatch()
    try:
        mp.setattr(engine, "_try", lambda m, p, b=None, failed=None: fake(m, p, b))
        for repo in ("me/a", "me/b"):
            rd = audit.Reader.__new__(audit.Reader)
            rd.owner, rd.shared, rd.failed = "me", shared, []
            assert "pro" in rd.concurrency({"free": 1, "pro": 3})[1]
    finally:
        mp.undo()
    assert calls == ["user"]


def test_g19_323_a_failed_read_is_reported_as_not_read(monkeypatch):
    # G19.323 W176: a read that failed (HTTP 503) is kept as NOT READ with GitHub's words, never as an empty answer.
    def boom(method, path, body=None):
        raise GhError("HTTP 503: upstream down", status=503)

    monkeypatch.setattr(engine, "api", boom)
    rd = audit.Reader.__new__(audit.Reader)
    rd.repo, rd.st, rd.owner, rd._cache, rd.failed = REPO, {"default": "main"}, "me", {}, []
    assert rd.get("repos/{repo}/rulesets") is None
    assert rd.failed and "HTTP 503: upstream down" in rd.failed[0]
