"""Which tests CI runs (R7 in docs/HARNESS-PLAN.md; owner, 2026-10-28: the full suite only at the end).

    python .github/ci_tests.py BASE     the tests covering BASE...HEAD (fieldkit testcost plan)
    python .github/ci_tests.py BASE --merged   same, but nothing when a merge commit's tree equals its PR head's tree
    A diff of only documentation, state/ files or version lines selects zero tests (testcost plan: no_code).
    python .github/ci_tests.py full     the whole suite (a finished project, a release)
    --shard I/N                         run only shard I of N of the selected files (fieldkit.method.shard; the
                                        workflow runs N shards per OS in parallel, plan P9 item 7)
    A batch pull request (head branch night/batch-*, fieldkit ship batch) carries its selection in its body
    (<!-- fieldkit-batch {"tests": [...]} -->): what no member's own green head proved plus what two members both
    cover. With "full": true in the marker (the default, batch.yaml select.full_suite) the batch runs the whole suite and
    reuses no receipt. Without that marker, or with "tests": null, the normal selection above applies.

Never the whole suite for a change (owner, 2026-11-02: "I don't want 40,000 tests for a small change because some
file has no card"). When the changed files cannot be read, there is no base to compare, or a changed file is covered
by no test ("unmapped"), CI FAILS at once with what to fix and runs no test. Before: each of those ran the whole
suite (29 of 66 PR runs, 720 min, `fieldkit ciaudit`). The whole suite runs only when asked: `full`. Mutation plans
(tests/*_mutations.yaml) are read only by `fieldkit mutate` and select nothing.
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path, PurePosixPath

STARTED = time.monotonic()            # the step's clock starts here, not when pytest starts (deadline_cap)
REFUSED = False                      # the selection refuses: CI fails in seconds, no test runs
MUTATION_PLAN = re.compile(r"^tests/[^/]+_mutations\.yaml$")


def merged_tree_already_tested(head="HEAD"):
    """True when HEAD is a merge commit whose tree equals its second parent's: the pull request already ran green on
    exactly these files, so the push to main proves nothing new. Any difference (main moved) returns False."""
    def tree(rev):
        r = subprocess.run(["git", "rev-parse", rev], capture_output=True, text=True)
        return r.stdout.strip() if r.returncode == 0 else None
    a, b = tree(f"{head}^{{tree}}"), tree(f"{head}^2^{{tree}}")
    return bool(a) and a == b


BATCH_MERGE = re.compile(r"^Merge pull request #\d+ from [^/\s]+/night/batch-[\w.-]+$")


def stop_after(env):
    """After how many failed tests a shard stops. One for a pull request. A merge batch holds about 30 of them, and a
    round takes half an hour: 2026-12-24 one batch was red three times, each time for one fault the last round hid."""
    if env.get("GITHUB_EVENT_NAME") != "pull_request":
        return []
    return ["--maxfail=20"] if env.get("GITHUB_HEAD_REF", "").startswith("night/batch-") else ["-x"]


def batch_merge_already_proven(head="HEAD", full=None):
    """True when HEAD is the merge commit of a merge-train batch (git's own subject names the night/batch- branch)
    whose tree equals the batch head's tree, and batches run the whole suite (batch.yaml select.full_suite). The train
    merges a batch only green, so the same suite on main proves nothing new. Main moved under the batch (the trees
    differ), any other merge, a selected batch, an unreadable policy: False, the whole suite runs.
    Measured 2026-12-23 (every job of the day's runs): a whole-suite run on main costs 231 machine minutes, 27 of
    them ran in 12 h, and main took 7,931 of about 16,700 machine minutes for 113 merges."""
    r = subprocess.run(["git", "log", "-1", "--format=%s", head], capture_output=True, text=True)
    if r.returncode != 0 or not BATCH_MERGE.match(r.stdout.strip()):
        return False
    if full is None:
        try:
            from fieldkit.method import batch
            full = batch.full_suite()
        except Exception:  # noqa: BLE001 - an unreadable policy never skips a test
            return False
    return full is True and merged_tree_already_tested(head)


BATCH_MARK = re.compile(r"<!-- fieldkit-batch (\{.*?\}) -->", re.S)


def batch_selection(event_path=None, head_ref=None):
    """-> the test files a batch PR's body names, or None (not a batch, no marker, or the tool could not select)."""
    import os
    head_ref = os.environ.get("GITHUB_HEAD_REF", "") if head_ref is None else head_ref
    event_path = os.environ.get("GITHUB_EVENT_PATH", "") if event_path is None else event_path
    if not head_ref.startswith("night/batch-") or not event_path:
        return None
    try:
        body = (json.load(open(event_path, encoding="utf-8")).get("pull_request") or {}).get("body") or ""
        m = BATCH_MARK.search(body)
        tests = json.loads(m.group(1)).get("tests") if m else None
    except (OSError, ValueError):
        return None
    return sorted({t.replace("\\", "/") for t in tests}) if isinstance(tests, list) else None


def batch_full(event_path=None, head_ref=None):
    """-> True when a batch PR's body says "full": the whole suite runs on the batch before main moves (W8, owner
    2026-12-15: main was red 32 times in 7 days because only selected tests ran before the merge). No receipt reuse."""
    head_ref = os.environ.get("GITHUB_HEAD_REF", "") if head_ref is None else head_ref
    event_path = os.environ.get("GITHUB_EVENT_PATH", "") if event_path is None else event_path
    if not head_ref.startswith("night/batch-"):
        return False
    # FAIL CLOSED (2026-12-15 22:30): a batch opened by an older keeper had no "full" in its marker, selected
    # "tests": [] and merged into main with ZERO tests run. A batch branch runs the whole suite unless its marker
    # says "full": false in so many words; an unreadable event or body is the whole suite too.
    try:
        body = (json.load(open(event_path, encoding="utf-8")).get("pull_request") or {}).get("body") or ""
        m = BATCH_MARK.search(body)
        return not (m and json.loads(m.group(1)).get("full") is False)
    except (OSError, ValueError, TypeError):
        return True


SELECTIONS = {}      # C4.4: both selections of the last testcost plan (import_selection, coverage_selection, gate)


def covmap_args():
    """-> ["--covmap", PATH] when a coverage map is available (FIELDKIT_COVMAP, else ./covmap.json), else []."""
    path = os.environ.get("FIELDKIT_COVMAP") or ("covmap.json" if Path("covmap.json").is_file() else "")
    return ["--covmap", path] if path and Path(path).is_file() else []


# A file that judges EVERY test (the leak guard fails any test that leaves something behind). A change to it is measured on
# the whole suite in the pull request, never on the tests that happen to import it: PR 1199 merged the leak guard after
# a subset run and main went red with 29 leaking tests (2026-12-12).
SUITE_WIDE = {"tests/conftest.py", "fieldkit/method/leakguard.py"}
# Tests that read EVERY module of the package (G19.507 step 6): a change whose own run skipped them is red only in the
# merge batch, which costs the other members a run. They run for every change that has code.
REPO_WIDE_TESTS = ("tests/test_package_wide_scans.py",)


def selection(base, merged=False):
    """-> (tests, why); tests None = the whole suite (only `full`), [] = nothing to run, REFUSED = fail, run nothing."""
    if base != "full" and batch_full():
        return None, "batch PR: the whole suite (a batch moves main only when everything is green)"
    picked = batch_selection() if base != "full" else None
    if picked is not None:
        return picked, f"batch PR: {len(picked)} test file(s) not already proven by a member's own green head"
    if merged and merged_tree_already_tested():
        return [], "the merged tree equals the pull request's tree, already green: nothing new to test"
    if base == "full":
        if os.environ.get("GITHUB_EVENT_NAME") == "push" and batch_merge_already_proven():
            return [], "the merge train's batch ran the whole suite green on exactly this tree: nothing new to test"
        return None, "the whole suite (asked for)"
    if not base or set(base) == {"0"}:                              # all zeros: a new branch has no "before"
        return REFUSED, "no base commit to compare with: nothing is selected and the whole suite is never the default"
    r = subprocess.run([sys.executable, "-m", "fieldkit", "testcost", "plan", "--base", base, "--json", *covmap_args()],
                       capture_output=True, text=True)
    try:
        plan = json.loads(r.stdout)
    except ValueError:
        return REFUSED, (f"testcost plan gave no answer (exit {r.returncode}): fix testcost; "
                         f"{(getattr(r, 'stderr', '') or '').strip()[-300:]}")
    SELECTIONS.clear()
    SELECTIONS.update({k: plan[k] for k in ("import_selection", "coverage_selection", "gate") if k in plan})
    wide = [p for p in plan.get("changed", []) if p.replace("\\", "/") in SUITE_WIDE]
    if wide:
        return None, f"the whole suite: {', '.join(wide)} judges every test (a suite-wide gate is measured on all of them)"
    if plan.get("no_code") or plan.get("docs_only"):
        return [], "no code changed - no tests"
    unmapped = [p for p in plan.get("unmapped", []) if not MUTATION_PLAN.match(p.replace("\\", "/"))]
    if unmapped:
        return REFUSED, ("no test covers " + ", ".join(unmapped) + ": map each in tests/testmap.yaml or give it a "
                         "test (`fieldkit testcost unmapped --all`)")
    wide_tests = present(REPO_WIDE_TESTS) if plan.get("changed") else ()      # only a change that names files has code
    tests = sorted({t.replace("\\", "/") for t in plan.get("tests", [])} | set(wide_tests))
    return tests, f"{len(tests)} test file(s) cover the change"


def present(tests, root="."):
    """-> the selected test files that still exist: a pull request that deletes a test file must not make pytest
    fail on "file not found" (PR 552). A deleted file has nothing left to run."""
    return [t for t in tests if (Path(root) / t).exists()]


def checkout_head():
    return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()


def read_selection(path, head):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != 1 or data.get("head") != head:
        raise ValueError("selection does not match the checked out commit")
    tests = data["tests"]
    if tests is not None and (not isinstance(tests, list) or any(
            not isinstance(t, str) or not t.startswith("tests/") or "\\" in t or ".." in PurePosixPath(t).parts
            for t in tests)):
        raise ValueError("invalid test paths in selection")
    return tests, data["why"]


def read_durations_block(path):
    """-> the durations block of a selection file (None when it has none)."""
    return json.loads(Path(path).read_text(encoding="utf-8")).get("durations")


def durations_block(path, tests, base):
    """-> (block, error): the weights every shard splits by, or why the selection must fail closed (ciplan.block)."""
    from fieldkit.method import ciplan

    selected = tests if tests is not None else sorted(p.as_posix() for p in Path("tests").rglob("test_*.py"))
    added = []
    if base and base != "full" and set(base) != {"0"}:
        r = subprocess.run(["git", "diff", "--diff-filter=A", "--name-only", f"{base}...HEAD"], capture_output=True, text=True)
        added = [x.replace("\\", "/") for x in r.stdout.split()] if r.returncode == 0 else []
    return ciplan.block(ciplan.read(path), selected, added, full=base == "full")


def option(argv, name):
    if name not in argv:
        return None
    index = argv.index(name)
    argv.pop(index)
    return argv.pop(index)


def shard_log(shard):
    return Path(os.environ["RUNNER_TEMP"]) / f"fieldkit-pytest-{(shard or '1').split('/')[0]}.log"


def tee(cmd, log):
    """Run cmd, echo its output live and keep it in `log` (C6 reads the log to find a hung test)."""
    env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
    with log.open("wb") as keep, subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env) as proc:
        for raw in proc.stdout:
            keep.write(raw)
            sys.stdout.write(raw.decode("utf-8", "replace"))
            sys.stdout.flush()
    return proc.returncode


def receipt_rc(rc, skip_nodes):
    """C5: pytest exits 5 ("no tests collected") when receipts deselected every test of the pending files.
    That shard has nothing left to run, so it passes; any other code, or 5 without receipts, stays as it was."""
    if rc == 5 and skip_nodes:
        print(f"ci-tests: all {len(skip_nodes)} remaining tests already passed by receipt; pytest exit 5 counts as 0",
              flush=True)
        return 0
    return rc


def planned_rc(rc, record):
    """G15.40: a green run in which a planned test was never reached is red. The ids come from pytest itself."""
    lost = record.get("not_run") or []
    if rc == 0 and lost:
        print(f"::error::ci-tests: {len(lost)} of {record.get('planned', '?')} planned tests never ran: "
              + ", ".join(lost[:10]), flush=True)
        return 1
    return rc


def flaky_skips(tests, head_ref=None, path=None):
    """-> pytest `--deselect` arguments for the listed flaky tests, in a batch run only; each is said out loud."""
    from fieldkit.method import flaky

    args, late = [], []
    summary_file = os.getenv("GITHUB_STEP_SUMMARY")
    for node, rec in sorted(flaky.quarantined(tests, head_ref, path).items()):
        expired = flaky.status(rec)["expired"]
        line = ("EXPIRED quarantine (fix or drop it): " if expired else "quarantined ") + flaky.describe(node, rec)
        print(f"::{'error' if expired else 'warning'}::{line}", flush=True)
        if summary_file:
            with open(summary_file, "a", encoding="utf-8") as handle:
                handle.write(line + chr(10))
        if expired:
            late.append(node)          # an expired quarantine is not skipped any more and turns the run red
        else:
            args += ["--deselect", node]
    if late:
        raise SystemExit(3)
    return args


def failure_annotations(report, limit=8):
    """-> one `::error` line per failed test of a junit report. The run page shows annotations to anyone; the log needs
    a sign-in, so an agent with no credential saw "exit code 2" and nothing else (2026-12-11, PR 1047: three blind
    rounds)."""
    import xml.etree.ElementTree as ET

    try:
        cases = ET.parse(report).getroot().iter("testcase")
        out = []
        for case in cases:
            bad = next((x for x in case if x.tag in ("failure", "error")), None)
            if bad is not None:
                why = " ".join((bad.get("message") or "").split())[:300]
                node = f"{case.get('file') or case.get('classname')}::{case.get('name')}"
                out.append(f"::error title=test failed::{node}: {why}".replace("%", "%25"))
        return out[:limit]
    except (OSError, ET.ParseError):
        return []


def run_checked(cmd, tests, shard):
    """C6: a hung test (pytest-timeout) gets one automatic re-run of the shard; hanging twice is quarantine."""
    rc = run_tests(cmd, tests, shard)
    if rc == 0 or os.getenv("GITHUB_ACTIONS") != "true":
        return rc
    from fieldkit.method import cihang

    log = shard_log(shard)
    text = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
    node = cihang.hung_node(text)
    if not node or cihang.other_failures(text):
        return rc
    print(f"ci-tests: HANG 1/2 {node}: re-running this shard once", flush=True)
    log.unlink(missing_ok=True)
    rc2 = run_tests(cmd, tests, shard)
    text2 = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
    if rc2 == 0:
        print(f"ci-tests: HANG-FLAKE {node} hung once and passed on the re-run", flush=True)
        print(f"::warning::HANG-FLAKE {node} hung once and passed on the re-run", flush=True)
        return 0
    if cihang.hung_node(text2) == node:
        print(f"ci-tests: HANG-QUARANTINE {node} hung twice. Add to .github/quarantine.yaml under tests:", flush=True)
        print(cihang.quarantine_line(node, os.getenv("GITHUB_RUN_ID", "")), flush=True)
    return rc2


def deadline_cap(default=1680, spent=None):
    """-> the most seconds the shard's own containment may give pytest: under the step's GitHub timeout
    (FIELDKIT_STEP_BUDGET_S, set by tests.yml), minus what this step already spent before pytest (selection, the
    reuse-evidence reads), with 60 s to stop the tree and print the hung test.
    2026-12-09: the cap was 1680 s against a 600 s step timeout, so GitHub's kill always came first; on Windows it could
    not end the process tree and the shard hung 36-53 min until the run was cancelled, with no log kept.
    2026-12-10 (PR 990): the reuse reads took 87 s, so 540 s from pytest's start ran past the 600 s step and GitHub's
    kill came first again; the time already spent now counts.
    2026-12-22 (PR 2259): two shards still passing tests were ended at 523 s. The step's own limit is the only wall;
    `default` is for a run with no step budget, and a stuck test is ended by cistall, on no progress."""
    try:
        step = int(os.environ.get("FIELDKIT_STEP_BUDGET_S") or 0)
    except ValueError:
        step = 0
    if step <= 120:
        return default
    spent = time.monotonic() - STARTED if spent is None else spent
    return max(60, int(step - 60 - spent))


def last_test_line(path, size=4096):
    """-> the last non-empty line of the log's tail ('' if none). X9 (d): a runner that freezes keeps no log, but the
    run page keeps the heartbeat lines, so each heartbeat names the test pytest was last seen on."""
    try:
        with Path(path).open("rb") as handle:
            handle.seek(0, os.SEEK_END)
            handle.seek(max(0, handle.tell() - size))
            tail = handle.read().decode("utf-8", "replace")
    except OSError:
        return "log unreadable"          # G19.305: not "no test name": the heartbeat says it could not look
    lines = [line.strip() for line in tail.splitlines() if line.strip()]
    return lines[-1][:200] if lines else ""


GONE = re.compile(r"fatal exception|worker '?\w+'? crashed|node down|Fatal Python error", re.I)
QUIET_GRACE_S = 120                  # after the longest one test may run: its dump, its worker's end, the next line


def quiet_proof(quiet_s, cmd, text):
    """-> the proof that a test run cannot end by itself, or "". With -vv every finished test writes a line, and
    cistall ends any ONE test at --stall-max seconds. So no new line for longer than that (plus QUIET_GRACE_S) means
    no test is running: a worker is gone and pytest waits for it. Never time alone: the bound is the test limit.
    2026-12-27 (run 52077295182): a worker died at 07:53, the last test ended at 08:06, the shard sat until 09:20."""
    most = next((int(a.split("=", 1)[1]) for a in cmd if str(a).startswith("--stall-max=")), 0)
    if not most or quiet_s <= most + QUIET_GRACE_S:
        return ""
    lines = text.splitlines()
    ended = sum(1 for line in lines if re.search(r"\] (PASSED|FAILED|SKIPPED|ERROR|XFAIL|XPASS) ", line))
    asked = re.search(r"workers? \[(\d+) items\]", text)
    cause = next((line.strip()[:160] for line in lines if GONE.search(line)), "no crash line in the log")
    return (f"NO TEST ENDED for {quiet_s:.0f} s and one test may run {most} s at most: a worker is gone "
            f"({ended} of {asked.group(1) if asked else '?'} tests ended; first sign: {cause})")


def run_tests(cmd, tests, shard, clock=None):
    """Bound PR shards, stream their progress, and stop only the shard's process tree."""
    if os.getenv("GITHUB_ACTIONS") == "true" and os.getenv("RUNNER_TEMP") and (
            not shard or os.getenv("GITHUB_EVENT_NAME") != "pull_request"):
        return tee(cmd, shard_log(shard))
    if not shard or os.getenv("GITHUB_ACTIONS") != "true" or os.getenv("GITHUB_EVENT_NAME") != "pull_request":
        return subprocess.call(cmd)

    import codecs
    import time

    from fieldkit.core import contain, liveness

    deadline = deadline_cap()            # never a multiple of the planned time: a slow runner is not a stuck one
    log = shard_log(shard)
    clock = clock or time.monotonic
    start = next_heartbeat = grew = clock()
    offset = 0
    decoder = codecs.getincrementaldecoder("utf-8")("replace")

    def progress(final=False):
        nonlocal offset, next_heartbeat, grew
        with log.open("rb") as output:
            output.seek(offset)
            chunk = output.read()
            offset = output.tell()
        now = clock()
        if chunk:
            grew = now
        if text := decoder.decode(chunk, final=final):
            print(text, end="", flush=True)
        if not final and now >= next_heartbeat:
            state = "active" if now - grew < 60 else f"NO NEW LINE for {now - grew:.0f}s"   # never "active" on a guess
            print(f"ci-tests: shard {shard} {state} {now - start:.0f}s / {deadline:.0f}s; log {offset} bytes; last: {last_test_line(log)}",
                  flush=True)
            next_heartbeat = now + 60

    def stuck():
        quiet = clock() - grew
        if not quiet_proof(quiet, cmd, ""):                 # the log is read only once the bound is passed
            return ""
        why = quiet_proof(quiet, cmd, log.read_text(encoding="utf-8", errors="replace") if log.is_file() else "")
        print(f"::error title=test part {shard} held::{why}", flush=True)
        return why

    env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
    label = f"CI {os.environ.get('RUNNER_OS', '')} shard {shard}"
    with liveness.beacon("ci-tests", f"shard-{shard.split('/')[0]}", label) as beacon:
        result = contain.run(cmd, label=label, deadline_s=deadline, beacon=beacon, idle_s=360,
                             env=env, stdout_path=log, merge=True, on_tick=progress, stop=stuck)
        if log.is_file():
            progress(final=True)
    print(f"ci-tests: {label} {result.status} in {result.seconds:.1f}s"
          + (f": {result.why}" if result.why else ""), flush=True)
    if result.err:
        print(result.err, file=sys.stderr)
    return result.rc


def saved_seconds(files):
    """Estimated machine-seconds not spent: the planned duration of each reused test file (the shard budget, 30 s when
    unknown). An estimate, said so."""
    try:
        from fieldkit.method import shard as durations
        budget = durations.load()
    except Exception:
        budget = {}
    return int(sum(budget.get(name, 30) for name in (files or [])))


def reuse_record(reused, ran, durations_of=None):
    """G12.4 item 5: reuse.json - heads read, files reused, files run, the reason when nothing was reused."""
    try:
        from ci_file_proof import LAST
        last = dict(LAST)
    except ImportError:
        last = {}
    files = sorted(durations_of or last.get("files_reused") or [])
    return {"reused": reused, "ran": ran, "heads": last.get("heads", []), "receipts": last.get("receipts", 0),
            "files_reused": len(files), "files_run": last.get("files_run", 0), "reason": last.get("reason", ""),
            "saved_s": saved_seconds(files)}


def summary(reused, ran, single=0, proof=None, durations_of=None):
    """C5: one line the release and the PR can quote: how many tests were reused and how many ran."""
    record = reuse_record(reused, ran, durations_of)
    line = (f"ci-tests: reused {reused} / ran {ran} tests ({single} single tests skipped by receipt); "
            f"{record['files_reused']} test files not run, about {record['saved_s'] // 60} min saved")
    print(line, flush=True)
    for path in filter(None, (os.getenv("GITHUB_STEP_SUMMARY"),)):
        try:
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(line + chr(10))
        except OSError:
            pass
    if proof:
        try:
            (Path(proof).parent / "reuse.json").write_text(json.dumps(record), encoding="utf-8")
        except OSError:
            pass


def _main(argv):
    merged = "--merged" in argv                      # a push to main: skip a tree the pull request already tested
    argv = [x for x in argv if x != "--merged"]
    try:
        shard = option(argv, "--shard")
        incoming = option(argv, "--read-selection")
        outgoing = option(argv, "--write-selection")
        durations_file = option(argv, "--durations")
        if incoming and outgoing:
            raise ValueError("cannot read and write a test selection in the same step")
        tests, why = (read_selection(incoming, checkout_head()) if incoming
                      else selection(argv[1] if len(argv) > 1 else "full", merged))
        block = read_durations_block(incoming) if incoming else None
        if outgoing and tests is not REFUSED:
            record = {"schema": 1, "head": checkout_head(), "tests": tests, "why": why, **SELECTIONS}
            if durations_file:
                from fieldkit.method import ciplan

                found, err = durations_block(durations_file, tests, argv[1] if len(argv) > 1 else "full")
                if err:
                    print(f"ci-tests: REFUSED - {err}")
                    return 1
                record["durations"] = found
                if found.get("estimated"):
                    print(f"::warning::durations estimated: {found['estimated']}")
                if found.get("degraded"):
                    print(f"::warning::durations degraded: {found['degraded']}")
                print("ci-tests:", ciplan.explain(found))
            Path(outgoing).write_text(json.dumps(record), encoding="utf-8")
            print("ci-tests:", why)
            return 0
    except (IndexError, KeyError, OSError, ValueError, AttributeError, subprocess.SubprocessError) as exc:
        print(f"ci-tests: REFUSED - selection unavailable: {exc}")
        return 1
    print("ci-tests:", why)
    hang_weights = {}
    if tests is not REFUSED and tests:
        tests = present(tests)
    if shard and tests is not REFUSED and tests != []:   # the whole suite (tests None) is every test file, split
        from fieldkit.method import shard as sh
        every = tests if tests is not None else sorted(p.as_posix() for p in Path("tests").rglob("test_*.py"))
        from fieldkit.method import ciplan

        weights = ((block or {}).get("weights") or {}).get(ciplan.os_key()) or sh.load()
        hang_weights = weights
        tests = sh.pick(every, weights, shard)
        print(f"ci-tests: shard {shard}: {len(tests)} file(s)")
        if not tests:
            return 0
    if tests is REFUSED:
        print("ci-tests: REFUSED - no test was run", flush=True)
        return 1
    if tests == []:
        return 0
    skip_nodes, reused_files = set(), 0
    evidence_token = os.environ.pop("FIELDKIT_CI_READ_TOKEN", "")
    rerun = os.getenv("GITHUB_RUN_ATTEMPT", "1") != "1"          # G18.131: also in a full batch, whose tree is the same
    if os.getenv("FIELDKIT_REUSE_CI") == "1" and (rerun or not batch_full()):
        import ci_file_proof

        selected = tests if tests is not None else sorted({path.as_posix() for root in (Path("tests"), Path("local/tests"))
                                                          for pattern in ("test_*.py", "*_test.py")
                                                          for path in root.rglob(pattern)})
        if selected:
            if rerun and hasattr(ci_file_proof, "reuse_rerun"):
                pending, skip_nodes, reused_files = ci_file_proof.reuse_rerun(selected, token=evidence_token)
            elif hasattr(ci_file_proof, "reuse_plan"):
                pending, skip_nodes, reused_files = ci_file_proof.reuse_plan(
                    selected, token=evidence_token, repair=os.getenv("GITHUB_EVENT_NAME") == "pull_request")
            else:                                     # an older module: file level only
                pending, skip_nodes, reused_files = ci_file_proof.reuse(selected, token=evidence_token), set(), 0
            if tests is not None or pending != selected:
                tests = pending
            carried = dict(getattr(ci_file_proof, "LAST", {}).get("files_reused") or {})
            if carried:                               # G12.4: the cancelled-run salvage step hands these on
                (Path(os.environ.get("RUNNER_TEMP", ".")) / "fieldkit-reused.json").write_text(json.dumps(carried), encoding="utf-8")
            if tests == []:
                if os.getenv("FIELDKIT_TEST_EVIDENCE") and carried:
                    identity = ci_file_proof.context()
                    if identity:
                        ci_file_proof.write_carry(Path(os.environ["FIELDKIT_TEST_EVIDENCE"]), identity, carried)
                summary(len(selected), 0, proof=os.getenv("FIELDKIT_TEST_EVIDENCE"), durations_of=carried)
                return 0
    proof = os.getenv("FIELDKIT_TEST_EVIDENCE")
    nodes_out = None
    if skip_nodes:
        skip_file = Path(os.environ.get("RUNNER_TEMP", ".")) / "fieldkit-skip-nodes.json"
        skip_file.write_text(json.dumps(sorted(skip_nodes)), encoding="utf-8")
        os.environ["FIELDKIT_SKIP_NODES"] = str(skip_file)
    if proof:
        nodes_out = Path(os.environ.get("RUNNER_TEMP", ".")) / "fieldkit-nodes.json"
        os.environ["FIELDKIT_NODES_OUT"] = str(nodes_out)
    cmd = [sys.executable, "-m", "pytest", "-q", "-rsf"]
    if os.getenv("GITHUB_ACTIONS") == "true":
        from fieldkit.method import cihang, ciplan

        hang = ciplan.load_config().get("hang")
        limit = cihang.timeout_for(hang_weights, hang)
        # thread method: the only one that works on Windows; it ends the process, and run_checked re-runs the shard once
        # W3: a test is ended only when it shows no progress (no CPU time) for `limit` s, never for being slow
        cmd.extend(["-vv", "-p", "fieldkit.method.cistall", f"--stall-idle={limit}",
                    f"--stall-max={cihang.test_limit_seconds(hang)}"])   # its dump: only when stuck
        # C7: the runner has several cores; `serial` tests share one xdist group (tests/conftest.py)
        from fieldkit.method import cirunner

        fp = cirunner.fingerprint()
        workers = os.getenv("FIELDKIT_XDIST") or str(cirunner.workers(fp, ciplan.load_config().get("runner")))
        print(cirunner.describe(fp, workers), flush=True)
        cmd.extend(["-n", workers, "--dist", "loadgroup"])
        cmd.extend(stop_after(os.environ))
        print(f"ci-tests: per-test no-progress limit {limit}s (hang config {hang})", flush=True)
        cmd.extend(cihang.deselect_args(cihang.load_quarantine(), tests))
        cmd.extend(flaky_skips(tests))
    cmd.extend(tests or [])
    if proof and tests:
        from ci_file_proof import context, write_receipt

        identity = context()
        if identity:
            report = Path(os.environ["RUNNER_TEMP"]) / "fieldkit-test-report.xml"
            cmd.extend(["--junitxml", str(report), "-o", "junit_family=xunit1"])
            print("ci-tests:", " ".join(cmd), flush=True)
            status = receipt_rc(run_checked(cmd, tests, shard), skip_nodes)
            if status != 0:
                print("\n".join(failure_annotations(report)), flush=True)
            if report.is_file():                      # C1: every shard hands its junit to the durations job
                import shutil
                Path(proof).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(report, Path(proof).parent / "junit.xml")
            passed_nodes, ran, record = [], 0, {}
            try:
                record = json.loads(nodes_out.read_text(encoding="utf-8"))
                passed_nodes = record.get("passed", [])
                ran = len(passed_nodes) + len(record.get("failed", []))
            except (OSError, ValueError, AttributeError):
                pass
            if not report.is_file():                  # G19.158: a timed-out shard wrote no report: no receipt from nothing
                print(f"ci-tests: shard {shard} ended with no test report (timed out or killed); last: "
                      f"{last_test_line(shard_log(shard)) if shard else 'unknown'}; no receipt written", flush=True)
                status = status or 1                  # nothing proves that the tests passed
            elif status == 0 or passed_nodes:         # C5: a red run still records what passed
                import ci_file_proof as _cfp
                write_receipt(Path(proof), report, tests, identity, nodes=passed_nodes,
                              reused=getattr(_cfp, "LAST", {}).get("files_reused"), unrun=record.get("not_run") or ())
            summary(reused_files + len(skip_nodes), ran, len(skip_nodes), proof,
                    durations_of=getattr(sys.modules.get("ci_file_proof"), "LAST", {}).get("files_reused"))
            return planned_rc(status, record)
    print("ci-tests:", " ".join(cmd), flush=True)
    return receipt_rc(run_checked(cmd, tests, shard), skip_nodes)


def leftover_processes(since, root=None):
    """G17.26: processes this run started that outlived it (a pytest worker, a test's child, its console holder's cmd).

    Looked for by what they run (pytest, the workspace path) and when they began, not by parentage: the parent that
    started them is already gone. This process and its ancestors are never counted."""
    try:
        import psutil
    except ImportError:
        return []
    root = (root or os.getenv("GITHUB_WORKSPACE") or os.getcwd()).replace("\\", "/").lower()
    mine = {os.getpid()}
    try:
        mine |= {p.pid for p in psutil.Process().parents()}
    except psutil.Error:
        pass
    out = []
    for proc in psutil.process_iter():
        try:
            if proc.pid in mine or proc.create_time() < since:
                continue
            cmd = " ".join(proc.cmdline()).replace("\\", "/").lower()
            if proc.status() != psutil.STATUS_ZOMBIE and ("pytest" in cmd or root in cmd):
                out.append(f"{proc.pid} {cmd[:90]}")
        except psutil.Error:
            pass
    return out


def main(argv):
    since = time.time() - 1
    rc = _main(argv)
    if (sys.platform == "win32" and os.getenv("GITHUB_ACTIONS") == "true"
            and os.getenv("GITHUB_EVENT_NAME") == "pull_request" and rc == 0):
        left = leftover_processes(since)
        if left:
            print("ci-tests: LEAK - the tests left these processes running (the PR that adds a leak goes red):\n  "
                  + "\n  ".join(left), flush=True)
            return 3
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))
