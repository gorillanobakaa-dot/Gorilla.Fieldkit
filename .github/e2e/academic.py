"""e2e for `fieldkit academic`: the real entry point answers offline for countries and types."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import subprocess
import sys

for words, needle in ((["countries"], "apa7"), (["types"], "")):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "academic", *words], capture_output=True, text=True)
    print(r.stdout, r.stderr)
    assert r.returncode == 0 and r.stdout.strip() and needle in r.stdout, (words, r.returncode)
print("academic e2e ok")
