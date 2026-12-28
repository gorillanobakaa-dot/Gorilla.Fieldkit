"""G19.198 part B: the catalog (fieldkit/aiclean/catalog.py) is the one list of where AI tools keep files.
The app cleaner (`fieldkit capture clean`) takes its folders from it; no second list may appear beside it."""
from pathlib import Path

import pytest

from fieldkit.aiclean import catalog as C
from fieldkit.capture import profiles as P

CAPTURE = Path(P.__file__).parent
W, L, M = "{APPDATA}/", "{XCFG}/", "{LIB}/Application Support/"

# Every folder the cleaner selects in, as it was before the catalog gave it (compared 2026-12-27). A wrong line here
# moves the wrong files to the Trash: change one only when the tool itself moved its folder.
EVERY_SYSTEM = {
    "claude-code/home": "{HOME}/.claude", "claude-code/cache": "{XCACHE}/claude",
    "kiro/home": "{HOME}/.kiro", "kiro/crew": "{HOME}/.kiro/crew", "kiro/temp-logs": "{TEMP}/kiro-log",
    "gorilla-opencode/data": "{XDATA}/gorilla-opencode", "gorilla-opencode/old-home": "{HOME}/.gorilla-opencode",
    "gorilla-opencode/cache": "{XCACHE}/gorilla-opencode", "gorilla-opencode/state": "{XSTATE}/gorilla-opencode",
    "gorilla-opencode/config": "{XCFG}/gorilla-opencode",
    "github-copilot/home": "{HOME}/.copilot", "github-copilot/old-home": "{HOME}/.github-copilot-cli",
    "ibm-bob/home": "{HOME}/.bob", "qwen-code/home": "{HOME}/.qwen", "gemini-cli/home": "{HOME}/.gemini",
    "opencode/data": "{XDATA}/opencode", "opencode/cache": "{XCACHE}/opencode",
    "opencode/state": "{XSTATE}/opencode", "opencode/config": "{XCFG}/opencode",
    "google-antigravity/home": "{HOME}/.gemini/antigravity",
    "google-antigravity/ide-home": "{HOME}/.gemini/antigravity-ide",
    "google-antigravity/backup": "{HOME}/.gemini/antigravity-backup",
    "antigravity-cli/home": "{HOME}/.gemini/antigravity-cli", "openai-codex/home": "{HOME}/.codex",
}
WINDOWS_ONLY = {
    "claude-code/desktop-data": "{LOCAL}/Claude-Data", "claude-code/cli-cache": "{LOCAL}/claude-cli-nodejs",
    "claude-code/desktop-logs": "{LOCAL}/Claude", "gorilla-opencode/local": "{LOCAL}/gorilla-opencode",
    "github-copilot/local": "{LOCAL}/copilot", "opencode/temp": "{TEMP}/opencode",
}
DESKTOP = {
    "claude-code/desktop": "Claude", "claude-code/desktop-3p": "Claude-3p",
    "claude-code/desktop-id": "com.anthropic.claudefordesktop",
    "kiro/desktop": "Kiro", "kiro/desktop-crew-id": "kirocrew-desktop", "kiro/desktop-crew": "Kiro Crew",
    "github-copilot/desktop": "GitHub Copilot", "github-copilot/desktop-short": "Copilot",
    "ibm-bob/desktop": "IBM Bob", "ibm-bob/desktop-short": "BobIDE", "ibm-bob/desktop-ide": "IBM Bob IDE",
    "qwen-code/desktop": "Qwen Code", "qwen-code/desktop-id": "qwen-code-desktop",
    "qwen-code/desktop-long": "Qwen Code Desktop",
    "opencode/desktop": "ai.opencode.desktop", "opencode/desktop-beta": "ai.opencode.desktop.beta",
    "opencode/desktop-name": "OpenCode",
    "google-antigravity/desktop": "Antigravity", "google-antigravity/desktop-ide": "Antigravity IDE",
}
# The only roots the catalog cannot give: shared temp folders, folders inside another root, a folder set by the person.
OWN = {("claude", "temp"), ("claude", "package"), ("kiro", "crew"), ("kiro", "runtime-logs"),
       ("gorilla-opencode", "temp"), ("gorilla-opencode", "local-temp"), ("copilot", "temp"),
       ("qwen", "runtime"), ("qwen", "serve-attachments"), ("codex", "temp"), ("codex", "local-temp")}


@pytest.fixture
def person(tmp_path, monkeypatch):
    """A made-up person: nothing here reads the real profile or its environment."""
    home, env = tmp_path.resolve() / "home", {}
    monkeypatch.setattr(P, "profile_home", lambda: home)
    monkeypatch.setattr(P, "profile_temp", lambda: str(home.parent / "tmp"))
    monkeypatch.setattr(P, "profile_env", env.get)
    monkeypatch.setattr(P, "windows_installs", lambda *a, **k: [])
    return home, env


def rows():
    return [(app, r) for app, prof in P.load_spec()["profiles"].items() for r in prof["roots"]]


def refs(root):
    got = root.get("catalog", [])
    return got if isinstance(got, list) else [got]


def test_every_profile_home_root_is_in_the_catalog():
    assert {(app, r["label"]) for app, r in rows() if not r.get("catalog")} == OWN
    for app, root in rows():
        assert not (root.get("catalog") and {"path", "default", "base", "names", "child"} & set(root)), (app, root)


def test_the_cleaner_keeps_exactly_the_folders_it_had():
    want = {ref: (t, t, t) for ref, t in EVERY_SYSTEM.items()}
    want |= {ref: (W + n, L + n, M + n) for ref, n in DESKTOP.items()}
    used = {ref for _, r in rows() for ref in refs(r)}
    assert used == set(want) | set(WINDOWS_ONLY)
    assert {ref: tuple(C.place(ref, s) for s in "wlm") for ref in want} == want
    assert {ref: C.place(ref, "w") for ref in WINDOWS_ONLY} == WINDOWS_ONLY
    assert all(r.get("os") == "nt" for _, r in rows() if set(refs(r)) & set(WINDOWS_ONLY))


def test_a_folder_changed_in_the_catalog_changes_what_the_cleaner_selects(person, monkeypatch):
    home, env = person
    assert [r.path for r in P.discover("gemini")[0]] == [home / ".gemini"]
    moved = C.P("gemini-cli", "Gemini", "agent", [], [C.at("home", C.home("S", ".gemini-moved"))])
    monkeypatch.setattr(C, "PROVIDERS", [moved])
    assert [r.path for r in P.discover("gemini")[0]] == [home / ".gemini-moved"]
    env["GEMINI_CLI_HOME"] = str(home / "elsewhere")
    assert [r.path for r in P.discover("gemini")[0]] == [home / "elsewhere" / ".gemini-moved"]


def test_all_ten_profiles_follow_the_catalog(person, monkeypatch):
    monkeypatch.setattr(C, "PROVIDERS", [dict(p, places=[(n, m, t + "-moved") for n, m, t in p["places"]])
                                         for p in C.PROVIDERS])
    monkeypatch.setattr(P, "named_children", lambda base, regex: [base / "claude_x"])
    stay = {(app, r.label) for app in P.profile_names() for r in P.discover(app)[0] if "-moved" not in str(r.path)}
    assert {(app, label) for app, label in stay if not label.startswith(("temp", "local-temp", "package"))} \
        == {("kiro", "runtime-logs")}


@pytest.mark.parametrize("places,why", [
    ([], "names 0 places"),
    ([("home", "wlm", "{HOME}/.bob"), ("home", "wlm", "{HOME}/.bob2")], "names 2 places"),
    ([("home", "wlm", "{HOME}")], "nothing is selected"),
    ([("home", "wlm", "{HOME}/../other")], "nothing is selected"),
    ([("home", "wlm", "{HOME}/*")], "nothing is selected"),
    ([("home", "wlm", "{NOWHERE}/.bob")], "does not know"),
])
def test_a_missing_or_too_wide_place_stops_the_cleaner(person, monkeypatch, capsys, places, why):
    monkeypatch.setattr(C, "PROVIDERS", [{"id": "ibm-bob", "places": places}])
    with pytest.raises(ValueError, match=why):
        P.discover("bob")
    assert P.main("bob", ["preview"]) != 0
    assert why in capsys.readouterr().err


@pytest.mark.parametrize("place", ["{home}/.x", "{xdata}/nowhere", "{cache}/x", "{data}/x", "{state}/x", "{config}/x",
                                   "{local}/x", "{temp}/x"])
def test_a_profile_root_the_catalog_lacks_is_found(place):
    with pytest.raises(ValueError, match="needs either"):
        P.check_sources("x", [{"label": "native", "path": place}])


def test_the_cleaner_checks_its_rows_before_it_selects(person, monkeypatch):
    spec = P.load_spec()
    spec["profiles"]["bob"]["roots"].append({"label": "extra", "path": "{home}/.second-list"})
    monkeypatch.setattr(P, "load_spec", lambda: spec)
    with pytest.raises(ValueError, match="'extra' of bob needs either"):
        P.discover("bob")


def test_every_slate_root_names_a_catalog_place_or_says_why_not():
    from fieldkit.aiclean import catalog
    from fieldkit.capture import slate
    from fieldkit.core.settings import load_yaml
    rows = load_yaml((CAPTURE / "slate_roots.yaml").read_text(encoding="utf-8"))["roots"]
    assert any("catalog" in r for r in rows) and any("own" in r for r in rows)
    for row in rows:
        assert bool(row.get("catalog")) != bool(row.get("own")), row
        if "catalog" in row:
            assert "path" not in row, row
            assert slate.row_path(row).startswith("~/"), row
    with pytest.raises(ValueError):
        slate.row_path({"agent": "x", "path": "~/.x"})
    with pytest.raises(ValueError):
        slate.row_path({"agent": "x", "catalog": "claude-code/no-such-place"})


def test_no_second_profile_list_beside_profiles_yaml():
    others = [p.name for p in CAPTURE.glob("*.yaml")
              if p.name not in ("profiles.yaml", "slate_roots.yaml")
              and any(k in "\n" + p.read_text(encoding="utf-8") for k in ("\nprofiles:", "\nroots:"))]
    assert others == []
