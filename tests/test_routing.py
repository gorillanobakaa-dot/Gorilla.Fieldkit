"""Solo / Multiplayer and the model router (data: fieldkit/lifecycle/routing.yaml; mutation plan:
tests/routing_mutations.yaml). Owner order 2026-11-02: the router goes DOWN from the owner's ceiling, never above it;
a job that needs Fable is parked; solo runs one job at a time. No network, no model, no clock but the ones passed in."""
import json
import time

import pytest

from fieldkit.lifecycle import routing, tasks


@pytest.fixture(autouse=True)
def iso(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path / "lc"))
    monkeypatch.delenv("FIELDKIT_ROUTING_MODE", raising=False)


EASY = "fix a typo in the readme and rename one heading"
HARD = "redesign the architecture of the mandate signature protocol, a migration with rollback and a security review"
MID = "refactor the schema with a migration in one module"
VERY = HARD + " plus the credential and secret handling, concurrency and a schema change, privacy and data loss"


def job(i, status="started", on="here", pid=None, at=None, wall=120):
    return {"id": f"T{i}", "status": status, "on": on, "pid": pid, "wall": wall,
            "at": at or time.strftime("%Y-%m-%d %H:%M:%S")}


def test_assess_is_deterministic_and_ranked():
    a, b = routing.assess(EASY), routing.assess(HARD)
    assert a == routing.assess(EASY)
    assert a["rung"] == "haiku" and b["rung"] in ("opus", "fable") and b["score"] > a["score"]


def test_downgrade_from_the_ceiling_not_above():
    r = routing.route(EASY, "sonnet")
    assert (r["model"], r["action"]) == ("haiku", "downgrade")
    r = routing.route(MID, "haiku")
    assert r["model"] == "haiku"                       # the ceiling holds even if the risk wants more
    r = routing.route(MID, "sonnet")
    assert (r["model"], r["action"]) == ("sonnet", "capped")      # needs opus, the owner's ceiling is sonnet


def test_fable_need_is_parked_and_pin_overrides():
    r = routing.route(VERY, "sonnet")
    assert r["action"] == "park" and r["model"] == ""
    assert routing.route(VERY, "fable", pin=True)["model"] == "fable"


def test_cascade_climbs_one_rung_per_failure_up_to_the_ceiling():
    assert routing.cascade("haiku", 0, "sonnet") == "haiku"
    assert routing.cascade("haiku", 1, "sonnet") == "sonnet"
    assert routing.cascade("sonnet", 1, "sonnet") == ""          # at the ceiling the reviewer role repairs it
    assert routing.cascade("haiku", 5, "haiku") == ""


def test_default_choice_is_cheap_and_accept_is_per_day(monkeypatch):
    ch = routing.choice()
    assert (ch["mode"], ch["ceiling"], ch["fresh"]) == ("solo", "sonnet", False)
    routing.set_choice("multi", "opus")
    ch = routing.choice()
    assert (ch["mode"], ch["ceiling"], ch["fresh"]) == ("multi", "opus", True)
    later = routing.choice(today=time.time() + 5 * 86400)                            # midnight never resets it
    assert (later["mode"], later["ceiling"], later["fresh"]) == ("multi", "opus", False)
    with pytest.raises(ValueError):
        routing.set_choice("duo", "sonnet")
    with pytest.raises(ValueError):
        routing.set_choice("solo", "gpt")


def test_solo_admits_one_job_and_no_peer():
    alive = lambda pid: True
    assert routing.admit({}, None)[0]
    ok, why = routing.admit({"T1": job(1, pid=7)}, None, alive=alive)
    assert not ok and "T1" in why
    assert routing.admit({"T1": job(1, pid=7)}, None, alive=lambda p: False)[0]       # its process is gone
    assert routing.admit({"T1": job(1, status="done")}, None)[0]
    ok, why = routing.admit({}, "vaio")
    assert not ok and "another device" in why
    old = job(1, on="peer", at="2026-01-01 00:00:00")
    assert routing.admit({"T1": old}, None)[0]                                         # past its wall time


def test_multi_caps_the_parallel_jobs():
    routing.set_choice("multi", "sonnet")
    cap = int(routing.load()["parallel"]["multi"])                  # the owner's number (6 since 2026-12-13)
    live = {f"T{i}": job(i, pid=i) for i in range(cap)}
    assert not routing.admit(live, None, alive=lambda p: True)[0]
    assert routing.admit(dict(list(live.items())[:cap - 1]), None, alive=lambda p: True)[0]
    assert routing.admit({}, "vaio")[0]


def test_yesterdays_choice_still_admits_multi_today():
    routing.set_choice("multi", "sonnet")
    p = routing._choice_path()
    rec = json.loads(p.read_text(encoding="utf-8"))
    rec["accepted"] = time.strftime("%Y-%m-%d", time.localtime(time.time() - 86400))
    p.write_text(json.dumps(rec), encoding="utf-8")
    ch = routing.choice()
    assert (ch["mode"], ch["fresh"]) == ("multi", False)                               # only a reminder
    live = {"T1": job(1, pid=7)}
    assert routing.admit(live, None, alive=lambda p: True, ch=ch)[0]                   # not "solo runs 1 job"


def brief(tmp_path, text):
    p = tmp_path / "b.md"
    if text.strip():                    # G11.39: a job brief opens with a plain title
        text = f"# Alpha bravo {text.strip().splitlines()[0]}\n\n{text}"
    p.write_text(text + "\nPLAN ITEM: G15.4\n", encoding="utf-8")
    return str(p)


def fake_start(tmp_path, text, **kw):
    return tasks.start(brief(tmp_path, text), plan="G15.4", launch=lambda a: {"pid": 99999, "log": "x"},
                       worktree=lambda repo, tid: (None, "test"), **kw)


def test_start_routes_down_and_logs(tmp_path):
    rec = fake_start(tmp_path, EASY, model="sonnet")
    assert rec["model"] == "haiku"
    assert json.loads((tmp_path / "lc" / "routing.jsonl").read_text().splitlines()[-1])["action"] == "downgrade"


def test_start_pin_keeps_the_model(tmp_path):
    assert fake_start(tmp_path, EASY, model="sonnet", pin=True)["model"] == "sonnet"


def test_a_job_scored_for_fable_degrades_to_sonnet_and_is_never_parked(tmp_path, monkeypatch):
    """rules/CORE.md MODELS: "a refusal degrades to Sonnet". 2026-12-14: 20-row briefs scored "needs fable" were parked
    unseen and 72 open rows waited a day while five job slots sat idle. Fable stays the owner's pasted command."""
    from fieldkit.lifecycle import slotfill
    monkeypatch.setattr(slotfill, "opus_allowed", lambda: False)
    parked = []
    rec = fake_start(tmp_path, VERY, model="sonnet", park=lambda t, w: parked.append((t, w)))
    assert rec["model"] == "sonnet" and not parked
    last = [json.loads(x) for x in (tmp_path / "lc" / "routing.jsonl").read_text().splitlines()]
    assert any(x["action"] == "degrade" and "fable" in x["why"] for x in last)


def test_a_job_scored_for_fable_runs_on_opus_when_the_owner_allows_opus(tmp_path, monkeypatch):
    """Owner 2026-12-14: never parked; a risky job goes to opus (allowed by `models allow`), fable stays the owner's."""
    from fieldkit.lifecycle import slotfill, modelexception
    monkeypatch.setattr(slotfill, "opus_allowed", lambda: True)
    monkeypatch.setattr(modelexception, "active", lambda m, now=None: {"until": "x", "why": "test"} if "opus" in m else None)
    parked = []
    rec = fake_start(tmp_path, VERY, model="sonnet", park=lambda t, w: parked.append((t, w)))
    assert "opus" in rec["model"] and not parked


def test_start_solo_refuses_a_second_job(tmp_path, monkeypatch):
    monkeypatch.setattr("fieldkit.peers.peers.pid_alive", lambda pid: True)
    fake_start(tmp_path, EASY, model="sonnet")
    with pytest.raises(routing.ModeRefused):
        fake_start(tmp_path, EASY + " again", model="sonnet", again=True)


def test_a_long_run_of_characters_is_read_once_not_once_per_character():
    """G19.218, 2026-12-27: each character of a run was a new start, so 40,000 characters with no space held the thread
    for about 39 s in one `re` call (test_slotfill.py::test_triage_never_chooses_fable: eight of them). Counted, not timed."""
    assert routing.PATHISH.match("abc/file", 0) and routing.PATHISH.match("abc/file", 1) is None, "a start inside a run"
    assert routing.PATHISH.match("x" * 255 + ".py") and routing.PATHISH.match("x" * 256 + ".py") is None, "no bound"
    text = r"see docs/A.md, a\b\c.txt and run-me.py; ./x/y -z.sh a.py-b.py v1.2"
    assert [m.group(0) for m in routing.PATHISH.finditer(text)] == [
        "docs/A.md", r"a\b\c.txt", "run-me.py", "./x/y", "z.sh", "a.py", "-b.py"], "the same paths as before"


def test_easy_words_lower_the_score():
    assert routing.assess("fix the typo")["score"] < routing.assess("fix the")["score"]


def test_the_cost_guard_checks_the_ceiling_before_the_router_lowers_it(tmp_path):
    with pytest.raises(ValueError, match="fable"):
        fake_start(tmp_path, EASY, model="fable")           # an easy brief would be lowered, but fable was asked for
    assert not (tmp_path / "lc" / "tasks.jsonl").exists()


# The brief that went to Haiku on 2026-11-03 (T-20261103-013221-61849b), its words kept: score 0 by the words alone.
HAIKU_BRIEF = ("Budget warnings at 50% and 90%, a session counter for names, no release; see docs/WHERE-THINGS-LIVE.md. "
               "Add tests and mutate the new checks; wire the room hook.")


def test_floor_keeps_a_tests_and_hooks_job_on_sonnet():
    a = routing.assess(HAIKU_BRIEF)
    assert a["floor"] == "sonnet" and a["rung"] == "sonnet"
    r = routing.route(HAIKU_BRIEF, "sonnet")
    assert (r["model"], r["action"]) == ("sonnet", "use")
    assert routing.route(EASY, "sonnet")["model"] == "haiku"      # no floor word: the router still goes down


def test_floor_holds_in_the_window_squeeze(monkeypatch):
    monkeypatch.setattr(routing, "window_state", lambda d=None: {"fraction": 0.99})
    assert routing.route(HAIKU_BRIEF, "sonnet")["model"] == "sonnet"
    assert routing.route(EASY, "sonnet")["model"] == "haiku"


def test_floor_above_the_ceiling_parks_instead_of_shrinking():
    r = routing.route(HAIKU_BRIEF, "haiku")
    assert r["action"] == "park" and r["model"] == "" and "floor sonnet" in r["why"]


def test_multi_mode_runs_the_owner_chosen_eight_jobs_at_once(monkeypatch):
    # owner 2026-12-23 11:48: "You can increase the workplace, jobs and the GitHubs" (was 4 since 2026-12-16, 6 before);
    # a change of this number is an owner decision
    d = routing.load()
    assert int(d["parallel"]["multi"]) == 8
    now = time.time()
    at = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
    seven = {f"T{i}": {"id": f"T{i}", "status": "started", "at": at, "on": "peer"} for i in range(7)}
    ok, _ = routing.admit(seven, now=now, data=d, ch={"mode": "multi"}, window={})
    assert ok
    ok, why = routing.admit({**seven, "T7": dict(seven["T0"], id="T7")}, now=now, data=d, ch={"mode": "multi"}, window={})
    assert not ok and "8 job(s) at once" in why


def test_parallel_starts_never_pass_the_cap(tmp_path, monkeypatch):
    """2026-12-13: seven jobs ran against a cap of six. Admit and the ledger write are one step under a lock."""
    import threading
    monkeypatch.setenv("FIELDKIT_ROUTING_MODE", "multi")
    cap = int(routing.load()["parallel"]["multi"])
    brief = tmp_path / "b.md"
    brief.write_text("x", encoding="utf-8")
    seen, errs = [], []

    def fake(brief_path, **kw):                       # the real admit, a slow launch, then the ledger line
        ok, why = routing.admit(tasks.ledger(), None)
        if not ok:
            raise routing.ModeRefused(why)
        time.sleep(0.05)
        i = len(tasks.ledger())
        tasks._append(job(i))
        seen.append(i)

    monkeypatch.setattr(tasks, "_start", fake)

    def go():
        try:
            tasks.start(brief)
        except routing.ModeRefused as e:
            errs.append(e)
    ts = [threading.Thread(target=go) for _ in range(cap + 4)]
    [x.start() for x in ts]
    [x.join() for x in ts]
    assert len(seen) == cap and len(errs) == 4


def test_a_start_while_another_holds_the_lock_is_queued_not_a_crash(tmp_path, monkeypatch):
    """2026-12-16: `task start --again` while the keeper held the start lock died with NameError: routing."""
    import os
    from fieldkit.zero import anchor
    monkeypatch.setenv("FIELDKIT_START_LOCK_S", "0.3")
    lock = tasks.state_dir() / "tasks.start.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(json.dumps({"pid": os.getpid(), "born": anchor._born(os.getpid()), "at": time.time()}),
                    encoding="utf-8")
    monkeypatch.setattr(tasks, "_start", lambda *a, **kw: pytest.fail("started while the lock was held"))
    brief = tmp_path / "b.md"
    brief.write_text("x", encoding="utf-8")
    with pytest.raises(routing.ModeRefused) as e:
        tasks.start(brief)
    assert "stays queued" in str(e.value)


def test_a_peer_job_past_its_limit_keeps_its_record_but_not_this_computers_place():
    from fieldkit.lifecycle import tasks
    now = time.time()
    old = job(1, on="peer", at="2026-01-01 00:00:00")
    assert tasks.is_live(old, now, None) and routing.running({"T1": old}, now) == []       # no second copy, no held place
    assert len(routing.running({"T1": job(1, on="peer")}, now)) == 1


BIG = {"cores": 12, "ram_gb": 63.7, "free_gb": 44.6, "temp_c": 82.0, "hot": 90.0}      # the laptop of 2026-12-23
COOL = dict(BIG, temp_c=78.0)      # under heat_falls_from_c: the class line whole (its fall: tests/test_machine.py)


@pytest.mark.parametrize("name,m,n,word", [
    ("the laptop it was measured on: the owner's number stands", BIG, 8, ""),
    ("a 2010 laptop, 2 cores and 4 GiB", dict(BIG, cores=2, ram_gb=3.8, free_gb=2.0), 1, "carries 1 of the 8"),
    ("two cores with four threads, 4 GiB: memory decides", dict(BIG, cores=4, ram_gb=3.8, free_gb=2.0), 1, "carries 1"),
    ("four threads, 8 GiB", dict(BIG, cores=4, ram_gb=7.7, free_gb=4.0), 1, "carries 1"),
    ("eight threads, 16 GiB", dict(BIG, cores=8, ram_gb=15.8, free_gb=9.0), 3, "carries 3 of the 8"),
    ("at the owner's pause line: one at a time", dict(BIG, temp_c=90.0), 1, "90 C"),
    ("one degree under it: all of them", dict(BIG, temp_c=89.0), 8, ""),
    ("no temperature reading is not a hot machine", dict(BIG, temp_c=None), 8, ""),
    ("memory nearly gone: one at a time", dict(BIG, free_gb=1.2), 1, "1.2 GiB"),
    ("a machine that cannot be read is the smallest", {"cores": None}, 1, "could not be read"),
    ("G19.518 a modern laptop past 80 % of its processor: no new job", dict(COOL, cpu=81.0, klass="modern"), 1,
     "processor is 81 % in use and this modern-class computer may be used up to 80 %"),
    ("G19.518 under its line: all of them", dict(COOL, cpu=79.0, klass="modern"), 8, ""),
    ("G19.518 an old laptop is full at half", dict(COOL, cpu=55.0, klass="old"), 1, "this old-class computer may be used up to 50 %"),
    ("G19.518 memory past the line counts the same", dict(COOL, cpu=10.0, free_gb=10.0, klass="modern"), 1, "memory is 84 % in use"),
    ("G19.518 the same laptop at 82 C: the line has fallen", dict(BIG, cpu=73.0, klass="modern"), 1, "may be used up to 72 %"),
    ("G19.518 no reading of the processor is not a full machine", dict(BIG, cpu=None, klass="modern"), 8, ""),
    ("G19.518 a machine of no known class has no line", dict(BIG, cpu=99.0), 8, ""),
])
def test_the_place_number_is_an_upper_bound_and_the_machine_decides_under_it(name, m, n, word):
    got, why = routing.places(routing.load(), "multi", m)
    assert got == n and word in why and bool(why) == bool(word), (name, got, why)


def test_never_no_place_and_solo_or_old_data_ask_no_machine(monkeypatch):
    monkeypatch.setattr(routing, "MACHINE", lambda: 1 / 0)
    d = routing.load()
    assert routing.places(d, "solo") == (1, "")
    assert routing.places({"parallel": {"multi": 6}}, "multi") == (6, "")            # data without the bound keys
    assert routing.places(d, "multi") == (1, "this computer's cores and memory could not be read: one job at a time")
    now = time.time()
    at = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
    one = {"T0": {"id": "T0", "status": "started", "at": at, "on": "peer"}}
    hot = dict(BIG, temp_c=91.0)
    assert routing.admit({}, now=now, data=d, ch={"mode": "multi"}, window={}, machine=hot)[0]       # never none
    ok, why = routing.admit(one, now=now, data=d, ch={"mode": "multi"}, window={}, machine=hot)
    assert not ok and "1 job(s) at once" in why and "pause line 90 C" in why
    assert routing.admit(one, now=now, data=d, ch={"mode": "multi"}, window={}, machine=BIG)[0]


def test_the_real_reader_answers_what_the_bound_asks(monkeypatch):
    monkeypatch.setattr(routing, "machine_klass", lambda: "modern")       # the saved profile is tests/test_machine.py's
    m = routing.machine_now()
    assert set(m) == {"cores", "ram_gb", "free_gb", "temp_c", "hot", "cpu", "klass", "programs", "disk"} and 0 <= m["cpu"] <= 100
    assert m["programs"] >= 1                                             # G19.521: the program count is read too
    assert m["disk"] is None or 0 <= m["disk"] <= 100                     # G19.518 1d: how busy the disk is, None where not read
    assert m["cores"] >= 1 and m["ram_gb"] > m["free_gb"] > 0 and m["hot"] == 90.0
    assert routing.places(routing.load(), "multi", m)[0] >= 1


def test_the_cost_guard_itself_refuses_the_ceiling_when_the_job_model_decision_lets_it_pass(tmp_path, monkeypatch):
    """The job-model decision also refuses fable: with it out of the way the cost guard alone must refuse, before the router
    lowers the easy brief to haiku and the later check would see only haiku."""
    from fieldkit.lifecycle import jobmodel
    monkeypatch.setattr(jobmodel, "decide", lambda *a, **k: {"refused": False, "model": None, "thinking": None})
    with pytest.raises(ValueError, match="fable"):
        fake_start(tmp_path, EASY, model="fable")
