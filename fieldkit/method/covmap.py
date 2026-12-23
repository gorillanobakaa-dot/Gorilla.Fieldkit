# Version: 1.0.0 · updated 26-11-22-18-30
"""Coverage map: which test ran which lines (CI-SPEED-PLAN C4.1, the base of C5 test-level receipts and C4.2 selection).

    fieldkit ci covmap build DB OUT [--root DIR]    coverage database (pytest --cov-context=test) -> map JSON
    fieldkit ci covmap merge A B ... OUT            union of maps (Linux + Windows, or shards)
    fieldkit ci covmap show MAP [--test NODE]       size, or the files one test covered
    fieldkit ci covmap key MAP NODE [--root DIR]    the receipt key of a test: sha256 of node + the git blob of each covered file
    fieldkit ci covmap fetch --out F [--repo O/N]   the newest nightly map GitHub still keeps (gh): what the selection job reads

Map: {"schema": 1, "tests": {"tests/test_x.py::test_y": {"fieldkit/a.py": [[first, last], ...]}}}. Only files inside
the repository are recorded (paths relative to --root, forward slashes). A test whose covered files are all unchanged
cannot change its result, so its key is stable exactly until one of those files changes (C5).
"""
import argparse
import hashlib
import json
import subprocess
from fieldkit import proc as fkproc
import sys
import tempfile
from pathlib import Path

SCHEMA = 1
ARTIFACT = "ci-covmap-Linux"     # what covmap.yml uploads each night; the selection job that reads it runs on Linux
TRIES = 3                        # downloads per fetch: an unusable newest map is skipped, never ten downloads per run


def parse_context(ctx):
    """pytest-cov context 'tests/test_x.py::Class::test_y[param]|run' -> 'tests/test_x.py::Class::test_y[param]'; '' = not a test
    (a line run at import or collection time has an empty context). setup and teardown count as the test."""
    node = (ctx or "").split("|", 1)[0].replace("\\", "/")
    return node if ".py::" in node else ""


def ranges(lines):
    """Sorted line numbers -> [[first, last], ...]."""
    out = []
    for n in sorted(set(lines)):
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return out


def relative(path, root):
    try:
        return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return ""


def from_lines(by_file, root="."):
    """{abs file: {line: [context, ...]}} -> map. Files outside root and lines run outside a test are dropped."""
    tests = {}
    for path, by_line in by_file.items():
        rel = relative(path, root)
        if not rel:
            continue
        mine = {}
        for line, contexts in by_line.items():
            for ctx in contexts:
                node = parse_context(ctx)
                if node:
                    mine.setdefault(node, set()).add(line)
        for node, lines in mine.items():
            tests.setdefault(node, {})[rel] = ranges(lines)
    return {"schema": SCHEMA, "tests": {k: tests[k] for k in sorted(tests)}}


def build(db, root="."):
    from coverage import CoverageData

    data = CoverageData(basename=str(db))
    data.read()
    return from_lines({f: data.contexts_by_lineno(f) for f in data.measured_files()}, root)


def merge(maps):
    tests = {}
    for m in maps:
        if m.get("schema") != SCHEMA:
            raise ValueError(f"covmap schema {m.get('schema')!r}, expected {SCHEMA}")
        for node, files in m["tests"].items():
            for f, rs in files.items():
                have = tests.setdefault(node, {}).get(f, [])
                lines = {n for a, b in have + rs for n in range(a, b + 1)}
                tests[node][f] = ranges(lines)
    return {"schema": SCHEMA, "tests": {k: tests[k] for k in sorted(tests)}}


def key(cmap, node, blob):
    """-> receipt key of a test, or None when the map does not know it (no receipt may then be reused).
    `blob(path)` returns the content id of a file ('' = missing); one missing covered file also gives None."""
    files = (cmap.get("tests") or {}).get(node)
    if not files:
        return None
    parts = []
    for f in sorted(files):
        b = blob(f)
        if not b:
            return None
        parts.append((f, b))
    return hashlib.sha256(json.dumps([node, parts]).encode()).hexdigest()


def git_blob(root="."):
    cache = {}

    def look(path):
        if path not in cache:
            r = fkproc.run(["git", "rev-parse", f"HEAD:{path}"], cwd=root, capture_output=True, text=True)
            cache[path] = r.stdout.strip() if r.returncode == 0 else ""
        return cache[path]
    return look


def _load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def _save(p, m):
    Path(p).write_text(json.dumps(m, separators=(",", ":"), sort_keys=True), encoding="utf-8")


def usable(cm):
    """A map the selection may read: schema 1 and at least one test. An empty map chooses nothing and says so nowhere."""
    return isinstance(cm, dict) and cm.get("schema") == SCHEMA and bool(cm.get("tests"))


def fetch(out, repo=None, name=ARTIFACT, tries=TRIES):
    """Download the newest `name` artifact GitHub still keeps whose map is usable; write OUT. -> its test count, 0 = none."""
    api = ["gh", "api", f"repos/{repo or '{owner}/{repo}'}/actions/artifacts?name={name}&per_page=10"]
    items = json.loads(fkproc.check_output(api, text=True)).get("artifacts", [])
    kept = [i for i in items if not i.get("expired")]
    for item in sorted(kept, key=lambda i: i.get("created_at") or "", reverse=True)[:tries]:
        with tempfile.TemporaryDirectory(prefix="fieldkit-covmap-") as tmp:
            try:
                fkproc.check_call(["gh", "run", "download", str(item["workflow_run"]["id"]), "-n", name, "-D", tmp])
                src = next(Path(tmp).rglob("covmap.json"), None)
                cm = _load(src) if src else None
            except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError):
                continue
            if usable(cm):
                _save(out, cm)
                return len(cm["tests"])
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fieldkit ci covmap", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="make a test coverage map from a database")
    b.add_argument("db")
    b.add_argument("out")
    b.add_argument("--root", default=".")
    m = sub.add_parser("merge", help="join several coverage maps")
    m.add_argument("paths", nargs="+")
    s = sub.add_parser("show", help="the size of a map, or the files one test covers")
    s.add_argument("map")
    s.add_argument("--test")
    k = sub.add_parser("key", help="the receipt key of one test")
    k.add_argument("map")
    k.add_argument("node")
    k.add_argument("--root", default=".")
    f = sub.add_parser("fetch", help="download the newest nightly map GitHub still keeps")
    f.add_argument("--out", required=True)
    f.add_argument("--repo")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "build":
            cm = build(a.db, a.root)
            if not cm["tests"]:                       # 2026-12-22: the Windows job uploaded an empty map and said success
                print(f"covmap: {a.db} holds no line that ran under a test's name: no map written")
                return 3
            _save(a.out, cm)
            print(f"covmap: {len(cm['tests'])} tests -> {a.out}")
        elif a.cmd == "merge":
            if len(a.paths) < 3:
                print("covmap: merge needs at least two maps and an output")
                return 2
            cm = merge(_load(p) for p in a.paths[:-1])
            _save(a.paths[-1], cm)
            print(f"covmap: merged {len(a.paths) - 1} maps, {len(cm['tests'])} tests -> {a.paths[-1]}")
        elif a.cmd == "fetch":
            n = fetch(a.out, a.repo)
            if not n:
                print(f"covmap: GitHub keeps no usable {ARTIFACT} map: nothing written")
                return 3
            print(f"covmap: {n} tests -> {a.out}")
        elif a.cmd == "show":
            cm = _load(a.map)
            if a.test:
                files = cm["tests"].get(a.test)
                if not files:
                    print(f"covmap: {a.test} not in the map")
                    return 3
                for f in sorted(files):
                    print(f"{f}: {len(sum((list(range(x, y + 1)) for x, y in files[f]), []))} lines")
            else:
                print(f"covmap: {len(cm['tests'])} tests, {len({f for t in cm['tests'].values() for f in t})} files")
        else:
            kk = key(_load(a.map), a.node, git_blob(a.root))
            if kk is None:
                print(f"covmap: no key for {a.node} (not in the map, or a covered file is missing)")
                return 3
            print(kk)
    except (OSError, ValueError, KeyError, ImportError, subprocess.CalledProcessError) as exc:
        print(f"covmap: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
