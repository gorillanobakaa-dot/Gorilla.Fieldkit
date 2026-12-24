# Version: 1.0.0 · updated 26-10-23-16-17
"""fieldkit ship commit: the commit loop (2026-10-23: five attempts for one change, each diagnosed by hand). Known hook
refusals are fixed and tried again; the same one twice, or an unknown one, stops; never --no-verify."""
import subprocess

from fieldkit.method import shipcommit as C

PRIVACY = "pre-commit: privacy findings in files git would publish - commit refused\ntests/x.py\n   line 4   email   (shortened)\n"
PLATFORM = "pre-commit: tests failed - commit refused\ntests/test_platform_gate.py::test_index\n"
TESTS = ("pre-commit: tests failed - commit refused (python -m pytest to see why)\n"
         "tests/test_videokit.py::test_doctor_reports_and_passes_here tests/test_buildh_decision.py::test_plain\n")


def test_the_classes_read_from_what_the_hook_prints():
    assert C.classify("pre-commit: COULD NOT RUN THE TESTS - no interpreter with pytest - commit refused")[0] == "no-pytest"
    assert C.classify("pre-commit: a new module could not be put in a documentation group - commit refused")[0] == "docs-group"
    cls, shown = C.classify(PRIVACY)
    assert cls == "privacy" and any("line 4" in s for s in shown)
    assert C.classify("pre-commit: tests failed - commit refused\ntests/test_platform_gate.py::test_index\n")[0] == \
        "platform-index"
    cls, failed = C.classify(TESTS)
    assert cls == "test-failure" and failed == ["tests/test_videokit.py::test_doctor_reports_and_passes_here",
                                             "tests/test_buildh_decision.py::test_plain"]


class Git:
    """git commit answered by a script of hook outputs; everything else runs for real."""

    def __init__(self, outputs):
        self.outputs, self.commits, self.envs, self.cmds = list(outputs), 0, [], []

    def __call__(self, cmd, **kw):
        self.cmds.append(" ".join(map(str, cmd)))
        if cmd[:1] == ["git"] and "commit" in cmd:
            self.commits += 1
            self.envs.append(dict(kw.get("env") or {}))
            out = self.outputs.pop(0)
            return subprocess.CompletedProcess(cmd, 0 if out == "ok" else 1, out if out != "ok" else "", "")
        if cmd[:1] == ["git"]:
            return subprocess.run(cmd, **{k: v for k, v in kw.items() if k != "env"})
        return subprocess.CompletedProcess(cmd, 0, "", "")             # pytest alone, platform_gate: pass


def _repo(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path / "r")], check=True)
    msg = tmp_path / "msg.txt"
    msg.write_text("a change\n")
    return tmp_path / "r", msg


def test_a_known_refusal_is_fixed_and_tried_again(tmp_path):
    repo, msg = _repo(tmp_path)
    g = Git([PLATFORM, "ok"])
    r = C.commit(repo, msg, run=g, env={"PATH": "/usr/bin"})
    assert r["ok"] and g.commits == 2 and r["attempts"][0]["class"] == "platform-index"
    assert not any(" -m pytest" in c for c in g.cmds)               # G19.83: no second run (the CI temp folder is named pytest-of-...)
    assert (repo / "state" / "ship-commit" / "attempts.jsonl").is_file()


def test_the_same_refusal_twice_stops_never_a_third_try(tmp_path):
    repo, msg = _repo(tmp_path)
    g = Git([PLATFORM, PLATFORM, "ok"])
    r = C.commit(repo, msg, run=g, env={"PATH": "/usr/bin"})
    assert not r["ok"] and g.commits == 2 and "again after its fix" in r["stopped"]


def test_privacy_and_real_failures_are_reported_not_fixed(tmp_path):
    repo, msg = _repo(tmp_path)
    g = Git([PRIVACY])
    r = C.commit(repo, msg, run=g, env={"PATH": "/usr/bin"})
    assert not r["ok"] and g.commits == 1 and r["stopped"].startswith("privacy")
    assert "--no-verify" not in str(g.envs) and all("--no-verify" not in a for a in ["commit"])
    text = "\n".join(C.lines(r))
    assert "NOT COMMITTED" in text and "line 4" in text and "whole output" in text


def test_never_no_verify(tmp_path):
    repo, msg = _repo(tmp_path)
    seen = []

    def run(cmd, **kw):
        seen.append(cmd)
        return Git(["ok"])(cmd, **kw)
    C.commit(repo, msg, run=run, env={"PATH": "/usr/bin"})
    assert not any("--no-verify" in c or "-n" in c for c in seen if "commit" in c)


def test_a_stale_index_lock_stops_the_commit_and_the_push(tmp_path, monkeypatch):
    from fieldkit.buildh import preflight
    from fieldkit.method import ship
    repo, msg = _repo(tmp_path)
    lock = repo / ".git" / "index.lock"
    lock.write_text("")
    monkeypatch.setattr(preflight, "_running", lambda image: [])
    r = C.commit(repo, msg, run=Git([]), env={"PATH": "/usr/bin"})
    assert not r["ok"] and "fieldkit size recycle" in r["stopped"] and lock.exists()
    assert ship.push(repo)["state"] == "stale-lock"
    monkeypatch.setattr(preflight, "_running", lambda image: [123])      # a live git owns it
    assert ship.stale_lock(repo) == ""


def test_a_message_text_gets_its_own_unique_file_and_a_shared_scratch_name_is_flagged(tmp_path):
    """G11.45: two sessions wrote C:/fk-scratch/msg.txt together and one commit got the other's message."""
    repo, _ = _repo(tmp_path)
    one, two = C.message_file_for(repo, "first"), C.message_file_for(repo, "second\n")
    assert one != two
    assert open(one, encoding="utf-8").read() == "first\n" and open(two, encoding="utf-8").read() == "second\n"
    assert C.flat_scratch_name("C:/fk-scratch/msg.txt") and C.flat_scratch_name("C:\\fk-scratch\\msg.txt")
    assert not C.flat_scratch_name("C:/fk-scratch/wt-job-1/msg.txt") and not C.flat_scratch_name(one)
    g = Git(["ok"])
    r = C.commit(repo, "C:/fk-scratch/msg.txt", run=g, env={"PATH": "/usr/bin"})
    assert r["ok"] and r["warning"] == C.SHARED_WARNING
    assert "warning" not in C.commit(repo, one, run=Git(["ok"]), env={"PATH": "/usr/bin"})
