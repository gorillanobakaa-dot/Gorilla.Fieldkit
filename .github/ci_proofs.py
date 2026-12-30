"""Every proof plan (a *mutations*.yaml, in any folder) is run on GitHub, and only when something it depends on changed (G17.103).

    python .github/ci_proofs.py pick --ledger proofs.json --out picked.json [--most N] [--shards N]     the plans that need a run
    python .github/ci_proofs.py pick ... --only tests/a_mutations.yaml[,...] [--split yes]   these plans alone, one machine each;
                                                                       --split: one machine a rule (which rule kills a machine)
    python .github/ci_proofs.py run --picked picked.json --shard 3 --of 12 --out r3.json
    python .github/ci_proofs.py run --weak FOLDER --shard 1 --of 3 --out rw1.json       the rules still weak, on this system
    python .github/ci_proofs.py join --ledger proofs.json FOLDER                       exit 3 when a rule is held by no test

A plan proves that a test can fail: `fieldkit mutate` breaks one rule and the test has to go red. 407 plans, 3,859 rows: on
the one heavy slot of the laptop that is days (2026-12-23: 5 of 77 plans in 97 minutes), so nobody ran them all and a test
that holds nothing stayed hidden. A plan is keyed by its own text, the files it breaks and the tests it runs: the same key
was proven before and is not run again. A plan that is not clean keeps no key, so the next run looks again.

A rule its own tests do not hold is looked at twice more before it is called weak (the first whole run, 2026-12-24: 213
rules, for 54 of them only a test file the plan does not name runs the line): with the test files that ran its line (the
nightly coverage map), then on Windows, where the tests of Windows rules are not skipped."""
import argparse
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEST = re.compile(r"tests/(?:\w+/)*test_\w+\.py(?:::\w+)?")
JUDGED = ("CAUGHT", "SURVIVED", "REFUSED")
OTHERS_MOST = 20               # the test files of a second look: a line that more files run is a line everybody loads
TOTAL = re.compile(r"(\d+) caught, (\d+) survived, (\d+) refused")
MARK = "FIELDKIT_PROOF_OF"     # in the environment of everything a proof starts: what it left running is found by it
MACHINES_MOST = 200            # named plans run one machine a row; GitHub allows 256 jobs in one matrix
LIMITS = ROOT / "fieldkit" / "github" / "limits.yaml"


def machines(text=None):
    """-> how many parts a whole run is cut into, one for every machine of the working limit of fieldkit/github/limits.yaml (the measured total, else the
    most seen live, times use_pct). The workflow types no number and no cap: from 2026-12-24 to 27 it capped itself at 10
    machines, with no look at the measurement, and every whole run waited in three waves. Read with no YAML reader, because
    the pick step runs before Python is set up; tests/test_ci_proofs.py holds it equal to fieldkit.github.limits.working()."""
    text = LIMITS.read_text(encoding="utf-8") if text is None else text
    pct = int(re.search(r"^use_pct:\s*(\d+)", text, re.M).group(1))
    totals = {name: re.search(r"^  total:\s*(\d+)", part, re.M) for name, part in
              re.findall(r"^(measured|observed):(.*?)(?=^\S|\Z)", text, re.M | re.S)}
    total = totals.get("measured") or totals["observed"]
    return int(total.group(1)) * pct // 100


def broken_files(text):
    """-> the files a plan breaks."""
    return sorted(set(re.findall(r"^\s*-?\s*file:\s*['\"]?([^'\"\s#]+)", text, re.M)))


def with_own_tests(tests, text, root=ROOT):
    """-> `tests` and the test file named after each module the plan breaks. The first run on GitHub called a rule held by
    no test because the plan's command left out the file that holds it. With `-k` the plan chose its tests: they stay."""
    if "-k" in tests:
        return tests
    own = [Path(f).parent.name if Path(f).stem in ("core", "cli", "__init__") else Path(f).stem for f in broken_files(text)]
    own = [f"tests/test_{name}.py" for name in own]
    has = {t.split("::")[0] for t in tests}
    return tests + [t for t in dict.fromkeys(own) if t not in has and (root / t).is_file()]


def tests_of(plan, root=ROOT):
    """-> the pytest arguments of a plan: those of the command in its comments (tests, -k), else the test of its name."""
    said = [x.lstrip("# ").strip() for x in plan.read_text(encoding="utf-8").splitlines() if x.startswith("#")]
    out = []
    for line in (x for x in said if "pytest" in x):
        out += TEST.findall(line)
        try:
            words = shlex.split(line)
        except ValueError:
            words = line.split()
        out += [w.rstrip("/") for w in words if w.startswith("tests/") and (root / w).is_dir()]
        if out and "-k" in words[:-1]:
            out += ["-k", words[words.index("-k") + 1]]
        if out:
            return out
    own = plan.with_name(f"test_{plan.name.replace('_mutations.yaml', '')}.py").relative_to(root).as_posix()
    out = list(dict.fromkeys(TEST.findall(" ".join(said)))) or [own]
    return [t for t in out if (root / t.split("::")[0]).is_file()]


def key_of(plan, tests, root=ROOT):
    """-> what the result of this plan depends on: its text, the files it breaks, its tests."""
    text = plan.read_text(encoding="utf-8")
    files = set(broken_files(text)) | {t.split("::")[0] for t in tests if t.startswith("tests/")}
    h = hashlib.sha256(text.encode("utf-8") + " ".join(tests).encode("utf-8"))
    for f in sorted(files):
        p = root / f
        inside = sorted(p.rglob("*.py")) if p.is_dir() else [p]
        h.update(f.encode("utf-8") + b"".join(x.read_bytes() if x.is_file() else b"-" for x in inside))
    return h.hexdigest()[:20]


def plans(root=ROOT):
    """-> every plan of the repository. Until 2026-12-24 only tests/*_mutations.yaml ran: thirteen lists lay beside the code
    they break, and nobody saw that they never ran."""
    top = (d for d in root.iterdir() if d.is_dir() and not d.name.startswith("."))
    return sorted(p for d in top for p in d.rglob("*mutations*.yaml"))


def pick(ledger, root=ROOT):
    """-> [{plan, tests, key}] that were not proven with today's text."""
    out = []
    for plan in plans(root):
        tests = with_own_tests(tests_of(plan, root), plan.read_text(encoding="utf-8"), root)
        row = {"plan": plan.relative_to(root).as_posix(), "tests": tests, "key": key_of(plan, tests, root)}
        if ledger.get(row["plan"]) != row["key"]:
            out.append(row)
    return out


def only(rows, names):
    """-> the rows of the plans named in `names` (paths with commas between); every row when no plan is named."""
    want = {n.strip() for n in (names or "").split(",") if n.strip()}
    return [r for r in rows if r["plan"] in want] if want else rows


def split(rows, root=ROOT):
    """-> one row a rule, named PLAN#PLACE. 2026-12-27: the same plan lost its machine three nights and no log was left to
    say which rule did it. Alone on a machine, the rule that kills it is the one row with no result."""
    out = []
    for r in rows:
        n = len(re.findall(r"^- ", (root / r["plan"]).read_text(encoding="utf-8"), re.M))
        out += [{**r, "plan": f"{r['plan']}#{i}"} for i in range(n)]
    return out


def rule_of(name):
    """'tests/a_mutations.yaml#3' -> ('tests/a_mutations.yaml', 3); a whole plan -> (its name, None)."""
    plan, _, at = name.rpartition("#")
    return (plan, int(at)) if plan and at.isdigit() else (name, None)


def one_rule(plan, at, folder, root=ROOT):
    """-> the path of a plan in `folder` that holds only rule `at` of `plan`."""
    one = Path(folder) / "one_mutations.yaml"
    one.write_text(json.dumps([rules_of(plan, root)[at]]), encoding="utf-8")             # JSON is YAML
    return str(one)


def left_by(token):
    """-> the programs that carry this proof's mark: started below it and still running after it ended. A child inherits
    the mark, also one whose parent ended, so no list of parents is needed. A program that was given an environment of its
    own does not carry the mark and is not found."""
    try:
        import psutil
    except ImportError:
        return []
    out = []
    for p in psutil.process_iter():
        try:
            if p.pid != os.getpid() and p.environ().get(MARK) == token:
                out.append(p)
        except (psutil.Error, OSError):                    # another user's program, or one that ended while it was read
            pass
    return out


def stop_left(token):
    """Stop what a proof left running. -> one line each: its number, the processor seconds it used, its command."""
    lines = []
    for p in left_by(token):
        try:
            lines.append(f"{p.pid} used {sum(p.cpu_times()[:2]):.0f} s: {' '.join(p.cmdline())[:160]}")
            p.kill()
        except Exception:  # noqa: BLE001 - it ended between the look and the stop
            pass
    return lines


def prove(row, root=ROOT, run=subprocess.run):
    """-> the row with how it went: clean, survived (a rule no test holds), refused (dead text) or red (cannot be judged here).
    left = what it left running, stopped here (a broken stop rule leaves programs; they cost the audit a machine a night)."""
    if not row["tests"]:
        return {**row, "state": "red", "lines": ["the plan names no test file: write its command in the first comment line"]}
    began, token = time.time(), f"{os.getpid()}-{time.time_ns()}"
    plan, at = rule_of(row["plan"])
    with tempfile.TemporaryDirectory(prefix="fk-proof-") as tmp:
        r = run([sys.executable, "-m", "fieldkit", "mutate", "--plan", plan if at is None else one_rule(plan, at, tmp, root),
                 "--", sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *row["tests"]], cwd=root,
                capture_output=True, text=True, encoding="utf-8", errors="replace", env={**os.environ, MARK: token})
    left = stop_left(token)
    said = f"{r.stdout}\n{r.stderr}"
    total = TOTAL.search(said)
    caught, survived, refused = map(int, total.groups()) if total else (0, 0, 0)
    state = "red" if not total else "survived" if survived else "refused" if refused else "clean" if r.returncode == 0 else "red"
    lines = [timed_out(x.strip(), row["plan"], root)[:300] for x in said.splitlines() if x.startswith(("SURVIVED", "REFUSED"))]
    if state == "red":
        lines = [x.strip()[:300] for x in said.splitlines() if x.strip()][-12:]
    judged = [x for x in said.splitlines() if x.startswith(JUDGED)]          # one line a rule, in the order of the plan
    weak = {str(i): x.strip()[:300] for i, x in enumerate(judged) if x.startswith("SURVIVED")}
    return {**row, "state": state, "caught": caught, "lines": lines, "weak": weak, "left": left,
            "seconds": round(time.time() - began)}


def rules_of(plan, root=ROOT):
    """-> the rows of a plan, as data."""
    import yaml
    return yaml.safe_load((root / plan).read_text(encoding="utf-8")) or []


def timed_out(line, plan, root=ROOT):
    """-> a REFUSED line said as what it is when its swap text IS in the file: the test ran until its time limit. The proof
    tool says "refused" for both; on 2026-12-27 two rows that looped for ever read like rows with a dead swap text."""
    rules = [] if not line.startswith("REFUSED") or not (root / rule_of(plan)[0]).is_file() else rules_of(rule_of(plan)[0], root)
    for rule in rules:
        path = root / rule["file"]
        if not rule.get("why") or not line.endswith(f"{path.name}: {rule['why']}") or not path.is_file():
            continue
        if path.read_text(encoding="utf-8").count(rule["swap"][0]) == rule.get("count", 1):
            return ("TIMED OUT (its swap text is in the file; the test never ended and was stopped at its time limit: give the "
                    f"test a bound of its own) {path.name}: {rule['why']}")
    return line


def others(rule, own, cmap, root=ROOT):
    """-> the test files that ran the line a rule breaks and that its plan does not name."""
    path = root / rule["file"]
    if not cmap or path.suffix != ".py" or not path.is_file():
        return []
    from fieldkit.method import covsel
    old, text = rule["swap"][0], path.read_text(encoding="utf-8")
    first = text[:text.find(old) + len(old) - len(old.lstrip("\n"))].count("\n") + 1
    hit = covsel.covering(cmap, rule["file"], [(first, first + old.strip("\n").count("\n"))])
    hit -= {t.split("::")[0] for t in own}
    return sorted(t for t in hit if (root / t).is_file())[:OTHERS_MOST]


def look_again(row, tests_for, root=ROOT, run=subprocess.run):
    """-> the row without the weak rules that `tests_for(rule)` hold. A plan with no weak rule left is clean."""
    left, rules = dict(row.get("weak") or {}), rules_of(row["plan"], root) if row.get("weak") else []
    for i in list(left):
        rule = rules[int(i)]
        tests = tests_for(rule)
        if not tests:
            continue
        with tempfile.TemporaryDirectory(prefix="fk-proof-") as tmp:
            one = Path(tmp) / "one_mutations.yaml"
            one.write_text(json.dumps([rule]), encoding="utf-8")             # JSON is YAML
            if prove({"plan": str(one), "tests": tests}, root, run)["state"] == "clean":
                del left[i]
    gone = set((row.get("weak") or {}).values()) - set(left.values())
    lines = [x for x in row["lines"] if x not in gone]
    return {**row, "weak": left, "lines": lines, "state": "clean" if row["state"] == "survived" and not lines else row["state"]}


def join(ledger, results):
    """-> (the new ledger, the rows that are not clean). Only a clean plan is remembered; a plan that is gone is forgotten."""
    known = {**ledger, **{r["plan"]: r["key"] for r in results if r["state"] == "clean"}}
    bad = [r for r in results if r["state"] != "clean"]
    return known, bad


def lost(picked, results):
    """-> a row for every picked plan that has no result: the machine that ran it died before it could say. 2026-12-26:
    one part of 24 lost its machine, seven plans were never judged, and the verdict said '173 run' of 180 picked."""
    seen = {r["plan"] for r in results}
    return [{**r, "state": "lost", "lines": ["no result: the machine that ran this plan was lost before it could say"]}
            for r in picked if r["plan"] not in seen]


SLOW_S = 120


def slow(results, limit=SLOW_S):
    """-> one line for each plan that needed more than `limit` seconds, with its tests (G19.473 step 3): a proof that
    loops until a time limit shows here, by name, before it is read as a dead swap text."""
    return [f"{r['plan']} needed {r['seconds']} s (over {limit} s); tests: {' '.join(r.get('tests') or []) or 'none named'}"
            for r in sorted(results, key=lambda r: -r.get("seconds", 0)) if r.get("seconds", 0) > limit]


def results_of(folder):
    """-> one row a plan from the shards' files. A second look (proofs-wN.json, read last) replaces the first."""
    out = {}
    for f in sorted(Path(folder).glob("proofs-*.json")):
        out.update({r["plan"]: r for r in _load(f) or []})
    return list(out.values())


def _load(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write(path, data):
    Path(path).write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def _pick(a):
    rows = only(pick({} if a.only else _load(a.ledger)), a.only)      # a named plan runs, proven before or not
    rows = split(rows) if a.split.lower() in ("yes", "true", "1") else rows
    print(f"PROOFS {len(rows)} plan(s) to run; the others were proven with the same text", file=sys.stderr)
    rows = rows[:a.most or None]
    _write(a.out, rows)
    a.shards = a.shards or machines()      # a whole run: a part for every machine of the working limit
    of = min(len(rows), MACHINES_MOST) if a.only else a.shards
    print("shards=" + json.dumps(list(range(1, min(of, len(rows)) + 1))))         # the two lines GitHub reads
    print(f"of={max(of, 1)}")
    return 0


def judge(row, weak, cmap):
    """-> how one row went. A single rule (PLAN#PLACE) is run once: it is there to name what kills a machine."""
    if rule_of(row["plan"])[1] is not None:
        return row if weak else prove(row)
    if weak:
        return look_again(row, lambda _rule: row["tests"])
    return look_again(prove(row), lambda rule: others(rule, row["tests"], cmap))


def _run(a):
    done, cmap = [], _load(a.covmap) if a.covmap else {}
    rows = [r for r in results_of(a.weak) if r.get("weak")] if a.weak else _load(a.picked)
    for row in rows[a.shard - 1::a.of]:
        print(f"START    {row['plan']}", flush=True)          # a machine that dies has named its plan in the log
        done.append(judge(row, a.weak, cmap))
        print(f"{done[-1]['state'].upper():9}{row['plan']}  {done[-1].get('seconds', 0)} s", flush=True)
        for x in done[-1]["lines"] + [f"LEFT RUNNING, stopped: {x}" for x in done[-1].get("left") or []]:
            print("    " + x, flush=True)
        _write(a.out, done)
    return 0


def _join(a):
    results = results_of(a.folder)
    results += lost(_load(Path(a.folder) / "picked.json") or [], results)       # the picked list comes with the results
    known, bad = join({k: v for k, v in _load(a.ledger).items() if (ROOT / k).is_file()}, results)
    _write(a.ledger, known)
    rows = sum(len(r["lines"]) for r in bad)
    print(f"PROOFS {len(results)} run: {len(results) - len(bad)} clean, {len(bad)} not; {rows} row(s) to repair")
    for r in sorted(bad, key=lambda r: (r["state"], r["plan"])):
        for line in r["lines"]:                      # one line a row: a joined, cut text hid the third survivor (G19.466)
            print(f"::warning file={r['plan']}::{r['state']}: {line}")
    for line in slow(results):
        print(f"::warning title=slow proof::{line}")
    for r in (r for r in results if r.get("left")):
        print(f"::warning file={rule_of(r['plan'])[0]}::{r['plan']} left {len(r['left'])} program(s) running, stopped by "
              f"the run: {' | '.join(r['left'])[:700]}")
    return 3 if any(r["state"] in ("survived", "refused", "lost") for r in bad) else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pick", help="choose the proof plans of this run and write them to --out")
    p.add_argument("--most", type=int, default=0)
    p.add_argument("--shards", type=int, default=0, help="parts of a whole run; 0 = one for every machine of the working limit")
    p.add_argument("--only", default="", help="run these plans alone (paths with commas between), one machine a row")
    p.add_argument("--split", default="", help="yes: one row a rule, to find the rule that kills a machine")
    p.set_defaults(go=_pick)
    r = sub.add_parser("run", help="run one shard of the chosen plans")
    what = r.add_mutually_exclusive_group(required=True)
    what.add_argument("--picked", help="the plans of this run")
    what.add_argument("--weak", metavar="FOLDER", help="the shards' results: only their weak rules, with the plan's own tests")
    r.add_argument("--covmap", help="the coverage map: a weak rule is tried with the other test files that ran its line")
    r.add_argument("--shard", type=int, default=1)
    r.add_argument("--of", type=int, default=1)
    r.set_defaults(go=_run)
    j = sub.add_parser("join", help="join the shards' results into the ledger")
    j.add_argument("folder")
    j.set_defaults(go=_join)
    for x in (p, j):
        x.add_argument("--ledger", required=True)
    for x in (p, r):
        x.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    return a.go(a)


if __name__ == "__main__":
    sys.exit(main())
