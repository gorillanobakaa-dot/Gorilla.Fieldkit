"""fieldkit trim end to end: the real entry point cuts a long output, keeps the error and the exit code."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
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
assert [f for f in os.listdir(env["FIELDKIT_TRIM_DIR"]) if f.endswith(".log")] == ["000.log"]   # beside it: the counter
event = json.dumps({"tool_name": "Bash", "tool_input": {"command": "x"},
                    "tool_response": {"stdout": "row\n" * 3 + "\n".join(map(str, range(2000))), "stderr": ""}})
hooked = subprocess.run([sys.executable, "-m", "fieldkit", "trim", "--hook"], input=event,
                        capture_output=True, text=True, env=env)
assert hooked.returncode == 0 and "elided" in json.loads(hooked.stdout)["hookSpecificOutput"]["updatedToolOutput"]["stdout"]
print("trim e2e: pass")
