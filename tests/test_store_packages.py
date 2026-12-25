"""The packages for the stores: the plugin (Claude, Antigravity) and the GitHub action say what is true and can fail."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
P = ROOT / "plugins" / "gorilla-fieldkit"                    # Claude
AGY = ROOT / "plugins" / "antigravity" / "gorilla-fieldkit"
SCAN = ROOT / "packaging" / "github-action" / "scan.py"


def load(name, folder=P):
    return json.loads((folder / name).read_text(encoding="utf-8"))


def test_the_two_manifests_say_the_same():
    a, b = load(".claude-plugin/plugin.json"), load("plugin.json", AGY)
    for k in ("name", "displayName", "version", "description", "author", "license", "repository"):
        assert a[k] == b[k], k
    page = a["privacyPolicyUrl"].partition("/blob/main/")[2]    # the store's form makes the person confirm this page
    assert page and (ROOT / page).is_file()
    assert "mcpServers" not in a                           # Claude's store: a local server only from a Verified maker
    names = {f.relative_to(P).as_posix() for f in P.rglob("*") if f.is_file()}   # its form refuses any other file
    assert names == {".claude-plugin/plugin.json", ".claude-plugin/icon.png", "README.md", "skills/fieldkit/SKILL.md"}
    skill = "skills/fieldkit/SKILL.md"
    assert (P / skill).read_text(encoding="utf-8") == (AGY / skill).read_text(encoding="utf-8")
    assert load("mcp_config.json", AGY) == {"mcpServers": {"fieldkit": {"command": "fieldkit", "args": ["mcp"],
                                                                 "env": {"FIELDKIT_MCP_LOG": "off"}}}}
    assert (P / a["icon"]).is_file() and (AGY / b["logo"]).is_file() and len(b["suggestedPrompts"]) <= 3


@pytest.mark.parametrize("folder", [P, AGY], ids=["claude", "antigravity"])
def test_the_folder_keeps_the_stores_rules(folder):
    files = [f for f in folder.rglob("*") if f.is_file()]
    assert all(f.suffix in (".json", ".md", ".png") and f.stat().st_size < 256 * 1024 for f in files)
    assert len(re.findall(r"\w+", (folder / "README.md").read_text(encoding="utf-8"))) >= 40
    for s in (folder / "skills").iterdir():
        head = yaml.safe_load((s / "SKILL.md").read_text(encoding="utf-8").split("---")[1])
        assert head["name"] == s.name and isinstance(head["description"], str)


def test_the_plugin_keeps_no_copy_of_the_talk(tmp_path, monkeypatch):
    """The Claude store's policy (1.E): no conversation data beyond the job, "even for logging purposes"."""
    import io

    from fieldkit import mcp
    call = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": "describe", "arguments": {"name": "no-such-tool"}}}) + "\n"
    log = tmp_path / "log.jsonl"
    monkeypatch.setenv("FIELDKIT_MCP_LOG", "on")
    mcp.serve(io.StringIO(call), io.StringIO(), log)
    assert log.is_file()                                   # the log works, so its absence below means something
    log.unlink()
    monkeypatch.setenv("FIELDKIT_MCP_LOG", load("mcp_config.json", AGY)["mcpServers"]["fieldkit"]["env"]["FIELDKIT_MCP_LOG"])
    mcp.serve(io.StringIO(call), io.StringIO(), log)
    assert not log.exists()


def test_every_tool_has_a_title_and_a_short_name():
    from fieldkit import mcp
    assert all(t["annotations"]["title"] and len(t["name"]) <= 64 for t in [*mcp.TOOLS, mcp.AUDIT_TOOL])


def run(folder, tmp_path, **env):
    out = {k: tmp_path / k for k in ("GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY")}
    for f in out.values():
        f.write_text("", encoding="utf-8")
    r = subprocess.run([sys.executable, str(SCAN)], cwd=folder, capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, "GITHUB_WORKSPACE": str(folder), "PYTHONIOENCODING": "utf-8",
                            **{k: str(v) for k, v in out.items()}, **env})
    return r, *(f.read_text(encoding="utf-8") for f in out.values())


KEY = "AKIA" + "IOSFODNN7" + "ABCDEFG"


def test_a_key_fails_the_job_and_is_never_shown(tmp_path):
    d = tmp_path / "repo"
    d.mkdir()
    (d / "a.py").write_text(f"x = 1\nk = '{KEY}'\n", encoding="utf-8")
    r, out, page = run(d, tmp_path)
    assert r.returncode == 3, r.stdout + r.stderr
    assert "::error file=a.py,line=2::" in r.stdout and "findings=1" in out and "| a.py | 2 |" in page
    assert KEY not in r.stdout + r.stderr + out + page
    r, out, _ = run(d, tmp_path, SCAN_FAIL="false")
    assert r.returncode == 0 and "::warning file=a.py" in r.stdout and "findings=1" in out


def test_clean_passes_and_nothing_read_does_not(tmp_path):
    d = tmp_path / "repo"
    d.mkdir()
    assert run(d, tmp_path)[0].returncode == 1
    assert run(d, tmp_path, SCAN_PATH="missing")[0].returncode == 1
    (d / "a.py").write_text("x = 1\n", encoding="utf-8")
    r, out, _ = run(d, tmp_path)
    assert r.returncode == 0 and "findings=0" in out and "files=1" in out


def test_a_file_name_cannot_start_a_command():
    sys.path.insert(0, str(SCAN.parent))
    try:
        import scan
    finally:
        sys.path.pop(0)
    assert scan.esc("a\n::set-output name=x::y,z", True) == "a%0A%3A%3Aset-output name=x%3A%3Ay%2Cz"


def test_the_action_passes_inputs_by_environment():
    a = yaml.safe_load((ROOT / "action.yml").read_text(encoding="utf-8"))
    assert a["runs"]["using"] == "composite" and a["name"] and a["branding"]
    assert 0 < len(a["description"]) < 125                 # GitHub Marketplace refuses a longer one, after the release
    assert all("${{" not in s["run"] and s["shell"] for s in a["runs"]["steps"])
