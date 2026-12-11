"""I-62 (owner 2026-12-11): `tools find` must reach `models bench` and `models preset` for the words a person uses."""
import json
import subprocess
import sys

import pytest

CASES = [("lmstudio profile", "models-preset"), ("lmstudio preset", "models-preset"), ("preset", "models-preset"),
         ("profil", "models-preset"), ("benchmark", "models-bench"), ("lmstudio benchmark", "models-bench")]


@pytest.mark.parametrize("words,tool", CASES)
def test_tools_find_reaches_the_sub_verb(words, tool):
    out = subprocess.run([sys.executable, "-m", "fieldkit", "tools", "find", "--json", *words.split()],
                         capture_output=True, text=True, encoding="utf-8", timeout=120).stdout
    assert tool in [r["id"] for r in json.loads(out)][:3], (words, out[:400])
