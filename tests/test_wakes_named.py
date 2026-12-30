"""G19.253: every wake kind the keeper says is named in wakes.yaml with what ends it."""
import re
from pathlib import Path

import yaml

LC = Path(__file__).resolve().parent.parent / "fieldkit" / "lifecycle"
ENDS = {"program", "job", "person"}


def _kinds():
    return yaml.safe_load((LC / "wakes.yaml").read_text(encoding="utf-8"))["kinds"]


def test_every_wake_kind_says_what_ends_it():
    named = _kinds()
    sent = set()
    for f in LC.glob("*.py"):
        text = f.read_text(encoding="utf-8")
        if 'ctx["wake"]' not in text:
            continue
        sent |= {a or b for a, b in re.findall(r'insert\(0, \{"key": "([\w-]+)"|"key": f?"([\w-]+)[:"]', text)}
    assert {"batchred", "hung", "slots-empty"} <= sent, "the scan must find the known kinds"
    missing = sorted(k for k in sent if k not in named)
    assert not missing, f"wake kinds with no entry in wakes.yaml: {missing}"
    for k, v in named.items():
        assert v["ends_by"] in ENDS and v.get("how"), k
        # the text is read by a person: a plan code alone says nothing (owner: no internal codes)
        assert not re.search(r"\bG\d+\.\d+\b", v["how"]), f"{k}: how names a plan code, not what ends it"


def test_a_repeated_wake_names_the_next_step():
    """G19.246: a note said again must say what happens when it finds the same state; saying it is not a repair."""
    named = _kinds()
    assert named["slots-empty"].get("repeat_min"), "the case must be there: slots-empty repeats"
    bad = sorted(k for k, v in named.items() if v.get("repeat_min") and not v.get("after_repeat"))
    assert not bad, f"wake kinds that repeat with no after_repeat: {bad}"


def test_idle_note_counts_its_repeats_of_one_reason():
    from fieldkit.lifecycle import slotfill
    sent = []
    class P:
        wake_zero = staticmethod(sent.append)
        plan_rows = staticmethod(lambda: [])
    st = {}
    slotfill._idle_ladder = lambda *a, **k: None
    for i in range(2):
        slotfill._idle(P, st, {"now": 1e6 + i * 7200})
    assert "Said" not in sent[0], "the case must be there: the first note has no count"
    assert "Said 2 times" in sent[1] and st["slots_idle_n"] == 2


# kinds marked program or job whose ending code is not yet named in wakes.yaml (G19.253 step 4): the list only shrinks
NO_CODE_YET = set()


def test_a_program_or_job_kind_names_the_code_that_ends_it():
    import importlib
    named = _kinds()
    with_code = {k for k, v in named.items() if v.get("code")}
    assert len(with_code) >= 10, "the case must be there: kinds that name their code"
    for k in with_code:
        mod, _, fn = named[k]["code"].partition(":")
        assert callable(getattr(importlib.import_module(mod), fn, None)), f"{k}: {named[k]['code']} is not a function"
    open_ = {k for k, v in named.items() if v["ends_by"] != "person" and not v.get("code")}
    assert open_ == NO_CODE_YET, f"kinds with no code: {sorted(open_ ^ NO_CODE_YET)} (name the code, then shrink NO_CODE_YET)"


def test_an_unhandled_job_sends_no_line_to_zero_while_a_job_can_end_it(tmp_path, monkeypatch):
    """G19.524: 897 lines of kind unhandled reached Zero in ten days; the headless wake job ends it, so the note is not sent."""
    from fieldkit.lifecycle import keeper
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    sent = []
    class P:
        wake_zero = staticmethod(sent.append)
        watch_act = staticmethod(lambda *a, **k: None)
    f = {"state": "UNHANDLED", "id": "T-1", "line": "UNHANDLED T-1 failed", "next": "x"}
    g = {"key": "hung:1", "state": "HUNG", "line": "HUNG 1", "next": "x"}
    def run(cfg, extra):
        st = {"wake": {}, "woken": {}, "done": {}}
        ctx = {"wake": list(extra), "actions": [], "watch": [f], "led": {}, "now": 1e6, "dry": False, "hours": 24, "stamp": "s"}
        try:
            keeper.rule_wake(P, cfg, st, ctx)
        except Exception:  # noqa: BLE001 - only the note to Zero is read here
            pass
    run({"states": ["UNHANDLED"]}, [])
    assert sent == [], "a job can end it: no note"
    run({"states": ["UNHANDLED"]}, [g])
    assert len(sent) == 1 and "HUNG" in sent[0] and "UNHANDLED" not in sent[0]
    sent.clear()
    run({"states": ["RED"]}, [])
    assert len(sent) == 1, "no job can start for it: Zero is told"


def test_an_unhandled_job_is_not_named_in_the_room_line(tmp_path, monkeypatch):
    """G19.524: watch.act wrote every finding to the room (Zero reads it); an unhandled job ends by the wake job."""
    from fieldkit.lifecycle import keeper, watch
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    f = {"state": "UNHANDLED", "id": "T-1", "line": "UNHANDLED T-1 failed", "next": "x"}
    room = []
    monkeypatch.setattr(watch, "_state_file", lambda: tmp_path / "watch.json")
    watch.act([f], unsaid=["T-1"], room=lambda *a: room.append(a), inbox_add=lambda *a, **k: None, now=1e6)
    assert room == [], "no finding a job ends is named in the room"
    (tmp_path / "watch.json").unlink()
    watch.act([f], room=lambda *a: room.append(a), inbox_add=lambda *a, **k: None, now=1e6 + 1)
    assert len(room) == 1, "default: every finding is named (other callers unchanged)"
    seen = {}
    class P:
        wake_zero = staticmethod(lambda note: None)
        def watch_act(self, found, led, unsaid=()):
            seen["unsaid"] = list(unsaid)
            return []
    st = {"wake": {}, "woken": {}, "done": {}}
    ctx = {"wake": [], "actions": [], "watch": [f], "led": {}, "now": 1e6, "dry": False, "hours": 24, "stamp": "s"}
    try:
        keeper.rule_wake(P(), {"states": ["UNHANDLED"]}, st, ctx)
    except Exception:  # noqa: BLE001 - only the room names are read here
        pass
    assert seen.get("unsaid") == ["unhandled:T-1"], "the keeper leaves the ended kind out of the room line"


def test_a_row_closed_on_an_unchecked_proof_gets_a_recheck_row_not_only_a_note(tmp_path, monkeypatch):
    """G19.253 step 4: a job (the re-check row) ends the wait; the note to Zero is extra."""
    from fieldkit.core import settings
    from fieldkit.lifecycle import slotfill
    monkeypatch.setattr(settings, "state_root", lambda root=None: tmp_path)
    sent = []
    class P:
        wake_zero = staticmethod(sent.append)
    slotfill._tell_unchecked(P, "G1.2", "commit abc", "other repository", "T-1")
    f = tmp_path / "state" / "gaps" / "rows" / "G19.253-recheck-G1.2.md"
    assert sent and f.is_file(), "the note and the re-check row must both exist"
    assert "commit abc" in f.read_text(encoding="utf-8")


def test_the_no_evidence_note_ends_by_a_program_after_a_day():
    """G19.253 step 4: 'done with no evidence' is skipped NO_EVIDENCE_S, then the keeper offers the row again; no reader."""
    from fieldkit.lifecycle import slotfill
    k = _kinds()["plan_flip"]
    assert k["ends_by"] == "program" and k["code"].endswith(":rule_plan_flip")
    assert slotfill.NO_EVIDENCE_S == 24 * 3600
