from pathlib import Path

from fieldkit.capture import weaktest as W

REC = {"id": "r", "goal": "Save the work.", "accepted": True, "steps": [
    {"id": "a", "sentence": "Save your changes as a commit.", "check": "The commit shows in the log.",
     "failures": [{"error": "hook refused the commit"}]},
    {"id": "b", "sentence": "Run the work through the guard so heavy jobs run one at a time and the machine stays cool "
                            "while every single test in the whole suite runs again.", "check": "It passes.", "failures": []}]}


def test_reader_check_counts_the_long_sentence():
    r = W.reader_check(REC)
    assert (r["steps"], r["passed"]) == (2, 1) and r["failed"][0]["step"] == "b"


def test_verdict_takes_the_last_word_and_none_when_absent():
    assert W.verdict("It may FAIL at first, so: PASS") == "PASS"
    assert W.verdict("no idea") is None


def test_cases_use_the_recorded_error():
    cs = W.cases(REC)
    assert cs[1] == ("a", "exit code 1\nhook refused the commit", "FAIL") and len(cs) == 4


def test_model_check_scores_wrong_and_missing_answers():
    ok = W.model_check(REC, lambda t: "FAIL" if "exit code 1" in t else "PASS")
    assert ok["correct"] == 4
    bad = W.model_check(REC, lambda t: "PASS")
    assert bad["correct"] == 2 and {w["expected"] for w in bad["wrong"]} == {"FAIL"}
    assert W.model_check(REC, lambda t: "")["correct"] == 0


def test_run_without_model_says_not_verified_and_records_a_runner_error():
    res = W.run([REC])
    assert "not verified" in res["model_note"] and "model" not in res["recipes"][0]

    def boom(t):
        raise OSError("down")
    res = W.run([REC], runner=boom)
    assert res["recipes"][0]["model"]["error"].startswith("not verified")


def _fake_lms(monkeypatch, calls, up=True):
    import subprocess
    monkeypatch.setattr(W, "lms", lambda *a: calls.append(a) or subprocess.CompletedProcess(a, 0, "", ""))
    monkeypatch.setattr(W, "server_answers", lambda: up)
    monkeypatch.setattr(W, "ask", lambda model, text: "PASS")


def test_every_model_family_we_measured_finds_its_fastest_preset():
    from fieldkit.lifecycle import lmbench
    for key, name in (("qwen4-35b-a3b", "qwen4-35b-fast"), ("gemma-4-26b-a4b-it", "gemma-4-26b-fast"),
                      ("google/Gemma-4-26B-a4b-it", "gemma-4-26b-fast"), ("qwen3.6-35b-a3b-mtp", "qwen3.6-35b-fast")):
        assert lmbench.fastest_for(key).stem == name
    assert lmbench.fastest_for("qwen4-35b2-a3b") is None and lmbench.fastest_for("other") is None


def test_a_model_is_loaded_with_our_preset_never_plainly(monkeypatch):
    from fieldkit.lifecycle.lmbench import apply_preset
    calls, asked = [], []
    _fake_lms(monkeypatch, calls)
    monkeypatch.setattr(apply_preset, "main", lambda argv: asked.append(argv) or 0)
    res = W.run([REC], model="qwen4-35b-a3b")
    assert asked[0][3].endswith("qwen4-35b-fast.json") and calls == [("unload", "qwen4-35b-a3b")]
    assert W.lines(res)[0] == "model qwen4-35b-a3b: preset qwen4-35b-fast"


def test_a_plain_load_says_why_the_preset_was_not_used(monkeypatch):
    import sys
    from fieldkit.lifecycle.lmbench import apply_preset
    calls = []
    _fake_lms(monkeypatch, calls, up=False)
    monkeypatch.setattr(apply_preset, "main", lambda argv: print("Need 40 GiB", file=sys.stderr) or 1)
    res = W.run([REC], model="qwen4-35b-a3b")
    assert "Need 40 GiB" in W.lines(res)[0] and "slower" in W.lines(res)[0]
    assert calls == [("server", "start"), ("load", "qwen4-35b-a3b", "--yes"), ("unload", "qwen4-35b-a3b"), ("server", "stop")]


def test_shipped_recipes_pass_the_reader_rules():
    for rec in W.load_recipes():
        assert not W.reader_check(rec)["failed"], rec["id"]


def test_doc_skill_preflight_is_listed_offered_and_shown_as_data():
    from fieldkit.capture import workflows as WF

    recipes = WF.load()
    recipe = recipes["doc-skill-preflight"]
    assert recipe["accepted"] is True
    assert any("doc-skill-preflight" in line for line in WF.list_lines())
    assert "doc-skill-preflight" in WF.offer_line("preflight this skill doc")
    shown = "\n".join(WF.show_lines(recipe))
    assert "fieldkit skills validate PATH --strict --json" in shown
    assert "fieldkit cards show skill-frontmatter-check --json" in shown
    assert not W.reader_check(recipe)["failed"]


def test_workflow_offer_matches_intent_only_for_accepted_recipes(tmp_path):
    import yaml
    from fieldkit.capture import workflows as WF
    (tmp_path / "a.yaml").write_text(yaml.safe_dump(dict(REC, id="recipe-release", intent="release", title="T")))
    (tmp_path / "b.yaml").write_text(yaml.safe_dump({"id": "procedure-build", "intent": "build", "reason": "x"}))
    assert "recipe-release" in WF.offer_line("please publish the release", tmp_path)
    assert WF.offer_line("compile the kernel", tmp_path) == ""          # build is only a procedure
    assert WF.offer_line("hello", tmp_path) == ""
    assert WF.show_lines(WF.load(tmp_path)["recipe-release"])[2].startswith("1. Save your changes")


def test_prompt_hook_carries_the_offer():
    from fieldkit.autopilot import room
    out = room._workflows({"prompt": "publish the release notes"}, "UserPromptSubmit", "")
    assert out.startswith("WORKFLOW:")
    assert room._workflows({"prompt": "publish the release"}, "PreToolUse", "") == ""


def test_superseded_github_recipes_point_at_the_one_cookbook():
    from fieldkit.capture import workflows as WF
    for rid in ("recipe-release", "recipe-sync"):
        d = WF.load()[rid]
        assert d["superseded_by"] == "skills/fieldkit-ship/SKILL.md" and (Path(__file__).resolve().parents[2] / d["superseded_by"]).is_file()
        assert "HISTORICAL" in "\n".join(WF.show_lines(d))
    assert "follow skills/fieldkit-ship/SKILL.md" in WF.offer_line("publish the release")
