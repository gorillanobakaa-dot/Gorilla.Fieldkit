"""G15.4: the mistake-to-barrier registry and its check (lessons check runs it in CI)."""
import copy

from fieldkit.method import mistakes
from fieldkit.zero import anchor


def good():
    return {"entries": [{"id": "a.b", "seen": ["x", "y"], "what_happened": "w", "why_it_was_skipped": "no-check",
                         "barriers": {k: "n/a: not applicable" for k in mistakes.BARRIERS}, "status": "open"}]}


def test_the_shipped_registry_is_sound():
    assert mistakes.check() == []


def test_a_sound_entry_passes():
    assert mistakes.check(good()) == []


def test_seen_twice_with_a_blank_barrier_fails():
    d = good()
    d["entries"][0]["barriers"]["hook"] = ""
    assert any("hook" in f["why"] for f in mistakes.check(d))


def test_seen_once_may_leave_a_barrier_blank():
    d = good()
    d["entries"][0].update(seen=["x"])
    d["entries"][0]["barriers"]["hook"] = ""
    assert mistakes.check(d) == []


def test_pending_only_while_open():
    d = good()
    d["entries"][0]["barriers"]["hook"] = "pending: job X"
    assert mistakes.check(d) == []
    d["entries"][0]["status"] = "barrier-built"
    assert any("pending" in f["why"] for f in mistakes.check(d))


def test_released_needs_pr_and_tag():
    d = good()
    d["entries"][0]["status"] = "released"
    assert mistakes.check(d)
    d["entries"][0]["ships_in"] = "https://github.com/o/r/pull/12 v1.2.3"
    assert mistakes.check(d) == []


def test_an_empty_entry_fails():
    assert mistakes.check({"entries": [{"id": "a.b"}]})


def test_new_copies_the_blank_and_refuses_a_duplicate(tmp_path):
    p = tmp_path / "m.yaml"
    p.write_text("entries: []\n", encoding="utf-8")
    mistakes.new("x.y", path=p, today="2026-12-19")
    data = mistakes.load(p)
    assert data["entries"][0]["id"] == "x.y" and "2026-12-19" in data["entries"][0]["seen"][0]
    assert mistakes.check(data)  # a blank new entry fails until it is filled
    try:
        mistakes.new("x.y", path=p)
    except ValueError:
        pass
    else:
        raise AssertionError("duplicate id accepted")


def test_mutation_the_check_can_fail():
    """Mutate the shipped registry: blank a barrier of a twice-seen entry; the check must notice."""
    d = copy.deepcopy(mistakes.load())
    victim = next(e for e in d["entries"] if len(e["seen"]) >= 2)
    victim["barriers"]["in_command"] = ""
    assert mistakes.check(d)


def test_the_hook_reminds_on_again_and_stays_quiet_otherwise():
    assert "fk mistake" in anchor.repeat_notice({"prompt": "you did the same mistake again"})
    assert anchor.repeat_notice({"prompt": "please build the thing"}) == ""


def test_verified_needs_30_quiet_days():
    d = good()
    d["entries"][0].update(seen=["2026-12-10 a", "2026-12-15 b"], status="verified",
                           ships_in="https://github.com/o/r/pull/1 v1.2.3")
    assert any("30 days" in f["why"] for f in mistakes.check(d, today="2026-12-20"))
    assert mistakes.check(d, today="2027-02-01") == []


def test_waiting_lists_unverified():
    d = good()
    assert mistakes.waiting(d) == [("a.b", "open")]

def test_the_two_week_review_ids_are_in_the_registry():
    ids = {e["id"] for e in mistakes.load()["entries"]}
    for want in ("train.never-started", "zero.idle-with-work-waiting", "zero.ended-turn-without-watcher",
                 "release.placeholder-check", "done.ended-turn-unsaved-work", "worker.asks-owner"):
        assert want in ids


def test_release_door_barriers_are_built_not_pending():
    """G17.11: the release door is built (fieldkit/method/releasedoor.py); its record must say so, with real files."""
    import re
    from pathlib import Path
    data = mistakes.load()
    e = next(x for x in data["entries"] if x["id"] == "release.bypassed-procedure")
    assert e["status"] != "open"
    for k in ("ci_test", "mutation"):
        v = e["barriers"][k]
        assert not v.startswith("pending")
        for f in re.findall(r"tests/[\w./-]+\.(?:py|yaml)", v):
            assert Path(f).is_file(), f
