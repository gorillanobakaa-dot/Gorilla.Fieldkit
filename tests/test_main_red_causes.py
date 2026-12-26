"""P23: every cause of a red main is a library entry and a gate (owner order 2026-12-13).

Main was red 01:05-08:45 on 2026-12-13 from five causes; the review said 23 of 33 CI failures of the week came back
although a gate existed. Each cause below has its log line named by `fieldkit triage`, and where the cause was only an
end-to-end run, a seconds-long check that fails on it."""
import ast
import json
import re
import subprocess
from pathlib import Path

import pytest

from fieldkit import proc as fkproc
from fieldkit.build import triage
from fieldkit.desk import finder, findlist
from fieldkit.method import lessons, mainfix

ROOT = Path(__file__).resolve().parents[1]
E2E = ROOT / ".github" / "e2e"

# the red log line of each cause -> the signature that must name it
LOG_LINES = {
    "ci-rationale-card-rules": "E   AssertionError: fieldkit/desk/rationale/ci.yaml: how_it_works has 4 sentences (3 at most)",
    "ci-e2e-script-shadows-stdlib": "AssertionError: rename these, they shadow the standard library: ['e2e/queue.py']",
    "ci-e2e-verdict-words": "AssertionError: BUSY: every Windows runner is in use, 30 jobs wait",
    "ci-row-of-a-closed-plan-refused": "E           fieldkit.lifecycle.tasks.BriefRefused: plan id G15.4 is not a row of the master plan (docs/plan/rows; `fk master` lists them)",
    "ci-counsel-lint-name": "AssertionError: a new rung-picking function outside lifecycle/counsel.py: ['fieldkit/zero/pace.py: rungs']",
    "ci-hook-room-yaml": "AssertionError: the room step loaded the YAML parser",
    "ci-bench-ram": "AssertionError: ('a small model can be tried on this computer', {'trial': 1}, 3.1)",
    "ci-flaky-program-ends-between-two-looks": "FAILED tests/test_sweep_reaps.py::test_a_program_the_command_started_is_stopped_by_its_process_id - psutil.NoSuchProcess: process no longer exists (pid=9880)",
    "ci-flaky-who-agent-race": "FAILED tests/test_who.py::test_a_live_fake_server_child_names_the_session_that_called_it",
    "ci-flaky-reused-pid": "FAILED tests/test_checkout_hold.py::test_a_live_hold_names_the_run_a_dead_one_is_stale_and_release_clears_it",
    "ci-e2e-find": "Run python .github/e2e/fieldkit_find.py\nAssertionError: ('my computer gets too hot', 'tool:thermal-monitor', [])",
}


@pytest.mark.parametrize("sig,line", sorted(LOG_LINES.items()))
def test_triage_names_each_cause_from_its_log_line(sig, line):
    got = [m["id"] for m in triage.triage_text(line, lessons.SET)["matches"]]
    assert got and got[0] == sig, (sig, got)


def test_every_signature_of_a_red_main_names_a_gate_that_exists():
    sigs = lessons.signatures()
    for sig in LOG_LINES:
        assert lessons.gate_exists(sigs[sig].get("gate")), (sig, sigs[sig].get("gate"))


# ---- the pinned searches of the find e2e, without cargo ------------------------------------------------------------
def _pins():
    tree = ast.parse((E2E / "fieldkit_find.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.For) and isinstance(node.target, ast.Tuple) and isinstance(node.iter, ast.Tuple):
            return [(a.value, b.value) for a, b in (tuple(e.elts) for e in node.iter.elts)]
    return []


def test_the_pins_of_the_find_e2e_are_found():
    assert len(_pins()) >= 15 and all(w and want for w, want in _pins())


def test_the_pinned_searches_find_what_the_e2e_expects(tmp_path):
    exe = finder.find_binary()
    if exe is None:
        pytest.skip("no ready fieldkit-find program on this computer")
    snap = findlist.fresh(tmp_path / "snap.tsv")
    off = []
    for words, want in _pins():
        r = fkproc.run([str(exe), "--snapshot", str(snap), "--compact", *words.split()], capture_output=True, text=True,
                       encoding="utf-8", timeout=60)
        got = [x["id"] for x in json.loads(r.stdout)["results"]] if r.returncode == 0 else []
        if want not in got[:1]:
            off.append((words, want, got[:3]))
    assert not off, f"a change moved what these searches find first (e2e fieldkit_find.py would go red): {off}"


# ---- an e2e script quotes only words a command still prints --------------------------------------------------------
QUOTED = re.compile(r'"([A-Z]{3,}: [^"{}]+)" in (?:r|out|got)\.stdout')


def test_every_verdict_word_an_e2e_script_quotes_is_printed_by_the_source():
    source = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "fieldkit" / "github").glob("*.py"))
    missing = []
    for script in sorted(E2E.glob("*.py")):
        for quoted in QUOTED.findall(script.read_text(encoding="utf-8")):
            if quoted not in source:
                missing.append(f"{script.name}: {quoted}")
    assert not missing, f"an e2e script quotes words no command prints any more: {missing}"


def test_the_verdict_check_can_fail():
    assert QUOTED.findall('assert "BUSY: every Windows runner is in use" in r.stdout') == ["BUSY: every Windows runner is in use"]


def test_the_bench_e2e_asserts_the_measured_reason_not_the_size_of_the_runner():
    text = (E2E / "models_bench.py").read_text(encoding="utf-8")
    assert 'plan["available_gib"]' in text and "start_gib" in text, "compare the free RAM with what trial 1 needs"
    assert "darwin" not in text, "no runner system is exempt from the measured reason"
    assert not re.search(r'^assert 1 in \[t\["trial"\] for t in small\["eligible"\]\]', text, re.M)


# ---- a fix of a red main carries its lesson ------------------------------------------------------------------------
SIG = "fieldkit/build/signatures/ci-gates.yaml"


def test_a_main_fix_branch_without_a_signature_is_refused():
    f = mainfix.finding("fix/main-abc", [], ["fieldkit/zero/pace.py"])
    assert f and "ci-gates.yaml" in f and "fk triage" in f


def test_a_commit_that_says_main_was_red_marks_the_branch():
    assert mainfix.finding("fix/pace-ladder-name", ["PACE: name it ladder()"], ["a.py"]) is None
    f = mainfix.finding("fix/pace-ladder-name", ["so the counsel lint passes: main was red since 01:05"], ["a.py"])
    assert f and "main was red" in f


def test_only_the_subject_line_declares_a_fix_of_main():
    """2026-12-22, PR 2486: the body said 'every fix of a red main appends to the same file' and the push was refused;
    the change repaired no red main. The subject line is the declaration, the body is explanation."""
    body_only = "lesson files merge entry by entry\n\nEvery fix of a red main appends to the same file, so two always conflicted."
    assert mainfix.finding("fix/lesson-files-merge", [body_only], ["a.py"]) is None
    assert mainfix.finding("feat/x", ["e2e packs run for a pack change\n\na mistake would have turned main red."], ["a.py"]) is None
    for subject in ("main red: the model server start is recorded", "icons: the printed command is real; fixes red main",
                    "pages workflow: install before the check (main red: No module named 'yaml')",
                    "fix main: the front page names the report languages again", "Hotfix main: lint"):
        f = mainfix.finding("feat/x", [subject + "\n\nwords about something else"], ["a.py"])
        assert f and "subject line" in f and "must not say it does" in f, subject
    for subject in ("fix the main menu: one key per row", "prefix mainly reworded", "fix mainline docs"):
        assert mainfix.finding("feat/x", [subject], ["a.py"]) is None, subject


def test_a_main_fix_with_a_signature_or_an_ordinary_branch_passes():
    assert mainfix.finding("fix/main-abc", [], ["a.py", SIG]) is None
    assert mainfix.finding("feat/x", ["add a thing"], ["a.py"]) is None
    assert mainfix.finding("hotfix/main-1", [], ["fieldkit/build/signatures/ci-infra.yaml"]) is None


def test_the_gate_reads_the_branch_its_messages_and_its_files(tmp_path):
    def run(cmd, **kw):
        if "--show-current" in cmd:
            return subprocess.CompletedProcess(cmd, 0, "fix/main-1\n", "")
        if "log" in cmd:
            return subprocess.CompletedProcess(cmd, 0, "a fix\x00", "")
        return subprocess.CompletedProcess(cmd, 0, "fieldkit/x.py\n", "")
    assert "adds no lesson" in mainfix.gate(tmp_path, run=run)


def test_the_gate_is_in_the_preflight_list():
    from fieldkit.method import shippreflight
    g = {x["id"]: x for x in shippreflight.load()}
    assert g["main-fix-lesson"]["fn"] == "fieldkit.method.mainfix:gate"


# ---- the review names the top three causes in plain words -----------------------------------------------------------
def test_the_review_names_the_top_three_causes_and_their_gate_state(monkeypatch):
    now = 1_000_000.0
    rows = ([{"at": now - 10, "sig": "ci-e2e-find", "sha": str(i), "gated": False} for i in range(4)]
            + [{"at": now - 10, "sig": "ci-bench-ram", "sha": str(i), "gated": True} for i in range(2)]
            + [{"at": now - 10, "sig": "ci-x", "sha": "1"}, {"at": now - 10, "sig": "ci-y", "sha": "1"},
               {"at": 1.0, "sig": "ci-old", "sha": "1"}])
    sigs = {"ci-e2e-find": {"gate": None}, "ci-bench-ram": {"gate": "tests/test_main_red_causes.py"},
            "ci-x": {"gate": "tests/nope.py"}, "ci-y": {"gate": "hold"}}
    top = lessons.top_causes(rows, sigs=sigs, gates={"hold"}, now=lambda: now)
    assert [t["sig"] for t in top] == ["ci-e2e-find", "ci-bench-ram", "ci-x"], top
    assert [t["state"] for t in top] == ["none", "gate", "missing"]
    monkeypatch.setattr(lessons, "signatures", lambda: sigs)
    monkeypatch.setattr(lessons, "gate_ids", lambda path=lessons.PREFLIGHT: {"hold"})
    text = "\n".join(lessons.review_lines(rows, now=lambda: now))
    assert "top cause 1: ci-e2e-find seen 4 time(s): no gate yet" in text and "top cause 2" in text


def test_a_report_about_a_red_main_is_not_a_fix_of_one():
    """G15.46 item 2: 'Red main lasted 11.5 h' is a measure, not a fix; the real fix wording is still caught."""
    for t in ("Red main lasted 11.5 h", "main was red for 3 h", "main-red minutes KPI"):
        assert mainfix.finding("feat/x", [t], ["a.py"]) is None, t
    for t in ("Fix red main: lint", "so it passes: main was red since 01:05"):
        assert mainfix.finding("feat/x", [t], ["a.py"]) is not None, t
