"""e2e for fieldkit signin: the real command lists agents in English and by language number, and refuses a bad language."""
import subprocess
import sys


def fk(*a):
    return subprocess.run([sys.executable, "-m", "fieldkit", "signin", *a], capture_output=True, text=True)


r = fk()
assert r.returncode == 0 and "Coding agents" in r.stdout, r.stdout + r.stderr
r = fk("--lang", "2")
assert r.returncode == 0 and "Agenti de cod" in r.stdout, r.stdout + r.stderr
r = fk("--lang", "99")
assert r.returncode == 2, r.stdout + r.stderr
print("signin e2e ok")
