"""P18 stage 5: align an intent group into a recipe, name it, replay it. Each check can fail (mutations.yaml)."""
import json

import pytest

from fieldkit.capture import episodes as ep, recipes as R, store as st
from tests.capture.test_distill import rec


@pytest.fixture
def s(tmp_path):
    return st.Store(tmp_path / "cap")


def flow(s, session, cmds, request="release the build now"):
    for c in cmds:
        code, err = (1, "Error: boom happened") if c.startswith("!") else (0, None)
        s.record(rec(c.lstrip("!") + " " + session, code=code, errors=err, session=session, problem=request))


def episodes(s, intent="release"):
    ep.store_episodes(s)
    st_ = s.state()
    s.append_many("episode", [dict(e, intent=intent) for e in st_["episodes"].values()])
    return s.state()


def test_action_filter():
    assert R.is_action("git push") and R.is_action("python -m pytest") and R.is_action("gh release")
    assert not R.is_action("git status") and not R.is_action("cat") and not R.is_action("python script")


def test_template_keeps_the_start_only():
    assert R.template("cd /x && git push origin main --force | tail -3") == "git push origin main"
    assert "secretname" not in R.template("gh release upload v1 " + chr(47) + "srv" + chr(47) + "secretname" + chr(47) + "a.zip")


def test_align_keeps_supported_families_in_order(s):
    for i in range(4):
        flow(s, f"s{i}", ["git add .", "git commit -m x", "gh release create v1"])
    flow(s, "odd", ["git add .", "docker ps", "git commit -m x", "gh release create v1"])
    state = episodes(s)
    steps = R.align(R.group_episodes(s, state, "release"))
    assert [x["family"] for x in steps] == ["git add", "git commit", "gh release"]


def test_unsupported_family_is_not_a_step(s):
    for i in range(6):
        flow(s, f"s{i}", ["git add .", "git commit -m x", "gh release create v1"] + (["docker ps"] if i == 0 else []))
    steps = R.align(R.group_episodes(s, episodes(s), "release"))
    assert "docker" not in [x["family"] for x in steps]


def test_replay_needs_enough_steps_order_and_a_finished_run():
    steps = [{"family": f} for f in ["git add", "git commit", "gh release", "git fetch"]]
    a = lambda fam, failed=False: (fam, "", failed, "", "")
    assert R.replay(steps, [a("git add"), a("git commit"), a("gh release")])["ok"]
    assert not R.replay(steps, [a("git add"), a("git commit")])["ok"]                               # too few steps
    assert not R.replay(steps, [a("gh release"), a("git commit"), a("git add")])["ok"]              # wrong order
    assert not R.replay(steps, [a("git add"), a("git commit"), a("gh release", True)])["ok"]        # never finished
    assert R.replay(steps, [a("git add"), a("gh release", True), a("gh release"), a("git commit")])["order"] < 1


def test_recipe_accepted_only_when_three_episodes_replay(s):
    for i in range(2):
        flow(s, f"s{i}", ["git add .", "git commit -m x", "gh release create v1"])
    for i in range(3):                                           # the release never finished: these do not replay
        flow(s, f"bad{i}", ["git add .", "git commit -m x", "!gh release create v1"])
    episodes(s)
    r = R.build(s, "release")
    assert r["steps"] and r["episodes"]["replayed_ok"] == 2 and r["accepted"] is False
    flow(s, "s9", ["git add .", "git commit -m x", "gh release create v1"])
    episodes(s)
    r = R.build(s, "release")
    assert r["accepted"] and r["episodes"]["replayed_ok"] == 3


def test_episode_without_anchor_command_is_left_out(s):
    for i in range(3):
        flow(s, f"s{i}", ["git add .", "git commit -m x", "gh release create v1"])
    flow(s, "q", ["git add .", "git commit -m x", "git fetch"])
    r = R.build(s_with(s), "release")
    assert r["episodes"]["in_group"] == 3 and r["episodes"]["without_anchor_command"] == 1


def test_sync_group_keeps_only_episodes_that_fetch_pull_merge_or_rebase(s):
    for i in range(3):
        flow(s, f"s{i}", ["git add .", "git fetch", "git merge origin/main"], request="sync with github")
    flow(s, "q", ["git add .", "git commit -m x", "gh pr create"], request="sync with github")
    episodes(s, "sync")
    r = R.build(s, "sync")
    assert r["episodes"]["in_group"] == 3 and r["episodes"]["without_anchor_command"] == 1


def s_with(s):
    episodes(s)
    return s


STEPS = [{"id": "a", "command": "x", "purposes": [], "failures": []}, {"id": "b", "command": "y", "purposes": [], "failures": []}]


def ans(**kw):
    d = {"title": "Ship it", "goal": "Get it out", "steps": {"a": {"sentence": "Do the first thing", "check": "It worked fine"},
                                                          "b": {"sentence": "Do the second thing", "check": "It also worked"}}}
    d.update(kw)
    return "Here:\n" + json.dumps(d)


def test_names_accepted_when_complete():
    names, why = R.parse_names(ans(), STEPS)
    assert names and not why


@pytest.mark.parametrize("text", ["no json", ans(steps={"a": {"sentence": "one", "check": "two ok"}}),
                                  ans(steps={"a": {"sentence": "Do the first thing", "check": ""},
                                             "b": {"sentence": "Do the second thing", "check": "ok fine"}}),
                                  ans(steps={"a": {"sentence": "Do the first thing", "check": "It worked fine"},
                                             "zzz": {"sentence": "Do the second thing", "check": "It also worked"}}),
                                  ans(goal="Mail me at someone@example.com please")])
def test_names_refused_when_incomplete_or_personal(text):
    names, why = R.parse_names(text, STEPS)
    assert names is None and why


def test_model_answer_names_the_recipe_else_default(s):
    for i in range(3):
        flow(s, f"s{i}", ["git add .", "git commit -m x", "gh release create v1"])
    episodes(s)
    good = lambda p: ans_for(p)
    assert R.build(s, "release", runner=good)["named_by"] == "sonnet"
    r = R.build(s, "release", runner=lambda p: "nonsense")
    assert r["named_by"] == "deterministic" and r["naming_note"] and r["accepted"]


def ans_for(prompt):
    ids = [ln.split('"')[3] for ln in prompt.splitlines() if ln.strip().startswith('"id"')]
    return json.dumps({"title": "Release it", "goal": "Publish a release", "steps": {i: {"sentence": "Do " + i + " now", "check": "It passes ok"} for i in ids}})


def test_the_model_call_is_capped_and_goes_through_the_spend_guard(monkeypatch, tmp_path):
    seen = {}

    def fake(argv, **kw):
        seen["argv"], seen["env"] = argv, kw["env"]

        class P:
            returncode, stdout, stderr = 0, "{}", ""
        return P()
    from fieldkit import proc
    from fieldkit.lifecycle import counsel
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path / "lc"))
    monkeypatch.setattr(counsel, "advisor_for", lambda w, data=None, check=None, env=None: {"advisor": "opus", "why": "t"})
    monkeypatch.setattr(proc, "run", fake)
    R.run_sonnet("hi")
    a = seen["argv"]
    assert a[a.index("--advisor") + 1] == "opus"                       # I10: the naming call carries the advisor too
    assert a[a.index("--model") + 1] == "sonnet" and a[a.index("--max-budget-usd") + 1] == R.BUDGET_USD
    assert seen["env"]["ANTHROPIC_MODEL"] == "sonnet"


def test_order_follows_what_most_episodes_do_not_the_average_position():
    # b is early on average (position of a long episode) but most episodes run a before b
    firsts = [{"a": 0, "b": 1}, {"a": 0, "b": 1}, {"a": 0, "b": 1}, {"b": 0, "a": 1}]
    assert R.kemeny(["b", "a"], firsts) == ["a", "b"]
    assert R.kemeny(["a", "b"], firsts) == ["a", "b"]


def test_build_group_needs_a_build_command(s):
    for i in range(3):
        flow(s, f"s{i}", ["git add .", "git commit -m x", "fieldkit emerge run x"])
    flow(s, "q", ["git add .", "git commit -m x", "git fetch"])
    episodes(s, "build")
    r = R.build(s, "build")
    assert r["episodes"]["in_group"] == 3 and r["episodes"]["without_anchor_command"] == 1


def test_test_group_needs_a_test_runner_anchor(s):
    for i in range(3):
        flow(s, f"t{i}", ["git add .", "python -m pytest -q", "git commit -m x"], request="run the tests for the parser")
    flow(s, "n", ["git add .", "git fetch", "git commit -m x"], request="run the tests for the parser")
    episodes(s, intent="test")
    r = R.build(s, "test")
    assert r["episodes"]["in_group"] == 3 and r["episodes"]["without_anchor_command"] == 1
    assert "python -m pytest" in R.ANCHORS["test"] and "go test" in R.ANCHORS["test"]



def test_group_that_does_not_replay_becomes_a_procedure(s):
    for i in range(2):
        flow(s, f"s{i}", ["git add .", "git commit -m x", "go build ./cmd"])
    flow(s, "c", ["git add .", "git commit -m x", "cargo build"])
    state = episodes(s, "build")
    rec = R.build(s, "build")
    rec["accepted"] = False
    proc, marks = R.procedure(s, rec)
    assert proc["toolchain_split"] == {"go": 2, "cargo": 1} and proc["items_marked"] == len(marks) == 9
    assert all(v[0] == "procedure" and "not accepted" in v[1] for v in marks.values())
    tool_item = next(iter(marks))
    s.append_many("state", [{"item": tool_item, "state": "tool", "evidence": "x", "error": None}])
    assert tool_item not in R.procedure(s, rec)[1]                                      # an item with a state keeps it
def test_research_group_needs_a_search_command(s):
    for i in range(3):
        flow(s, f"s{i}", ["git add .", "git commit -m x", "gh api repos/x/y"])
    flow(s, "q", ["git add .", "git commit -m x", "git fetch"])
    episodes(s, "research")
    r = R.build(s, "research")
    assert r["episodes"]["in_group"] == 3 and r["episodes"]["without_anchor_command"] == 1


def test_documents_group_needs_a_document_or_privacy_command(s):
    for i in range(3):
        flow(s, f"s{i}", ["git add .", "git commit -m x", "fieldkit privacy scan docs"])
    flow(s, "q", ["git add .", "git commit -m x", "git fetch"])
    episodes(s, "documents")
    r = R.build(s, "documents")
    assert r["episodes"]["in_group"] == 3 and r["episodes"]["without_anchor_command"] == 1


def test_debug_group_needs_a_test_or_check_command(s):
    for i in range(3):
        flow(s, f"s{i}", ["git add .", "git commit -m x", "python -m pytest tests"])
    flow(s, "q", ["git add .", "git commit -m x", "git fetch"])
    episodes(s, "debug")
    r = R.build(s, "debug")
    assert r["episodes"]["in_group"] == 3 and r["episodes"]["without_anchor_command"] == 1


def test_personal_pattern_takes_private_terms_from_settings_not_from_the_source():
    assert R.personal_pattern(["zzprivate"]).search("by ZZPrivate today")
    assert not R.personal_pattern([]).search("by zzprivate today")
    assert R.personal_pattern([]).search("see " + "/ho" + "me/x")
def test_cleanup_group_needs_a_size_or_scratch_command(s):
    for i in range(3):
        flow(s, f"s{i}", ["git add .", "git commit -m x", "fieldkit size recycle old"])
    flow(s, "q", ["git add .", "git commit -m x", "git fetch"])
    episodes(s, "cleanup")
    r = R.build(s, "cleanup")
    assert r["episodes"]["in_group"] == 3 and r["episodes"]["without_anchor_command"] == 1


def test_all_intents_covers_every_group_once(s):
    """G14.15: `--intent all` walks every intent group: the fixed list first, then any stored one, never twice."""
    from fieldkit.capture import distill as D
    flow(s, "a", ["git add .", "git commit -m x"])
    episodes(s, intent="install")
    got = R.all_intents(s)
    assert got[:len(D.INTENTS)] == [k for k, _ in D.INTENTS]
    assert got.count("install") == 1 and len(got) == len(set(got))


def test_cli_intent_all_distills_every_group(s, monkeypatch, capsys):
    """G14.15: one deterministic command converts every intent group of the capture, not only `release`."""
    from fieldkit.capture import cli
    built = []
    monkeypatch.setattr(cli, "_one_recipe", lambda st_, a, i, sigs: built.append(i) or
                        {"accepted": i == "release", "steps": 3, "replayed_ok": "1 of 1"})
    monkeypatch.setattr(cli.st, "Store", lambda *a, **k: s)
    rc = cli.main(["distill", "recipes", "--intent", "all", "--json"])
    out = json.loads(capsys.readouterr().out)
    assert rc == 0 and built == R.all_intents(s) and out["intents"] == len(built) and out["accepted"] == 1


def test_a_named_recipe_is_kept_and_a_refused_draft_is_not_written(tmp_path):
    """G14.15: a deterministic draft never replaces a recipe a model or person named, and a draft that fails the
    weak-model check (a git flag that does not exist, an unguarded build) is never written."""
    from fieldkit.capture import cli
    step = {"id": "s", "sentence": "Run it.", "check": "Exit code 0.", "command": "fieldkit gh"}
    rec = {"id": "recipe-x", "intent": "x", "accepted": True, "named_by": "deterministic", "steps": [dict(step)]}
    named = tmp_path / "x.yaml"
    named.write_text("id: recipe-x\nnamed_by: sonnet\n", encoding="utf-8")
    assert "kept the recipe named by sonnet" in cli._held_back(str(named), rec)
    assert cli._held_back(str(tmp_path / "new.yaml"), rec) == ""
    bad = dict(rec, steps=[dict(step, command="git " + "add -a")])
    assert "bad-git-flag" in cli._held_back(str(tmp_path / "new.yaml"), bad)
