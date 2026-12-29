"""e2e: the real `fieldkit aiclean` entry point on this OS, on a made-up home folder: the catalog lists the 83 AI tools,
a preview of the clean slate moves nothing and says so, one tool alone can be named, a wrong verb exits 2."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import os
import subprocess
import sys
import tempfile
from pathlib import Path

home = Path(tempfile.mkdtemp())
(home / "t").mkdir()
env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), APPDATA=str(home / "r"), LOCALAPPDATA=str(home / "l"),
           TEMP=str(home / "t"), TMP=str(home / "t"), TMPDIR=str(home / "t"))
for k in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME"):
    env.pop(k, None)


def fk(*a, expect=0):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "aiclean", *a], capture_output=True, text=True, env=env)
    print(r.stdout[-1500:], r.stderr[-500:])
    assert r.returncode == expect, f"{a}: exit {r.returncode}, wanted {expect}"
    return r


tools = [x for x in fk("map", "--preview").stdout.splitlines() if x.strip()]
assert len(tools) >= 83, len(tools)
assert any(x.startswith("cursor ") for x in tools)
fk("slate", "--preview", "--no-elevate", "--yes")
fk("slate", "--preview", "--no-elevate", "--yes", "--only", "cursor")
fk("slate", "--help")
fk("nope", expect=2)
assert not any(p.name.startswith("FRESH-START") for p in home.rglob("*")), "a preview wrote a scripts archive"
print("aiclean e2e ok")
