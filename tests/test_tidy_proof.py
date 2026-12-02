"""Run the real Git fixture suite through the same recipe that builds the Rust binary."""
import subprocess
import sys
from pathlib import Path


def test_rust_release_proofs():
    root = Path(__file__).resolve().parents[1]
    subprocess.run([sys.executable, "-m", "fieldkit", "emerge", "run", "gorilla-tidy",
                    "--only", "test", "--no-fix", "--local", "--var", f"src={root}"],
                   cwd=root, check=True)

