"""e2e: the real `fieldkit kerneltweak` entry point on this OS: the .config change-set previewed, applied, verified and
undone on a throwaway tree, and an old card id doing what its script did. No network, no kernel build."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import subprocess
import sys
import tempfile
from pathlib import Path

tree = Path(tempfile.mkdtemp()) / "linux"
tree.mkdir()
cfg = tree / ".config"
before = "CONFIG_HZ_250=y\n# CONFIG_PREEMPT is not set\nCONFIG_KEEP=y\n"
cfg.write_text(before, encoding="utf-8")


def fk(*a, expect=0):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "kerneltweak", *a], capture_output=True, text=True)
    print(r.stdout, r.stderr)
    assert r.returncode == expect, f"{a}: exit {r.returncode}, wanted {expect}"
    return r


assert "16 old id(s)" in fk("list").stdout
fk("config", str(tree), "--verify", expect=3)
fk("config", str(tree), "--preview")
assert cfg.read_text(encoding="utf-8") == before
fk("tb-debian-kernel-kernel-config-injector", str(tree))          # the old id applies, as the script did
text = cfg.read_text(encoding="utf-8")
assert "CONFIG_PREEMPT=y\n" in text and "# CONFIG_NO_HZ_FULL is not set\n" in text and "CONFIG_KEEP=y\n" in text
fk("config", str(tree), "--verify")
fk("config", str(tree), "--undo")
assert cfg.read_text(encoding="utf-8") == before
fk("tb-debian-kernel-make-patches", "--preview", expect=3)       # a script that does more keeps running itself
print("kerneltweak e2e: PASS")
