"""End to end: build gorilla-audit, then drive it only through `fieldkit audit` (help, md, deps)."""
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
subprocess.run(["cargo", "build", "--release"], cwd=ROOT / "rust" / "gorilla-audit", check=True)


def fk(*args):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "audit", *args], cwd=ROOT, capture_output=True,
                       text=True, encoding="utf-8")
    print(f"$ fieldkit audit {' '.join(args)} -> {r.returncode}\n{r.stdout}{r.stderr}")
    return r


h = fk("deps", "--help")
assert h.returncode == 0 and "EXAMPLES" in h.stdout and "ga deps install" in h.stdout, "deps help"
with tempfile.TemporaryDirectory() as d:
    src = pathlib.Path(d) / "note.txt"
    src.write_text("gorilla e2e line\n", encoding="utf-8")
    out = pathlib.Path(d) / "note.md"
    m = fk("md", str(src), "--out", str(out))
    assert m.returncode == 0 and "gorilla e2e line" in out.read_text(encoding="utf-8"), "md"
s = fk("deps", "scan")
assert s.returncode in (0, 3) and "git" in s.stdout, "deps scan"
i = fk("deps", "install", "000000000000")
assert i.returncode != 0, "install of an unknown plan must fail"
print("E2E gorilla-audit: PASS")
