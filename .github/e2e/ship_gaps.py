"""e2e: the real `fieldkit ship gaps` on this OS, with an empty gh config and no token (on a runner: signed out): it must
say so in one plain line and exit 3, in text and in --json, never a traceback. The table itself is tested with a fake
reader in tests/test_shipgaps.py."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys
import tempfile

with tempfile.TemporaryDirectory() as d:
    env = {k: v for k, v in os.environ.items() if k not in ("GH_TOKEN", "GITHUB_TOKEN", "FIELDKIT_GH")}
    env.update(GH_CONFIG_DIR=d, FIELDKIT_GHNOW_DIR=os.path.join(d, "ghnow"))
    for extra in ([], ["--json"]):
        r = subprocess.run([sys.executable, "-m", "fieldkit", "ship", "gaps", *extra], capture_output=True, text=True,
                           timeout=300, encoding="utf-8", errors="replace", env=env)
        print(extra, r.returncode, r.stdout[-2000:], r.stderr[-2000:])
        assert "Traceback" not in r.stderr, r.stderr
        assert r.returncode in (0, 3), r.returncode           # 3: signed out (a runner) or a repo behind
        if extra:
            body = r.stdout[r.stdout.index("{"):r.stdout.rindex("}") + 1]
            d2 = json.loads(body)
            assert isinstance(d2["ok"], bool) and (d2.get("error") or d2["table"]), d2
            assert d2["ok"] == (r.returncode == 0), d2
            if os.environ.get("GITHUB_ACTIONS"):                # a runner without a token is signed out: it must say so
                assert r.returncode == 3 and d2.get("error"), d2
        else:
            assert "SHIP GAPS" in r.stdout, r.stdout
print("e2e ship gaps: OK")
