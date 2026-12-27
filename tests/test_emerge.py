"""fieldkit emerge: content-addressed stages, a model only on failure, fixes only as commits, tiers, offload, pins."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from fieldkit.autopilot import hardlines
from fieldkit.emerge import main as emerge_main
from fieldkit.emerge import recipe as R
from fieldkit.emerge import runner as E

PY = sys.executable
OK_CHECKS = [("disk", "ok", "fine")]


def git(repo, *a):
    return subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, check=True).stdout.strip()


def make_repo(d):
    d.mkdir(parents=True, exist_ok=True)
    git(d, "init", "-q", "-b", "main")
    git(d, "config", "user.email", "t@t")
    git(d, "config", "user.name", "t")
    return d


def commit_all(d, msg="c"):
    git(d, "add", "-A")
    git(d, "commit", "-q", "-m", msg)


def write(p, text):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(text.encode("utf-8"))
    return p


def copy_cmd(src, dst):
    """A stage command: copy src to dst (a 'compile')."""
    return [PY, "-c", "import os,shutil,sys; os.makedirs(os.path.dirname(sys.argv[2]), exist_ok=True); "
                      "shutil.copyfile(sys.argv[1], sys.argv[2])", str(src), str(dst)]


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_TESTCOST_DIR", str(tmp_path / "tc"))
    monkeypatch.setattr(hardlines, "STOP_FILE", tmp_path / "STOP")
    work = make_repo(tmp_path / "proj")
    write(work / "a.txt", "alpha\n")
    write(work / "b.txt", "beta\n")
    write(work / "README.md", "readme\n")
    write(work / ".gitignore", "out/\nrestored\ngated\n")
    commit_all(work)
    return tmp_path, work


def spec(work, **extra):
    s = {"name": "demo", "vars": {"w": str(work)},
         "sources": [{"id": "w", "git": "{w}", "track": "tree"}],
         "stages": [
             {"id": "one", "run": {"cmd": copy_cmd("{w}/a.txt", "{w}/out/a.bin")},
              "inputs": ["{w}/a.txt"], "outputs": ["{w}/out/a.bin"], "uses": ["inputs"], "needs": []},
             {"id": "two", "run": {"cmd": copy_cmd("{w}/b.txt", "{w}/out/b.bin")},
              "inputs": ["{w}/b.txt"], "outputs": ["{w}/out/b.bin"], "uses": ["inputs"], "needs": []},
             {"id": "pack", "run": {"cmd": [PY, "-c", "open(r'{w}/out/p.zip','w').write('packed')"]},
              "outputs": ["{w}/out/p.zip"], "uses": [], "needs": ["one", "two"]},
         ]}
    s.update(extra)
    return s


def recipe(tmp, s, source="<memory>"):
    return R.Recipe(s, source=source, state_root=tmp / "state", strict=False)


ROUNDS_MAX = 40      # no test here needs more fix attempts or log lines of one kind: past it the run never ends


class NeverEnds(BaseException):
    """Not an Exception on purpose: the run catches a fixer that crashed ("fixed nothing") and would go on looping."""


class Fixer:
    """The fake model. It ends a run that never stops: a broken retry limit must FAIL a test, not hang it (2026-12-27:
    two proof rows took the limit away, the tests looped for 855 s and the proofs run on main ended "refused")."""
    def __init__(self, action=None):
        self.prompts, self.action = [], action

    def __call__(self, prompt, cwd=None):
        self.prompts.append(prompt)
        if len(self.prompts) > ROUNDS_MAX:
            raise NeverEnds(f"the run asked for fix {len(self.prompts)}: its retry limit is gone")
        if self.action:
            self.action()


class Inbox:
    def __init__(self):
        self.items = []

    def __call__(self, title, why, command="", kind=""):
        self.items.append((title, why, command))
        return len(self.items)


# household.json as the link keeps it: devices by their host names, each with its tag (never this machine's file)
HOUSE = {"me": "vaio-host", "devices": [{"name": "vaio-host", "tag": "[VAIO-LNX]", "link": "cable"},
                                       {"name": "l15-host", "tag": "[L15-WIN]", "link": "cable"}]}


class Said:
    """What the run printed. A line about the spent fix budget said again and again is a run that never ends."""
    def __init__(self):
        self.reruns = 0

    def __call__(self, m):
        self.reruns += "one clean re-run" in m
        if self.reruns > ROUNDS_MAX:
            raise NeverEnds("the stage was re-run again and again: the once-only mark is gone")


def emerge(r, **kw):
    kw.setdefault("say", Said())
    kw.setdefault("guard", False)
    kw.setdefault("checks", OK_CHECKS)
    kw.setdefault("fixer", Fixer())
    kw.setdefault("inbox_add", Inbox())
    kw.setdefault("who", "testhost")
    kw.setdefault("merged", lambda trees, branch: False)
    kw.setdefault("merge_wait_s", 0)
    kw.setdefault("household", HOUSE)
    return E.Emerge(r, **kw)


def statuses(rep):
    return {e["id"]: e["status"] for e in rep["stages"]}


# -- the cache ----------------------------------------------------------------------------------------------------
def test_green_then_everything_cached_and_no_model(env):
    tmp, work = env
    fixer = Fixer()
    rep = emerge(recipe(tmp, spec(work)), fixer=fixer).run()
    assert rep["ok"] and statuses(rep) == {"one": "pass", "two": "pass", "pack": "pass"}
    rep2 = emerge(recipe(tmp, spec(work)), fixer=fixer).run()
    assert statuses(rep2) == {"one": "skip", "two": "skip", "pack": "skip"}
    assert rep["llm_calls"] == rep2["llm_calls"] == 0 and fixer.prompts == []
    ov = json.loads((tmp / "state" / "demo" / "overhead.json").read_text())
    assert {"job", "kind", "start", "end", "wall_s", "bare_s", "bare_parts", "ratio", "max_ratio", "level", "buckets",
            "rework", "runs", "counts", "sessions", "notes"} <= set(ov)
    assert set(ov["buckets"]) == {"bare", "rework", "tests", "tools", "llm", "owner", "idle"}
    assert ov["counts"]["owner_prompts"] == 0 and ov["counts"]["cached"] == 3
    events = [json.loads(l)["event"] for l in (tmp / "state" / "demo" / "journal.jsonl").read_text().splitlines()]
    assert events.count("build-stage-done") == 3 and "build-start" in events and "build-done" in events


def test_changed_input_rebuilds_that_stage_and_its_dependents_only(env):
    tmp, work = env
    emerge(recipe(tmp, spec(work))).run()
    write(work / "a.txt", "alpha 2\n")
    rep = emerge(recipe(tmp, spec(work))).run()
    assert statuses(rep) == {"one": "pass", "two": "skip", "pack": "pass"}


def test_a_changed_output_is_not_trusted(env):
    tmp, work = env
    emerge(recipe(tmp, spec(work))).run()
    write(work / "out" / "b.bin", "tampered\n")
    rep = emerge(recipe(tmp, spec(work))).run()
    assert statuses(rep)["two"] == "pass" and (work / "out" / "b.bin").read_text() == "beta\n"
    write(work / "out" / "b.bin", "BETA\n")             # same size, other bytes
    rep = emerge(recipe(tmp, spec(work))).run()
    assert statuses(rep)["two"] == "pass" and (work / "out" / "b.bin").read_text() == "beta\n"


def test_dependency_receipt_reuses_identical_output_and_rechecks_changed_bytes(env, monkeypatch):
    tmp, work = env
    monkeypatch.setenv("FIELDKIT_WORK_ID", "fixture-restart")
    spec_data = spec(work)
    spec_data["stages"][0]["always_run"] = True
    first = emerge(recipe(tmp, spec_data)).run()
    assert first["ok"] and first["work_id"] == "fixture-restart"
    unchanged = emerge(recipe(tmp, spec_data)).run()
    assert statuses(unchanged) == {"one": "pass", "two": "skip", "pack": "skip"}

    def produce_changed_bytes(stage):
        assert stage["id"] == "one"
        out = write(work / "out" / "a.bin", "different artifact\n")
        return True, 1.0, E.outputs_of(dict(stage, outputs=[str(out)])), ""

    runner = emerge(recipe(tmp, spec_data))
    original = runner._execute
    monkeypatch.setattr(runner, "_execute",
                        lambda stage: produce_changed_bytes(stage) if stage["id"] == "one" else original(stage))
    changed = runner.run()
    assert statuses(changed) == {"one": "pass", "two": "skip", "pack": "pass"}
    assert changed["overhead"]["work_id"] == "fixture-restart"


def test_a_stage_fix_cap_comes_from_its_recipe_not_a_global_number(env):
    tmp, work = env
    s = failing_spec(work)
    s["stages"][0]["max_fix"] = 8
    git(work, "checkout", "-q", "-b", "fix/try")
    n = [0]

    def fix():
        n[0] += 1
        write(work / f"note{n[0]}.txt", "tried\n")
        commit_all(work, f"try {n[0]}")
    fixer = Fixer(fix)
    rep = emerge(recipe(tmp, s), fixer=fixer).run()
    assert not rep["ok"] and len(fixer.prompts) == 8 and not hasattr(E, "MAX_FIXES_PER_RUN")
    assert rep["overhead"]["counts"]["fixes_by_stage"] == {"one": 8}


def test_a_declared_output_that_was_not_made_fails_closed(env):
    tmp, work = env
    s = spec(work)
    s["stages"][0]["outputs"] = ["{w}/out/never.bin"]
    inbox = Inbox()
    rep = emerge(recipe(tmp, s), allow_fix=False, inbox_add=inbox).run()
    assert not rep["ok"] and rep["stopped_at"] == "one"
    assert "declared output missing" in inbox.items[0][1]


def test_a_failed_test_stage_is_rerun_once_before_the_owner_is_asked(env):
    tmp, work = env
    s = spec(work)
    s["stages"][0]["id"] = "one"
    s["stages"][0]["tests"] = "local"
    inbox = Inbox()
    runner = emerge(recipe(tmp, s), allow_fix=False, inbox_add=inbox)
    calls = []
    runner._execute = lambda st: (calls.append(st["id"]) or (False, 1.0, [], "stalled"))
    rep = runner.run()
    assert calls.count("one") == 2 and not rep["ok"] and len(inbox.items) == 1
    assert E.is_test_stage({"id": "x", "tests": "ci"}) and not E.is_test_stage({"id": "compile"})


def test_keys_are_portable_between_machines(env, tmp_path):
    tmp, work = env
    other = make_repo(tmp_path / "elsewhere" / "deeper" / "proj")
    for n in ("a.txt", "b.txt", "README.md"):
        write(other / n, (work / n).read_text())
    commit_all(other)
    k1 = recipe(tmp, spec(work)).keys()
    k2 = R.Recipe(spec(other), state_root=tmp_path / "state2", strict=False).keys()
    assert k1 == k2
    write(other / "a.txt", "different\n")
    k3 = R.Recipe(spec(other), state_root=tmp_path / "state3", strict=False).keys()
    assert k3["one"] != k1["one"] and k3["two"] == k1["two"]


def test_the_chain_default_feeds_each_stage_the_one_before(env):
    tmp, work = env
    s = spec(work)
    for st in s["stages"]:
        st.pop("needs")
    r = recipe(tmp, s)
    assert r.needs("one") == [] and r.needs("two") == ["one"] and r.needs("pack") == ["two"]
    k = r.keys()
    write(work / "a.txt", "changed\n")
    k2 = recipe(tmp, s).keys()
    assert all(k[x] != k2[x] for x in ("one", "two", "pack"))


# -- fix on failure ---------------------------------------------------------------------------------------------
def failing_spec(work):
    """Stage `one` runs fix.py, which fails until it says ok: a fix is a commit changing fix.py."""
    write(work / "fix.py", "import sys; sys.exit(1)\n")
    commit_all(work, "broken")
    s = spec(work)
    s["stages"][0]["run"] = {"cmd": [PY, str(work / "fix.py")]}
    s["stages"][0]["outputs"] = []
    s["stages"][0]["inputs"] = ["{w}/fix.py"]
    return s


def test_a_failure_calls_one_model_run_and_a_committed_fix_resumes(env):
    tmp, work = env
    s = failing_spec(work)
    write(work / "demo.yaml", yaml.safe_dump(s))
    commit_all(work, "recipe")

    def fix():
        git(work, "checkout", "-q", "-b", "fix/emerge-demo-one")
        write(work / "fix.py", "print('ok')\n")
        commit_all(work, "fix")
    fixer = Fixer(fix)
    rep = emerge(R.Recipe(s, source=work / "demo.yaml", state_root=tmp / "state", strict=False), fixer=fixer).run()
    assert rep["ok"] and rep["llm_calls"] == 1 and len(fixer.prompts) == 1
    assert "stage one failed" in fixer.prompts[0] and "fix/emerge-demo-one" in fixer.prompts[0]
    assert rep["fixes"][0]["ok"] and statuses(rep)["one"] == "pass"
    assert statuses(rep)["two"] == "pass"


def test_an_uncommitted_fix_is_refused_and_goes_to_the_inbox(env):
    tmp, work = env
    s = failing_spec(work)
    fixer = Fixer(lambda: write(work / "fix.py", "print('hand edit')\n"))
    inbox = Inbox()
    rep = emerge(recipe(tmp, s), fixer=fixer, inbox_add=inbox).run()
    assert not rep["ok"] and rep["fixes"][0]["ok"] is False
    assert "never a hand edit" in rep["fixes"][0]["why"] and len(inbox.items) == 1
    assert "two" not in statuses(rep)


def test_a_fix_committed_on_main_is_refused(env):
    tmp, work = env
    s = failing_spec(work)

    def fix():
        write(work / "fix.py", "print('ok')\n")
        commit_all(work, "on main")
    rep = emerge(recipe(tmp, s), fixer=Fixer(fix)).run()
    assert not rep["ok"] and "committed on main" in rep["fixes"][0]["why"]


def test_a_fix_that_changes_nothing_stops_the_run(env):
    tmp, work = env
    rep = emerge(recipe(tmp, failing_spec(work)), fixer=Fixer()).run()
    assert not rep["ok"] and "committed nothing" in rep["fixes"][0]["why"]


def test_bounded_retries_then_the_inbox(env):
    tmp, work = env
    s = failing_spec(work)
    s["stages"][0]["max_fix"] = 2
    git(work, "checkout", "-q", "-b", "fix/try")
    n = [0]

    def fix():                   # a commit that does not fix it
        n[0] += 1
        write(work / f"note{n[0]}.txt", "tried\n")
        commit_all(work, f"try {n[0]}")
    fixer, inbox = Fixer(fix), Inbox()
    rep = emerge(recipe(tmp, s), fixer=fixer, inbox_add=inbox).run()
    assert not rep["ok"] and len(fixer.prompts) == 2 and rep["llm_calls"] == 2
    assert len(inbox.items) == 1 and "after 2 fix attempt(s)" in inbox.items[0][1]


def test_fix_false_goes_straight_to_the_inbox(env):
    tmp, work = env
    s = failing_spec(work)
    s["stages"][0]["fix"] = False
    fixer, inbox = Fixer(), Inbox()
    rep = emerge(recipe(tmp, s), fixer=fixer, inbox_add=inbox).run()
    assert not rep["ok"] and fixer.prompts == [] and len(inbox.items) == 1


def test_an_always_stage_runs_after_a_failure(env):
    tmp, work = env
    s = failing_spec(work)
    s["stages"][0]["fix"] = False
    s["stages"].append({"id": "restore", "always": True, "always_run": True, "uses": [], "needs": [],
                        "run": {"cmd": [PY, "-c", "open(r'%s','w').write('x')" % (work / "restored")]}})
    rep = emerge(recipe(tmp, s)).run()
    assert not rep["ok"] and (work / "restored").exists()


def test_an_advisory_failure_is_reported_and_the_run_goes_on(env):
    tmp, work = env
    s = spec(work)
    s["stages"].insert(1, {"id": "repro", "advisory": True, "uses": [], "needs": [], "run": {"cmd": [PY, "-c", "raise SystemExit(4)"]}})
    fixer = Fixer()
    rep = emerge(recipe(tmp, s), fixer=fixer).run()
    assert rep["ok"] and rep["advisories"][0]["stage"] == "repro" and fixer.prompts == []


# -- tiers and docs-only ------------------------------------------------------------------------------------------
def test_tiers_follow_the_mode(env):
    tmp, work = env
    s = spec(work)
    s["stages"].append({"id": "gate", "tier": "release", "uses": [], "needs": ["pack"],
                        "run": {"cmd": [PY, "-c", "open(r'%s','w').write('g')" % (work / "gated")]}})
    s["stages"].append({"id": "postinst", "tier": "install", "uses": [], "needs": ["pack"],
                        "run": {"cmd": [PY, "-c", "pass"]}})
    rep = emerge(recipe(tmp, s)).run()
    assert statuses(rep)["gate"] == "tier-skip" and statuses(rep)["postinst"] == "tier-skip"
    assert not (work / "gated").exists()
    rep = emerge(recipe(tmp, s), mode="install").run()
    assert statuses(rep)["postinst"] == "pass" and statuses(rep)["gate"] == "tier-skip"
    rep = emerge(recipe(tmp, s), mode="release").run()
    assert statuses(rep)["gate"] == "pass" and statuses(rep)["one"] == "skip"


def test_a_docs_only_change_runs_only_the_privacy_stages(env):
    tmp, work = env
    s = spec(work, docs_only={"source": "w"})
    for st in s["stages"]:
        st["uses"] = ["sources"]
    s["stages"].append({"id": "privacy", "privacy": True, "uses": ["sources"], "needs": [],
                        "run": {"cmd": [PY, "-c", "pass"]}})
    emerge(recipe(tmp, s)).run()
    write(work / "README.md", "only docs changed\n")
    commit_all(work, "docs")
    rep = emerge(recipe(tmp, s)).run()
    st = statuses(rep)
    assert st["privacy"] == "pass" and st["one"] == st["two"] == st["pack"] == "docs-skip"
    write(work / "a.txt", "code\n")
    rep = emerge(recipe(tmp, s)).run()
    assert statuses(rep)["one"] == "pass"


# -- offload and reproducibility -----------------------------------------------------------------------------------
class FakeOffloader:
    def __init__(self, tmp, ok=True, sha=None):
        self.tmp, self.ok, self.sha, self.sent = tmp, ok, sha, []

    def dispatch(self, recipe, stage, key):
        self.sent.append(stage["id"])
        return {"stage": stage["id"]}

    def collect(self, h):
        if not self.ok:
            return {"ok": False, "why": "the cable is down"}
        f = write(self.tmp / "received" / f"{h['stage']}.deb", "deb from the vaio\n")
        return {"ok": True, "host": "vaio", "outputs": [{"name": f.name, "sha256": R.sha256_file(f),
                                                         "bytes": f.stat().st_size, "path": str(f)}]}


def offload_spec(work):
    s = spec(work)
    s["stages"].append({"id": "deb", "platforms": ["nowhere"], "uses": ["inputs"], "inputs": ["{w}/a.txt"],
                        "needs": [], "offload": {"device": "vaio"}, "run": {"cmd": [PY, "-c", "pass"]}})
    return s


def test_a_stage_for_the_other_os_is_offloaded_first_and_its_artefacts_cached(env):
    tmp, work = env
    off = FakeOffloader(tmp)
    rep = emerge(recipe(tmp, offload_spec(work)), offloader=off).run()
    assert rep["ok"] and statuses(rep)["deb"] == "pass" and off.sent == ["deb"]
    rec = E.Store(tmp / "state" / "demo" / "cache").get("deb", recipe(tmp, offload_spec(work)).keys()["deb"])
    assert "vaio" in rec["hosts"]
    off2 = FakeOffloader(tmp)
    rep = emerge(recipe(tmp, offload_spec(work)), offloader=off2).run()
    assert statuses(rep)["deb"] == "skip" and off2.sent == []


def test_a_failed_offload_is_not_given_to_a_model(env):
    tmp, work = env
    fixer, inbox = Fixer(), Inbox()
    rep = emerge(recipe(tmp, offload_spec(work)), offloader=FakeOffloader(tmp, ok=False), fixer=fixer,
                 inbox_add=inbox).run()
    assert not rep["ok"] and fixer.prompts == [] and "cable is down" in inbox.items[0][1]


def test_a_stage_with_no_offload_for_another_os_stops(env):
    tmp, work = env
    s = spec(work)
    s["stages"].append({"id": "mac", "platforms": ["nowhere"], "uses": [], "needs": [], "run": {"cmd": [PY, "-c", "pass"]}})
    rep = emerge(recipe(tmp, s), fixer=Fixer()).run()
    assert not rep["ok"] and statuses(rep)["mac"] == "not-here"


def test_same_key_different_bytes_is_reported(tmp_path):
    st = E.Store(tmp_path)
    assert st.put("build", "k1", "laptop", [{"name": "x.exe", "sha256": "aa"}], 1) == []
    diffs = st.put("build", "k1", "vaio", [{"name": "x.exe", "sha256": "bb"}], 1)
    assert diffs and diffs[0]["laptop"] == "aa" and diffs[0]["vaio"] == "bb"
    assert st.put("build", "k1", "third", [{"name": "x.exe", "sha256": "aa"}], 1)[0]["vaio"] == "bb"


def test_compare_two_machines_exports():
    mine = {"records": [{"stage": "b", "key": "k", "hosts": {"here": [{"name": "x", "sha256": "1"}]}},
                        {"stage": "c", "key": "q", "hosts": {"here": [{"name": "y", "sha256": "2"}]}}]}
    theirs = {"records": [{"stage": "b", "key": "k", "hosts": {"vaio": [{"name": "x", "sha256": "1"}]}},
                          {"stage": "c", "key": "q", "hosts": {"vaio": [{"name": "y", "sha256": "3"}]}}]}
    res = E.compare(mine, theirs)
    assert len(res["same"]) == 1 and res["different"][0]["name"] == "y"


# -- pins and preflight ----------------------------------------------------------------------------------------------
def test_a_file_source_with_the_wrong_sha256_refuses_before_stage_one(env):
    tmp, work = env
    tar = write(work / "src.tar", "upstream bytes\n")
    s = spec(work, sources=[{"id": "tar", "path": str(tar), "sha256": "0" * 64}])
    r = recipe(tmp, s)
    rows = E.own_checks(r, "iterate", [], disk=lambda p: 10 ** 12, ram=lambda: 10 ** 11, longpath_rows=[], thermal=67)
    assert ("pin tar", "stop") == rows[0][:2] and "pinned 0000" in rows[0][2]
    rep = E.Emerge(r, say=lambda m: None, guard=False, checks=rows, inbox_add=Inbox()).run()
    assert not rep["ok"] and rep["refused"] and rep["stages"] == [] and not (work / "out").exists()


def test_an_unpinned_file_source_is_a_stop_and_the_manifest_pins_it(env):
    tmp, work = env
    tar = write(work / "src.tar", "upstream bytes\n")
    s = spec(work, sources=[{"id": "tar", "path": str(tar)}])
    rpath = write(tmp / "recipes" / "demo.yaml", yaml.safe_dump(s))
    r = R.Recipe(s, source=rpath, state_root=tmp / "state", strict=False)
    assert r.pin(s["sources"][0])[0] == "unpinned"
    assert emerge_main(["manifest", str(rpath), "--write"]) == 0
    r = R.Recipe(s, source=rpath, state_root=tmp / "state", strict=False)
    assert r.pin(r.sources[0])[0] == "ok"
    write(work / "src.tar", "someone changed it\n")
    assert r.pin(r.sources[0])[0] == "mismatch"
    assert emerge_main(["manifest", str(rpath), "--write"]) == 3      # a pin moves only by a reviewed commit


def test_git_pins_commit_and_base(env):
    tmp, work = env
    head = git(work, "rev-parse", "HEAD")
    r = recipe(tmp, spec(work))
    assert r.pin({"id": "x", "git": str(work), "commit": head})[0] == "ok"
    assert r.pin({"id": "x", "git": str(work), "commit": "deadbeef"})[0] == "mismatch"
    write(work / "ours.txt", "our patch\n")
    commit_all(work, "ours on top")
    assert r.pin({"id": "x", "git": str(work), "base": head})[0] == "ok"
    other = make_repo(tmp / "other")
    write(other / "z", "z")
    commit_all(other)
    assert r.pin({"id": "x", "git": str(work), "base": git(other, "rev-parse", "HEAD")})[0] == "mismatch"
    inner = work / "sub"
    inner.mkdir()
    assert r.pin({"id": "x", "git": str(inner)})[0] == "absent"      # a folder inside another repository


def test_a_source_fetched_by_a_stage_is_checked_right_after_it(env):
    tmp, work = env
    s = spec(work, sources=[{"id": "tar", "path": str(work / "out" / "a.bin"), "sha256": "1" * 64,
                             "fetched_by": "one"}])
    inbox, fixer = Inbox(), Fixer()
    rep = emerge(recipe(tmp, s), inbox_add=inbox, fixer=fixer).run()
    assert not rep["ok"] and rep["stopped_at"] == "one" and fixer.prompts == []


def test_preflight_disk_stop(env):
    tmp, work = env
    r = recipe(tmp, spec(work, preflight={"disk_gb": 50, "path": str(work)}))
    rows = E.own_checks(r, "iterate", [], disk=lambda p: 2 * 2 ** 30, ram=lambda: 10 ** 11, longpath_rows=[],
                        thermal=67)
    assert dict((n, st) for n, st, _ in rows)["disk"] == "stop"


def test_the_owner_stop_file_halts_between_stages(env):
    tmp, work = env
    hardlines.STOP_FILE.write_text("stop", encoding="utf-8")
    rep = emerge(recipe(tmp, spec(work))).run()
    assert not rep["ok"] and rep["stopped"] and not (work / "out").exists()


def test_unknown_overlay_key_is_an_error(env):
    tmp, work = env
    with pytest.raises(R.RecipeError):
        R.Recipe({"name": "x", "pipeline": "go-app", "stages": {"build": {"ouputs": []}}}, state_root=tmp, strict=False)
    with pytest.raises(R.RecipeError):
        R.Recipe({"name": "x", "pipeline": "go-app", "stages": {"nosuch": {}}}, state_root=tmp, strict=False)


# -- the shipped recipes ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", R.available())
def test_every_shipped_recipe_loads_and_plans(name, tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_TESTCOST_DIR", str(tmp_path / "tc"))
    raw = yaml.safe_load(R.find(name).read_text(encoding="utf-8"))
    base = R.Recipe(raw, source=R.find(name), state_root=tmp_path / "s0", strict=False)
    # every machine path pointed at an empty folder: the plan must work anywhere, fail closed on what is absent
    over = {k: str(tmp_path / "m" / k) for k, v in base.vars.items() if isinstance(v, str) and ("${" in v or R._ABS.match(v))}
    r = R.Recipe(raw, source=R.find(name), overrides=over, state_root=tmp_path / "s1", strict=False,
                 run=lambda *a, **k: subprocess.CompletedProcess(a, 0, "tool 1.0\n", ""))
    pl = E.Emerge(r, checks=OK_CHECKS, who="t").plan()
    assert len(pl["stages"]) == len(r.stages) and all(len(x["key"]) == 64 for x in pl["stages"])
    assert {x["action"] for x in pl["stages"]} <= {"run", "offload", "tier-skip", "not-here", "skip"}
    assert raw.get("baseline_minutes")


def test_the_inventory_and_the_recipes_name_each_other():
    inv = yaml.safe_load((R.HERE / "inventory.yaml").read_text(encoding="utf-8"))["projects"]
    named = set()
    for p in inv.values():
        r = p.get("recipe")
        named.update(r if isinstance(r, list) else [r] if r else [])
    assert named == set(R.available())


def test_every_inventory_project_has_a_recipe():
    # HARNESS-PLAN R6: no project without a recipe; a new repository enters the inventory with its recipe
    inv = yaml.safe_load((R.HERE / "inventory.yaml").read_text(encoding="utf-8"))["projects"]
    assert [n for n, p in inv.items() if not p.get("recipe")] == []


def test_an_offloaded_stage_names_a_device_and_a_mandate_project_and_runs_itself_there():
    # an offload is a run job of this same recipe and stage on the other machine: a wrong recipe name, stage id or
    # project in the argv sends a job that builds something else, or nothing
    owner = yaml.safe_load((R.HERE.parent / "mandate" / "owner-wide.yaml").read_text(encoding="utf-8"))
    seen = 0
    for name in R.available():
        stages = yaml.safe_load(R.find(name).read_text(encoding="utf-8")).get("stages") or []
        if isinstance(stages, dict):          # a pipeline's overlay: {stage id: fields}
            stages = [dict(v or {}, id=k) for k, v in stages.items()]
        for s in stages:
            if not s.get("offload"):
                continue
            o, seen = s["offload"], seen + 1
            assert o.get("device") and o.get("tree"), (name, s["id"])
            assert o["project"] in owner["repos"], (name, s["id"], o["project"])
            assert o["argv"][:5] == ["emerge", "run", name, "--only", s["id"]], (name, s["id"], o["argv"])
            assert "--local" in o["argv"], (name, s["id"])
    assert seen >= 3


def _offloads():
    for name in R.available():
        stages = yaml.safe_load(R.find(name).read_text(encoding="utf-8")).get("stages") or []
        if isinstance(stages, dict):
            stages = [dict(v or {}, id=k) for k, v in stages.items()]
        for s in stages:
            if s.get("offload"):
                yield name, s


def test_every_offload_stage_of_every_recipe_resolves_to_a_household_cable_device():
    # R6 + C1: recipes say l15 / vaio, household.json says the host names; both must mean one household device,
    # reached over the cable, and the link must be handed the household.json name
    from fieldkit.peers import household as hh
    plan, seen = hh.load(), set()
    for name, s in _offloads():
        row = hh.resolve(s["offload"]["device"], plan)
        assert row["path"] == "cable", (name, s["id"], row["tag"])
        r, link_name, why = E.offload_target(s["offload"]["device"], HOUSE)
        assert link_name == {"[L15-WIN]": "l15-host", "[VAIO-LNX]": "vaio-host"}[row["tag"]] and why == "", (name, s)
        seen.add((name, row["id"]))
    assert {("gorilla-portable-network-hub", "l15"), ("windows-11-tweaks", "l15"), ("firefox-debian", "vaio"),
            ("debian-kernel", "vaio")} <= seen


def test_every_name_of_a_device_resolves_to_its_one_id_and_an_unknown_name_is_refused():
    from fieldkit.peers import household as hh
    for n in ("l15", "L15", "[L15-WIN]", "thinkpad"):
        assert hh.resolve(n)["id"] == "l15"
    assert hh.resolve("l15-host", h=HOUSE)["id"] == "l15" and hh.resolve("vaio-host", h=HOUSE)["id"] == "vaio"
    for n in ("pigeon", "", None, "l15-host"):        # a host name means nothing without household.json
        with pytest.raises(ValueError, match="unknown device"):
            hh.resolve(n)


def test_a_recipe_offloading_to_an_unknown_device_is_refused(env):
    tmp, work = env
    s = offload_spec(work)
    s["stages"][-1]["offload"]["device"] = "pigeon"
    with pytest.raises(R.RecipeError, match="unknown device 'pigeon'"):
        recipe(tmp, s)


def test_the_plan_names_the_resolved_device_and_the_link_is_handed_its_household_name(env, monkeypatch):
    tmp, work = env
    s = offload_spec(work)
    s["stages"][-1]["offload"].update(device="l15", tree=str(work), argv=["x"])
    rows = {r["id"]: r for r in emerge(recipe(tmp, s)).plan()["stages"]}
    assert rows["deb"]["action"] == "offload" and rows["deb"]["why"].startswith("to l15 [L15-WIN] = l15-host")
    from fieldkit import orchestrate_work as ow
    sent = []
    monkeypatch.setattr(ow, "send", lambda kind, device, *a, **k: sent.append(device) or ("j1", "sent", {}))
    r = recipe(tmp, s)
    assert E.LinkOffloader(HOUSE).dispatch(r, r.by_id["deb"], "k")["ok"] and sent == ["l15-host"]
    h = E.LinkOffloader({"me": "vaio-host", "devices": []}).dispatch(r, r.by_id["deb"], "k")
    assert not h["ok"] and "[L15-WIN]" in h["why"] and sent == ["l15-host"]
    s["stages"][-1]["offload"]["device"] = "air"           # SSH only: never handed to the cable
    r = recipe(tmp, s)
    h = E.LinkOffloader(HOUSE).dispatch(r, r.by_id["deb"], "k")
    assert not h["ok"] and "never the cable" in h["why"] and sent == ["l15-host"]


def test_a_recipes_mandate_entry_is_the_inventory_project_that_lists_it():
    # config.mandate keys the build to one repository's mandate entry: it must be the inventory project naming this
    # recipe, and a repository of the owner-wide mandate (a typo there silently keys the build to "none")
    inv = yaml.safe_load((R.HERE / "inventory.yaml").read_text(encoding="utf-8"))["projects"]
    owner = yaml.safe_load((R.HERE.parent / "mandate" / "owner-wide.yaml").read_text(encoding="utf-8"))
    repos = set(owner["repos"])
    for name in R.available():
        m = (yaml.safe_load(R.find(name).read_text(encoding="utf-8")).get("config") or {}).get("mandate")
        if not m:
            continue
        r = inv[m]["recipe"]
        assert name in (r if isinstance(r, list) else [r]), (name, m)
        assert m in repos, (name, m)


def test_firefox_tiers_match_the_audit(tmp_path):
    r = R.Recipe(yaml.safe_load(R.find("firefox-windows").read_text(encoding="utf-8")), state_root=tmp_path,
                 strict=False)
    tier = {s["id"]: s.get("tier", "every") for s in r.stages}
    assert tier["leak-gate"] == "release" and tier["package-checks"] == tier["post-install"] == "install"
    assert r.by_id["leak-gate"].get("fix") is False


def test_cli_lists_and_routes():
    from fieldkit import cli
    assert emerge_main(["list"]) == 0
    assert cli.main(["emerge", "list"]) == 0
    assert emerge_main(["plan"]) == 2


def test_a_run_aborts_when_another_writer_moves_the_checkout(env):
    """Owner order 2026-10-29: a session branched and committed in the checkout a release emerge was running in."""
    tmp, work = env
    s = spec(work)
    s["stages"][0]["run"] = {"cmd": [PY, "-c",
        "import os,shutil,subprocess; os.makedirs(r'%s/out',exist_ok=True); shutil.copyfile(r'%s/a.txt',r'%s/out/a.bin'); g=lambda *a: subprocess.run(['git','-C',r'%s',*a],check=True); "
        "g('checkout','-q','-b','intruder'); g('commit','-q','--allow-empty','-m','x')" % (work, work, work, work)]}
    rep = emerge(recipe(tmp, s)).run()
    assert not rep["ok"] and "checkout moved" in rep["refused"] and "intruder" in rep["refused"]
    assert [e["id"] for e in rep["stages"] if e.get("status") == "pass"] == ["one"]
    assert next(e for e in rep["stages"] if e["id"] == "two")["status"] == "aborted"


def test_an_unmoved_checkout_does_not_abort_the_run(env):
    tmp, work = env
    assert emerge(recipe(tmp, spec(work))).run()["ok"]


def test_a_branch_switch_with_the_same_head_is_a_move_too(env):
    tmp, work = env
    s = spec(work)
    s["stages"][0]["run"] = {"cmd": [PY, "-c",
        "import os,shutil,subprocess; os.makedirs(r'%s/out',exist_ok=True); shutil.copyfile(r'%s/a.txt',r'%s/out/a.bin'); "
        "subprocess.run(['git','-C',r'%s','checkout','-q','-b','sibling'],check=True)" % (work, work, work, work)]}
    rep = emerge(recipe(tmp, s)).run()
    assert not rep["ok"] and "sibling" in rep["refused"]


def test_a_fix_committed_in_the_repo_holding_the_config_is_seen(env):
    """2026-11-09: firefox-windows' fix landed in the harness checkout, which is neither the recipe's repo nor a git
    source; the runner judged it "committed nothing". Repos holding the config files and patch dir are watched."""
    tmp, work = env
    harness = make_repo(tmp / "harness")
    write(harness / "fix.py", "import sys; sys.exit(1)\n")
    write(harness / "cfg.txt", "c\n")
    commit_all(harness, "broken")
    s = spec(work)
    s["stages"][0]["run"] = {"cmd": [PY, str(harness / "fix.py")]}
    s["stages"][0]["outputs"] = []
    s["config"] = {"files": [str(harness / "cfg.txt")]}
    assert str(harness.resolve()) in [str(Path(x).resolve()) for x in E.fix_repos(recipe(tmp, s))]

    def fix():
        git(harness, "checkout", "-q", "-b", "fix/emerge-demo-one")
        write(harness / "fix.py", "print('ok')\n")
        commit_all(harness, "fix")
    rep = emerge(recipe(tmp, s), fixer=Fixer(fix)).run()
    assert rep["fixes"][0]["ok"], rep["fixes"][0]["why"]


def _side_fix(work, tmp, name="wt-side"):
    """A fake model that commits in a side worktree it makes itself (the 2026-11-10 failure)."""
    side = tmp / name

    def fix():
        git(work, "worktree", "add", "-q", "-b", "fix/side", str(side))
        write(side / "fix.py", "print('ok')\n")
        commit_all(side, "side fix")
    return side, fix


def test_a_fix_committed_in_a_side_worktree_is_named_and_not_called_nothing(env):
    tmp, work = env
    s = failing_spec(work)
    write(work / 'demo.yaml', yaml.safe_dump(s))
    commit_all(work, 'recipe')
    side, fix = _side_fix(work, tmp)
    rep = emerge(R.Recipe(s, source=work / 'demo.yaml', state_root=tmp / 'state', strict=False), fixer=Fixer(fix)).run()
    why = rep["fixes"][0]["why"]
    assert "committed nothing" not in why and str(side) in why and "fix/side" in why
    sha = git(side, "rev-parse", "HEAD").strip()
    assert sha[:10] in why


def test_a_side_fix_is_cherry_picked_when_the_build_tree_is_on_a_branch(env):
    tmp, work = env
    git(work, "checkout", "-q", "-b", "build")
    s = failing_spec(work)
    write(work / 'demo.yaml', yaml.safe_dump(s))
    commit_all(work, 'recipe')
    side, fix = _side_fix(work, tmp, "wt-side2")
    rep = emerge(R.Recipe(s, source=work / 'demo.yaml', state_root=tmp / 'state', strict=False), fixer=Fixer(fix)).run()
    assert rep["fixes"][0]["ok"], rep["fixes"][0]["why"]
    assert "cherry-picked onto build" in rep["fixes"][0]["why"]
    assert "print('ok')" in (work / "fix.py").read_text() and statuses(rep)["one"] == "pass"


def test_a_side_fix_that_conflicts_is_aborted_and_the_tree_untouched(env):
    tmp, work = env
    git(work, "checkout", "-q", "-b", "build")
    write(work / "f.txt", "base\n")
    commit_all(work, "base")
    git(work, "checkout", "-q", "-b", "side")
    write(work / "f.txt", "side\n")
    commit_all(work, "side")
    sha = git(work, "rev-parse", "HEAD").strip()
    git(work, "checkout", "-q", "build")
    write(work / "f.txt", "other\n")
    commit_all(work, "other")
    head = git(work, "rev-parse", "HEAD").strip()
    ok, why = E.bring_in(str(work), [{"sha": sha}])
    assert not ok and "does not apply cleanly" in why
    assert git(work, "status", "--porcelain").strip() == "" and git(work, "rev-parse", "HEAD").strip() == head


def test_a_side_fix_is_never_put_on_main(env):
    tmp, work = env
    ok, why = E.bring_in(str(work), [{"sha": "x"}])
    assert not ok and "never put on main" in why


def test_a_fix_in_another_repository_is_named_with_its_path(env):
    tmp, work = env
    other = make_repo(tmp / "other-repo")
    write(other / "x.txt", "x\n")
    commit_all(other, "seed")
    s = failing_spec(work)
    write(work / 'demo.yaml', yaml.safe_dump(s))
    commit_all(work, 'recipe')
    s["stages"][0]["run"] = {"cmd": [PY, "-c", f"import sys; print('compare against {other}/x.txt'); sys.exit(1)"]}

    def fix():
        git(other, "checkout", "-q", "-b", "fix/o")
        write(other / "x.txt", "y\n")
        commit_all(other, "fix other")
    rep = emerge(R.Recipe(s, source=work / 'demo.yaml', state_root=tmp / 'state', strict=False), fixer=Fixer(fix)).run()
    why = rep["fixes"][0]["why"]
    assert not rep["fixes"][0]["ok"] and "another repository" in why and str(other) in why


def _detached_tree(tmp):
    """A port work tree: its own repository on a detached HEAD, no branch (firefox-160, 2026-11-11)."""
    tree = make_repo(tmp / "port-tree")
    write(tree / "moz.build", "LOCAL_INCLUDES += ['/third_party/gone']\n")
    commit_all(tree, "pristine")
    git(tree, "checkout", "-q", "--detach")
    git(tree, "branch", "-q", "-D", "main")
    return tree


def test_a_fix_committed_on_a_detached_build_tree_named_by_the_log_is_accepted(env):
    tmp, work = env
    tree = _detached_tree(tmp)
    s = failing_spec(work)
    s["stages"][0]["run"] = {"cmd": [PY, "-c", f"import sys; print('error in {tree.as_posix()}/moz.build'); "
                                     f"sys.exit(0 if 'gone' not in open(r'{tree}/moz.build').read() else 1)"]}
    write(work / 'demo.yaml', yaml.safe_dump(s))
    commit_all(work, 'recipe')

    def fix():
        write(tree / "moz.build", "# excised\n")
        commit_all(tree, "checkpoint: excise gone")
    rep = emerge(R.Recipe(s, source=work / 'demo.yaml', state_root=tmp / 'state', strict=False), fixer=Fixer(fix)).run()
    why = rep["fixes"][0]["why"]
    assert rep["fixes"][0]["ok"], why
    assert "committed in the build tree" in why and str(tree) in why and "checkpoint: excise gone" in why
    assert statuses(rep)["one"] == "pass"


def test_a_detached_build_tree_reset_backwards_is_not_a_fix(env):
    tmp, work = env
    tree = _detached_tree(tmp)
    write(tree / "x.txt", "x\n")
    commit_all(tree, "second")
    before = E.detached_heads([str(tree)])
    git(tree, "checkout", "-q", "--detach", "HEAD~1")
    assert E.moved_detached(before) == []
    git(tree, "checkout", "-q", "--detach", before[str(tree)])
    write(tree / "y.txt", "y\n")
    commit_all(tree, "third")
    assert [c["subject"] for c in E.moved_detached(before)] == ["third"]


def test_a_sibling_jobs_wip_ref_and_main_moving_are_not_a_fix(env):
    """Refs are shared by every worktree: another job's wip/ snapshot and main fast-forwarded by a merged pull request
    while the fix ran were refused as 'landed in another repository' (2026-11-11)."""
    tmp, work = env
    s = failing_spec(work)
    write(work / 'demo.yaml', yaml.safe_dump(s))
    commit_all(work, 'recipe')
    git(work, "checkout", "-q", "-b", "build")

    def not_a_fix():
        git(work, "branch", "-q", "wip/T-other-work", "main")
        git(work, "checkout", "-q", "wip/T-other-work")
        write(work / "other.txt", "o\n")
        commit_all(work, "wip T-other")
        git(work, "checkout", "-q", "main")
        write(work / "merged.txt", "m\n")
        commit_all(work, "Merge pull request #1")
        git(work, "checkout", "-q", "build")
    rep = emerge(R.Recipe(s, source=work / 'demo.yaml', state_root=tmp / 'state', strict=False),
                 fixer=Fixer(not_a_fix)).run()
    why = rep["fixes"][0]["why"]
    assert not rep["fixes"][0]["ok"] and why == "the fix run committed nothing", why


def test_the_fix_brief_names_the_build_tree_and_refuses_side_worktrees(env):
    tmp, work = env
    fixer = Fixer()
    sp = failing_spec(work)
    write(work / 'demo.yaml', yaml.safe_dump(sp))
    commit_all(work, 'recipe')
    emerge(R.Recipe(sp, source=work / 'demo.yaml', state_root=tmp / 'state', strict=False), fixer=fixer).run()
    assert "never make a side worktree" in fixer.prompts[0] and str(work) in fixer.prompts[0]


# -- failure checks scan the recipe's source tree, never the process cwd (2026-11-14) --------------------------------
ROLL = "curl https://github.com/x/y/releases/download/latest/z.tgz\n"


def test_failure_checks_scan_the_source_not_the_cwd(env, monkeypatch):
    tmp, work = env
    other = tmp / "elsewhere"
    write(other / "state" / "meters.json", '{"u": "%s"}' % ROLL.strip())    # planted in dir A (the cwd)
    write(work / "docs" / "install.md", ROLL)                                # planted in dir B (the source)
    monkeypatch.chdir(other)
    em = emerge(recipe(tmp, failing_spec(work)))
    passed, _secs, _outs, tail = em._execute({"id": "one"})
    assert not passed
    assert "install.md" in tail and "rolling tag" in tail
    assert "meters.json" not in tail and "elsewhere" not in tail


def test_check_findings_come_after_the_real_error_and_are_capped(env, monkeypatch):
    tmp, work = env
    for i in range(25):
        write(work / "docs" / f"r{i}.md", ROLL)
    monkeypatch.chdir(tmp)
    sp = failing_spec(work)
    write(work / "fix.py", "import sys; print('REAL ERROR'); sys.exit(1)\n")
    em = emerge(recipe(tmp, sp))
    passed, _s, _o, tail = em._execute({"id": "one"})
    assert "REAL ERROR" in tail.splitlines()[0] or "REAL ERROR" in tail.split("rolling tag")[0]
    rows = tail.splitlines()
    first = next(i for i, l in enumerate(rows) if "rolling tag" in l)
    assert not passed and first > 0
    assert 0 < sum("rolling tag" in l for l in rows) < E.CHECK_LINES_MAX + 1
    assert "more check findings not shown" in tail


def test_rolling_url_without_a_root_scans_nothing(tmp_path, monkeypatch):
    from fieldkit.build import failure_checks as fc
    write(tmp_path / "a.md", ROLL)
    monkeypatch.chdir(tmp_path)
    assert fc.rolling_url({}) == []
    assert fc.rolling_url({"root": str(tmp_path)})


def test_a_fix_to_a_python_file_is_not_hidden_by_a_stale_pyc(tmp_path):
    """CI 2026-11-15 (PR 490): the fix (`a - b` -> `a + b`, same size) landed in the same second as the failing run,
    so the re-run imported the stale .pyc, failed again, and the second fix "committed nothing" -> inbox. The fixer
    here keeps the old mtime: the same second on any machine, however fast."""
    w = make_repo(tmp_path / "w")
    write(w / "calc.py", "def add(a, b):\n    return a - b\n")
    write(w / "check.py", "import sys; sys.path.insert(0, sys.argv[1]); import calc\n"
                          "sys.exit(0 if calc.add(2, 3) == 5 else 1)\n")
    write(w / ".gitignore", "__pycache__/\n")
    commit_all(w)
    s = {"name": "pyc", "vars": {"w": str(w)}, "sources": [{"id": "w", "git": "{w}", "track": "tree"}],
         "stages": [{"id": "test", "tests": "ci", "run": {"cmd": [PY, "{w}/check.py", "{w}"]}, "inputs": ["{w}/calc.py"],
                     "outputs": [], "uses": ["inputs"], "needs": []}]}

    def same_second():
        src = w / "calc.py"
        st = src.stat()
        git(w, "checkout", "-q", "-B", "fix/pyc")
        write(src, "def add(a, b):\n    return a + b\n")
        commit_all(w, "fix")                     # commit first: git's stat cache would skip a file whose mtime is back
        os.utime(src, ns=(st.st_atime_ns, st.st_mtime_ns))

    inbox = Inbox()
    rep = emerge(recipe(tmp_path, s), fixer=Fixer(same_second), inbox_add=inbox).run()
    assert list((w / "__pycache__").glob("calc.*.pyc")), "the failing run wrote no .pyc: the test proves nothing"
    assert rep["ok"] and len(rep["fixes"]) == 1, (rep["fixes"], statuses(rep))
    assert E.refresh_bytecode({str(w): {"head": git(w, "rev-parse", "HEAD")}}, [str(w)]) == []


def test_exe_auto_is_the_suffix_of_this_system_and_var_still_wins(env):
    tmp, work = env
    s = spec(work)
    s["vars"] = {**s["vars"], "exe": "auto"}
    assert recipe(tmp, s).vars["exe"] == (".exe" if sys.platform == "win32" else "")
    assert R.Recipe(s, state_root=tmp / "state2", strict=False, overrides={"exe": ".bin"}).vars["exe"] == ".bin"


def live_run(tmp, monkeypatch, action=None):
    """A failing recipe that lives in the installed copy, whose repair branch name is already taken by an old branch."""
    monkeypatch.setenv("FIELDKIT_SCRATCH_ROOT", str(tmp / "scratch"))
    live = make_repo(tmp / "Fieldkit-installed")
    write(live / ".gitignore", "out/\n")
    s = failing_spec(live)
    write(live / "demo.yaml", yaml.safe_dump(s))
    commit_all(live, "recipe")
    git(live, "branch", "fix/emerge-demo-one")
    fixer = Fixer(action and (lambda: action(live, tmp / "scratch" / "wt-fix-emerge-demo-one-2")))
    rep = emerge(R.Recipe(s, source=live / "demo.yaml", state_root=tmp / "state", strict=False), fixer=fixer).run()
    return live, rep, fixer


def test_a_repair_of_the_live_copy_works_in_its_own_worktree_on_a_new_branch(env, monkeypatch):
    """2026-12-20: the repair was told to commit in the live copy, on a name that existed 5,639 commits behind main."""
    def fix(live, tree):
        write(tree / "fix.py", "print('ok')\n")
        commit_all(tree, "fix")
    live, rep, fixer = live_run(env[0], monkeypatch, fix)
    assert "Work ONLY in" in fixer.prompts[0] and "fix/emerge-demo-one-2" in fixer.prompts[0]
    assert "already open there" not in fixer.prompts[0]
    assert rep["fixes"][0]["ok"] and rep["repair"] == "fix/emerge-demo-one-2" and not rep["ok"] and rep["llm_calls"] == 1
    assert "sys.exit(1)" in (live / "fix.py").read_text(encoding="utf-8"), "the live copy gets it through main"
    assert (live / ".git" / "HEAD").read_text(encoding="utf-8").strip() == "ref: refs/heads/main"


def test_a_repair_that_moves_the_live_copy_is_refused(env, monkeypatch):
    live, rep, _ = live_run(env[0], monkeypatch, lambda live, tree: git(live, "checkout", "-q", "-b", "fix/other"))
    assert not rep["fixes"][0]["ok"] and "LIVE copy" in rep["fixes"][0]["why"]


@pytest.mark.parametrize("path", sorted((Path(__file__).resolve().parents[1] / "fieldkit/emerge/recipes").glob("*.yaml")),
                         ids=lambda p: p.stem)
def test_no_project_is_ever_told_to_repair_inside_the_live_copy(path):
    """OpenCode, Firefox, the kernel: one runner, one rule, every recipe."""
    from types import SimpleNamespace
    from fieldkit.emerge import runner
    r = SimpleNamespace(name=path.stem, source=path, by_id={"x": {"run": {}}})
    p = runner.fix_prompt(r, "x", "k" * 20, 1, 2, "log", ["C:/scratch/wt"], "fix/b", {"C:/a/Fieldkit-installed": "C:/scratch/wt"})
    assert "Work ONLY in C:/scratch/wt" in p and "never edit, check out, commit" in p and "already open there" not in p


def test_g19_292_a_spent_fix_budget_reruns_the_stage_once_before_the_inbox(env):
    tmp, work = env
    s = failing_spec(work)
    s["stages"][0]["max_fix"] = 1
    git(work, "checkout", "-q", "-b", "fix/try")
    runs = [0]

    def fix():
        write(work / "note.txt", "tried\n")
        commit_all(work, "try")
    inbox = Inbox()
    r = emerge(recipe(tmp, s), fixer=Fixer(fix), inbox_add=inbox)
    original = r._execute

    def counted(stage):
        runs[0] += 1
        return original(stage)
    r._execute = counted
    rep = r.run()
    # run 1 fails, one fix, run 2 fails (budget spent), ONE clean re-run (run 3) fails, only then the inbox
    assert not rep["ok"] and runs[0] == 3 and len(inbox.items) == 1


def test_g19_293_the_runner_reruns_the_stage_after_the_repair_merged(env, monkeypatch):
    """W140: a repair on a side branch is followed to its merge; the stage then runs again in the same call."""
    def fix(live, tree):
        write(tree / "fix.py", "print(1)\n")
        commit_all(tree, "fix")
    monkeypatch.setenv("FIELDKIT_SCRATCH_ROOT", str(env[0] / "scratch"))
    live = make_repo(env[0] / "Fieldkit-installed")
    write(live / ".gitignore", "out/\n")
    s = failing_spec(live)
    write(live / "demo.yaml", yaml.safe_dump(s))
    commit_all(live, "recipe")
    asked = []
    fixer = Fixer(lambda: fix(live, env[0] / "scratch" / "wt-fix-emerge-demo-one"))
    rep = emerge(R.Recipe(s, source=live / "demo.yaml", state_root=env[0] / "state", strict=False), fixer=fixer,
                 merged=lambda t, b: asked.append(b) or True).run()
    assert asked, "the runner asked whether the repair merged"
    assert rep["llm_calls"] >= 2 and "repair" not in rep, "the stage ran again after the merge"


def test_g19_293_a_wait_for_the_merge_ends_only_the_waiter():
    now = [0]
    run = E.Emerge.__new__(E.Emerge)
    run.clock, run.merge_wait_s = lambda: now[0], 300
    run.sleep = lambda n: now.__setitem__(0, now[0] + n)
    run.merged = lambda t, b: False
    assert run._wait_merged(["x"], "b") is False and now[0] >= 300
    seen = iter([False, False, True])
    run.merged = lambda t, b: next(seen)
    assert run._wait_merged(["x"], "b") is True
