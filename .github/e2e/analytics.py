"""e2e: `fieldkit analytics` on a runner, offline: the Rust engine (built just before) and the Python rules classify
the same failed jobs into byte-identical clusters, and status needs no network."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXE = ROOT / "rust" / "gorilla-analytics" / "target" / "release" / ("gorilla-analytics" + (".exe" if os.name == "nt" else ""))


def fk(env, *a):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "analytics", *a], capture_output=True, text=True, env=env)
    print(f"$ analytics {' '.join(a)} -> {r.returncode}\n{r.stdout}{r.stderr}")
    return r


jobs = []
for i in range(300):
    kind = i % 5
    excerpt = [f"FAILED tests/test_{kind}.py::test_x - AssertionError: assert {i} == 0",
               f"##[error]timeout after {i}s at /srv/work/r/a.py",
               f"--- FAIL: TestThing{kind} (0.0{i % 9}s)",
               f"error[E0{400 + kind}]: cannot find value",
               ""][kind]
    jobs.append({"repo": f"o/r{i % 4}", "run_id": i, "job_id": 10_000 + i, "workflow": "CI", "job_name": f"j{kind}",
                 "created": f"2026-12-{1 + i % 28:02d}T00:00:00Z", "failed_steps": ["test"],
                 "annotations": ["Process completed with exit code 1."], "excerpt": excerpt})
assert EXE.is_file(), f"build first: {EXE}"
with tempfile.TemporaryDirectory() as d:
    out = {}
    for engine in (str(EXE), "python"):
        root = Path(d) / ("rust" if engine != "python" else "py")
        (root / "raw").mkdir(parents=True)
        (root / "raw" / "o__r.jsonl").write_text("\n".join(json.dumps(j) for j in jobs) + "\n", encoding="utf-8")
        env = dict(os.environ, FIELDKIT_ANALYTICS_DIR=str(root), FIELDKIT_GH_CACHE=str(Path(d) / "cache"))
        r = fk(env, "classify", "--engine", engine, "--json")
        assert r.returncode == 3, "new clusters are findings (exit 3)"
        summary = json.loads(r.stdout)
        # every cluster is new unless a triage signature already knows it (the planted Rust error[E0403] is
        # ci-compile-error in build/signatures/ci-gates.yaml since lessons-loop G11.26)
        assert summary["clusters"] == 5 and summary["new"] + summary["known"] == 5 and summary["new"] >= 4, summary
        assert summary["engine"]["engine"] == ("python" if engine == "python" else "rust"), summary["engine"]
        out[engine] = (root / "engine" / "clusters.json").read_bytes()
        assert fk(env, "status", "--json").returncode == 0
    assert out[str(EXE)] == out["python"], "Rust and Python clusters differ"
print("e2e analytics: ok")
