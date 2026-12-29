"""End to end on the runner's own system: every kit that claims it starts through `fieldkit kit`, and the file
checks give a real answer on real files."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

HERE_OS = "windows" if sys.platform == "win32" else "linux"
CARDS = yaml.safe_load(Path("fieldkit/desk/tools.yaml").read_text(encoding="utf-8"))["tools"]


def kit(*args, want=0, code=False):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "kit", *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=300)
    print(f"kit {' '.join(args)} -> {r.returncode}")
    assert r.returncode in (want if isinstance(want, tuple) else (want,)), r.stdout[-2000:] + r.stderr[-2000:]
    return (r.returncode, r.stdout) if code else r.stdout


ran = 0
for card in CARDS:
    if card.get("entry", [])[:4] == ["python", "-m", "fieldkit", "kit"] and HERE_OS in card["platforms"]:
        kit(card["id"], "--help")
        ran += 1
assert ran >= 12, ran

with tempfile.TemporaryDirectory() as d:
    folder = Path(d)
    (folder / "a.json").write_text("{}", encoding="utf-8")
    (folder / "a.md").write_text("same text\n", encoding="utf-8")
    (folder / "b.md").write_text("same text\n", encoding="utf-8")
    kit("validate-json", d)
    kit("sweep-encoding", d)
    assert "a.md" in kit("duplicate-report", "--dir", d, "--action", "report")
    kit("prompt-tokens", "--text", "hello")
    kit("preflight-backup", "--target", str(folder / "a.json"), want=1)
    if HERE_OS == "windows":
        (folder / "ok.ps1").write_text("Write-Output 1\n", encoding="utf-8")
        kit("elevate", "check")
    else:
        kit("black-gorilla-theme", "--check")
    (folder / "ok.ps1").write_text("Write-Output 1\n", encoding="utf-8")
    kit("validate-pwsh", d)
    rc, out = kit("env-bootstrap", want=(0, 3), code=True)       # 3: tools are missing here, and each one is named
    assert "tools present" in out and (rc == 3) == ("  missing " in out), (rc, out)
print("PASS", ran, "kits")
