"""G14.35: peers link power verb (cable only, owner order to apply) and job deaths reported."""
import json

from fieldkit.peers import link, link_jobs, link_power


def test_verb_is_cable_only():
    assert "power" in link.JOB_VERBS


def test_apply_without_owner_order_refused():
    seen = []
    r = link_power.power_verb({"action": "off", "apply": True}, do=lambda *a, **k: seen.append(a))
    assert not r["ok"] and "owner" in r["error"] and not seen


def test_dry_run_open_and_unknown_action_refused():
    r = link_power.power_verb({"action": "sleep"})
    assert r["ok"] and not r["applied"]
    r = link_power.power_verb({"action": "format-c"})
    assert not r["ok"]


def test_owner_order_applies():
    seen = []
    r = link_power.power_verb({"action": "off", "apply": True, "owner_order": True},
                              do=lambda a, apply=False: seen.append((a, apply)) or {"ok": True, "applied": True, "why": "done"})
    assert r["ok"] and seen == [("off", True)]


def test_remote_apply_needs_owner_order_flag():
    assert link_power.power_remote("off", apply=True, call_fn=lambda *a, **k: {"ok": True}) == 3


def test_a_dead_job_is_reported_once(tmp_path):
    d = tmp_path / "J1"
    d.mkdir()
    (d / "job.json").write_text(json.dumps({"id": "J1", "pid": 999999, "status": "started"}), encoding="utf-8")
    dead = link_jobs.mark_deaths(tmp_path, alive_fn=lambda j: False)
    assert [j["id"] for j in dead] == ["J1"]
    assert link_jobs.find("J1", tmp_path)["status"] == "died"
    assert link_jobs.mark_deaths(tmp_path, alive_fn=lambda j: False) == []
    res = link_jobs.list_verb(root=tmp_path)
    assert res["jobs"][0]["status"] == "died"
