"""Every tool belongs to the harness of the job it does (owner, 2026-12-09): GitHub, Firefox, kernel, Gorilla OpenCode,
Windows, Fieldkit, ... (fieldkit/desk/domains.yaml)."""
import yaml

from fieldkit.desk import cards, readiness


def test_every_public_tool_has_a_harness_for_its_job():
    public = yaml.safe_load(open(cards.Path(cards.__file__).with_name("tools.yaml"), encoding="utf-8"))["tools"]
    homeless = sorted(t["id"] for t in public if cards.domain(t) == "other")
    assert not homeless, f"add a rule to fieldkit/desk/domains.yaml for: {homeless}"


def test_windows_holds_everything_about_windows():
    for tid in ("take-ownership", "trashmenu", "win11-onedrive", "tb-windows-tweaks-services-off", "tb-gorilla-trash"):
        assert cards.domain({"id": tid}) == "windows", tid
    assert cards.domain({"id": "x", "path": "C:\\tb\\windows-tweaks\\a.ps1"}) == "windows"
    assert cards.domain({"id": "ship"}) == "github" and cards.domain({"id": "no-such-thing"}) == "other"


def test_readiness_counts_by_harness():
    r = readiness.report(cards=[{"id": "ship", "draft": False, "domain": "github"},
                                {"id": "take-ownership", "draft": False, "domain": "windows"}], public=None)
    assert r["domains"] == {"github": 1, "windows": 1}
    assert any(line.startswith("by harness (the job it does): github 1, windows 1") for line in readiness.lines(r))


def test_the_cable_and_the_other_computer_have_their_own_harness():
    for tid in ("peers-link", "peers-link-relay", "orchestrate-offload", "linkcheck", "catchup", "sync", "task"):
        assert cards.domain({"id": tid}) == "devices", tid
    assert cards.domain({"id": "wifi-status"}) == "network" and cards.domain({"id": "hdmi-status"}) == "network"


def test_windows_front_door_and_every_part_of_it():
    """G9.8: `fk windows` lists the one harness; the docs index, the Recycle Bin viewer, the right-click tools and the
    service tweaks are all in it, and PowerToys and Sysinternals are known to the windows rule."""
    a = yaml.safe_load(open(cards.Path(cards.__file__).with_name("aliases.yaml"), encoding="utf-8"))
    flat = {k: v for g in a.values() if isinstance(g, dict) for k, v in g.items() if isinstance(v, dict)}
    assert flat["windows"]["run"] == "find --harness windows"
    for tid in ("win-kb-find", "win-kb-get", "win-kb-fix", "recycle-bin-viewer", "take-ownership", "trashmenu",
                "win11-services", "wintweak", "powertoys", "sysinternals"):
        assert cards.domain({"id": tid}) == "windows", tid
