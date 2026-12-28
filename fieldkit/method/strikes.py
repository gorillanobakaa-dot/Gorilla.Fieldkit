# Version: 1.1.0 · updated 26-10-31-21-00
"""THREE STRIKES (rules/CORE.md; owner, 2026-10-29, limit 3 and escalation 2026-11-16): a branch or PR with LIMIT (3) own
failed CI rounds on one model is handed to the next stronger model (models.yaml ladder, spend guard applies); it is
PARKED only when the strongest allowed model also failed, with the reason in plain words. Deterministic, no model.

    fieldkit strikes list [--json]               the failed CI rounds per branch and what is parked
    fieldkit strikes park ID [--why TEXT]        park by hand (ID: a branch name or a PR number)
    fieldkit strikes unpark ID [--note TEXT]     owner only: let a parked branch be tried again; logged
    fieldkit strikes check BRANCH                read `gh run list` for the branch and record its failed rounds
    fieldkit strikes recount BRANCH              re-read the recorded rounds through whose_red: own/main/unproven per
                                                 head; parked branches whose own count drops below 2 are reported

A failed round is one red CI verdict on one head commit; the same head read red twice is one round. Only the
branch's OWN red is a round. The park (past the top allowed model, or ladder off after LIMIT rounds) writes a record in
state/parked.json (git-ignored) and an owner inbox item with the PR, the branch, every failure and why. Then `fieldkit ship ci-wait` exits 4 (NEXT: parked, go on with the plan), `fieldkit ship push` refuses the
branch, `fieldkit task start` refuses a brief that names the branch or its PR (`#N`), and `fieldkit plan next` shows
the parked items on one line.

WHOSE RED (plan P9, F4; 2026-11-16 PR 553): a red round is a strike only when at least one failed test id PASSES when
run on the PR's merge base with main (a direct run of exactly those ids on a fresh detached worktree; a green main CI
proves nothing, its push CI runs only targeted tests). Every id failing there too = main's red, no strike. When that run
cannot be made, `prove_more` reads main's own failed CI runs (the merge base's and the newest red): the ids a main run
also failed = main's red. Still unknown = UNPROVEN: recorded, NEVER a strike and never a park (a verdict of "I do not
know" is not evidence against the branch); the next step is a stronger model that judges it (`escalate_to`).

Exit 0 fine, 2 bad input, 3 refused or found parked, 4 parked by this call (ci-wait).
"""
import argparse
import json
import os
import re
import subprocess
from fieldkit import proc as fkproc
import sys
import time
from pathlib import Path

from . import emit
from ..core import heldfile

LIMIT = 3                                   # own failed rounds on one model before the next stronger model takes over
FLAKE_LIMIT = 2                             # timing-flake rounds forgiven per branch; the next one counts (fail closed)
DEFAULT_MODEL = "sonnet"                    # a round whose model is unknown ran on the default rung (rules: MODELS)
TIMING = Path(__file__).with_name("timing_tests.yaml")
PARKED_EXIT = 4
ENV = "FIELDKIT_PARKED_FILE"


class StoreError(RuntimeError):
    """The registry's folder is missing or the file is not JSON: refused, never replaced by a fresh empty one."""


def path():
    if os.environ.get(ENV):
        return Path(os.environ[ENV])
    from ..core import settings
    return Path(settings.state_root()) / "state" / "parked.json"


def load(p=None):
    """-> {"strikes": {branch: {...}}, "parked": {branch: {...}}, "log": [...]}. A file not written yet is no strikes;
    a file that cannot be read as JSON is an error (it would be rewritten empty on the next record)."""
    p = Path(p or path())
    if not p.exists():
        return {"strikes": {}, "parked": {}, "log": [], "cleared": {}, "ops": {}}
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return {"strikes": dict(d.get("strikes") or {}), "parked": dict(d.get("parked") or {}),
                "log": list(d.get("log") or []), "cleared": dict(d.get("cleared") or {}),
                "ops": dict(d.get("ops") or {})}
    except (OSError, ValueError, AttributeError) as e:
        raise StoreError(f"{p} cannot be read ({e}); fix or move it, nothing was changed") from e


def save(d, p=None):
    p = Path(p or path())
    if not p.parent.is_dir():
        raise StoreError(f"{p.parent} does not exist; this is not a Fieldkit checkout's state folder")
    tmp = p.with_name(f"{p.name}.{os.getpid()}.tmp")       # its own name: five sessions save at the same time
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    heldfile.replace_quiet(tmp, p)


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _match(d, ident):
    """-> the branch a branch name or PR number (`166`, `#166`) stands for, or None."""
    ident = str(ident).strip()
    if ident in d["parked"] or ident in d["strikes"]:
        return ident
    n = ident.lstrip("#")
    for table in (d["parked"], d["strikes"]):
        for br, rec in table.items():
            if n.isdigit() and str(rec.get("pr") or "") == n:
                return br
    return None


def parked_for(branch, p=None, head=None):
    """-> the parked record of this branch, or None. With `head` (G19.320): a head none of the parked rounds judged is
    a new commit, judged anew, so a repaired branch can push; a branch parked by hand (no rounds) stays parked."""
    rec = load(p)["parked"].get(branch)
    heads = {r.get("head") for r in (rec or {}).get("rounds") or ()}
    return None if rec and head and heads and head not in heads else rec


def attempt_model():
    """P9: the model making this attempt, from the environment (the cost guard sets ANTHROPIC_MODEL); '' when unknown."""
    return os.environ.get("FIELDKIT_ATTEMPT_MODEL") or os.environ.get("ANTHROPIC_MODEL") or ""


def operation_key(ids, target=""):
    """G15.43: one logical operation = the same cause (the failed test ids) on the same target. Not the branch name,
    the session, the model or the command, so a rename or a rerun never resets the count. '' when there is no cause."""
    import hashlib
    ids = sorted(set(ids or ()))
    if not ids:
        return ""
    return hashlib.sha1(("\n".join(ids) + "|" + str(target or "")).encode("utf-8")).hexdigest()[:16]


def record_failure(branch, head, why="", pr=None, inbox=None, p=None, model=None, op=""):
    """One red CI verdict of `head`. -> {"rounds": N, "parked": bool, "new": bool (parked by this call)}.
    `inbox`: callable(title, why, command) -> item; default fieldkit's owner inbox."""
    d = load(p)
    rec = d["strikes"].setdefault(branch, {"pr": pr, "rounds": []})
    if pr:
        rec["pr"] = pr
    if all(r["head"] != head for r in rec["rounds"]):
        rec["rounds"].append({"head": head, "at": _now(), "why": str(why)[:400],
                              "model": attempt_model() if model is None else model})
        try:                                              # P23: a red CI round is a ledger row (both computers share it)
            from .. import refusals
            if p is None:                                 # a test's own strikes file never writes the real ledger
                refusals.record("ci", f"CI red: {str(why)[:100]} ({branch})")
        except Exception:  # noqa: BLE001
            pass
    if op:                                                # G15.43: one ledger per operation, across branches
        o = d["ops"].setdefault(op, {"heads": [], "branches": []})
        if head not in o["heads"]:
            o["heads"].append(head)
        if branch not in o["branches"]:
            o["branches"].append(branch)
        for h in o["heads"]:                              # rounds other branches counted count here too
            if all(x["head"] != h for x in rec["rounds"]):
                rec["rounds"].append({"head": h, "at": _now(), "why": f"same operation {op} (other branch or rerun)",
                                      "model": ""})
    n = len(rec["rounds"])
    new = False
    step = ladder_step(rec["rounds"])
    if step is not None and step["next"] and step["next"] != step["cur"] and not step["same"]:
        if rec.get("climbed") != step["next"]:            # one rung-change row per climb, not per call
            rec["climbed"] = step["next"]
            _rung(branch, step["cur"], step["next"], f"{step['own']} own failures on {step['cur']}", step["skipped"])
    if n >= LIMIT and branch not in d["parked"] and (step is None or step["next"] is None):
        why = f"{n} own failed CI rounds (limit {LIMIT}); the escalation ladder is off"
        if step is not None:                              # ladder on: parked only past the top allowed rung
            tried = _tried(rec["rounds"])
            why = (f"{n} own failed CI rounds ({tried}); no stronger model is allowed now"
                   + (f" ({', '.join(step['skipped'])} skipped)" if step["skipped"] else ""))
            _rung(branch, step["cur"], None, why, step["skipped"])
        d["parked"][branch] = {"pr": rec.get("pr"), "at": _now(), "why": why, "rounds": rec["rounds"][:]}
        new = True
    save(d, p)
    if new:
        _inbox(branch, d["parked"][branch], inbox)
    return {"rounds": n, "parked": branch in d["parked"], "new": new,
            "escalate_to": step["next"] if step and step["next"] and not step["same"] else None}


# Only a line that STARTS with FAILED (after GitHub's time stamp) is pytest's summary; the same words inside a printed
# source line (`... "FAILED tests/t.py::t"]),`, batch PR 2777, 2026-12-23) are not a test that failed.
FAILED_TEST = re.compile(r"^(?:[^\t]*\t)*(?:\S+Z\s+)?\s*FAILED\s+([\w./\\-]+\.py::\S+)")


def telling_lines(log_lines, lines=60):
    """-> the last `lines` of a failed log, and before them every earlier line that names a failed test. The tail alone
    lost the names: the checks that only add up come last, and 1,357 reds were filed as "no failed test id could be
    read" (2026-11-19 to 2026-12-24)."""
    log_lines = list(log_lines or ())
    cut = max(0, len(log_lines) - lines)
    return [x for x in log_lines[:cut] if FAILED_TEST.match(str(x))] + log_lines[cut:]


def failed_tests(log_lines):
    """-> the pytest ids a failed log names (`FAILED tests/x.py::test_y`)."""
    return {m.group(1) for x in log_lines or () for m in [FAILED_TEST.match(str(x))] if m}


# A whole run packs e2e scripts onto shared machines (job `e2e-pack (...)`, .github/ci_e2e_run.py). The check name then
# says which machine, not which script; the log line `FAILED-E2E [e2e / NAME]` carries the name the script's own check
# has when it runs alone.
FAILED_E2E = re.compile(r"\bFAILED-E2E \[([^\]]+)\]")
PACK_CHECK = "e2e-pack ("


def failed_e2e(log_lines):
    """-> the e2e scripts a failed pack log names, each as its own check name (`e2e / e2e-ci-linux`)."""
    return {m.group(1).strip() for x in log_lines or () for m in FAILED_E2E.finditer(x)}


def checks_by_script(checks, log_lines):
    """-> the failed checks with each red pack replaced by the scripts its log names. A red pack whose log names no
    script stays as it is: unknown is never read as "the same failure"."""
    checks, named = set(checks or ()), failed_e2e(log_lines)
    return ({c for c in checks if not str(c).startswith(PACK_CHECK)} | named) if named else checks


def timing_tests(p=None):
    """-> the listed timing-sensitive pytest ids (forward slashes). Plain line reading: the hook path loads no YAML."""
    try:
        text = Path(p or TIMING).read_text(encoding="utf-8")
    except OSError:
        return set()
    return {m.group(1) for m in re.finditer(r"^-\s+test:\s*(\S+)\s*$", text, re.M)}


def flake(log_lines, p=None):
    """Owner, 2026-10-31 ("all approved"): -> the evidence when EVERY test the red log names is a listed timing test,
    else "". No test names in the log: never a flake (fail closed)."""
    own = {x.replace("\\", "/") for x in failed_tests(log_lines)}
    listed = timing_tests(p)
    return f"only timing-sensitive test(s) failed: {', '.join(sorted(own))}" if own and own <= listed else ""


def record_flake(branch, head, why="", pr=None, p=None):
    """One flake round of `head`. -> {"flakes": N, "counted": bool}: the round past FLAKE_LIMIT is counted as a
    strike by the caller."""
    d = load(p)
    rec = d["strikes"].setdefault(branch, {"pr": pr, "rounds": []})
    fl = rec.setdefault("flakes", [])
    if all(r["head"] != head for r in fl):
        fl.append({"head": head, "at": _now(), "why": str(why)[:400]})
    save(d, p)
    return {"flakes": len(fl), "counted": len(fl) > FLAKE_LIMIT}


INFRA_SET = "ci-infra"                      # fieldkit/build/signatures/ci-infra.yaml: runner DNS / apt fetch / network
INFRA_RERUNS = 3                            # automatic re-runs per head; the network not back by then = a human looks
PYTEST_SUMMARY = re.compile(r"=+ .*\b\d+ (?:failed|errors?)\b.* =+|^\s*(?:ERROR|FAILED) tests?[/\\]", re.M)


def infra(log_lines, set_name=INFRA_SET):
    """Plan P9 (2026-11-11, PR 461): -> "signature-id: the matching line" when the red log is the runner's
    infrastructure (its DNS, apt's mirrors, its network: data in build/signatures/ci-infra.yaml), else "". A log that
    names a failed test or a pytest failure summary is never infrastructure (fail closed: a test failure stays a
    strike); an unreadable signature set is never infrastructure either."""
    lines = [str(x) for x in log_lines or ()]
    text = "\n".join(lines)
    if not text.strip() or failed_tests(lines) or PYTEST_SUMMARY.search(text):
        return ""
    try:
        from ..build import triage
        sigs = triage.load_signatures(set_name)
    except Exception:  # noqa: BLE001 - no data, no infrastructure verdict
        return ""
    for s in sigs:
        for x in lines:
            if s["_rx"].search(x):
                return f"{s['id']}: {x.strip()[-200:]}"
    return ""


def infra_reruns(branch, head, p=None):
    """-> how many automatic infrastructure re-runs the journal holds for `head` of `branch`."""
    rec = load(p)["strikes"].get(branch) or {}
    return sum(1 for r in rec.get("infra") or () if r.get("head") == head and not r.get("gave_up"))


def record_infra(branch, head, why="", pr=None, runs=(), gave_up=False, p=None):
    """One infrastructure red of `head`, journaled (state/parked.json, strikes[branch].infra): a re-run made, or
    `gave_up` when the bound was reached. Never a strike, never a round. -> {"reruns": N re-runs for this head,
    "allowed": N <= INFRA_RERUNS}."""
    d = load(p)
    rec = d["strikes"].setdefault(branch, {"pr": pr, "rounds": []})
    if pr:
        rec["pr"] = pr
    row = {"head": head, "at": _now(), "why": str(why)[:400], "runs": [str(r) for r in runs or ()]}
    rec.setdefault("infra", []).append(dict(row, gave_up=True) if gave_up else row)
    save(d, p)
    n = infra_reruns(branch, head, p)
    return {"reruns": n, "allowed": n <= INFRA_RERUNS}


def infra_backoff(k):
    """Seconds to wait before automatic re-run number `k` (1-based): 60, 120, 240 ... capped at 600."""
    return min(600, 60 * 2 ** max(0, k - 1))


def mains_failure(own_log, main_log, own_checks=(), main_checks=()):
    """B2 (2026-10-31: #253 parked for two failures that came from main): -> the evidence when this red is main's,
    else "". Main's when every test the branch fails also fails on main's head; with no test names in the logs,
    when every failed check of the branch is failed on main's head too. A failure main does not share is the
    branch's own and counts."""
    own, mains = failed_tests(own_log), failed_tests(main_log)
    if own:
        return (f"main's head fails the same test(s): {', '.join(sorted(own)[:3])}"
                if own <= mains else "")
    # a packed e2e script is compared by its own name, never by the machine it shared (two scripts of one pack differ)
    own_c, main_c = checks_by_script(own_checks, own_log), checks_by_script(main_checks, main_log)
    if own_c and own_c <= main_c:
        return f"main's head fails the same check(s): {', '.join(sorted(own_c)[:3])}"
    return ""


def record_unproven(branch, head, why="", pr=None, p=None):
    """One red round of `head` whose owner could not be proven. -> {"unproven": N, "counted": False, "new": bool}.
    NEVER counted (owner, 2026-11-16, PR 553: "I do not know" punished the branch): the caller escalates instead."""
    d = load(p)
    rec = d["strikes"].setdefault(branch, {"pr": pr, "rounds": []})
    un = rec.setdefault("unproven", [])
    new = all(r["head"] != head for r in un)
    if new:
        un.append({"head": head, "at": _now(), "why": str(why)[:400]})
    save(d, p)
    return {"unproven": len(un), "counted": False, "new": new}


def whose_red(branch_head, failed_ids, base_sha, runner, job="", more=None):
    """F4 / plan P9: -> (verdict, evidence). `runner(base_sha, ids, job)` runs exactly `ids` (never a suite) on a fresh
    detached tree of `base_sha` and returns {id: "pass" | "fail"}. "own": at least one failed id passes on the merge
    base with main. "main": every failed id also fails there. "unproven": no ids, no base, or the run gave no answer
    for them (a raise counts as no answer). `more(ids)` -> ("main", evidence) | None: asked only when the direct run
    is unproven (main's own CI runs, see prove_more); it can make the red main's, never the branch's."""
    kind, ev = _whose_red(branch_head, failed_ids, base_sha, runner, job)
    if kind == "unproven" and more is not None and failed_ids:
        try:
            got = more(sorted({x.replace("\\", "/") for x in failed_ids}))
        except Exception:  # noqa: BLE001 - no extra evidence, the red stays unproven (never a strike)
            got = None
        if got and got[0] == "main":
            return "main", f"{got[1]} (direct run on the merge base: {ev})"
    return kind, ev


def _whose_red(branch_head, failed_ids, base_sha, runner, job=""):
    ids = sorted({x.replace("\\", "/") for x in failed_ids or ()})
    if not ids:
        return "unproven", "no failed test id could be read from the log"
    if not base_sha:
        return "unproven", "the merge base with main could not be read"
    try:
        got = {k.replace("\\", "/"): v for k, v in (runner(base_sha, ids, job) or {}).items()}
    except Exception as e:  # noqa: BLE001 - any runner trouble is an unproven red, never a strike or a pass
        return "unproven", f"the failed test(s) could not be run on {base_sha[:10]}: {str(e)[:120]}"
    passed = [i for i in ids if got.get(i) == "pass"]
    if passed:
        return "own", f"{', '.join(passed[:3])} passes on the merge base {base_sha[:10]}: the failure is this branch's"
    if all(got.get(i) == "fail" for i in ids):
        return "main", f"every failed test also fails on the merge base {base_sha[:10]}: {', '.join(ids[:3])}"
    return "unproven", f"the run on {base_sha[:10]} gave no answer for {', '.join(i for i in ids if got.get(i) not in ('pass', 'fail'))[:160]}"


def default_runner(base_sha, ids, job="", repo="."):
    """Runs exactly `ids` with pytest on a fresh detached worktree of `base_sha` in the scratch root; on Windows under
    `fieldkit guard --`; a job named ubuntu goes to the peer (`fieldkit task start --on peer --run --tree DIR -- LINE`).
    -> {id: "pass" | "fail"}, ids missing from pytest's report left out (unproven)."""
    from ..autopilot.toolrouter import LOCAL_TESTS_ENV
    if os.environ.get(LOCAL_TESTS_ENV) != "1":
        raise RuntimeError("local verification is disabled; use existing GitHub CI evidence")
    out = fkproc.run([sys.executable, "-m", "fieldkit", "scratch", "new", "whose-red", "--print-path"],
                         capture_output=True, text=True, timeout=120, cwd=repo)
    scratch = out.stdout.strip().splitlines()[-1] if out.returncode == 0 and out.stdout.strip() else ""
    if not scratch:
        raise RuntimeError(f"fieldkit scratch new: {(out.stderr or out.stdout).strip()[-120:]}")
    tree = str(Path(scratch) / "base")
    try:
        fkproc.run(["git", "fetch", "-q", "origin", base_sha], capture_output=True, timeout=300, cwd=repo)
        r = fkproc.run(["git", "worktree", "add", "--detach", tree, base_sha], capture_output=True, text=True,
                           timeout=300, cwd=repo)
        if r.returncode:
            raise RuntimeError(f"git worktree add: {r.stderr.strip()[-120:]}")
        line = [sys.executable, "-m", "pytest", "-q", "-rA", "--no-header", "-p", "no:cacheprovider", *ids]
        if "ubuntu" in job.lower() and sys.platform == "win32":
            cmd = [sys.executable, "-m", "fieldkit", "task", "start", "--on", "peer", "--run", "--tree", tree, "--",
                   "python3 -m pytest -q -rA --no-header " + " ".join(ids)]
        elif sys.platform == "win32":
            cmd = [sys.executable, "-m", "fieldkit", "guard", "--", *line]
        else:
            cmd = line
        r = fkproc.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800,
                           cwd=tree)
        text = (r.stdout or "") + (r.stderr or "")
        res = {}
        for m in re.finditer(r"^(PASSED|FAILED|ERROR)\s+(\S+::\S+)", text, re.M):
            res[m.group(2).replace("\\", "/")] = "pass" if m.group(1) == "PASSED" else "fail"
        return {i: res[i] for i in ids if i in res}
    finally:
        fkproc.run(["git", "worktree", "remove", "--force", tree], capture_output=True, timeout=120, cwd=repo)
        fkproc.run([sys.executable, "-m", "fieldkit", "scratch", "clean", "--mine"], capture_output=True,
                       timeout=300, cwd=repo)


def prove_more(ids, base_sha="", fetch=None, logger=None):
    """2026-11-16 (PR 553): when the failed ids cannot be run on the merge base, main's OWN failed CI runs speak: the run
    at the merge base, then the newest three red runs of main. -> ("main", evidence) when one of them failed every id,
    else None. Never says "own": only a direct run can."""
    runs = (fetch or (lambda: runs_from_gh("main")))()
    red = [r for r in runs if r.get("conclusion") == "failure"]
    pick = [r for r in red if base_sha and r.get("headSha") == base_sha] + [r for r in red if r.get("headSha") != base_sha][:3]
    for r in pick:
        main_ids = {x.replace("\\", "/") for x in failed_tests((logger or run_log)(r))}
        if ids and set(ids) <= main_ids:
            return "main", (f"main's own CI run on {str(r.get('headSha') or '?')[:10]} fails the same test(s): "
                            f"{', '.join(list(ids)[:3])}")
    return None


def proven_by_ci(log_lines, job="", fetch=None):
    """-> evidence that the red is the branch's own, from GitHub alone, or "". One test failed on two systems (two
    computers, so no hiccup of one machine) while main's newest finished run of the same workflow is green. Tests known
    to depend on the clock never count. Why: the only proof there was ran the tests here, and tests run on GitHub only
    since November: 2,084 reds unproven against 13 proven, and no repair started by itself (2026-12-24)."""
    from . import train                                    # the one reader of "red on two systems", also in a log it cut
    said = [str(x)[len(train.TWO_SYSTEMS):] for x in log_lines or () if str(x).startswith(train.TWO_SYSTEMS)]
    both = sorted({*said, *train.on_two_systems(log_lines)} - set(timing_tests()))
    if not both:
        return ""
    runs = [r for r in (fetch or (lambda: runs_from_gh("main")))() if r.get("name") == job]
    last = next((r for r in runs if r.get("conclusion") in ("success", "failure")), {})
    if last.get("conclusion") != "success":
        return ""
    return (f"{', '.join(both[:3])} failed on two systems while main's own run on {str(last.get('headSha') or '?')[:10]} "
            "is green: the failure is this branch's")


def _judged_by_ci(kind, ev, log, job, fetch=None):
    """An unproven red gets the evidence of GitHub's own runs; every other verdict stays."""
    if kind != "unproven":
        return kind, ev
    try:
        own = proven_by_ci(log, job, fetch)
    except Exception:  # noqa: BLE001 - GitHub does not answer: the red stays unproven, never a strike
        own = ""
    return ("own", own) if own else (kind, ev)


def default_proof(ids, base_sha=""):
    try:
        return prove_more(ids, base_sha)
    except Exception:  # noqa: BLE001 - gh down: no extra evidence
        return None


def diff_note(ids, base_sha, head, repo="."):
    """-> a plain sentence on whether the branch touches the failing test files at all ("" when git cannot say). Only a
    note for the report: a branch can break a test it never touches, so it never decides."""
    try:
        r = fkproc.run(["git", "diff", "--name-only", f"{base_sha}...{head}"], capture_output=True, text=True,
                           timeout=60, cwd=repo)
        if r.returncode:
            return ""
        changed = {x.strip() for x in r.stdout.splitlines() if x.strip()}
    except (OSError, subprocess.SubprocessError):
        return ""
    files = sorted({i.split("::")[0] for i in ids})
    hit = [f for f in files if f in changed]
    return (f"the branch changes the failing test file(s) {', '.join(hit[:3])}" if hit else
            f"the branch does not touch the failing test file(s) {', '.join(files[:3])} (it may still break them)")


def escalate_for(branch, p=None):
    """-> the model that should judge or repair next: the next usable rung above the last attempt (models.climb with the
    rung's own failures used up; the spend guard and availability apply), None when nobody stronger is allowed."""
    try:
        from ..lifecycle import models
        d = load(p)
        rounds = (d["strikes"].get(branch) or d["parked"].get(branch) or {}).get("rounds", [])
        cur = (rounds[-1].get("model") if rounds else "") or attempt_model() or DEFAULT_MODEL
        step = models.climb(cur, int(models.ladder_cfg().get("own_limit") or LIMIT))
        return step["next"] if step["next"] and step["next"] != cur else None
    except (OSError, KeyError, ValueError, StoreError):
        return None


def count_red(branch, head, log, base_sha, why="", pr=None, job="", runner=None, inbox=None, p=None, proof=None, mains=None):
    """One red CI verdict of `head`, judged by whose_red. -> {"kind": own|main|unproven, "evidence", "counted": bool,
    "rounds", "parked", "new"}; only an OWN round is a strike. An unproven red is never counted: it is recorded, filed
    once in the owner's inbox, and `escalate_to` names the stronger model that should judge it (None: nobody stronger)."""
    if head in set(load(p).get("cleared", {}).get(branch, [])):    # forgiven by an unpark: never counted again,
        return {"kind": "forgiven", "evidence": "counted before the owner's unpark", "counted": False,  # by any
                "parked": parked_for(branch, p) is not None}                                          # caller
    from . import lessons                                  # G11.23: every red teaches the lesson ledger first
    lessons.record_lines(log, pr=pr, branch=branch, sha=head, path=Path(p or path()).parent / "lessons-sightings.jsonl")
    ids = failed_tests(log)
    proof = proof or default_proof
    kind, ev = whose_red(head, ids, base_sha, runner or default_runner, job,
                         more=lambda i: proof(i, base_sha))
    kind, ev = _judged_by_ci(kind, ev, log, job, mains)
    if kind == "main":
        _attempt(branch, job, False, p)
        return {"kind": kind, "evidence": ev, "counted": False, "parked": parked_for(branch, p) is not None}
    if kind == "unproven":
        note = diff_note(sorted(ids), base_sha, head) if ids and base_sha else ""
        ev = f"{ev}{'; ' + note if note else ''}"
        r = record_unproven(branch, head, f"{ev}; {why}", pr=pr, p=p)
        up = escalate_for(branch, p)
        if r["new"]:
            _inbox_unproven(branch, head, pr, ev, up, inbox)
        return {"kind": kind, "evidence": ev, "counted": False, "escalate_to": up,
                "parked": parked_for(branch, p) is not None}
    s = record_failure(branch, head, f"own failure: {ev}; {why}", pr=pr, inbox=inbox, p=p,
                       op=operation_key(ids, pr or ""))
    _attempt(branch, job, kind == "own", p)
    return dict(s, kind=kind, evidence=ev, counted=True)


def _inbox_unproven(branch, head, pr, ev, up, inbox=None):
    if inbox is None:
        from ..autopilot import inbox as ib
        inbox = ib.add
    who = f"{up} judges it next" if up else "no stronger model is allowed now; it is judged again when the head or main changes"
    inbox(f"UNPROVEN red {branch} ({'PR #' + str(pr) if pr else 'no PR yet'})",
          f"Head {head[:10]} is red and nobody could prove whose fault it is: {ev}. Not counted as a strike, not parked; "
          f"{who}.", f"fieldkit strikes check {branch}")


def _attempt(branch, job, own, p=None):
    """P9: every red round is an attempt of the current model; one not the branch's own is marked so the success table
    leaves it out. Never raises (the ledger is advice)."""
    try:
        from ..lifecycle import models
        models.record_attempt(branch, job, attempt_model(), "fail", own=own)
    except (OSError, ValueError, KeyError) as err:
        import sys
        print(f"strikes: attempt ledger write failed for {branch} ({err}); the success table counts one round fewer",
              file=sys.stderr)


def _tried(rounds):
    from ..lifecycle import models
    return models.tried_note([r.get("model") or "" for r in rounds])


def _rung(branch, frm, to, why, skipped=()):
    """A rung change goes to escalation.jsonl. Never raises (the ledger is advice)."""
    try:
        from ..lifecycle import models
        models.record_rung(branch, "ci", frm, to, why, skipped)
    except (OSError, ValueError, KeyError):
        pass


def ladder_step(rounds):
    """P9: -> None when the ladder is off or there is no round yet; else {"cur", "own", "next", "same", "skipped"}:
    `cur` the model of the last round, `own` its rounds on this rung, `next` what models.climb allows (same model, a
    higher allowed rung, or None = park)."""
    try:
        from ..lifecycle import models
        if not models.ladder_cfg().get("enabled") or not rounds:
            return None
        cur = rounds[-1].get("model") or DEFAULT_MODEL    # 2026-11-16: unknown was "off the ladder" = park at once
        own = sum(1 for r in rounds if (r.get("model") or DEFAULT_MODEL) == cur)
        return dict(models.climb(cur, own), cur=cur, own=own)
    except (OSError, KeyError):
        return None


def escalation(branch, p=None):
    """P9: -> the model for the next attempt on a branch when the ladder is on, else None. Counts the branch's own
    rounds made by the model of the last round; a rung the spend guard refuses is skipped."""
    try:
        d = load(p)
        rounds = (d["strikes"].get(branch) or d["parked"].get(branch) or {}).get("rounds", [])
    except (StoreError, OSError, KeyError):
        return None
    step = ladder_step(rounds)
    return step["next"] if step else None


def _inbox(branch, rec, inbox=None):
    if inbox is None:
        from ..autopilot import inbox as ib
        inbox = ib.add
    pr = f"PR #{rec['pr']}" if rec.get("pr") else "no PR yet"
    fails = "; ".join(f"{r['head'][:10]}: {r['why'] or 'red'}" for r in rec["rounds"])
    inbox(f"PARKED {branch} ({pr})", f"STRIKES: {branch} ({pr}) was parked: {rec.get('why') or 'own failed CI rounds'}. "
          f"Own failures, one per head: {fails}. {_tried(rec['rounds'])}. "
          "Not tried again on these heads; a new commit is judged anew at the next push.",
          f"fieldkit strikes unpark {rec.get('pr') or branch}")


def park(ident, why="parked by hand", inbox=None, p=None):
    d = load(p)
    br = _match(d, ident) or str(ident)
    if br in d["parked"]:
        return {"ok": True, "branch": br, "state": "already-parked"}
    rec = d["strikes"].get(br, {})
    d["parked"][br] = {"pr": rec.get("pr") or (str(ident).lstrip("#") if str(ident).lstrip("#").isdigit() else None),
                       "at": _now(), "why": why, "rounds": rec.get("rounds", [])}
    save(d, p)
    _inbox(br, d["parked"][br], inbox)
    return {"ok": True, "branch": br, "state": "parked"}


def unpark(ident, note="", who=None, p=None):
    """Owner only: the branch may be tried again, with a clean count. Logged."""
    d = load(p)
    br = _match(d, ident)
    if br is None or br not in d["parked"]:
        return {"ok": False, "state": "not-parked", "error": f"{ident} is not parked"}
    rec = d["parked"].pop(br)
    st = d["strikes"].pop(br, None) or {}
    # 2026-11-15: the red heads counted before the unpark stay forgiven. check() re-reads every red head that
    # `gh run list` still shows; without this list the next push recounted them and parked the branch again at once.
    heads = {r.get("head") for r in (rec.get("rounds") or []) + (st.get("rounds") or []) if r.get("head")}
    d.setdefault("cleared", {})[br] = sorted(set(d.get("cleared", {}).get(br, [])) | heads)
    d["log"].append({"at": _now(), "action": "unpark", "branch": br, "pr": rec.get("pr"), "note": note,
                     "by": who or os.environ.get("USER") or os.environ.get("USERNAME") or "?"})
    save(d, p)
    return {"ok": True, "branch": br, "state": "unparked"}


def named_in(text, p=None):
    """-> the parked branches a text names: the branch name as a whole word, or its PR as `#N`."""
    d = load(p)
    hits = []
    for br, rec in d["parked"].items():
        word = re.search(r"(?<![\w/.-])" + re.escape(br) + r"(?![\w/.-])", text)
        pr = rec.get("pr")
        num = pr and re.search(r"#" + re.escape(str(pr)) + r"(?!\d)", text)
        if word or num:
            hits.append(br)
    return hits


def refusal(branches, p=None):
    d = load(p)
    out = []
    for br in branches:
        r = d["parked"][br]
        out.append(f"{br}{' (PR #' + str(r['pr']) + ')' if r.get('pr') else ''} is PARKED since {r['at']}: "
                   f"{r.get('why') or 'own failed CI rounds'}. A new head that is green ends the park by itself (the keeper); otherwise the owner or a stronger "
                   f"model repairs it, then `fieldkit strikes unpark {r.get('pr') or br}`.")
    return " ".join(out)


def parked_line(p=None):
    """-> one line for `fieldkit plan next`, or "" when nothing is parked (or the store cannot be read)."""
    try:
        d = load(p)
    except StoreError:
        return ""
    if not d["parked"]:
        return ""
    return "PARKED (strikes): " + ", ".join(
        f"{b}" + (f" #{r['pr']}" if r.get("pr") else "") for b, r in sorted(d["parked"].items()))


def runs_from_gh(branch, env=None):
    """env: the environment `gh` gets (None: this process's own). The keeper hands its own, with the harness's login."""
    try:
        r = fkproc.run(["gh", "run", "list", "--branch", branch, "--limit", "30", "--json", "headSha,conclusion,status,name,databaseId"],
                       capture_output=True, text=True, timeout=120, env=env)    # waiter: said as unread; the caller asks again
    except subprocess.TimeoutExpired:
        raise RuntimeError("gh run list: no answer in 120 s (asked again next time)") from None
    if r.returncode:
        raise RuntimeError(f"gh run list: {(r.stderr or r.stdout).strip()[-200:]}")
    return json.loads(r.stdout or "[]")


def run_log(run, lines=60, env=None):
    """-> the last lines of `gh run view --log-failed` for one run dict ([] when unreadable: the red is unproven)."""
    if not run.get("databaseId"):
        return []
    try:
        r = fkproc.run(["gh", "run", "view", str(run["databaseId"]), "--log-failed"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=300, env=env)    # waiter: an unread log leaves the red unproven
    except subprocess.TimeoutExpired:
        return []                       # no answer: unread, the red is unproven
    return telling_lines(r.stdout.splitlines(), lines) if r.returncode == 0 else []


def merge_base(head, base="main", repo="."):
    """-> the merge base of `head` with origin/`base` (main at the same time), "" when it cannot be read."""
    fkproc.run(["git", "fetch", "-q", "origin", base, head], capture_output=True, timeout=300, cwd=repo)
    r = fkproc.run(["git", "merge-base", f"origin/{base}", head], capture_output=True, text=True, timeout=60,
                       cwd=repo)
    return r.stdout.strip() if r.returncode == 0 else ""


def red_heads(runs):
    """-> {head: first failed run of it}: a strike is a red COMMIT, not a red run."""
    heads = {}
    for run in runs:
        if run.get("conclusion") == "failure":
            heads.setdefault(run.get("headSha") or f"run{len(heads)}", run)
    return heads


def check(branch, fetch=runs_from_gh, inbox=None, p=None, logger=run_log, base_of=merge_base, runner=None):
    """Record every head of `branch` whose workflow run failed (one round per head), each judged by whose_red.
    -> the last record's answer, plus `own`/`main`/`unproven` head counts."""
    forgiven = set(load(p).get("cleared", {}).get(branch, []))
    heads = {h: r for h, r in red_heads(fetch(branch)).items() if h not in forgiven}
    res = {"rounds": len(load(p)["strikes"].get(branch, {}).get("rounds", [])), "parked": parked_for(branch, p) is not None,
           "new": False}
    kinds = {"own": 0, "main": 0, "unproven": 0}
    for sha, run in heads.items():
        r = count_red(branch, sha, logger(run), base_of(sha), run.get("name") or "red", job=run.get("name") or "",
                      runner=runner, inbox=inbox, p=p)
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
        res = dict(res, **{k: r[k] for k in ("rounds", "parked", "new") if k in r})
    return dict(res, ok=True, branch=branch, **kinds)


def recount(branch, fetch=runs_from_gh, p=None, logger=run_log, base_of=merge_base, runner=None):
    """Re-read the recorded rounds (and the red heads `gh run list` still shows) of `branch` through whose_red, writing
    nothing. -> {"heads": {head: {"kind","evidence"}}, "own": N, "parked": bool, "would_unpark": bool}: a parked
    branch whose own count is below LIMIT is reported; unpark is the owner's."""
    d = load(p)
    rec = d["strikes"].get(branch) or d["parked"].get(branch) or {}
    runs = {}
    try:
        runs = red_heads(fetch(branch))
    except RuntimeError:
        pass
    heads = [r["head"] for r in rec.get("rounds", [])]
    heads += [h for h in runs if h not in heads]
    out = {}
    for h in heads:
        run = runs.get(h) or {}
        log, job = logger(run) if run else (), run.get("name") or ""
        kind, ev = whose_red(h, failed_tests(log), base_of(h), runner or default_runner, job)
        kind, ev = _judged_by_ci(kind, ev, log, job)
        out[h] = {"kind": kind, "evidence": ev}
    own = sum(1 for v in out.values() if v["kind"] == "own")
    parked = branch in d["parked"]
    return {"ok": True, "branch": branch, "heads": out, "own": own, "parked": parked,
            "would_unpark": parked and own < LIMIT}


def release_green(branch, head, green, p=None):
    """G19.320: a parked branch whose newest `head` none of its own rounds judged, and whose CI is `green`, leaves the
    park by program (logged: who keeper, branch, head, why). -> True when it was released. Silent or red: stays parked."""
    d = load(p)
    rec = d["parked"].get(branch)
    if not rec or not head or not green or any(r.get("head") == head for r in rec.get("rounds") or ()):
        return False
    unpark(branch, note=f"head {head[:10]} is new and its CI is green", who="keeper", p=p)
    return True


def _list_lines(d):
    out = [f"{b}{' #' + str(r['pr']) if r.get('pr') else ''}: {len(r['rounds'])} own failed round(s)"
           + (f", {len(r.get('unproven') or [])} unproven (not counted)" if r.get("unproven") else "")
           + (f" - PARKED: {d['parked'][b].get('why', '')}" if b in d["parked"] else "")
           for b, r in sorted(d["strikes"].items())]
    out += [f"{b}: PARKED by hand ({r['why']})" for b, r in sorted(d["parked"].items()) if b not in d["strikes"]]
    return out or ["no failed CI rounds recorded"]


def _recount_lines(r):
    out = [f"{h[:10]}: {v['kind']} - {v['evidence']}" for h, v in r["heads"].items()] or ["no red head recorded"]
    out.append(f"{r['branch']}: {r['own']} own strike(s)" + (" - PARKED" if r["parked"] else ""))
    if r["would_unpark"]:
        out.append(f"{r['branch']} is parked with fewer than {LIMIT} own strikes: report it; only the owner unparks "
                   "(`fieldkit strikes unpark`)")
    return out


def main(argv=None, prog="fieldkit strikes"):
    ap = argparse.ArgumentParser(prog=prog, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["list", "park", "unpark", "check", "recount"])
    ap.add_argument("ident", nargs="?", help="park, unpark: a branch name or PR number; check: the branch")
    ap.add_argument("--why", default="parked by hand")
    ap.add_argument("--note", default="")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.action == "list":
            d = load()
            emit(dict(d, ok=True), a.json, _list_lines)
            return 0
        if not a.ident:
            ap.error(f"{a.action} needs a branch name or PR number")
        if a.action == "park":
            r = park(a.ident, a.why)
        elif a.action == "unpark":
            r = unpark(a.ident, a.note)
        elif a.action == "recount":
            r = recount(a.ident)
            emit(r, a.json, _recount_lines)
            return 0
        else:
            r = check(a.ident)
    except (StoreError, RuntimeError) as e:
        print(f"strikes: {e}")
        return 1
    emit(r, a.json, lambda d: [f"{d.get('branch', a.ident)}: {d.get('state') or ('PARKED' if d.get('parked') else str(d.get('rounds')) + ' failed round(s)')}"
                               + (f" ({d['error']})" if d.get("error") else "")])
    return 0 if r.get("ok") else 3


if __name__ == "__main__":
    sys.exit(main())
