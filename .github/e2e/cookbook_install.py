"""e2e (plan P53 Stage C, row C9): a clean computer. Install Fieldkit the way a new user does, with none of the owner's
folders, and every public cookbook loads and prints its first step.

1. clone this checkout into an empty folder; a new virtual environment with an empty HOME / USERPROFILE and no
   FIELDKIT_* setting: `pip install -e` the clone (what INSTALL.md says; no fieldkit.local.json, no local/, no state/);
2. `fieldkit cookbook list --json` names every project;
3. for each one, `fieldkit cookbook text ID` (generated from the YAML) names its procedures, and
   `fieldkit cookbook next ID PROCEDURE --json` prints that procedure's first step with its command and its check.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

LESSONS_2026_12 = """
from fieldkit.build import triage
from fieldkit.core import contain
from fieldkit.github import engine
from fieldkit.method import dispatch, shipdoctor
from fieldkit.wintweak import data
assert shipdoctor.policy()["repos"] == ["@me/*"], "ship doctor must cover the new user's own repositories"
assert shipdoctor.policy()["defaults"]["checks_up_to_date"] is False, "strict up-to-date held every PR"
assert engine.catalogue()["profiles"]["long-horizon"]["settings"]["checks_up_to_date"] is False
assert dispatch.policy()["live_repos"] == [], "the home-made dispatcher is off"
names = {n.lower() for n in contain.protected_names()}
assert {"explorer", "tpfancontrol", "svchost"} <= names, names
for names in data.tweaks()["services"]["services"].values():
    assert not {n.lower() for n in names} & {"wersvc", "wercplsupport"}, "crash reporting stays on"
r = triage.triage_text("Model loading was stopped due to insufficient system resources\\n", "long-run")
assert r["verdict"] == "known", r
print("lessons 2026-12: ok")
"""


def run(cmd, cwd=None, env=None, timeout=900):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       cwd=cwd, env=env, timeout=timeout)
    print(f"$ {' '.join(str(c) for c in cmd)} -> {r.returncode}\n{r.stdout[-1500:]}{r.stderr[-1500:]}")
    assert r.returncode == 0, r.returncode
    assert "Traceback" not in r.stderr, r.stderr
    return r.stdout


def first_json(text):
    return json.JSONDecoder().raw_decode(text.lstrip())[0]


with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    home, clone, work = d / "home", d / "Fieldkit", d / "work"
    home.mkdir()
    work.mkdir()
    run(["git", "clone", "-q", "--no-hardlinks", str(ROOT), str(clone)], cwd=d)
    for private in ("fieldkit.local.json", "local", "state"):
        assert not (clone / private).exists(), f"the clone carries the owner's {private}"

    env = {k: v for k, v in os.environ.items() if not k.startswith(("FIELDKIT_", "CLAUDE_", "CODEX_", "GEMINI_"))}
    env.update(HOME=str(home), USERPROFILE=str(home), LOCALAPPDATA=str(home / "AppData" / "Local"),
               PYTHONIOENCODING="utf-8", FIELDKIT_COOKBOOK_STATE=str(d / "cookbook-state"))
    run([sys.executable, "-m", "venv", str(d / "venv")], env=env)
    vbin = d / "venv" / ("Scripts" if os.name == "nt" else "bin")
    vpy = vbin / ("python.exe" if os.name == "nt" else "python")
    run([vpy, "-m", "pip", "install", "-q", "-e", str(clone)], env=env)
    fieldkit = vbin / ("fieldkit.exe" if os.name == "nt" else "fieldkit")
    assert fieldkit.is_file(), f"the install made no fieldkit command: {fieldkit}"

    projects = [p["id"] for p in first_json(run([fieldkit, "cookbook", "list", "--json"], cwd=work, env=env))]
    assert {"fieldkit", "firefox", "gorilla-opencode", "debian-kernel"} <= set(projects), projects
    seen = 0
    for pid in projects:
        text = run([fieldkit, "cookbook", "text", pid], cwd=work, env=env)
        procs = re.findall(rf"fieldkit cookbook next {re.escape(pid)} ([a-z0-9-]+)", text)
        assert procs, f"{pid}: its cookbook names no procedure"
        for proc in procs:
            v = first_json(run([fieldkit, "cookbook", "next", pid, proc, "--json"], cwd=work, env=env))
            assert v["number"] == 1 and not v["finished"], v
            assert v["run"].strip() and v["check"].strip() and v["does"].strip(), v
            assert v["step"] in text, f"{pid} {proc}: the text for people does not show step {v['step']}"
            seen += 1
    assert seen >= len(projects), seen

    # The 2026-12-08..11 lessons reach a clean install (docs/LESSONS-2026-12.md, the install-side rows).
    run([vpy, "-c", LESSONS_2026_12], cwd=work, env=env)
    assert "LONG HORIZON" in (clone / "rules" / "CORE.md").read_text(encoding="utf-8"), "rules lack LONG HORIZON"
print(f"e2e cookbook install: ok ({len(projects)} projects)")
