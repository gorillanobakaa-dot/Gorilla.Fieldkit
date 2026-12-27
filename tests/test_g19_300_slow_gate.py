"""G19.300: a slow gate runs once more, a NOTE-only gate reads UNCHECKED, a failed machine read keeps two workers."""
import subprocess
from types import SimpleNamespace

from fieldkit.method import newtests, shippreflight as sp


def test_g19_300_a_gate_that_timed_out_once_runs_again_and_a_note_only_gate_reads_unchecked(monkeypatch):
    seen = []

    def slow_then_ok(argv, **kw):
        seen.append(kw["timeout"])
        if len(seen) == 1:
            raise subprocess.TimeoutExpired(argv, kw["timeout"])
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    ok, _, _ = sp._run_cmd({"cmd": ["x"], "timeout": 400}, ".", slow_then_ok)
    assert seen == [400, 600] and ok                       # second run at 2x, capped at 600

    def always_slow(argv, **kw):
        raise subprocess.TimeoutExpired(argv, kw["timeout"])

    assert sp._run_cmd({"cmd": ["x"], "timeout": 10}, ".", always_slow)[0] is False   # two timeouts still refuse

    rep = {"ok": True, "ran": [{"id": "g", "what": "w", "ok": True, "secs": 1, "said": "NOTE: nothing checked", "fix": ""}],
           "failed": [], "skipped": [], "files": 1}
    text = "\n".join(sp.lines(rep))
    assert "UNCH g" in text and "ok   g" not in text

    import psutil
    monkeypatch.setattr(psutil, "cpu_count", lambda logical=True: (_ for _ in ()).throw(OSError("no cores")))
    assert sp.worker_limit(temp_c=40) == min(sp.WORKERS, 2)


def test_g19_300_an_import_error_is_a_note_and_an_assertion_still_refuses():
    imp = SimpleNamespace(returncode=1, stdout="E   ModuleNotFoundError: No module named 'x'\nFAILED t.py::a", stderr="")
    ass = SimpleNamespace(returncode=1, stdout="E   AssertionError: 2 == 1\nFAILED t.py::a", stderr="")
    assert newtests._verdict(imp, []).startswith("NOTE:")
    assert newtests._verdict(ass, []).startswith("a test this change")
