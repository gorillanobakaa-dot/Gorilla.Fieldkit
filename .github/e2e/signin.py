"""e2e: `fieldkit signin` on a runner, offline: the list prints, a language number switches the text, a bad agent exits 2."""
import subprocess
import sys


def fk(*a):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "signin", *a], capture_output=True, text=True)
    print(f"$ signin {' '.join(a)} -> {r.returncode}\n{r.stdout}{r.stderr}")
    return r


r = fk()
assert r.returncode == 0 and "Free-account sign-in" in r.stdout and "NEXT:" in r.stdout
r = fk("--lang", "2")
assert r.returncode == 0 and "Conectare cu cont gratuit" in r.stdout
r = fk("claude", "--lang", "3")
assert r.returncode == 0 and "claude /login" in r.stdout and "KOSTENLOSEN" in r.stdout
assert fk("nope").returncode == 2
print("PASS")
