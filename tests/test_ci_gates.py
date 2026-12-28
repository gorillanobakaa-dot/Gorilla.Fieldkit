"""Lessons-loop G11.23 a and f: ship preflight runs the static gates before a push; a CI signature seen twice needs a
gate (docs/LESSONS.md, docs/VISION.md "The learning loop")."""
import json
from pathlib import Path
from types import SimpleNamespace

from fieldkit.method import lessons, ship, shippreflight as sp

ROOT = Path(__file__).resolve().parents[1]


def _ran(rc=0, out=""):
    return lambda *a, **k: SimpleNamespace(returncode=rc, stdout=out, stderr="")


# -- the gate data --------------------------------------------------------------------------------------------------
def test_every_gate_is_well_formed_and_names_its_source():
    gates = sp.load()
    ids = [g["id"] for g in gates]
    assert len(ids) == len(set(ids))
    assert {"main-red", "compile", "cmdtree", "find-plain", "no-console", "loop-gate"} <= set(ids)
    for g in gates:
        assert g.get("source") and g.get("what"), g["id"]
        assert not any("pytest" in str(x) for x in g.get("cmd") or []), "preflight never runs the test suite"
        if g.get("fn"):
            mod, _, name = g["fn"].partition(":")
            assert callable(getattr(__import__(mod, fromlist=[name]), name)), g["fn"]


def test_a_gate_without_a_fix_is_refused(tmp_path):
    p = tmp_path / "preflight.yaml"
    p.write_text("gates:\n- id: x\n  cmd: [python, -V]\n", encoding="utf-8")
    try:
        sp.load(p)
    except ValueError as e:
        assert "x" in str(e)
    else:
        raise AssertionError("a gate with no fix was accepted")


# -- which gates wake -----------------------------------------------------------------------------------------------
def test_only_the_gates_whose_files_changed_run():
    g = {"id": "a", "when": ["fieldkit/**/*.py"]}
    assert sp.wakes(g, ["fieldkit/method/ship.py"])
    assert not sp.wakes(g, ["docs/VISION.md"])
    assert sp.wakes({"id": "b"}, [])                      # no `when`: always


def test_a_failed_gate_refuses_with_its_fix_and_the_rest_still_run(tmp_path):
    gates = [{"id": "good", "cmd": ["python", "-V"], "fix": "none"},
             {"id": "bad", "fn": "tests.test_ci_gates:_always_finds", "fix": "do the thing"}]
    rep = sp.preflight(tmp_path, gates=gates, files=["x.py"], run=_ran(0))
    assert not rep["ok"] and [f["id"] for f in rep["failed"]] == ["bad"]
    assert len(rep["ran"]) == 2
    text = sp.refusal(rep)
    assert "bad" in text and "FIX: do the thing" in text and "planted finding" in text
    assert "FAIL" in "\n".join(sp.lines(rep))


def _always_finds(root):
    return "planted finding"


def test_a_gate_that_cannot_start_fails_never_skipped(tmp_path):
    gates = [{"id": "broken", "fn": "no.such.module:fn", "fix": "f"}]
    rep = sp.preflight(tmp_path, gates=gates, files=[], run=_ran(0))
    assert not rep["ok"] and "ModuleNotFoundError" in rep["failed"][0]["said"]


def test_a_gate_that_only_warns_never_refuses_when_its_time_runs_out(tmp_path):
    """G18.130: main-red only warns, yet its slow answer refused a push of 21 green pull requests."""
    def slow(*a, **k):
        raise TimeoutError("slow")
    gate = {"id": "w", "what": "warns", "cmd": ["python", "x.py"], "fix": "none", "source": "test"}
    told = sp.preflight(tmp_path, gates=[dict(gate, advisory=True)], files=["a"], run=slow)
    judged = sp.preflight(tmp_path, gates=[gate], files=["a"], run=slow)
    assert told["ok"] and not judged["ok"]
    # the whole list of gates that only warn; a new one is added here by name, with its reason:
    # skill-room (G19.213) says a skill page is nearly full; the limit itself is refused by tests/test_skills.py
    assert [g["id"] for g in sp.load() if g.get("advisory")] == ["main-red", "skill-room"]


def test_a_repository_without_gates_runs_only_the_one_for_every_repository(tmp_path):
    rep = sp.preflight(tmp_path, files=["a.py"], run=_ran(0, str(tmp_path)))
    assert rep["ok"] and [g["id"] for g in rep["ran"]] == ["repair-lesson"]   # G17.117: a repair in any project


def test_the_compile_gate_names_the_file_and_line(tmp_path):
    (tmp_path / "bad.py").write_text("def f(:\n    pass\n", encoding="utf-8")
    (tmp_path / "good.py").write_text("x = 1\n", encoding="utf-8")
    said = sp.compile_gate(tmp_path, ["bad.py", "good.py", "notes.md"])
    assert said and said.startswith("bad.py:1")
    assert sp.compile_gate(tmp_path, ["good.py"]) is None
    assert not (tmp_path / "__pycache__").exists()        # nothing written


def test_find_plain_gate_catches_a_duplicate_line(tmp_path, monkeypatch):
    desk = tmp_path / "fieldkit" / "desk"
    desk.mkdir(parents=True)
    (desk / "find_plain.txt").write_text("tool:a|A.|A.\ntool:a|A.|A.\n", encoding="utf-8")
    assert "twice" in sp.find_plain_gate(tmp_path)


def test_push_is_refused_before_git_when_a_gate_fails(monkeypatch, tmp_path):
    monkeypatch.setattr(ship, "stale_lock", lambda repo: None)
    monkeypatch.setattr(ship, "sync", lambda repo, base: {"ok": True, "state": "ahead", "branch": "b", "local": "1"})
    from fieldkit.method import strikes
    from fieldkit.integration import gate
    monkeypatch.setattr(strikes, "parked_for", lambda b, **k: None)
    monkeypatch.setattr(gate, "guard", lambda repo, base: {"ok": True})
    pushed = []
    monkeypatch.setattr(ship, "git", lambda *a, **k: pushed.append(a) or SimpleNamespace(returncode=0, stdout="", stderr=""))
    fail = {"ok": False, "failed": [{"id": "cmdtree", "what": "w", "said": "STALE", "fix": "write it"}], "ran": []}
    r = ship.push(tmp_path, "main", preflight=lambda repo, base: fail)
    assert r["state"] == "preflight" and not r["pushed"] and "write it" in r["error"]
    assert not any("push" in a for a in pushed)


# -- the lesson loop -------------------------------------------------------------------------------------------------
def test_every_ci_signature_parses_and_names_a_real_gate_or_none():
    sigs = lessons.signatures()
    assert "ci-registry-drift" in sigs and "ci-main-red" in sigs
    gates = lessons.gate_ids()
    for sid, s in sigs.items():
        g = s.get("gate")
        assert g is None or lessons.gate_exists(g, gates=gates), f"{sid}: gate {g!r} does not exist"


def test_a_red_log_is_counted_once_per_signature_and_commit(tmp_path):
    led = tmp_path / "s.jsonl"
    log = "E   AssertionError: write a line in find_plain.txt for: ['command:x']\n"
    r1 = lessons.record(log, pr=1, branch="b", sha="aaa", path=led)
    r2 = lessons.record(log, pr=1, branch="b", sha="aaa", path=led)
    assert r1["new"] == ["ci-registry-drift"] and r2["new"] == []
    assert r1["repeats"] == ["ci-registry-drift"]          # its gate (find-plain) already exists: a repeat
    assert len(lessons.sightings(led)) == 1


def test_seen_twice_without_a_gate_breaks_the_loop():
    sigs = {"s1": {"gate": None}, "s2": {"gate": "find-plain"}, "s3": {"gate": None}}
    rows = [{"sig": "s1", "sha": "a"}, {"sig": "s1", "sha": "b"}, {"sig": "s2", "sha": "a"}, {"sig": "s2", "sha": "b"},
            {"sig": "s3", "sha": "a"}]
    f = lessons.check(rows, sigs=sigs, gates={"find-plain"})
    assert [x["sig"] for x in f] == ["s1"]                # s2 has a gate; s3 was seen once


def test_a_gate_named_but_missing_is_not_a_gate():
    f = lessons.check([{"sig": "s", "sha": "a"}, {"sig": "s", "sha": "b"}], sigs={"s": {"gate": "nope"}}, gates=set())
    assert f and "does not exist" in f[0]["fix"]


def test_the_repeat_rate_counts_only_reds_past_an_existing_gate():
    now = 1_000_000
    rows = [{"at": now - 10, "gated": True}, {"at": now - 10, "gated": False}, {"at": now - 10, "gated": False},
            {"at": now - 40 * 86400, "gated": True}]
    r = lessons.rate(rows, days=7, now=lambda: now)
    assert r == {"reds": 3, "repeats": 1, "rate": 0.333, "target": 0.0, "days": 7}
    assert "33%" in lessons.review_lines(rows, now=lambda: now)[0]


def test_a_red_with_no_known_cause_counts_as_a_red_once(tmp_path):
    led = tmp_path / "s.jsonl"
    known = "E   AssertionError: write a line in find_plain.txt for: ['command:x']\n"
    lessons.record(known, sha="aaa", path=led)
    for _ in range(2):                                     # the same red, read twice, is one red
        assert lessons.record("E   nothing anybody has seen\n", sha="bbb", path=led)["new"] == []
    assert [s["sha"] for s in lessons.sightings(led)] == ["aaa", "bbb"]       # written down once, not once per read
    lessons.record("", sha="aaa", path=led)                # a red already counted by its cause
    r = lessons.rate(lessons.sightings(led))
    assert (r["reds"], r["repeats"], r["rate"]) == (2, 1, 0.5)
    assert lessons.check(lessons.sightings(led)) == [] and "" not in {c["sig"] for c in lessons.top_causes(lessons.sightings(led))}


def test_one_red_commit_with_two_causes_is_one_red():
    rows = [{"at": 10, "sha": "a", "sig": "x", "gated": True}, {"at": 10, "sha": "a", "sig": "y", "gated": False}]
    r = lessons.rate(rows, now=lambda: 20)
    assert (r["reds"], r["repeats"]) == (1, 1)


def test_every_red_ci_wait_sees_is_recorded(tmp_path, monkeypatch):
    from fieldkit.method import strikes
    p = tmp_path / "parked.json"
    seen = []
    monkeypatch.setattr(lessons, "record_lines", lambda log, **kw: seen.append(kw) or {})
    monkeypatch.setattr(strikes, "whose_red", lambda *a, **k: ("main", "main's own"))
    strikes.count_red("b", "sha1", ["FAILED tests/test_x.py::test_y"], "base", p=p)
    assert seen and seen[0]["sha"] == "sha1" and seen[0]["path"] == tmp_path / "lessons-sightings.jsonl"


def test_review_shows_the_lesson_lines(monkeypatch):
    from fieldkit import review
    monkeypatch.setattr(lessons, "review_lines", lambda: ["Repeat-failure rate (7 days): 50%"])
    assert review.lessons_lines() == ["Repeat-failure rate (7 days): 50%"]


def test_the_find_plain_gate_reads_the_cards_of_the_branch_it_checks(tmp_path, monkeypatch):
    """PR 1021: the installed `fk push` read its own cards, so a branch that added a command was refused."""
    from fieldkit.desk import findlist
    from fieldkit.method import shippreflight
    seen = []
    monkeypatch.setattr(findlist, "plain_lines", lambda root: {"en": {}, "ro": {}})
    monkeypatch.setattr(findlist, "export", lambda root=None, strict=False: seen.append(root) or {})
    shippreflight.find_plain_gate(tmp_path)
    assert seen == [tmp_path]


def test_preflight_respects_small_machine_capacity_without_skipping_failures(tmp_path, monkeypatch):
    from fieldkit import admission

    assert sp.worker_limit(cores=2, ram_gb=16, temp_c=40) == 1            # the 2010 laptop: one check at a time
    assert sp.worker_limit(cores=8, ram_gb=4, temp_c=40) == 1             # 4 GiB: one
    assert sp.worker_limit(cores=10, ram_gb=64, temp_c=43) == sp.WORKERS  # 2026-12-23: this machine ran them one by one
    assert sp.worker_limit(cores=10, ram_gb=64, temp_c=admission.hot_line()) == 1     # hot: one
    # the heavy-job setting (one build at a time) is not the limit of a short check
    monkeypatch.setattr(admission, "base_slots", lambda *a, **k: 1)
    assert sp.worker_limit(cores=10, ram_gb=64, temp_c=43) == sp.WORKERS
    monkeypatch.setattr(sp, "worker_limit", lambda: 1)
    gates = [{"id": name, "cmd": [name], "fix": "repair"} for name in ("a", "b", "c")]
    calls = []

    def run(cmd, **kw):
        calls.append(cmd[0])
        return SimpleNamespace(returncode=int(cmd[0] != "b"), stdout="", stderr="")

    result = sp.preflight(tmp_path, gates=gates, files=[], run=run)
    assert calls == ["a", "b", "c"]
    assert not result["ok"] and result["skipped"] == []
    assert [x["id"] for x in result["failed"]] == ["a", "c"]


def test_missing_capacity_probe_serializes_preflight(monkeypatch):
    from fieldkit import admission

    def unavailable(**kw):
        raise OSError("probe unavailable")

    monkeypatch.setattr(admission, "temperature", unavailable)
    assert sp.worker_limit(cores=10, ram_gb=64) == min(sp.WORKERS, 2)   # G19.300: a failed read narrows the pool, never waives a check
