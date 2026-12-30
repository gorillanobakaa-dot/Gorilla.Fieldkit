import subprocess

from fieldkit.lifecycle import choice


def test_g19_277_a_slow_probe_is_slow_not_failed():
    def run(argv, **kw):
        raise subprocess.TimeoutExpired(argv, kw["timeout"])
    rows = [{"agent": "a", "installed": True, "path": "a"}]
    data = {"live_run_seconds": 7, "agents": {"a": {"run_cmd": ["{prompt}"]}}}
    res = choice.live_run(rows=rows, data=data, run=run, now=1)
    assert res["a"]["result"] == "SLOW" and "7 s" in res["a"]["why"]
