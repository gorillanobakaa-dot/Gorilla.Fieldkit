"""Write and reuse passing test-file receipts from the trusted Fieldkit tests workflow."""

import functools
import hashlib
import importlib.metadata
import json
import math
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as xml
from pathlib import Path

INPUTS = Path(".github/test-proof-inputs.json")
COMMON_INPUTS = (".gitattributes", ".github/test-proof-inputs.json", ".github/ci_file_proof.py",
                 ".github/ci_tests.py", ".github/workflows/tests.yml", ".github/workflows/release.yml",
                 "pyproject.toml", "tests/conftest.py")
RELEASE_FIXTURES = {
    ("tests/test_releasecandidate.py", "test_draft_recovers_an_interrupted_upload_without_changing_latest"): "release",
    ("tests/test_emerge_repair.py", "test_reuse_requires_the_same_runtime_dependencies"): "emergency-repair",
}


def idle_window():
    """Seconds with NO progress before a helper is given up: `hang.idle` of .github/ci.yaml (the CI watchdog's own
    window), never a fixed limit. A slow machine or a slow network that still makes progress is never stopped."""
    try:
        from fieldkit.method import ciplan
        return float(ciplan.load_config()["hang"]["idle"])
    except Exception as e:                             # no config to read: the watchdog's documented least window
        print(f"::warning title=fallback::ci.yaml hang.idle unreadable ({type(e).__name__}); idle window 120 s", file=sys.stderr)
        return 120.0


def progress(proc):
    """CPU seconds plus bytes read and written by the process tree: any change is progress (a 5400 rpm disk or a slow
    download uses little CPU but moves bytes)."""
    import psutil
    total = 0.0
    try:
        root = psutil.Process(proc.pid)
        for p in [root, *root.children(recursive=True)]:
            try:
                total += sum(p.cpu_times()[:2])
                io = p.io_counters()
                total += (getattr(io, "read_bytes", 0) + getattr(io, "write_bytes", 0)
                          + getattr(io, "other_bytes", 0)) / 1e6
            except (psutil.Error, AttributeError, NotImplementedError):
                continue
    except psutil.Error:
        pass
    return total


def command(*args, env=None, idle=None, clock=time.monotonic, sample=progress, tick=1.0):
    """Run a helper until it ends. It is stopped only after `idle` seconds with no progress at all (owner 2026-12-21:
    old laptops, 4 GB, slow networks; a time limit is only the waiter's, never a reason to give up working code)."""
    idle = idle_window() if idle is None else idle
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(args, stdout=out, stderr=err, env=env)
        seen, since = sample(proc), clock()
        while proc.poll() is None:
            try:
                proc.wait(timeout=tick)
            except subprocess.TimeoutExpired:
                now, used = clock(), sample(proc)
                if used != seen:
                    seen, since = used, now
                elif now - since >= idle:
                    proc.kill()
                    proc.wait()
                    raise subprocess.TimeoutExpired(args, idle, output=b"no progress")
        out.seek(0)
        err.seek(0)
        text, problem = out.read().decode("utf-8", "replace"), err.read().decode("utf-8", "replace")
    if proc.returncode:
        raise subprocess.CalledProcessError(proc.returncode, args, output=text, stderr=problem)
    return text.strip()


def context():
    image = {name: os.getenv(name) for name in ("ImageOS", "ImageVersion", "RUNNER_OS", "RUNNER_ARCH")}
    if not all(image.values()) or os.getenv("GITHUB_ACTIONS") != "true":
        return None
    packages = sorted((d.metadata["Name"].lower(), d.version) for d in importlib.metadata.distributions()
                      if d.metadata["Name"].lower() != "fieldkit")
    return {"tree": command("git", "rev-parse", "HEAD^{tree}"), "image": image,
            "python": platform.python_version(), "git": command("git", "--version"),
            "packages": hashlib.sha256(json.dumps(packages).encode()).hexdigest()}


@functools.lru_cache(maxsize=1)
def head_entries():
    """G19.54: every path of HEAD (trees too) in one `git ls-tree`, as the line `git ls-tree HEAD -- PATH` prints."""
    rows = {}
    for record in command("git", "ls-tree", "-r", "-t", "-z", "HEAD").split("\0"):
        head, _, path = record.partition("\t")
        if path:
            rows[path] = f"{head}\t{path}"
    return rows


def head_entry(path):
    return head_entries().get(path, "")


def scoped_inputs(files, declarations=None, lookup=None):
    """Opt into cross-tree reuse only for an explicitly scoped test with all declared paths present in Git."""
    if declarations is None:
        declarations = json.loads(INPUTS.read_text(encoding="utf-8"))
    lookup = lookup or head_entry
    fingerprints = {}
    seen = {}
    for name in files:
        extra = declarations.get(name)
        if not isinstance(extra, list):
            continue
        paths = [name, *COMMON_INPUTS, *extra]
        if any(not isinstance(p, str) or not re.fullmatch(r"[\w.-]+(?:/[\w.-]+)*", p)
               or set(p.split("/")) & {".", ".."} for p in paths):
            continue
        paths = sorted(set(paths))
        for path in paths:
            if path not in seen:
                seen[path] = lookup(path)
        if all(seen[path] for path in paths):
            content = json.dumps([(path, seen[path]) for path in paths])
            fingerprints[name] = hashlib.sha256(content.encode()).hexdigest()
    return fingerprints


def passed_files(report):
    passing, incomplete = set(), set()
    for case in report.iter("testcase"):
        filename = case.get("file", "").replace("\\", "/")
        if not filename:
            continue
        if any(case.find(result) is not None for result in ("error", "failure", "skipped")):
            incomplete.add(filename)
        else:
            passing.add(filename)
    return passing - incomplete


def write_receipt(output, report, selected, identity, inputs=None, nodes=None, reused=None, unrun=()):
    """`nodes` (C5): node ids that passed, from the pytest hook; recorded even when the run was red. `unrun`: planned
    tests a red run stopped before; their files did not pass, whatever the report says of their other tests."""
    junit = xml.parse(report)
    matched = sorted((set(selected) & passed_files(junit)) - {n.split("::", 1)[0] for n in unrun})
    timings = {}
    counts = {}
    for case in junit.iter("testcase"):
        filename = case.get("file", "").replace("\\", "/")
        label = RELEASE_FIXTURES.get((filename, case.get("name")))
        if label and filename in selected and not any(case.find(x) is not None for x in ("error", "failure", "skipped")):
            duration = float(case.get("time", "nan"))
            if math.isfinite(duration) and duration >= 0:
                timings[label] = duration
                counts[label] = {item.get("name").removeprefix("fieldkit_fixture_"): int(item.get("value"))
                                 for item in case.findall("properties/property")
                                 if item.get("name", "").startswith("fieldkit_fixture_")
                                 and item.get("value", "").isdigit()}
    nodes = sorted(n for n in (nodes or []) if isinstance(n, str) and n.split("::", 1)[0] in selected)
    reused = clean_reused(reused)
    if matched or timings or nodes or reused:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps({"schema": 3 if nodes else 2, "context": identity, "passed": matched,
                                     "inputs": scoped_inputs(matched) if inputs is None else inputs,
                                     "nodes": nodes, "reused": reused,
                                     "fixture_seconds": timings, "fixture_counts": counts}), encoding="utf-8")
    print(f"ci-tests: recorded passes for {len(matched)} of {len(selected)} test files, {len(nodes)} tests", flush=True)


def clean_reused(reused):
    """{file: run id it was first proven in}: the files this run did not run because an earlier run had them green."""
    return {k: str(v) for k, v in sorted((reused or {}).items()) if isinstance(k, str) and k.endswith(".py")}


def write_carry(output, identity, reused, nodes=None):
    """G12.4: a receipt with no junit report. Used when every selected file was reused (nothing ran) and when a run was
    cancelled (`salvage`): what was reused or passed so far is handed on, so a chain of pushes never loses it."""
    reused, nodes = clean_reused(reused), sorted(n for n in (nodes or []) if isinstance(n, str))
    if not (reused or nodes):
        return False
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({"schema": 3, "context": identity, "passed": [], "inputs": {}, "nodes": nodes,
                                  "reused": reused, "fixture_seconds": {}, "fixture_counts": {}}), encoding="utf-8")
    return True


def _said(result):
    """G19.305: three answers, three words: no receipt (could not build one), nothing passed, or what was kept."""
    return "no receipt (no run identity)" if result is None else result or "nothing to keep (nothing passed)"


def salvage(output, nodes_file, carried_file):
    """G12.4 item 1: a run a newer push cancels never reaches write_receipt. The workflow runs this in an `always()` step:
    when no receipt exists it is built from the node record pytest keeps on disk every 15 s and from the files reused.
    Returns what it wrote: '' = nothing to keep, 'receipt exists' = left alone, None = no identity, so no receipt."""
    if Path(output).is_file():
        return "receipt exists"
    identity = context()
    if not identity:
        return None
    try:
        record = json.loads(Path(nodes_file).read_text(encoding="utf-8"))
        nodes = [n for n in record.get("passed", []) if isinstance(n, str)]
    except (OSError, ValueError, AttributeError):
        nodes = []
    try:
        carried = json.loads(Path(carried_file).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        carried = {}
    if not isinstance(carried, dict):
        carried = {}
    done = write_carry(Path(output), identity, carried, nodes)
    return f"{len(clean_reused(carried))} reused files, {len(nodes)} passed tests" if done else ""


def trusted_run(run, repo, head, red_ok=False):
    return (run.get("head_sha") == head and (run.get("head_repository") or {}).get("full_name") == repo
            and run.get("status") == "completed"
            and (run.get("conclusion") == "success" or (red_ok and run.get("conclusion") in ("failure", "cancelled")))   # G12.4: a run a newer push cancelled kept its passes
            and run.get("event") in ("pull_request", "push", "workflow_dispatch")
            and run.get("path", "").split("@", 1)[0] == ".github/workflows/tests.yml")


def missing_files(files, identity, receipts, inputs=None):
    remaining = set(files)
    inputs = inputs or {}
    environment = {key: value for key, value in identity.items() if key != "tree"}
    for proof in receipts:
        if (not isinstance(proof, dict) or proof.get("schema") not in (1, 2, 3)
                or not isinstance(proof.get("passed"), list) or not all(isinstance(p, str) for p in proof["passed"])):
            continue
        prior = proof.get("context")
        if prior == identity:
            remaining.difference_update(proof["passed"])
        elif (proof["schema"] in (2, 3) and isinstance(prior, dict) and "tree" in prior
              and {key: value for key, value in prior.items() if key != "tree"} == environment
              and isinstance(proof.get("inputs"), dict)):
            remaining.difference_update(name for name in proof["passed"]
                                        if name in inputs and proof["inputs"].get(name) == inputs[name])
        if not remaining:
            break
    return [name for name in files if name in remaining]


def receipts_of(repo, run_id, attempt, system, env=None):
    """The proof files one attempt of one run left, or nothing when it left none."""
    with tempfile.TemporaryDirectory(prefix="fieldkit-ci-evidence-") as folder:
        try:
            command("gh", "run", "download", str(run_id), "-R", repo,
                    "-p", f"test-pass-{system}-*-attempt-{attempt}", "-D", folder, env=env)
        except subprocess.CalledProcessError as error:       # older successful runs may have no receipts
            said = str(error.stderr or error).strip().splitlines()[:1]
            print(f"ci-tests: no result files read from run {run_id} attempt {attempt}: {''.join(said)[:200]}", flush=True)
            return
        for path in Path(folder).rglob("proof.json"):
            proof = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(proof, dict):
                yield proof


def earlier_attempts():
    """(run id, attempts before this one): a re-run of failed jobs is the same run with a higher attempt."""
    run_id, attempt = os.getenv("GITHUB_RUN_ID", ""), os.getenv("GITHUB_RUN_ATTEMPT", "")
    return (run_id, range(1, int(attempt))) if run_id.isdigit() and attempt.isdigit() else ("", range(0))


def rerun_plan(files, identity, proofs):
    """(files to run, tests to skip) on a re-run: what an earlier attempt of THIS run passed on the same files, runner
    image and packages is not run again; the failed test and those never reached are (G18.131)."""
    same = [p for p in proofs if p.get("context") == identity]
    carried = {n for p in same for n in clean_reused(p.get("reused") if isinstance(p.get("reused"), dict) else {})}
    pending = [name for name in files if name not in carried]
    nodes = {n for p in same if isinstance(p.get("nodes"), list) for n in p["nodes"] if isinstance(n, str)}
    return pending, {n for n in nodes if n.split("::", 1)[0] in set(pending)}


def reuse_rerun(files, token=""):
    """`rerun_plan` with the records GitHub keeps; anything unreadable runs every selected test."""
    try:
        identity, repo = context(), os.getenv("GITHUB_REPOSITORY", "")
        run_id, attempts = earlier_attempts()
        if not (identity and run_id):
            return files, set(), 0
        env = dict(os.environ, GH_TOKEN=token) if token else None
        proofs = [p for n in attempts for p in receipts_of(repo, run_id, n, identity["image"]["RUNNER_OS"], env)]
        pending, skip = rerun_plan(files, identity, proofs)
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
        print("ci-tests: the earlier attempt's record is unreadable; running all selected checks", flush=True)
        return files, set(), 0
    LAST.clear()
    LAST.update({"receipts": len(proofs), "selected": len(files), "files_run": len(pending),
                 "files_reused": {n: run_id for n in files if n not in pending},
                 "reason": "" if skip or len(pending) < len(files) else "the earlier attempt left no matching record"})
    print(f"ci-tests: re-run: {len(skip)} tests passed in an earlier attempt of this run and are not run again", flush=True)
    return pending, skip, len(files) - len(pending)


def receipts(repo, heads, system, token="", red_ok=False):
    env = dict(os.environ, GH_TOKEN=token) if token else None
    for head in heads:
        runs = json.loads(command("gh", "api", f"repos/{repo}/actions/workflows/tests.yml/runs?head_sha={head}&per_page=6",
                                  env=env))
        for run in runs["workflow_runs"]:
            if not trusted_run(run, repo, head, red_ok):
                print(f"ci-tests: run {run.get('id')} of {head[:9]} not read: {run.get('status')} {run.get('conclusion')}", flush=True)
                continue
            run_id, attempt = run["id"], run["run_attempt"]
            if type(run_id) is not int or type(attempt) is not int:
                continue
            for proof in receipts_of(repo, run_id, attempt, system, env):
                proof["_head"] = head
                proof["_run"] = run_id
                yield proof


def skippable_nodes(files, identity, receipts, deltas):
    """C5 repair rule: a node that passed in a previous head's receipt (same image, python, packages) is skipped when
    its file is still selected but not in the delta selection of that head (`deltas[head]` = files covering the diff
    since it). A head with no delta (the covering map failed or is unmapped) gives no reuse."""
    wanted = set(files)
    environment = {key: value for key, value in identity.items() if key != "tree"}
    skip = set()
    for proof in receipts:
        if not isinstance(proof, dict) or proof.get("schema") != 3 or not isinstance(proof.get("nodes"), list):
            continue
        prior = proof.get("context")
        if not isinstance(prior, dict) or {k: v for k, v in prior.items() if k != "tree"} != environment:
            continue
        delta = deltas.get(proof.get("_head"))
        if delta is None:
            continue
        skip.update(n for n in proof["nodes"] if isinstance(n, str) and n.split("::", 1)[0] in wanted
                    and n.split("::", 1)[0] not in delta)
    return skip


def reusable_files(files, identity, receipts, deltas, why=None, sources=None):
    """Owner rule (2026-12-21): a test file that passed at an earlier head of this pull request is not run again when
    nothing it covers changed since that head (it is not in that head's delta). A failed file is never in `passed`, so
    it always runs. Same environment (image, python, git, packages) required; an unknown delta reuses nothing.
    `why` (a dict) counts each reason a receipt gave nothing, so a shard says why it reused nothing."""
    why = {} if why is None else why
    wanted = set(files)
    environment = {key: value for key, value in identity.items() if key != "tree"}
    reuse = set()
    for proof in receipts:
        if not isinstance(proof, dict) or proof.get("schema") not in (2, 3) or not isinstance(proof.get("passed"), list):
            why["old receipt"] = why.get("old receipt", 0) + 1
            continue
        prior = proof.get("context")
        same_environment = isinstance(prior, dict) and {k: v for k, v in prior.items() if k != "tree"} == environment
        if not same_environment:
            why["other runner image or packages"] = why.get("other runner image or packages", 0) + 1
            continue
        delta = deltas.get(proof.get("_head"))
        if delta is None:
            why["change since that run could not be mapped"] = why.get("change since that run could not be mapped", 0) + 1
            continue
        carried = proof.get("reused") if isinstance(proof.get("reused"), dict) else {}   # G12.4: handed on by that run
        passed = {n for n in [*proof["passed"], *carried] if isinstance(n, str)}
        got = {n for n in passed if n in wanted and n not in delta}
        if not got:                                   # say exactly why this receipt gave nothing (owner 2026-12-21)
            if not passed & wanted:
                key = "its passed files are not selected here (e.g. %s vs %s)" % (
                    next(iter(sorted(passed)), "-"), next(iter(sorted(wanted)), "-"))
            else:
                key = "every passed file changed since that head (%d of %d covered by the change map)" % (
                    len(passed & wanted & delta), len(passed & wanted))
            why[key] = why.get(key, 0) + 1
        for n in got:
            reuse.add(n)
            if sources is not None:
                sources.setdefault(n, str(carried.get(n) or proof.get("_run") or ""))
    return reuse


def delta_files(head):
    """Test files covering the change since `head`, or None when it cannot be told."""
    try:
        plan = json.loads(command(sys.executable, "-m", "fieldkit", "testcost", "plan", "--base", head, "--json"))
    except (subprocess.SubprocessError, ValueError, OSError):
        return None
    if plan.get("unmapped") or not isinstance(plan.get("tests"), list):
        return None
    return {t.replace("\\", "/") for t in plan["tests"]}


def deltas_of(evidence):
    """{head: delta_files(head)}, asked once per head. A run leaves one receipt per shard: asked once per receipt,
    PR 1021's shards spent their whole 10 minutes here (run 48569810842) and ran no test."""
    heads = dict.fromkeys(proof.get("_head") for proof in evidence if isinstance(proof, dict))
    return {head: delta_files(head) for head in heads}


def reasons_of(why, evidence):
    return "; ".join(f"{k}: {v}" for k, v in sorted(why.items())) or (
        "sources changed" if evidence else "no earlier run of this pull request left results")


LAST = {}      # G12.4 item 5: what the last reuse_plan did (heads read, files reused with their run, files run, reason)


def pushed_heads(cwd=None):
    """The newest five commits of the pull request's own line. After the branch took main in, a plain `git log -5` named
    five commits of main, and the run of the push before was never read (3 of 4 re-pushed runs, 2026-12-24)."""
    return command("git", *(["-C", str(cwd)] if cwd else []), "log", "-5", "--first-parent", "--format=%H", "HEAD^2").split()


def reuse_plan(files, token="", repair=False):
    """(pending files, node ids to skip, count of reused test files). On a pull request `repair` also reads red runs."""
    started = time.monotonic()
    try:
        identity = context()
        repo = os.getenv("GITHUB_REPOSITORY", "")
        if not identity or not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
            return files, set(), 0
        heads = list(dict.fromkeys(command("git", "log", "-3", "--format=%H %P").split()))
        if repair:
            heads = list(dict.fromkeys(heads + pushed_heads()))
        if not heads or any(not re.fullmatch(r"[a-f0-9]{40}", head) for head in heads):
            return files, set(), 0
        evidence = list(receipts(repo, heads, identity["image"]["RUNNER_OS"], token=token, red_ok=repair))
        pending = missing_files(files, identity, evidence, scoped_inputs(files))
        skip, why, sources = set(), {}, {}
        if repair:
            deltas = deltas_of(evidence)
            same = reusable_files(pending, identity, evidence, deltas, why, sources)
            pending = [name for name in pending if name not in same]
            skip = skippable_nodes(pending, identity, evidence, deltas)
        if repair:
            print("ci-tests: change map per earlier head: " + ", ".join(
                f"{h[:9]}={'unknown' if d is None else len(d)}" for h, d in deltas.items()), flush=True)
        print(f"ci-tests: reused recorded passes for {len(files) - len(pending)} of {len(files)} test files, "
              f"{len(skip)} single tests, in {time.monotonic() - started:.2f} s", flush=True)
        if repair and len(pending) == len(files):
            reasons = reasons_of(why, evidence)
            print(f"ci-tests: nothing reused from {len(evidence)} earlier result file(s) of heads {', '.join(h[:9] for h in heads)}"
                  f" - {reasons}", flush=True)
        LAST.clear()
        LAST.update({"heads": [h[:9] for h in heads], "receipts": len(evidence), "selected": len(files),
                     "files_reused": {n: sources.get(n, "") for n in files if n not in pending},
                     "files_run": len(pending), "reason": "" if len(pending) < len(files) else reasons_of(why, evidence)})
        return pending, skip, len(files) - len(pending)
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
        print("ci-tests: previous file evidence unavailable; running all selected checks", flush=True)
        return files, set(), 0


def reuse(files, token=""):
    return reuse_plan(files, token)[0]


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "salvage":
    print("ci-tests: salvage -", _said(salvage(*sys.argv[2:5])))
