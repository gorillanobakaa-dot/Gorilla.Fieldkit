"""G17.33 two doors, every agent: condition 7 of `fieldkit integration check` (docs/INTEGRATION.md).

Each new rule can fail (seeded omission in the fixture, and `fieldkit mutate` on core.py); a sample tool is driven from a
fresh HOME as every agent in lifecycle/agent_jobs.yaml and through the text screen in plain mode (NO_COLOR, piped)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from fieldkit.integration import core, selftest
from fieldkit.lifecycle import jobadapters

ROOT = Path(__file__).resolve().parent.parent
AGENTS = sorted(jobadapters.load()["agents"])
VENDOR_VARS = [k for k in os.environ if k.startswith(("CLAUDE", "ANTHROPIC", "CODEX", "GEMINI", "KIRO"))]


def _gaps(tmp_path, omit=None):
    d = tmp_path / "fixture"
    d.mkdir()
    selftest.build(d, "fieldkit", omit)
    return {g["surface"] for g in core.run_check(d, strict=True)["gaps"] if g["capability"] == "alpha"}


@pytest.mark.parametrize("rid", ["7-cli", "7-tui", "7-agents"])
def test_each_door_rule_fails_when_its_omission_is_seeded(tmp_path, rid):
    clean, seeded = tmp_path / "a", tmp_path / "b"
    clean.mkdir()
    seeded.mkdir()
    assert not [g for g in _gaps(clean) if g.startswith("7-")]
    assert rid in _gaps(seeded, ("tool", rid))


def _card(**kw):
    return dict({"id": "t", "entry": ["python", "-m", "fieldkit", "t"]}, **kw)


class _R:  # a repository with no backlog
    def text(self, rel):
        return None


@pytest.mark.parametrize("card,cli_ok,tui_ok,agents_ok", [
    (_card(), True, False, True),
    (_card(doors={"tui": "fieldkit theme"}), True, True, True),
    (_card(doors={"tui_why": "one line of output"}), True, True, True),
    (_card(doors={"tui_why": "x"}, agents=["claude"]), True, True, False),
    (_card(doors={"tui_why": "x"}, agents=["claude"], agents_why="needs a Claude-only API"), True, True, True),
    (_card(doors={"tui": "null"}), True, False, True),
    (_card(agents="all"), True, False, True),
    (_card(doors={"tui_why": "x"}, agents="claude"), True, True, False),
    ({"id": "t"}, False, False, True),
    (_card(entry=["bash", "~/.claude/hooks/x.sh"]), False, False, True),
    (_card(doors={"cli": "CLAUDE_CODE_ENTRYPOINT=cli run"}), False, False, True),
])
def test_rules_on_cards(card, cli_ok, tui_ok, agents_ok):
    r = _R()
    assert (core.cli_gap(r, card, "w") is None) == cli_ok
    assert (core.tui_gap(r, card, "w") is None) == tui_ok
    assert (core.agents_gap(r, card, "w") is None) == agents_ok


def _env(home, **extra):
    env = {k: v for k, v in os.environ.items() if k not in VENDOR_VARS}
    env.update(HOME=str(home), USERPROFILE=str(home), APPDATA=str(home), LOCALAPPDATA=str(home), NO_COLOR="1",
               PYTHONPATH=str(ROOT), **extra)
    return env


def test_every_agent_reaches_the_same_command_from_a_fresh_home(tmp_path):
    fixture = tmp_path / "repo"
    fixture.mkdir()
    selftest.build(fixture, "fieldkit")
    assert len(AGENTS) >= 5 and "generic" in AGENTS
    seen = {}
    for agent in AGENTS:
        home = tmp_path / f"home-{agent}"
        home.mkdir()
        p = subprocess.run([sys.executable, "-m", "fieldkit", "integration", "check", "--repo", str(fixture), "--doors",
                            "--json"], env=_env(home, FIELDKIT_AGENT=agent), capture_output=True, text=True,
                           timeout=120, stdin=subprocess.DEVNULL)
        assert p.returncode == 0, (agent, p.stdout[-300:], p.stderr[-300:])
        seen[agent] = json.loads(p.stdout)
    assert all(v == seen["generic"] for v in seen.values())     # no agent gets a different answer


def test_the_text_screen_is_plain_when_piped(tmp_path):
    p = subprocess.run([sys.executable, "-m", "fieldkit", "theme"], env=_env(tmp_path, TERM="dumb"),
                       capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    assert "\x1b" not in p.stdout and "Warm Archival" in p.stdout, p.stdout[:200]


def test_the_backlog_only_names_real_cards():
    cards = {str(c["id"]) for c in yaml.safe_load((ROOT / "fieldkit/desk/tools.yaml").read_text(encoding="utf-8"))["tools"]}
    ids = {ln.split("#")[0].strip() for ln in (ROOT / "fieldkit/desk/doors_baseline.txt").read_text(encoding="utf-8").splitlines()}
    ids.discard("")
    assert ids <= cards, sorted(ids - cards)[:5]


def _doors_rc(tmp_path, omit, doors):
    d = tmp_path / "fx"
    d.mkdir(parents=True)
    selftest.build(d, "fieldkit", omit)
    cmd = [sys.executable, "-m", "fieldkit", "integration", "check", "--repo", str(d), "--json"] + (["--doors"] if doors else [])
    p = subprocess.run(cmd, env=_env(tmp_path), capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
    return p.returncode


def test_doors_flag_reports_only_condition_7(tmp_path):
    assert _doors_rc(tmp_path / "a", ("tool", "3-undo"), False) == 3      # the fixture really has a gap outside 7
    assert _doors_rc(tmp_path / "b", ("tool", "3-undo"), True) == 0       # fk doors does not show it
    assert _doors_rc(tmp_path / "c", ("tool", "7-cli"), True) == 3        # but it does show a door gap
