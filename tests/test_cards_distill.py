"""The distill sort (G11.36, fieldkit cards distill) and the LOCAL rationale check: each rule can fail."""
import json

import yaml

from fieldkit.desk import distill, rationalecheck

PUB = [{"id": "win11-services", "entry": ["python", "-m", "fieldkit", "win11"], "path": "/fk/fieldkit/win11"},
       {"id": "installed", "entry": ["python", "-m", "fieldkit", "installed"], "path": "/fk/fieldkit/installed"},
       {"id": "triage", "entry": ["python", "-m", "fieldkit", "triage"], "path": "/fk/fieldkit/triage.py"}]


def rules():
    return distill.load_rules(distill.RULES)


def one(tool, privacy=None, extra=None):
    return distill.sort([tool], PUB, (extra or []) + rules(), privacy=privacy)[0]


def test_public_rules_parse_and_every_group_is_known():
    for r in rules():
        assert r["group"] in distill.GROUPS and r.get("why") and r.get("match")


def test_program_is_merged_into_installed():
    r = one({"id": "prog-git", "path": "C:/Program Files/Git/git.exe"})
    assert (r["group"], r["into"]) == ("merge", "installed")


def test_tweaks_step_is_merged_into_its_module_card():
    r = one({"id": "x", "path": "/fk/toolbox/windows-tweaks/modules/06-services/5 - APPLY profile LIGHT.cmd"})
    assert (r["group"], r["into"]) == ("merge", "win11-services")


def test_duplicate_of_a_public_card_is_merged_whatever_the_rules_say():
    r = one({"id": "my-triage", "entry": ["python", "-m", "fieldkit", "triage"]},
            extra=[{"match": {"id_prefix": "my-"}, "group": "publish", "why": "w"}])
    assert (r["group"], r["into"], r["rule"]) == ("merge", "triage", "duplicate")


def test_unmatched_tool_stays_local():
    r = one({"id": "mystery", "path": "/somewhere/tool.py"})
    assert r["group"] == "local" and r["rule"] == "default"


GENERAL = [{"match": {"id_prefix": "diag"}, "group": "publish", "why": "general"}]


def test_publish_with_a_privacy_finding_is_kept_local():
    r = one({"id": "diag", "path": "/fk/scan.ps1"}, privacy=lambda p: 2, extra=GENERAL)
    assert r["group"] == "local" and "privacy" in r["why"]
    r = one({"id": "diag", "path": "/fk/scan.ps1"}, privacy=lambda p: 0, extra=GENERAL)
    assert r["group"] == "publish"


def test_a_tool_whose_file_is_missing_is_not_called_a_privacy_finding(tmp_path):
    """2026-12-24: 151 tools were reported as "privacy scan found 1 item(s)"; the installed copy had no such files."""
    r = one({"id": "diag", "path": str(tmp_path / "gone.py")}, privacy=distill.privacy_count, extra=GENERAL)
    assert r["group"] == "local" and "file" in r["why"] and "privacy" not in r["why"]


def test_a_missing_file_is_looked_up_beside_the_state_folder(tmp_path, monkeypatch):
    from fieldkit.core import settings
    copy, main = tmp_path / "copy", tmp_path / "main"
    (main / "toolbox").mkdir(parents=True)
    (main / "toolbox" / "a.py").write_text("x = 1\n")
    copy.mkdir()
    monkeypatch.setattr(settings, "ROOT", copy)
    monkeypatch.setattr(settings, "state_root", lambda root=None: main)
    want = str(copy / "toolbox" / "a.py")
    assert distill._at(want, copy) == str(main) + want[len(str(copy)):]
    assert distill._at(str(copy / "toolbox" / "b.py"), copy) == str(copy / "toolbox" / "b.py")


def test_a_script_of_a_published_kit_is_merged_into_the_card_of_that_kit():
    """Each `into` of these folders is a real public card, so a published kit is never listed as still to publish."""
    cards = rationalecheck.published()
    for path, card in (("windows-tweaks/READ-ONLY-diagnostics/Scan-System.ps1", "windows-diagnostics"),
                       ("firefox-working-scripts/shell_icon.py", "firefox-scripts"),
                       ("gpnh-bench/net-load-test.py", "gpnh-bench"),
                       ("tpfanctrl2/linux", "fan-installer"),
                       ("codex-agent-sandbox/agent_sandbox.py", "agent-sandbox")):
        r = distill.sort([{"id": "t", "path": "/fk/toolbox/" + path}], cards, rules())[0]
        assert (r["group"], r["into"]) == ("merge", card), r


def test_merge_into_a_missing_card_is_kept_local():
    r = one({"id": "x", "path": "/a/b.py"}, extra=[{"match": {"id_re": "^x$"}, "group": "merge",
                                                     "into": "no-such-card", "why": "w"}])
    assert r["group"] == "local" and r["evidence"]


def test_local_rules_come_first():
    r = one({"id": "prog-mine", "path": "/x"}, extra=[{"match": {"id_prefix": "prog-mine"}, "group": "local",
                                                        "why": "mine"}])
    assert r["group"] == "local" and r["why"] == "mine"


def test_public_rules_name_nothing_personal():
    text = distill.RULES.read_text(encoding="utf-8").lower()
    for word in ("lawyer", "job-hunting", "vaio", "household", "c:/users", "/home/"):
        assert word not in text, word
    from fieldkit.core import privacy
    assert not privacy.scan_text(distill.RULES.read_text(encoding="utf-8"), privacy.private_terms())


def test_private_check_seeds_once_and_then_only_shrinks(tmp_path, monkeypatch):
    (tmp_path / "local").mkdir()
    tools = [{"id": "mine-a", "entry": ["python", "a.py"]}, {"id": "mine-b", "entry": ["python", "b.py"]}]
    (tmp_path / "local" / "tools.yaml").write_text(yaml.safe_dump({"tools": tools}), encoding="utf-8")
    monkeypatch.setattr(rationalecheck, "published", lambda: [])
    r = rationalecheck.check_private(tmp_path)
    assert r["problems"] == [] and sorted(r["backlog"]) == ["mine-a", "mine-b"]
    tools.append({"id": "mine-c", "entry": ["python", "c.py"]})                 # a new local tool never joins it
    (tmp_path / "local" / "tools.yaml").write_text(yaml.safe_dump({"tools": tools}), encoding="utf-8")
    r = rationalecheck.check_private(tmp_path)
    assert any(p.startswith("mine-c: no rationale - write local/rationale/") for p in r["problems"])


def test_private_check_follows_the_ledger(tmp_path, monkeypatch):
    (tmp_path / "local" / "distill").mkdir(parents=True)
    tools = [{"id": "keep", "entry": ["k"]}, {"id": "merged", "entry": ["m"]}]
    (tmp_path / "local" / "tools.yaml").write_text(yaml.safe_dump({"tools": tools}), encoding="utf-8")
    (tmp_path / "local" / "distill" / "ledger.json").write_text(json.dumps(
        {"tools": [{"id": "keep", "group": "local"}, {"id": "merged", "group": "merge"}]}), encoding="utf-8")
    monkeypatch.setattr(rationalecheck, "published", lambda: [])
    assert [c["id"] for c in rationalecheck.private_cards(tmp_path)] == ["keep"]


def test_private_check_refuses_in_public_ci(monkeypatch, capsys):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert rationalecheck.main(["--private"]) == 0
    assert "never runs in public CI" in capsys.readouterr().out


def test_merge_target_may_be_an_alias_of_a_merged_card():
    """Main red eda2a800: win11-services became an alias of wintweak; the rule's target must still count."""
    from fieldkit.desk import distill
    pub = [{"id": "wintweak", "aliases": ["win11-services"], "entry": ["python", "-m", "fieldkit", "wintweak"]}]
    rules = [{"match": {"path_re": "Apply-ServiceProfile"}, "group": "merge", "into": "win11-services", "why": "x"}]
    row = distill.sort([{"id": "t", "path": "/x/Apply-ServiceProfile.ps1"}], pub, rules)[0]
    assert (row["group"], row["into"]) == ("merge", "win11-services")


def test_a_local_tool_a_public_card_supersedes_is_merged_not_published():
    pub = PUB + [{"id": "gorilla-size-dupes", "entry": ["gsize", "dupes"], "supersedes": "find-duplicates"}]
    tool = {"id": "find-duplicates", "harness": "fieldkit", "entry": ["python", "/x/find_duplicates.py"],
            "path": "/x/find_duplicates.py"}
    row = distill.sort([tool], pub, rules(), privacy=lambda p: 0)[0]
    assert row["group"] == "merge" and row["into"] == "gorilla-size-dupes" and row["rule"] == "supersedes"
