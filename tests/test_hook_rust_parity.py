"""I-52: the Rust hook client (rust/gorilla-hook) gives exactly the verdicts of the Python hook, on Windows and Linux.

The decision is made once, in Python (the resident server runs toolrouter.hook); Rust is a faster client of that server.
These tests build the binary through its recipe, replay the whole corpus through both implementations and fail on any
differing verdict, on any call the server did not answer, and on a route row with no corpus case."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from fieldkit.autopilot import toolrouter
from fieldkit.hookd import rustproof, switch

ROOT = Path(__file__).resolve().parents[1]
EXE = ".exe" if os.name == "nt" else ""


@pytest.fixture(scope="module")
def binary():
    subprocess.run([sys.executable, "-m", "fieldkit", "emerge", "run", "gorilla-hook", "--only", "build", "--no-fix",
                    "--local", "--var", f"src={ROOT}", "--var", f"exe={EXE}"], cwd=ROOT, check=True)
    path = rustproof.binary_path(ROOT)
    assert path.is_file(), path
    return path


def test_every_route_row_has_a_corpus_case():
    """A new route in Python must come with a case that it refuses, so the Rust client is proven on it too."""
    data = json.loads(rustproof.CORPUS.read_text(encoding="utf-8"))
    missing = []
    for name, *_ in toolrouter.ROUTES:
        cases = data["routes"].get(name) or []
        if not any((toolrouter.route(c, shell="Bash") or {}).get("route") == name for c in cases):
            missing.append(name)
    assert not missing, f"add a refused command per route to fieldkit/hookd/proof_corpus.json: {missing}"


def test_corpus_has_refusals_and_passes():
    calls = rustproof.corpus()
    assert len(calls) > 200
    with_route = sum(1 for c in calls if c["tool_name"] in rustproof.SHELLS
                     and toolrouter.route((c["tool_input"] or {}).get("command", ""), shell=c["tool_name"]))
    assert with_route > 40 and with_route < len(calls) - 40


def test_rust_client_and_python_hook_give_the_same_verdicts(binary):
    rep = rustproof.prove(binary)
    shown = [(i, c["tool_name"], c["tool_input"], r, g) for i, c, r, g in rep["differing"][:5]]
    assert not rep["differing"], f"differing verdicts: {shown}"
    assert rep["warm"] == rep["calls"], "every call must reach the server, or the proof proves the fallback only"
    assert not rep["fallback_differing"] and rep["fallback_warm"] == 0
    assert rep["calls"] > 200


def test_the_proof_catches_a_client_that_allows_everything(tmp_path, monkeypatch):
    """The check must be able to fail: a client that passes every call differs on every refused one."""
    fake = tmp_path / "fake"
    fake.write_text("x", encoding="utf-8")
    monkeypatch.setattr(rustproof, "Server", type("S", (), {"__init__": lambda s, *a: None, "__enter__": lambda s: s,
                                                             "__exit__": lambda s, *a: None}))
    monkeypatch.setattr(rustproof, "run_rust", lambda b, calls, env, module="", **kw: ([[0, "pass"]] * len(calls),
                                                                                      len(calls)))
    rep = rustproof.prove(fake, rustproof.corpus(60), fallback_sample=0)
    assert rep["differing"], "an allow-everything client must differ from the Python hook"
    assert all(r[1] == "decision" for _, _, r, _ in rep["differing"])


def test_a_missed_handshake_is_replayed_but_a_dead_server_stays_cold(monkeypatch):
    """G15.15 (2026-12-14): a busy Windows runner missed the 0.4 s handshake once and main went red. The call is
    replayed through the server; a client that never reaches it still counts as not warm, so the proof can fail."""
    tries = []

    def once_cold(binary, c, env, module):
        tries.append(c["n"])
        return [0, "pass"], tries.count(c["n"]) > 1 or c["n"] != 2
    monkeypatch.setattr(rustproof, "_rust_once", once_cold)
    stats = {}
    answers, warm = rustproof.run_rust("b", [{"n": 1}, {"n": 2}, {"n": 3}], {}, retries=2, stats=stats)
    assert warm == 3 and stats["retried"] == 1 and tries == [1, 2, 2, 3]
    monkeypatch.setattr(rustproof, "_rust_once", lambda binary, c, env, module: ([0, "pass"], False))
    stats = {}
    assert rustproof.run_rust("b", [{"n": 1}], {}, retries=2, stats=stats)[1] == 0 and stats["retried"] == 2
    assert rustproof.run_rust("b", [{"n": 1}], {})[1] == 0          # the cold-path proof never replays


def test_compare_flags_one_flipped_verdict():
    calls = [{"n": 1}, {"n": 2}]
    same = [[0, "pass"], [0, "decision", "{}"]]
    assert rustproof.compare(calls, same, list(same)) == []
    assert [d[0] for d in rustproof.compare(calls, same, [[0, "pass"], [0, "pass"]])] == [1]
    with pytest.raises(ValueError):
        rustproof.compare(calls, same, same[:1])


def test_switch_moves_between_python_client_and_rust_client_and_back():
    m = "fieldkit.autopilot.toolrouter"
    direct = f'"C:\\py\\pythonw.exe" -m {m} --hook'
    client, rust = "C:/fk/hookd/client.py", "C:/fk/gorilla-hook.exe"
    thin = switch.convert(direct, True, client)
    fast = switch.convert(direct, True, client, rust)
    assert thin == f'"C:\\py\\pythonw.exe" -S "{client}" {m} --hook'
    assert fast == f'"{rust}" --python "C:\\py\\pythonw.exe" --client "{client}" {m} --hook'
    assert switch.convert(fast, True, client, rust) == fast
    assert switch.convert(fast, True, client) == thin
    assert switch.convert(thin, True, client, rust) == fast
    back = f'"C:\\py\\pythonw.exe" "{switch.LAUNCH}" {m} --hook'     # G17.86: off starts from this copy, not -m
    assert switch.convert(fast, False) == back and switch.convert(thin, False) == back
    assert switch.convert(back, True, client) == thin
    assert switch.convert("echo hi", True, client, rust) == "echo hi"


def test_summarise_gives_median_p95_and_max():
    s = rustproof.summarise([40, 10, 30, 20])
    assert s == {"n": 4, "median": 25.0, "p95": 40.0, "max": 40.0}
    assert rustproof.summarise([5, 1, 3])["median"] == 3.0
    assert rustproof.summarise([])["median"] is None


def test_bench_lines_put_the_slowest_path_first():
    rep = {"rust_client": rustproof.summarise([5]), "python_hook": rustproof.summarise([90]),
           "python_client": rustproof.summarise([30])}
    lines = rustproof.bench_lines(rep)
    assert [l.split()[0] for l in lines] == ["python_hook", "python_client", "rust_client"]
    assert "median 90.0 ms" in lines[0]


def test_bench_measures_all_three_paths(binary):
    rep = rustproof.bench(binary, rustproof.corpus(6))
    assert set(rep) == {"python_hook", "python_client", "rust_client"}
    assert all(s["n"] == 6 and s["median"] > 0 for s in rep.values())


def test_over_budget_fails_only_when_the_rust_median_is_over():
    rep = {"rust_client": {"median": 12.0}}
    assert "over the budget of 10" in rustproof.over_budget(rep, 10.0)
    assert rustproof.over_budget(rep, 15.0) is None
    assert rustproof.over_budget(rep, None) is None
    assert rustproof.over_budget({"rust_client": {"median": 10.0}}, 10.0) is None


def test_bench_out_writes_the_baseline_and_budget_sets_exit_3(tmp_path, monkeypatch):
    import json
    rep = {"python_hook": {"median": 90.0, "p95": 99.0, "max": 120.0, "n": 2},
           "python_client": {"median": 30.0, "p95": 33.0, "max": 40.0, "n": 2},
           "rust_client": {"median": 12.0, "p95": 14.0, "max": 15.0, "n": 2}}
    monkeypatch.setattr(rustproof, "bench", lambda binary, calls: rep)
    out = tmp_path / "bench.json"
    assert rustproof.main(["--bench", "--limit", "2", "--out", str(out), "--budget-ms", "10"]) == 3
    d = json.loads(out.read_text(encoding="utf-8"))
    assert d["bench_ms"]["rust_client"]["median"] == 12.0 and d["budget_ms"] == 10.0 and d["finding"]
    assert rustproof.main(["--bench", "--limit", "2", "--out", str(out), "--budget-ms", "20"]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["finding"] is None


def test_a_missing_client_never_silences_the_owner(binary, tmp_path):
    """Python ends with 2 for a missing file and the agent app reads 2 as "refused" (2026-12-20, 43 minutes locked out)."""
    env = {**os.environ, "FIELDKIT_HOOKD_DIR": str(tmp_path), "FIELDKIT_HOOKD_PORT": "1"}
    gone = tmp_path / "Fieldkit-installed" / "fieldkit" / "hookd" / "client.py"

    def code(module):
        return subprocess.run([str(binary), "--python", sys.executable, "--client", str(gone), module, "--hook"],
                              input=b"{}", env=env, capture_output=True).returncode
    assert code("fieldkit.autopilot.room") == 1, "the message goes through, with a warning"
    assert code("fieldkit.autopilot.toolrouter") == 2, "a tool call without a guard stays refused"
    other = tmp_path / "Fieldkit" / "fieldkit" / "hookd" / "client.py"
    other.parent.mkdir(parents=True)
    other.write_text("import sys; sys.exit(0)")
    assert code("fieldkit.autopilot.toolrouter") == 0, "the main checkout's hook takes over"


def test_the_proof_reads_a_name_no_other_test_writes():
    """2026-12-21: the proof's Read of a missing file used x.py, a name other tests create in the repository root
    while the proof runs; the Python hook then saw it missing and the Rust client saw it present. A Read in the proof
    names a file nothing else makes."""
    data = json.loads(rustproof.CORPUS.read_text(encoding="utf-8"))
    reads = [ti["file_path"] for t, ti in data["tools"] if t == "Read"]
    assert reads and "x.py" not in reads
