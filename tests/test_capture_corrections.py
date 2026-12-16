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
    _, _, kinds = c.load()
    assert kinds and all(gate.strip() for _, _, gate in kinds)


def test_from_state_reads_only_user_requests():
    state = {"items": {"a": {"problem": "never delete my folder"}, "b": {"problem": "Tool loaded."}}}
    r = c.from_state(state)
    assert r["corrections"] == 1 and r["by_kind"][0]["kind"] == "delete"

def test_audit_brief_is_not_a_correction():
    assert c.classify("READ-ONLY audit. Do NOT modify any file")[0] is False

def test_new_kinds_gate_retry_and_reuse():
    assert c.classify("it stopped again...")[1] == "retry-stall"
    assert c.classify("never recreate tools, reuse the harness")[1] == "reuse-tools"
