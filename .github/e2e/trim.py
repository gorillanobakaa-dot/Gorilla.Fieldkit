"""fieldkit trim end to end: the real entry point cuts a long output, keeps the error and the exit code."""
import os
import subprocess
import sys
import tempfile

child = "import sys; [print('FATAL here' if i == 900 else f'line {i}') for i in range(2000)]; sys.exit(5)"
env = {**os.environ, "FIELDKIT_TRIM_DIR": tempfile.mkdtemp()}
done = subprocess.run([sys.executable, "-m", "fieldkit", "trim", "--", sys.executable, "-c", child],
                      capture_output=True, text=True, env=env)
assert done.returncode == 5, (done.returncode, done.stderr)
assert "FATAL here" in done.stdout and "elided" in done.stdout and len(done.stdout.splitlines()) < 200, done.stdout
assert os.listdir(env["FIELDKIT_TRIM_DIR"]) == ["000.log"]
print("trim e2e: pass")
