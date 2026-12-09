"""G9.10: installed programs are found and carded in their harness; machine-specific cards stay local."""
import os
import sys

import yaml

from fieldkit.desk import cards, programs


def _make(folder, *names):
    folder.mkdir(parents=True, exist_ok=True)
    for n in names:
        f = folder / (n + (".exe" if sys.platform == "win32" else ""))
        f.write_text("x")
        f.chmod(0o755)
    return folder


def test_family_and_known_programs_get_their_harness_and_safety(tmp_path):
    d = _make(tmp_path / "tools", "sigcheck", "handle", "rg", "mystery")
    recs = {r["name"]: r for r in programs.find([d])}
    assert recs["sigcheck"]["safety"] == "read-only" and recs["sigcheck"]["family"] == "sysinternals"
    assert recs["handle"]["safety"] == "irreversible"          # -c closes handles: not read from the data
    assert recs["rg"]["domain"] == "files"
    assert recs["mystery"]["safety"] == "irreversible"          # unknown means irreversible


def test_system_folders_are_skipped_and_a_name_is_listed_once(tmp_path):
    sysdir = _make(tmp_path / "Windows" / "System32", "notepadx")
    a, b = _make(tmp_path / "a", "tool1"), _make(tmp_path / "b", "tool1", "tool2")
    names = [r["name"] for r in programs.find([sysdir, a, b])]
    assert names == ["tool1", "tool2"]


def test_card_has_entry_safety_platforms_and_why(tmp_path):
    d = _make(tmp_path / "t", "pslist")
    c = programs.card(programs.find([d])[0])
    assert c["entry"] == [str(d / ("pslist.exe" if sys.platform == "win32" else "pslist"))]
    assert c["safety"] == "read-only" and c["platforms"] and c["platforms_why"]
    assert cards.domain(c) == "windows"                          # the card's own domain wins over the id rules


def test_cards_block_is_rewritten_and_the_rest_of_the_file_kept(tmp_path):
    d = _make(tmp_path / "t", "tool1")
    old = "tools:\n- id: mine\n  title: owner card\n"
    once = programs.merge(old, [programs.card(r) for r in programs.find([d])])
    twice = programs.merge(once, [programs.card(r) for r in programs.find([d])])
    assert once == twice and once.startswith(old)
    ids = [t["id"] for t in yaml.safe_load(twice)["tools"]]
    assert ids == ["mine", "prog-tool1"]


def test_public_data_names_no_machine():
    text = programs.DATA.read_text(encoding="utf-8")
    assert "C:/Users" not in text and os.path.expanduser("~").replace("\\", "/") not in text


def test_catalogue_harness_lines_count_the_same_tools():
    tools = [{"harness": "windows"}, {"harness": "windows"}, {"harness": "files"}]
    lines = cards.harness_lines(tools)
    assert {line["id"]: line["tools"] for line in lines} == {"files": 1, "windows": 2}
    assert all(line["title"] for line in lines)


def test_missing_programs_are_carded_with_the_install_step(tmp_path):
    d = _make(tmp_path / "t", "pslist")
    found = programs.find([d])
    gone = {r["name"]: r for r in programs.missing(found)}
    assert "pslist" not in gone
    if os.name != "nt":
        assert gone == {}                                        # the families are Windows ones
        return
    c = programs.card(gone["PowerToys"])
    assert c["installed"] is False and "winget install Microsoft.PowerToys" in c["notes"]
    assert "confirmed" in c["notes"] and "path" not in c and c["entry"] == ["PowerToys"]


def test_family_folder_lists_only_its_own_programs(tmp_path):
    folder = _make(tmp_path / "SysinternalsSuite", "handle", "handle64", "unrelated")
    names = [r["name"] for r in programs.find([folder])]
    assert "handle64" not in names and "handle" in names           # the 64-bit copy is not a second program


def test_a_new_local_file_gets_its_tools_key(tmp_path):
    d = _make(tmp_path / "t", "tool1")
    text = programs.merge("", [programs.card(r) for r in programs.find([d])])
    assert [t["id"] for t in yaml.safe_load(text)["tools"]] == ["prog-tool1"]
