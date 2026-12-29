"""Exercise the installed command and the compiled proof engine against an offline checkout."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[2]
suffix = ".exe" if sys.platform == "win32" else ""
subprocess.run([sys.executable, "-m", "fieldkit", "emerge", "run", "gorilla-tidy",
                "--only", "build", "--local", "--no-fix", "--var", f"src={root}",
                "--var", f"exe={suffix}"], cwd=root, check=True)
subprocess.run(["cargo", "clippy", "--release"], cwd=root / "rust/gorilla-tidy", check=True)   # only what costs time or memory fails
subprocess.run([sys.executable, "-m", "fieldkit.method.codelimits", "size", "gorilla-tidy",
                str(root / "rust/gorilla-tidy/target/release" / f"gorilla-tidy{suffix}")], cwd=root, check=True)
with tempfile.TemporaryDirectory() as folder:
    subprocess.run(["git", "init", "-q", "-b", "main", folder], check=True)
    subprocess.run(["git", "-C", folder, "-c", "user.name=fixture", "-c", "user.email=fixture",
                    "commit", "--allow-empty", "-qm", "initial"], check=True)
    pending = Path(folder) / "unpublished"
    pending.write_text("pending")
    result = subprocess.run([sys.executable, "-m", "fieldkit", "tidy", "status", "--repo", folder, "--json"],
                            cwd=root, capture_output=True, text=True)
    assert result.returncode == 3, (result.stdout, result.stderr)
    report = json.loads(result.stdout)["reports"][0]
    assert report["worktrees"][0]["dirty"] == ["?? unpublished"]
    exe = root / "rust/gorilla-tidy/target/release" / f"gorilla-tidy{suffix}"
    p = subprocess.run([str(exe),"prove","--repo",folder,"--json"], capture_output=True,text=True)
    assert p.returncode == 3
    assert {r["class"] for r in json.loads(p.stdout)["rows"]} == {"UNPROVEN","REAL-WORK"}
    assert pending.read_text() == "pending"
