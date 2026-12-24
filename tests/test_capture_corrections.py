"""G15.4: owner corrections are found and matched to their gate; an unknown one is reported ungated."""
from fieldkit.capture import corrections as c


def test_correction_matched_to_gate():
    ok, kind, gate = c.classify("never push to main directly again")
    assert ok and kind == "push-direct" and "ship" in gate


def test_plain_request_is_not_a_correction():
    assert c.classify("build the browser on windows") == (False, None, None)


def test_ungated_correction_reported():
    r = c.report(["stop renaming my files", "do not ask me questions", "stop renaming my files", "add a button"])
    assert r["corrections"] == 2 and r["gated"] == 1 and r["ungated"] == 1
    assert r["ungated_top"] == ["stop renaming my files"]
    assert r["next"] != "nothing to do"


def test_every_kind_has_a_gate():
    _, kinds = c.load()
    assert kinds and all(gate.strip() for _, _, gate in kinds)


def test_from_state_reads_only_user_requests():
    state = {"items": {"a": {"problem": "never delete my folder"}, "b": {"problem": "Tool loaded."}}}
    r = c.from_state(state)
    assert r["corrections"] == 1 and r["by_kind"][0]["kind"] == "delete"


def test_agent_step_and_approval_are_not_corrections():
    for t in ("Stop hook feedback:", "Start job with --again reason", "Okay, stop it", "wrong button. sorry"):
        assert c.classify(t) == (False, None, None)


def test_new_kinds_match_real_corrections():
    assert c.classify("stop every job on vaio, from now on we work here")[1] == "offload-to-peer"
    assert c.classify("Stop sabotaging me")[1] == "sabotage-stall"
    assert c.classify("why did you skip A1-A6 entirely")[1] == "skipped-part"
    assert c.classify("i don't see those tools installed, never again")[1] == "not-installed"


def test_ignore_pattern_is_a_mutation_target():
    ign = c._IGN
    try:
        c._IGN = None
        assert c.classify("Stop hook feedback:")[0] is True
    finally:
        c._IGN = ign


def test_last_ungated_kinds_and_job_titles():
    assert c.classify("make sure you never make it again, all the mistakes")[1] == "repeat-mistake"
    assert c.classify("I told you: how long is it gonna take, why does it take so long")[1] == "wait-slow-status"
    assert c.classify("you're the orchestrator, take point with the other session, don't step on each other")[1] == "sync-sessions"
    assert c.classify("stop ignoring the temperature")[1] == "thermal-first"
    assert c.classify("Side job A: Gorilla.Opencode - stop the exec.LookPath storm") == (False, None, None)
    assert c.classify("The worker failed this task twice. Fix it yourself, then stop.") == (False, None, None)


def test_a_line_the_owner_typed_is_never_hidden_as_a_job_title():
    for said in ("Yeah, about that: never do it again", "Before you go ahead, don't touch the fan", "Run the full test again"):
        assert c.classify(said)[0] is True, said


def test_the_title_of_a_step_is_never_a_correction_of_the_owner():
    """2026-12-23: 38 "ungated corrections" were titles an agent gave its own steps; the real number was 0."""
    step = {"problem": "Stop my own train run", "description": "Stop my own train run"}
    typed = {"problem": "Stop my own train run", "description": "Stop the run"}
    assert c.from_state({"items": {"a": step}})["corrections"] == 0
    assert c.from_state({"items": {"a": typed}})["corrections"] == 1
