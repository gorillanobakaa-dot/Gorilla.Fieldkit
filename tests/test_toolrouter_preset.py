"""A local model runs on our measured preset: a plain `lms load` is corrected or refused (owner, 2026-12-24)."""
import pytest

from fieldkit.autopilot import toolrouter as tr
from fieldkit.lifecycle import lmbench
from fieldkit.lifecycle.lmbench import apply_preset

GOOD = "python -m fieldkit models preset load qwen4-35b-a3b"


@pytest.mark.parametrize("line", ["lms load qwen4-35b-a3b", "lms load qwen4-35b-a3b --yes",
                                  "C:/apps/lm/bin/lms.exe load qwen4-35b-a3b -y"])
def test_a_plain_load_becomes_the_preset(line):
    assert tr.route(line)["route"] == "local-model-without-its-preset"
    assert tr.rewrite(line) == (GOOD, "local-model-without-its-preset")


@pytest.mark.parametrize("line", ["lms load qwen4-35b-a3b -c 16384", "lms server start; lms load qwen4-35b-a3b -y"])
def test_a_load_that_asks_for_more_is_refused_with_the_line_to_copy(line):
    assert tr.rewrite(line) is None and tr.route(line)["example"] == GOOD


@pytest.mark.parametrize("line", ["lms load nomic-embed-text", "lms load qwen4-35b-a3b --estimate-only -y", "lms ps",
                                  "lms unload qwen4-35b-a3b", 'git commit -m "lms load qwen4-35b-a3b"', GOOD])
def test_every_other_line_is_left_alone(line):
    assert tr.model_refusal(line) is None


def test_load_without_a_name_takes_the_fastest_and_a_name_wins(monkeypatch):
    seen = []
    monkeypatch.setattr(lmbench.shutil, "which", lambda name: None)
    monkeypatch.setattr(apply_preset, "main", lambda argv: seen.append(argv) or 0)
    assert lmbench.preset(["load", "qwen4-35b-a3b", "--replace-idle"]) == 0
    assert seen[0][3].endswith("qwen4-35b-fast.json") and seen[0][4:] == ["--replace-idle"]
    assert lmbench.preset(["load", "qwen4-35b-a3b", "qwen4-35b-coding-512k"]) == 0
    assert seen[1][3].endswith("qwen4-35b-coding-512k.json")
    assert lmbench.preset(["load", "unknown-model"]) == 1 and len(seen) == 2
