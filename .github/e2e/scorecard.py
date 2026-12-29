"""The scorecard audit end to end on this system: export the standalone copy, give it a made-up home with one Claude
log and a saved GitHub answer, run the launcher, and read the three files. No network, no real records."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

with tempfile.TemporaryDirectory() as tmp:
    home, tool = Path(tmp, "home"), Path(tmp, "tool")
    subprocess.run([sys.executable, "-m", "fieldkit", "models", "scorecard", "--export-standalone", str(tool)],
                   check=True)
    log = home / ".claude" / "projects" / "p" / "s.jsonl"
    log.parent.mkdir(parents=True)
    now = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    log.write_text("".join(json.dumps(x) + "\n" for x in [
        {"type": "user", "timestamp": now, "gitBranch": "fix/a", "message": {"content": "fix a bug"}},
        {"type": "assistant", "effort": "low", "gitBranch": "fix/a",
         "message": {"model": "claude-sonnet-5-5", "content": []}}]), encoding="utf-8")
    (tool / "out").mkdir()
    (tool / "out" / "github.json").write_text(json.dumps({"prs": [
        {"repo": "o/r", "number": 1, "title": "fix a bug", "branch": "fix/a", "state": "MERGED", "created": now,
         "commits": [{"at": now, "parents": 1, "ci": "SUCCESS"}]}]}), encoding="utf-8")
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), APPDATA=str(home), LOCALAPPDATA=str(home))
    env.pop("CLAUDE_CONFIG_DIR", None)
    launcher = ["cmd", "/c", str(tool / "scorecard.cmd")] if os.name == "nt" else ["sh", str(tool / "scorecard.sh")]
    subprocess.run(launcher + ["--offline", "--out", str(tool / "out")], check=True, env=env, cwd=tool)
    profile = yaml.safe_load((tool / "out" / "success.failure.profile.for.models.yaml").read_text(encoding="utf-8"))
    cell = next(c for c in profile["cells"] if c["kind"] == "all")
    assert (cell["model"], cell["effort"], cell["first_try_success"]) == ("sonnet-5-5", "low", 1), cell
    assert (tool / "out" / "raw.csv").is_file() and (tool / "out" / "README.md").is_file()
    print("scorecard e2e: PASS (exported copy, launcher, three files, one job counted)")
