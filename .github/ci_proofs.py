"""Every proof plan (tests/*_mutations.yaml) is run on GitHub, and only when something it depends on changed (G17.103).

    python .github/ci_proofs.py pick --ledger proofs.json --out picked.json [--most N] [--shards N]     the plans that need a run
    python .github/ci_proofs.py run --picked picked.json --shard 3 --of 12 --out r3.json
    python .github/ci_proofs.py join --ledger proofs.json FOLDER                       exit 3 when a rule is held by no test

A plan proves that a test can fail: `fieldkit mutate` breaks one rule and the test has to go red. 407 plans, 3,859 rows: on
the one heavy slot of the laptop that is days (2026-12-23: 5 of 77 plans in 97 minutes), so nobody ran them all and a test
that holds nothing stayed hidden. A plan is keyed by its own text, the files it breaks and the tests it runs: the same key
was proven before and is not run again. A plan that is not clean on Linux keeps no key, so the next run looks again."""
import argparse
import hashlib
import json
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEST = re.compile(r"tests/(?:\w+/)*test_\w+\.py(?:::\w+)?")
TOTAL = re.compile(r"(\d+) caught, (\d+) survived, (\d+) refused")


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
        h.update(f.encode("utf-8") + (p.read_bytes() if p.is_file() else b"-"))
    return h.hexdigest()[:20]


def pick(ledger, root=ROOT):
    """-> [{plan, tests, key}] that were not proven with today's text."""
    out = []
    for plan in sorted((root / "tests").rglob("*_mutations.yaml")):
        tests = with_own_tests(tests_of(plan, root), plan.read_text(encoding="utf-8"), root)
        row = {"plan": plan.relative_to(root).as_posix(), "tests": tests, "key": key_of(plan, tests, root)}
        if ledger.get(row["plan"]) != row["key"]:
            out.append(row)
    return out


def prove(row, root=ROOT, run=subprocess.run):
    """-> the row with how it went: clean, survived (a rule no test holds), refused (dead text) or red (cannot be judged here)."""
    if not row["tests"]:
        return {**row, "state": "red", "lines": ["the plan names no test file: write its command in the first comment line"]}
    began = time.time()
    r = run([sys.executable, "-m", "fieldkit", "mutate", "--plan", row["plan"], "--", sys.executable, "-m", "pytest", "-q",
             "-x", "-p", "no:cacheprovider", *row["tests"]], cwd=root, capture_output=True, text=True, encoding="utf-8",
            errors="replace")
    said = f"{r.stdout}\n{r.stderr}"
    total = TOTAL.search(said)
    caught, survived, refused = map(int, total.groups()) if total else (0, 0, 0)
    state = "red" if not total else "survived" if survived else "refused" if refused else "clean" if r.returncode == 0 else "red"
    lines = [x.strip()[:300] for x in said.splitlines() if x.startswith(("SURVIVED", "REFUSED"))]
    if state == "red":
        lines = [x.strip()[:300] for x in said.splitlines() if x.strip()][-12:]
    return {**row, "state": state, "caught": caught, "lines": lines, "seconds": round(time.time() - began)}


def join(ledger, results):
    """-> (the new ledger, the rows that are not clean). Only a clean plan is remembered; a plan that is gone is forgotten."""
    known = {**ledger, **{r["plan"]: r["key"] for r in results if r["state"] == "clean"}}
    bad = [r for r in results if r["state"] != "clean"]
    return known, bad


def _load(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write(path, data):
    Path(path).write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def _pick(a):
    rows = pick(_load(a.ledger))
    print(f"PROOFS {len(rows)} plan(s) to run; the others were proven with the same text", file=sys.stderr)
    rows = rows[:a.most or None]
    _write(a.out, rows)
    print("shards=" + json.dumps(list(range(1, min(a.shards, len(rows)) + 1))))         # the one line GitHub reads
    return 0


def _run(a):
    done = []
    for row in _load(a.picked)[a.shard - 1::a.of]:
        done.append(prove(row))
        print(f"{done[-1]['state'].upper():9}{row['plan']}  {done[-1].get('seconds', 0)} s", flush=True)
        for x in done[-1]["lines"]:
            print("    " + x, flush=True)
        _write(a.out, done)
    return 0


def _join(a):
    results = [r for f in sorted(Path(a.folder).glob("proofs-*.json")) for r in (_load(f) or [])]
    known, bad = join({k: v for k, v in _load(a.ledger).items() if (ROOT / k).is_file()}, results)
    _write(a.ledger, known)
    print(f"PROOFS {len(results)} run: {len(results) - len(bad)} clean, {len(bad)} not")
    for r in sorted(bad, key=lambda r: (r["state"], r["plan"])):
        print(f"::warning file={r['plan']}::{r['state']}: {' | '.join(r['lines'])[:900]}")
    return 3 if any(r["state"] in ("survived", "refused") for r in bad) else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pick", help="choose the proof plans of this run and write them to --out")
    p.add_argument("--most", type=int, default=0)
    p.add_argument("--shards", type=int, default=1)
    p.set_defaults(go=_pick)
    r = sub.add_parser("run", help="run one shard of the chosen plans")
    r.add_argument("--picked", required=True)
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
