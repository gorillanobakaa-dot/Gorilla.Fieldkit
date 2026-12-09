"""fieldkit cards adopt: every toolbox script gets a card in the private list, written from its code, never a guess that
it is safe (owner, 2026-12-09: "over 1,700 commands need cards")."""
import yaml

from fieldkit.desk import cards, registry


def _drafts():
    return [
        {"id": "tweaks/set-power.ps1", "title": "", "path": "/tb/tweaks/set-power.ps1", "draft": True,
         "entry": ["powershell", "-File", "/tb/tweaks/set-power.ps1"], "inputs": [], "effects": ["registry"],
         "safety": "unknown"},
        {"id": "tools/read.py", "title": "Reads a log", "path": "/tb/tools/read.py", "draft": True,
         "entry": ["python", "/tb/tools/read.py"], "inputs": [{"name": "path"}], "effects": [], "safety": "read-only"},
        {"id": "lib/helper.c", "title": "", "path": "/tb/lib/helper.c", "draft": True, "entry": None, "safety": "unknown"},
        {"id": "hog", "title": "curated", "path": "x", "draft": False, "entry": ["python"], "safety": "read-only"},
    ]


def test_adopt_cards_scripts_fail_closed_and_writes_only_the_private_list(monkeypatch, tmp_path):
    local = tmp_path / "tools.yaml"
    local.write_text("tools:\n- id: mine\n  title: x\n", encoding="utf-8")
    monkeypatch.setattr(cards, "_build_cards", _drafts)
    monkeypatch.setattr(registry, "load", lambda strict=False: yaml.safe_load(local.read_text(encoding="utf-8"))["tools"])
    monkeypatch.setattr(registry, "LOCAL_REGISTRY", local)
    counted = cards.adopt(today="2026-12-09")
    assert counted["adopted"] == 2 and not counted["written"] and local.read_text(encoding="utf-8").count("- id:") == 1
    assert counted["skipped"] == {"no way to start it (not a script a person runs)": 1}
    written = cards.adopt(write=True, today="2026-12-09")
    tools = {t["id"]: t for t in yaml.safe_load(local.read_text(encoding="utf-8"))["tools"]}
    power, read = tools["tb-tweaks-set-power"], tools["tb-tools-read"]
    assert written["written"] and power["safety"] == "irreversible" and read["safety"] == "read-only"
    assert power["platforms"] == ["windows"] and power["entry"][-1] == "${FIELDKIT}/toolbox/tweaks/set-power.ps1"
    assert all("model" in t["reviewed_by"] for t in (power, read))
    assert cards.adopt(folder="tools", today="2026-12-09")["adopted"] == 0      # already carded now


def test_an_adopted_script_is_counted_once_as_a_card_not_also_as_a_draft(monkeypatch, tmp_path):
    from fieldkit import gather
    from fieldkit.core import settings
    (tmp_path / "toolbox" / "tweaks").mkdir(parents=True)
    for name in ("carded.ps1", "loose.ps1"):
        (tmp_path / "toolbox" / "tweaks" / name).write_text("Write-Output hi\n", encoding="utf-8")
    monkeypatch.setattr(settings, "ROOT", tmp_path)
    monkeypatch.setattr(gather, "TOOLBOX", tmp_path / "toolbox")
    monkeypatch.setattr(cards, "curated_card", lambda t: dict(t))
    monkeypatch.setattr(registry, "load", lambda strict=False: [
        {"id": "tb-tweaks-carded", "path": "${FIELDKIT}/toolbox/tweaks/carded.ps1"}])
    drafts = [c["id"].replace("\\", "/") for c in cards._build_cards() if c.get("draft")]
    assert drafts == ["tweaks/loose.ps1"]


def test_adopt_takes_only_the_folder_asked_for(monkeypatch, tmp_path):
    monkeypatch.setattr(cards, "_build_cards", _drafts)
    monkeypatch.setattr(registry, "load", lambda strict=False: [])
    assert [c["id"] for c in cards.adopt(folder="tweaks")["cards"]] == ["tb-tweaks-set-power"]


def test_a_project_card_covers_the_sources_that_cannot_start_alone(monkeypatch, tmp_path):
    """A kernel's driver .c files and a Rust main.rs are reached through the project's card (owner, 2026-12-09)."""
    from fieldkit import gather
    from fieldkit.core import settings
    (tmp_path / "toolbox" / "kernel").mkdir(parents=True)
    (tmp_path / "toolbox" / "kernel" / "driver.c").write_text("int x;\n", encoding="utf-8")
    (tmp_path / "toolbox" / "kernel" / "fix.ps1").write_text("Write-Output hi\n", encoding="utf-8")
    (tmp_path / "toolbox" / "other.c").write_text("int y;\n", encoding="utf-8")
    monkeypatch.setattr(settings, "ROOT", tmp_path)
    monkeypatch.setattr(gather, "TOOLBOX", tmp_path / "toolbox")
    monkeypatch.setattr(cards, "curated_card", lambda t: dict(t))
    monkeypatch.setattr(registry, "load", lambda strict=False: [{"id": "kernel", "path": "${FIELDKIT}/toolbox/kernel"}])
    drafts = sorted(c["id"].replace("\\", "/") for c in cards._build_cards() if c.get("draft"))
    assert drafts == ["kernel/fix.ps1", "other.c"]       # a startable script still needs its own card


def test_a_script_beside_its_launcher_gets_its_own_id_and_node_starts_javascript(monkeypatch):
    monkeypatch.setattr(cards, "_build_cards", lambda: [
        {"id": "pfind/pfind.py", "path": "/tb/pfind/pfind.py", "draft": True, "entry": ["python", "/tb/pfind/pfind.py"],
         "safety": "read-only"}])
    monkeypatch.setattr(registry, "load", lambda strict=False: [{"id": "tb-pfind-pfind"}])
    assert [c["id"] for c in cards.adopt()["cards"]] == ["tb-pfind-pfind-py"]
    assert cards._entry_for("/tb/cv/build-cv.js", None) == ["node", "/tb/cv/build-cv.js"]
