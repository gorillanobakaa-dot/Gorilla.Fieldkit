"""e2e: the real `fieldkit dispatch` and `fieldkit enqueue` entry points on this OS, with no GitHub call: an empty
board, a board written by a tick read back for one PR, and the duration model's prediction for a changed file."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def fk(*args, env=None, mod=("-m", "fieldkit")):
    r = subprocess.run([sys.executable, *mod, *args], capture_output=True, text=True, timeout=600,
                       encoding="utf-8", errors="replace", env=dict(os.environ, **(env or {})))
    print(r.stdout[-3000:], r.stderr[-3000:])
    assert "Traceback" not in r.stderr, r.stderr
    return r.returncode, r.stdout


with tempfile.TemporaryDirectory() as d:
    env = {"FIELDKIT_DISPATCH_DIR": d}
    rc, out = fk("dispatch", "status", "--json", env=env)
    assert rc == 0, rc
    assert json.loads(out.splitlines()[0]) == {}, out
    rc, out = fk("dispatch", "status", "--json", env=env)
    slug = None
    from fieldkit.core import sync
    slug = sync._slug(".")
    assert slug, "the e2e runs inside a GitHub clone"
    board = Path(d) / slug.replace("/", "__") / "board.json"
    board.parent.mkdir(parents=True)
    board.write_text(json.dumps({"at": "now", "queue": [7], "stack": [{"pr": 900, "members": [5, 6], "ci": "pending",
                                                                       "base": "main", "pred_s": 240}], "held": {}}),
                     encoding="utf-8")
    rc, out = fk("dispatch", "status", "5", "--json", env=env)
    assert json.loads(out.splitlines()[0])["where"] == "in batch #900 (pending)", out
    rc, out = fk("dispatch", "status", "7", env=env)
    assert "PR #7: queued" in out, out
    rc, out = fk("enqueue", "--help")
    assert rc == 0 and "queue" in out
    rc, out = fk("predict", "--json", "fieldkit/method/dispatch.py", mod=("-m", "fieldkit.method.duration"))
    p = json.loads(out)
    assert rc == 0 and p["wall_s"] > 0 and p["shards"]["windows"] >= 1, p
print("E2E OK: dispatch on", sys.platform)
