"""Plan G11.45, the fast path: GitHub merges, repository settings are data. Each rule can fail
(tests/shipdoctor_mutations.yaml). No GitHub call: the API, gh and the inbox are fakes."""
import hashlib
import json
from types import SimpleNamespace

import pytest

from fieldkit.github import engine
from fieldkit.lifecycle import keeper, prwake
from fieldkit.method import dispatch, ship, shipdoctor as sd

SLUG = "gorillanobakaa-dot/example"
BOTH = ["test (ubuntu-latest)", "test (windows-latest)"]
POL = {"repos": ["gorillanobakaa-dot/*"], "defaults": {
    "checks_up_to_date": False, "required_checks": BOTH, "auto_merge": True, "delete_branch_on_merge": True,
    "block_deletion": True, "block_force_push": True, "tag_protection": True}, "every_h": 24}


def state(strict=False, checks=(), auto=False, rules=(), tags=False, **info):
    rs = [{"id": 1, "name": "main", "target": "branch", "enforcement": "active",
           "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
           "rules": [{"type": t} for t in rules] + [{"type": "required_status_checks", "parameters": {
               "strict_required_status_checks_policy": strict,
               "required_status_checks": [{"context": c} for c in checks]}}]}]
    if tags:
        rs.append({"id": 2, "target": "tag", "enforcement": "active",
                   "rules": [{"type": "deletion"}, {"type": "update"}]})
    return {"repo": SLUG, "default": "main", "rulesets": rs, "notes": [], "files": {},
            "pr_sampled": 5, "pr_ran_counts": {c: 5 for c in (*BOTH, *checks)},
            "info": dict({"allow_auto_merge": auto, "delete_branch_on_merge": auto,
                          "permissions": {"admin": True}}, **info)}


GOOD = dict(checks=BOTH, auto=True, rules=("deletion", "non_fast_forward"), tags=True)


def kinds(st, ran=BOTH, want=None):
    return {c["id"]: c["kind"] for c in sd.plan(st, want or POL["defaults"], set(ran))}


def test_the_shipped_settings_file_is_the_fast_path():
    want = sd.wanted("gorillanobakaa-dot/Gorilla.Fieldkit")
    assert want["checks_up_to_date"] is False and want["auto_merge"] is True and want["tag_protection"] is True
    assert set(want["required_checks"]) == set(ship.expected_contexts("gorillanobakaa-dot/Gorilla.Fieldkit"))
    assert dispatch.policy()["live_repos"] == []


def test_a_matching_repository_has_nothing_to_change():
    assert kinds(state(**GOOD)) == {}


def test_strict_up_to_date_is_a_removal_and_belongs_to_the_owner():
    assert kinds(state(strict=True, **GOOD)) == {"checks_up_to_date": "loosens"}


def test_dropping_a_protection_the_file_does_not_want_is_a_removal():
    assert kinds(state(**GOOD), want={"block_force_push": False}) == {"block_force_push": "loosens"}


def test_missing_protection_is_added():
    got = kinds(state())
    assert got == {k: "adds" for k in ("required_checks", "block_deletion", "block_force_push", "tag_protection",
                                       "delete_branch_on_merge", "auto_merge")}


def test_a_check_that_never_ran_on_a_pr_is_not_required_and_auto_merge_stays_off():
    got = kinds(state(), ran=[BOTH[0]])
    assert got["required_checks"] == "blocked" and got["auto_merge"] == "blocked"


def test_a_required_check_already_there_is_never_removed():
    c = [x for x in sd.plan(state(checks=["lint"]), POL["defaults"], set(BOTH)) if x["id"] == "required_checks"][0]
    assert set(c["wanted"]) == {"lint", *BOTH}


def test_tag_protection_needs_both_no_delete_and_no_move():
    st = state(tags=True)
    st["rulesets"][-1]["rules"] = [{"type": "deletion"}]
    assert not sd.tag_protected(st)


def test_pages_off_is_switched_on_as_an_addition_and_set_one_calls_the_pages_api(monkeypatch):
    c = [x for x in sd.plan(state(), {"pages": True}, set(BOTH)) if x["id"] == "pages"]
    assert c and c[0]["kind"] == "adds" and c[0]["current"] is False
    assert not [x for x in sd.plan(state(has_pages=True), {"pages": True}, set(BOTH)) if x["id"] == "pages"]
    calls, on = [], {"has_pages": False}
    def api(method, path, body=None):
        calls.append((method, path, body)); on["has_pages"] = True
    monkeypatch.setattr(engine, "api", api)
    monkeypatch.setattr(engine, "read_state", lambda slug: {"info": dict(on)})
    assert sd.set_one(SLUG, "pages", True) == ""
    assert calls == [("POST", f"repos/{SLUG}/pages", {"build_type": "workflow"})]
    assert "pages" in (sd.wanted("gorillanobakaa-dot/Gorilla.Fieldkit", checks=BOTH) or {})


@pytest.fixture
def world(monkeypatch):
    w = SimpleNamespace(st=state(strict=True), set=[], inbox=[], told=[], patch=monkeypatch)
    monkeypatch.setattr(engine, "read_state", lambda slug: w.st)
    monkeypatch.setattr(engine, "write_snapshot", lambda *a, **k: "snap")
    monkeypatch.setattr(sd, "pr_checks", lambda slug: set(BOTH))

    def inbox(title, why, command):
        repeats = any(t == title for t, _, _ in w.inbox)
        w.inbox.append((title, why, command))
        return {"n": 7, "repeats": 2} if repeats else {"n": 7}

    def run(**kw):
        args = dict(covered_fn=lambda s: True, inbox=inbox, tell=w.told.append, pol=POL,
                    setter=lambda s, sid, v: w.set.append(sid) or "")
        return sd.doctor(SLUG, **dict(args, **kw))
    w.run = run
    return w


def test_additions_are_applied_and_a_removal_is_one_inbox_item_never_applied(world):
    r = world.run()
    world.run()
    assert "checks_up_to_date" not in world.set and world.set[0] == "required_checks" and "auto_merge" in world.set
    assert len({t for t, _, _ in world.inbox}) == 1 and world.inbox[0][2] == f"fieldkit ship doctor --slug {SLUG} --loosen"
    assert len(world.told) == 1 and r["inbox"] == 7 and not r["ok"]


def test_nothing_is_applied_without_a_mandate_or_in_check_mode(world):
    world.run(covered_fn=lambda s: False)
    world.run(change=False)
    assert world.set == []


def test_a_refused_required_check_keeps_auto_merge_off(world):
    r = world.run(setter=lambda s, sid, v: world.set.append(sid) or "refused")
    assert world.set == ["required_checks"] and r["failed"] == ["required_checks: refused"]


def test_an_unreadable_repository_is_said_not_fatal(monkeypatch):
    def boom(slug):
        raise engine.GhError("no login")
    monkeypatch.setattr(engine, "read_state", boom)
    r = sd.doctor(SLUG, pol=POL)
    assert r["state"] == "not-checked" and r["ok"]


def test_loosening_is_refused_away_from_the_owners_terminal(monkeypatch):
    done = []
    monkeypatch.setattr(engine, "read_state", lambda s: state(strict=True, **GOOD))
    monkeypatch.setattr(engine, "write_snapshot", lambda *a, **k: "snap")
    setter = lambda s, sid, v: done.append((sid, v)) or ""      # noqa: E731
    assert sd.loosen(SLUG, owner=lambda: False, setter=setter, pol=POL, out=lambda *_: None) == 1 and not done
    assert sd.loosen(SLUG, owner=lambda: True, ask=lambda q: "y", setter=setter, pol=POL, out=lambda *_: None) == 0
    assert done == [("checks_up_to_date", False)]


def test_the_background_check_starts_once_a_day_and_never_in_autopilot(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_GITHUB_DOCTOR_DIR", str(tmp_path))
    monkeypatch.delenv("FIELDKIT_AUTOPILOT", raising=False)
    monkeypatch.delenv("FIELDKIT_NO_GH_DOCTOR", raising=False)
    seen = []
    go = lambda now: sd.start_if_stale(SLUG, ["--slug", SLUG], now=now, spawn=seen.append, pol=POL)  # noqa: E731
    assert go(1_000_000) and not go(1_000_000 + 3600) and go(1_000_000 + 25 * 3600) and len(seen) == 2
    monkeypatch.setenv("FIELDKIT_AUTOPILOT", "1")
    assert not go(2_000_000)


# -- G1: the queue the dispatcher leaves behind, conflicts, and green PRs that stay open -----------------------------
def fake_gh(calls, rules_names=BOTH, view=None):
    def run(argv, **kw):
        calls.append(argv[1:])
        if argv[1:3] == ["pr", "view"]:
            out = json.dumps(view or {"state": "OPEN", "isDraft": False, "headRefOid": "abc", "headRefName": "feat/x",
                                      "baseRefName": "main"})
        elif argv[1] == "api":
            out = json.dumps([{"type": "required_status_checks", "parameters": {
                "required_status_checks": [{"context": c} for c in rules_names]}}] if "/rules/" in argv[2] else None)
        else:
            out = ""
        return SimpleNamespace(returncode=0, stdout=out, stderr="")
    return run


@pytest.fixture
def queued(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_DISPATCH_DIR", str(tmp_path))
    left = []
    monkeypatch.setattr(dispatch, "dequeue", lambda slug, prs, gh=None: left.extend(prs))
    monkeypatch.setattr(ship, "expected_contexts", lambda slug: tuple(BOTH))
    monkeypatch.setattr("fieldkit.method.shiprelease.repo_slug", lambda repo: SLUG)
    return left


def release(calls, **kw):
    return dispatch.release_queue(".", SLUG, labelled=[5], run=fake_gh(calls, **kw), gh=object(), parked=lambda b: False)


def test_a_pr_left_in_the_dispatcher_queue_gets_auto_merge(queued):
    calls = []
    assert release(calls)["released"] == [5] and queued == [5]
    assert ["pr", "merge", "5", "--auto", "--merge", "--match-head-commit", "abc"] in calls


def test_a_batch_culprit_stays_held_until_its_head_changes(queued, tmp_path):
    f = dispatch.home(SLUG) / "state.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"held": {"5": {"why": "culprit", "head": "abc"}}}), encoding="utf-8")
    assert release([]) is None
    f.write_text(json.dumps({"held": {"5": {"why": "culprit", "head": "old"}}}), encoding="utf-8")
    assert release([])["released"] == [5]


def test_no_auto_merge_where_both_checks_are_not_required(queued):
    calls = []
    assert release(calls, rules_names=BOTH[:1]) is None and queued == []
    assert not [c for c in calls if c[:2] == ["pr", "merge"]]


def test_a_conflicting_auto_merge_pr_reaches_its_owner():
    pr = {"number": 3, "headRefOid": "h", "mergeStateStatus": "DIRTY", "autoMergeRequest": {}, "isDraft": False}
    assert prwake.conflicts([pr], SLUG, 1) == []                 # auto-merge not on: not ours to chase
    ev = prwake.conflicts([dict(pr, autoMergeRequest={"x": 1})], SLUG, 1)
    assert [e["kind"] for e in ev] == ["conflict"] and "conflicts with main" in prwake.text_of(ev[0])


def test_a_green_pr_that_stays_open_wakes_zero_after_the_limit():
    st, ctx = {}, {"now": 1000, "wake": [], "ci": lambda sha: ("green", "")}
    pr = {"number": 4, "headRefOid": "h", "headRefName": "feat/x", "mergeStateStatus": "CLEAN"}
    keeper._green_unmerged({"stall_after_min": 30}, st, ctx, [pr])
    assert ctx["wake"] == []
    ctx["now"] += 31 * 60
    keeper._green_unmerged({"stall_after_min": 30}, st, ctx, [pr])
    assert [w["key"] for w in ctx["wake"]] == ["unmerged:4:h"]


def test_the_shipped_keeper_rules_run_the_merge_train():     # owner 2026-12-14: batch the arrivals (was off: G11.45)
    assert keeper.load()["rules"]["batch_join"]["run"] is True


# -- numbers --------------------------------------------------------------------------------------------------------
def test_numbers_from_github_data_and_none_when_there_is_none():
    def get(path):
        if "state=closed" in path:
            return [{"merged_at": "2026-12-10T10:10:00Z", "updated_at": "2026-12-10T10:10:00Z",
                     "head": {"sha": "s", "ref": "feat/x"}}]
        if "/jobs" in path:
            return {"jobs": [{"started_at": "2026-12-10T09:00:00Z", "completed_at": "2026-12-10T09:30:00Z"}]}
        if "actions/runs" in path:
            return {"workflow_runs": [{"id": 1, "head_sha": "s", "head_branch": "feat/x", "conclusion": "success",
                                       "updated_at": "2026-12-10T10:00:00Z"}]}
        if "state=open" in path:
            return [{"number": 1}, {"number": 2}]
        return {"mergeable_state": "dirty" if path.endswith("/1") else "clean"}
    n = sd.numbers(SLUG, days=2, get=get, now=sd._t("2026-12-11T00:00:00Z"))
    assert (n["merges_per_day"], n["green_to_merged_min"], n["ci_job_min_per_pr"], n["conflicting_share"]) == (0.5, 10, 30, 0.5)
    empty = sd.numbers(SLUG, get=lambda p: {} if "actions" in p else [], now=0)
    assert empty["green_to_merged_min"] is None and "not measured" in "\n".join(sd.number_lines(empty))


def test_me_pattern_manages_the_signed_in_account_only():
    pol = {"repos": ["@me/*"]}
    assert sd.managed("someone/repo", pol, login="someone")
    assert not sd.managed("other/repo", pol, login="someone")
    assert not sd.managed("someone/repo", pol, login="")           # gh not signed in: nothing is managed


def test_the_shipped_file_names_no_account_and_reaches_every_user():
    assert sd.policy()["repos"] == ["@me/*"]
    assert sd.managed("newuser/project", login="newuser")


def test_long_horizon_profile_never_requires_up_to_date_branches():
    """2026-12-11: "require branches to be up to date" with auto-merge held every PR BEHIND main. The profile a new
    user picks at `fk github setup` and the settings `ship doctor` keeps must both say no."""
    prof = engine.catalogue()["profiles"]["long-horizon"]["settings"]
    assert prof.get("checks_up_to_date") is False
    assert sd.policy()["defaults"]["checks_up_to_date"] is False


def test_no_gh_login_is_not_checked_rather_than_not_managed(monkeypatch):
    monkeypatch.setattr(sd, "me", lambda: "")
    r = sd.doctor("someone/repo", pol={"repos": ["@me/*"], "defaults": {}})
    assert r["state"] == "not-checked" and "not signed in" in r["error"]


# ---- owner decision 2026-12-12: "require branches to be up to date" is off everywhere, no question to the owner
POL_DECIDED = dict(POL, owner_decisions=[{"id": "checks_up_to_date", "value": False, "date": "2026-12-12"}])


def test_the_shipped_file_carries_the_standing_owner_decision():
    assert sd.decided() == {"checks_up_to_date": False}


def test_strict_on_is_fixed_unattended_with_no_inbox_item(world):
    world.st = state(strict=True, **GOOD)
    r = world.run(pol=POL_DECIDED, covered_fn=lambda s: False)       # no mandate needed for the decided setting
    assert world.set == ["checks_up_to_date"] and r["applied"] == ["checks_up_to_date"]
    assert world.inbox == [] and world.told == [] and r["state"] == "fixed" and r["ok"]


def test_another_stricter_protection_still_files_the_hardline(world):
    world.st = state(strict=True, **dict(GOOD, rules=("deletion", "non_fast_forward", "required_linear_history")))
    pol = dict(POL_DECIDED, defaults=dict(POL["defaults"], linear_history=False))
    r = world.run(pol=pol)
    assert world.set == ["checks_up_to_date"]
    assert len(world.inbox) == 1 and "linear_history" in world.inbox[0][1] and "checks_up_to_date" not in world.inbox[0][1]
    assert not r["ok"]


def test_the_decision_does_not_cover_a_different_value():
    pol = dict(POL_DECIDED, defaults=dict(POL["defaults"], checks_up_to_date=True))
    got = {c["id"]: c["kind"] for c in sd.plan(state(**GOOD), pol["defaults"], set(BOTH), sd.decided(pol))}
    assert got == {"checks_up_to_date": "adds"}


def test_the_decision_does_not_fire_without_the_data():
    got = sd.plan(state(strict=True, **GOOD), POL["defaults"], set(BOTH), sd.decided(POL))
    assert {c["id"]: c["kind"] for c in got} == {"checks_up_to_date": "loosens"}


def test_classic_branch_protection_strict_is_read_and_switched_off(monkeypatch):
    st = state(**GOOD)
    st["classic_strict"] = True
    assert engine.values(st)["checks_up_to_date"] is True
    calls = []
    monkeypatch.setattr(engine, "api", lambda m, p, b=None: calls.append((m, p, b)))
    engine.set_value(st, "checks_up_to_date", False)
    assert calls == [("PATCH", "repos/gorillanobakaa-dot/example/branches/main/protection/required_status_checks",
                      {"strict": False})]


def test_every_ruleset_with_strict_is_switched_off(monkeypatch):
    st = state(strict=True, **GOOD)
    calls = []
    monkeypatch.setattr(engine, "api", lambda m, p, b=None: calls.append((m, p, b)))
    engine.set_value(st, "checks_up_to_date", False)
    assert calls and calls[0][0] == "PUT"
    rule = [x for x in calls[0][2]["rules"] if x["type"] == "required_status_checks"][0]
    assert rule["parameters"]["strict_required_status_checks_policy"] is False


def test_no_profile_template_switches_up_to_date_on():
    for name, p in engine.catalogue()["profiles"].items():
        assert not p.get("settings", {}).get("checks_up_to_date"), name


def fake_api(main_runs, statuses=()):
    def get(method, path, body=None):
        assert method == "GET"
        if "/commits?sha=main" in path:
            return [{"sha": "a"}, {"sha": "b"}]
        if path.endswith("/status"):
            return {"statuses": [{"context": c} for c in statuses]}
        return {"check_runs": [{"name": n} for n in main_runs]}
    return get


def test_a_required_name_nothing_reports_is_found():
    st = state(checks=[*BOTH, "shard (ubuntu-latest, 3)", "ghost"])
    st["pr_ran_counts"] = {c: 5 for c in BOTH}
    bad = engine.unreported_required(st, engine.values(st)["required_checks"],
                                     reader=fake_api([*BOTH, "shard (ubuntu-latest, 3)"]))
    assert set(bad) == {"ghost", "shard (ubuntu-latest, 3)"}
    assert "never seen on the last 2 commits of main" in bad["ghost"]
    assert "0 of the last 5 pull requests" in bad["shard (ubuntu-latest, 3)"]


def test_a_reported_name_an_outside_status_and_a_new_check_are_not_flagged():
    st = state()
    st["pr_newest_ran"] = ["just-added"]

    def no_call(*a):
        raise AssertionError("no call needed")
    assert engine.unreported_required(st, [*BOTH, "just-added"], reader=no_call) == {}
    assert engine.unreported_required(st, ["outside"], reader=fake_api(BOTH, statuses=["outside"])) == {}


def test_the_doctor_says_a_stale_required_name_and_never_removes_it(world):
    world.st = state(**dict(GOOD, checks=[*BOTH, "ghost"]))
    world.st["pr_ran_counts"] = {c: 5 for c in BOTH}
    engine_api = fake_api(BOTH)
    world.patch.setattr(engine, "api", engine_api)
    r = world.run()
    change = [c for c in r["changes"] if c["id"] == "required_checks"][0]
    assert not r["ok"] and world.set == [] and change["kind"] == "loosens" and set(change["wanted"]) == set(BOTH)
    assert "ghost" in change["why"] and "ghost" in world.inbox[0][1]


def test_a_name_that_blocks_is_never_added():
    st = state()
    got = {c["id"]: c["kind"] for c in sd.plan(st, POL["defaults"], set(BOTH), unreported={BOTH[0]: "gone"})}
    assert got["required_checks"] == "blocked" and got["auto_merge"] == "blocked"


def test_gorilla_firefox_requires_its_own_check_names():
    # gorilla-firefox's jobs are "checks (...)", not "test (...)": with the default names ship push refused
    # auto-merge on every PR (PR 34, 2026-12-14) although master requires both OS checks.
    assert ship.expected_contexts("gorillanobakaa-dot/gorilla-firefox") == ("checks (ubuntu-latest)", "checks (windows-latest)")


def test_an_unlisted_repository_gets_its_check_names_from_its_base_and_workflows(tmp_path):
    """G11.45: names are read from what the base requires and each workflow's runs-on, never guessed."""
    from fieldkit.core.sync import derive_os_jobs
    wf = tmp_path / ".github" / "workflows"
    wf.mkdir(parents=True)
    (wf / "ci.yml").write_text(
        "jobs:\n  lint:\n    runs-on: ubuntu-latest\n  build:\n    name: Build it\n    runs-on: windows-2022\n"
        "  checks:\n    runs-on: ${{ matrix.os }}\n    strategy:\n      matrix:\n        os: [ubuntu-latest, macos-latest]\n",
        encoding="utf-8")
    got = derive_os_jobs(["lint", "Build it", "checks (ubuntu-latest)"], wf)
    assert got == {"ubuntu": ["lint", "checks (ubuntu-latest)"], "windows": ["Build it"]}
    have = {"lint": None, "Build it": None}
    assert ship.derived_wanted("someone/new-repo", have, tmp_path, ship.REQUIRED_CONTEXTS) == ("lint", "Build it")
    assert ship.derived_wanted("someone/new-repo", {"lint": None}, tmp_path, ship.REQUIRED_CONTEXTS) == ship.REQUIRED_CONTEXTS


def test_unchanged_workflow_listing_reads_no_file_again(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_GITHUB_DOCTOR_DIR", str(tmp_path))
    calls = []

    def api(method, path):
        calls.append(path)
        if path.endswith("workflows?ref=main"):
            return [{"name": "a.yml", "path": ".github/workflows/a.yml", "sha": "s1"}]
        import base64
        return {"content": base64.b64encode(b"on: merge_group").decode()}

    assert sd.merge_group_ready("o/r", api=api) is True
    first = len(calls)
    assert sd.merge_group_ready("o/r", api=api) is True
    assert len(calls) - first == 1          # only the listing; the file read is skipped
    assert first == 2
