"""G17.29 wave 4: the rotate rule in gorilla-audit (rust/gorilla-audit/src/rotate_w4.rs) gives the same answers as the
old Python (fieldkit/tokens/rotate.py, rotate_stop.py), field by field, over a grid of sessions. No owner data."""
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "rust" / "gorilla-audit"


def _exe():
    spec = importlib.util.spec_from_file_location("parity_check_w4", CRATE / "parity_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cands = [mod.binary()]
    try:
        from fieldkit.desk import audit
        cands += list(audit.binaries())
    except Exception:
        pass
    for c in cands:
        if c and "stop-allow" in subprocess.run([str(c), "help", "rotate"], capture_output=True, text=True).stdout:
            return Path(c)
    return None


EXE = _exe()
pytestmark = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit with the wave-4 verbs is not here (fieldkit emerge run gorilla-audit)")

from fieldkit.tokens import rotate, rotate_stop  # noqa: E402


def ga(*args, env=None):
    import os
    r = subprocess.run([str(EXE), "rotate", *map(str, args)], capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, **(env or {})})
    return r.returncode, r.stdout.replace("\r\n", "\n").rstrip("\n")   # a leading space is part of the answer


SOURCES = ["claude-code", "antigravity", "codex", "kiro", "ibm-bob", "gorilla-opencode", "generic", "nobody", ""]
MODELS = ["", "claude-opus-4", "claude-sonnet-4[1m]", "gemini-3-pro", "claude-fable-5-2", "Claude-Haiku"]
PLACES = ["", "cli", "claude-desktop", "antigravity-cli", "ide"]
CONTEXTS = [0, 50_000, 89_999, 90_000, 119_999, 120_000, 149_999, 150_000, 280_000, 319_999, 320_000, 399_999, 400_000, 700_000]
USDS = [0.0, 39.99, 40.0, 74.99, 75.0, 120.5]


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for k in rotate.NO_COMPACT_ENV:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(rotate_stop, "permanent_zero", lambda stem: False)


def py_judged(source, model, place, ctx, usd, compactions=0, unpriced=0):
    facts = {"session": "s1", "source": source, "model": model, "entrypoint": place, "context_last": ctx, "usd": usd,
             "compactions": compactions, "unpriced_calls": unpriced}
    return rotate.judged(facts, cfg={})


def rust_judged(source, model, place, ctx, usd, compactions=0, unpriced=0, extra=()):
    code, out = ga("verdict", "--context", ctx, "--usd", usd, "--source", source, "--model", model, "--entrypoint", place,
                   "--compactions", compactions, "--unpriced", unpriced, "--json", *extra)
    return code, json.loads(out)


def test_the_verdict_is_the_same_over_every_source_model_place_and_size():
    n = 0
    for s in SOURCES:
        for m in MODELS[:3]:
            for p in PLACES[:2]:
                for c in CONTEXTS:
                    for u in (0.0, 75.0):
                        want = py_judged(s, m, p, c, u, compactions=2, unpriced=1)
                        code, got = rust_judged(s, m, p, c, u, 2, 1)
                        key = (s, m, p, c, u)
                        assert got["level"] == want["level"], key
                        assert got["why"] == want["why"], key
                        assert got["window"] == want["window"], key
                        assert got["compactable"] == want["compactable"], key
                        assert code == rotate.EXIT[want["level"]], key
                        n += 1
    assert n > 1000


def test_every_dollar_line_is_the_same():
    for u in USDS:
        want = py_judged("generic", "", "", 0, u)
        _, got = rust_judged("generic", "", "", 0, u)
        assert (got["level"], got["why"]) == (want["level"], want["why"]), u


def test_the_zero_seat_compacts_and_never_rotates(monkeypatch):
    monkeypatch.setattr(rotate_stop, "permanent_zero", lambda stem: True)
    for s in ("claude-code", "generic"):
        for c in (50_000, 130_000, 500_000):
            want = py_judged(s, "", "cli", c, 80.0)
            code, got = rust_judged(s, "", "cli", c, 80.0, extra=("--zero",))
            assert (got["level"], got["why"]) == (want["level"], want["why"]), (s, c)
            assert code == rotate.EXIT[want["level"]]


def test_a_claude_code_that_cannot_compact_can_rotate(monkeypatch):
    for env in rotate.NO_COMPACT_ENV:
        monkeypatch.setenv(env, "1")
        want = py_judged("claude-code", "", "cli", 160_000, 1.0)
        _, got = rust_judged("claude-code", "", "cli", 160_000, 1.0, extra=())
        _, got2 = ga_env_judged(env)
        monkeypatch.delenv(env)
        assert want["level"] == "ROTATE" and got2["level"] == want["level"] and got2["why"] == want["why"], env
        assert got["compactable"] == want["compactable"], env      # asked WITH the variable set
        assert got["level"] == want["level"] and got2["compactable"] == want["compactable"], env
    # and with none of them set the same question is answered alike (the fixture cleared the variables)
    want = py_judged("claude-code", "", "cli", 160_000, 1.0)
    _, got = rust_judged("claude-code", "", "cli", 160_000, 1.0, extra=())
    assert got["compactable"] == want["compactable"] and got["level"] == want["level"]


def ga_env_judged(env):
    code, out = ga("verdict", "--context", 160_000, "--usd", 1.0, "--source", "claude-code", "--entrypoint", "cli", "--json", env={env: "1"})
    return code, json.loads(out)


def test_window_and_lines_are_the_same():
    for s in SOURCES:
        for m in MODELS:
            cfg = rotate.cfg_for_source(s, {})
            w = rotate.window_of(m, cfg)
            assert ga("window", "--model", m, "--source", s) == (0, str(w)), (s, m)
            cw, cr = rotate.ctx_lines(w, cfg)
            assert ga("lines", "--model", m, "--source", s) == (0, f"{cw} {cr}"), (s, m)


def test_the_surface_and_the_shared_line_are_the_same():
    for s in SOURCES:
        for p in PLACES:
            for path in ("", "/x/codex/usage.jsonl", "C:\\u\\kiro\\usage.jsonl", "/x/other/usage.jsonl"):
                row = {"source": s, "entrypoint": p, "path": path}
                want = rotate.surface(row)
                code, out = ga("surface", "--source", s, "--entrypoint", p, "--path", path)
                assert out == f"{want['source']} {want['place']} {want['how']} {'compacts' if want['compacts'] else 'no-compact'}", row
            assert rotate.agent_rule(s, "rotate_at") is not None


def test_the_table_is_a_byte_copy_of_the_one_the_python_reads():
    assert (CRATE / "src" / "rotate_surfaces.yaml").read_bytes() == (ROOT / "fieldkit" / "tokens" / "surfaces.yaml").read_bytes()


def test_a_table_given_by_file_changes_the_answer(tmp_path):
    f = tmp_path / "s.yaml"
    f.write_text((ROOT / "fieldkit" / "tokens" / "surfaces.yaml").read_text(encoding="utf-8").replace("rotate_at: 400000", "rotate_at: 100000"), encoding="utf-8")
    _, a = ga("verdict", "--context", 150_000, "--usd", 1, "--source", "claude-code", "--json")
    code, b = ga("verdict", "--context", 150_000, "--usd", 1, "--source", "claude-code", "--surfaces", f, "--json")
    assert json.loads(a)["level"] == "WARN" and json.loads(b)["level"] == "ROTATE" and code == 2


COMMANDS = [
    "fieldkit rotate handover", "  fieldkit   rotate check", "cd x && git status", "git worktree list", "git  worktree\tlist -v",
    "gh pr create --fill", "gh pr checks 5", "gh pr merge 5", "git push", "git statusx", "xgit status", "rm -rf /", "fieldkit ship push",
    "fieldkit shipx", "fieldkit antigravity start-session", "fieldkit antigravity run", "echo fieldkit task", "git commit -m x",
    "gh  pr  view", "gh pr", "fieldkit", "git worktree", "_git status", "git_ status", "git-status", "fieldkit zero\n", "git\nstatus",
]


def test_the_stop_hook_list_of_commands_is_the_same():
    for c in COMMANDS:
        want = bool(rotate_stop.HANDOVER_CMD.search(c))
        code, out = ga("stop-allow", c)
        assert (code == 0) == want, c
        assert out == ("allowed" if want else "blocked"), c


def test_bad_use_is_exit_2():
    assert ga("verdict")[0] == 2
    assert ga("nothing")[0] == 2
    assert ga("verdict", "--context", 1, "--usd", 1, "--bogus")[0] == 2


def test_an_unpriced_session_counts_at_most_the_same():
    facts = {"session": "s1", "source": "generic", "model": "", "entrypoint": "", "context_last": 0, "usd": 0.0,
             "usd_at_most": 80.0, "compactions": 0, "unpriced_calls": 2}
    want = rotate.judged(facts, cfg={})
    code, out = ga("verdict", "--context", 0, "--usd", 0.0, "--usd-at-most", 80.0, "--source", "generic", "--unpriced", 2, "--json")
    got = json.loads(out)
    assert (got["level"], got["why"]) == (want["level"], want["why"])
    assert "at most $80.00, not $0.00" in " ".join(got["why"])
