"""The agent interface: refuses what it should, runs what it may, and undoes a failed change by itself."""
import sys

import pytest

from fieldkit import agent
from fieldkit.desk import cards as cardmod
from fieldkit.office import create, scrub

PY = sys.executable


@pytest.fixture(autouse=True)
def _isolated_state(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(agent, "BACKUPS", tmp_path / "backups")
    monkeypatch.setattr(cardmod, "test_results", lambda: {})


def _card(**kw):
    c = {"id": "t", "title": "Write a greeting file", "path": None, "entry": [PY, "-c", "print('hi')"],
         "inputs": [], "effects": [], "safety": "read-only", "modes": {}, "tests": ["x"], "platforms": [],
         "draft": False, "reviewed": True, "portable": True, "probe": "safe", "scope": []}
    c.update(kw)
    return c


def test_draft_cards_are_refused():
    c = _card(draft=True, reviewed=False)
    with pytest.raises(agent.Refused, match="not ready for an agent"):
        agent.run("t", {}, cards=[c])


def test_inputs_are_checked_before_anything_runs():
    c = _card(inputs=[{"name": "size", "flag": "--size", "type": "int", "required": True},
                      {"name": "mode", "flag": "--mode", "type": "str", "choices": ["fit", "fill"]}])
    with pytest.raises(agent.Refused, match="unknown input"):
        agent.run("t", {"size": 1, "colour": "red"}, cards=[c])
    with pytest.raises(agent.Refused, match="missing required"):
        agent.run("t", {}, cards=[c])
    with pytest.raises(agent.Refused, match="must be int"):
        agent.run("t", {"size": "big"}, cards=[c])
    with pytest.raises(agent.Refused, match="one of"):
        agent.run("t", {"size": 3, "mode": "stretch"}, cards=[c])


def test_argv_order_positionals_then_flags():
    c = _card(entry=["tool"], inputs=[{"name": "src", "flag": None, "type": "str"},
                                      {"name": "v", "flag": "-v", "type": "flag"},
                                      {"name": "tag", "flag": "--tag", "type": "list"}])
    assert agent.build_argv(c, {"src": "a.png", "v": True, "tag": ["x", "y"]}) == ["tool", "a.png", "-v", "--tag", "x", "y"]


def test_read_only_runs_directly():
    rec = agent.run("t", {}, cards=[_card()])
    assert rec["status"] == "DONE" and "hi" in rec["output"] and rec["answer"][-1].startswith("NEXT:")


@pytest.mark.parametrize("output,ok", [('{"matched":0,"results":[]}', True), ("search failed", False)])
def test_pfind_empty_search_requires_a_valid_result(tmp_path, output, ok):
    card = _card(id="pfind", entry=[PY, "-c", f"import sys; print({output!r}); sys.exit(1)"],
                 inputs=[{"name": "paths", "type": "list", "flag": None}])
    rec = agent.run("pfind", {"paths": [str(tmp_path)]}, cards=[card])
    assert rec["ok"] is ok
    if ok:
        assert f"No matches in {tmp_path}" in rec["answer"]


def test_irreversible_needs_approval(tmp_path):
    c = _card(safety="irreversible")
    with pytest.raises(agent.Refused, match="approve=true"):
        agent.run("t", {}, cards=[c])


def test_change_without_preview_says_so():
    c = _card(safety="reversible")
    with pytest.raises(agent.Refused, match="no preview"):
        agent.run("t", {}, mode="preview", cards=[c])


def test_failed_verify_restores_the_file(tmp_path):
    target = tmp_path / "data.txt"
    target.write_text("original")
    breaker = [PY, "-c", "import sys, pathlib; pathlib.Path(sys.argv[1]).write_text('BROKEN')"]
    c = _card(safety="reversible", entry=breaker, scope=["file"],
              inputs=[{"name": "file", "flag": None, "type": "str", "required": True}],
              modes={"verify": [{"command": [PY, "-c", "import sys, pathlib; "
                                              "sys.exit(pathlib.Path(sys.argv[1]).read_text() != 'fixed')", "{file}"]}]})
    rec = agent.run("t", {"file": str(target)}, cards=[c])
    assert rec["status"].startswith("FAILED - files restored") and target.read_text() == "original"


def test_file_created_by_a_failed_run_is_removed(tmp_path):
    target = tmp_path / "new.txt"
    maker = [PY, "-c", "import sys, pathlib; pathlib.Path(sys.argv[1]).write_text('x'); sys.exit(1)"]
    c = _card(safety="reversible", entry=maker, scope=["file"],
              inputs=[{"name": "file", "flag": None, "type": "str", "required": True}])
    agent.run("t", {"file": str(target)}, cards=[c])
    assert not target.exists()


def test_real_card_office_scrub_preview_apply_verify_undo(tmp_path):
    doc = tmp_path / "essay.docx"
    create.create({"type": "docx", "author": "Jane Public", "blocks": [{"paragraph": "Body text."}]}, doc)
    c = {
        "id": "office-scrub",
        "title": "Remove people's names from hidden properties",
        "entry": ["python", "-m", "fieldkit", "office", "scrub"],
        "inputs": [{"name": "file", "flag": None, "type": "str", "required": True}],
        "effects": ["writes-files"],
        "safety": "reversible",
        "scope": ["file"],
        "modes": {
            "preview": ["+", "--check"],
            "verify": [
                {"command": ["python", "-m", "fieldkit", "office", "check", "{file}"]},
                {"command": ["python", "-m", "fieldkit", "office", "scrub", "{file}", "--check"]},
            ],
        },
        "platforms": ["windows", "linux"],
        "draft": False,
        "reviewed": True,
    }
    prev = agent.run("office-scrub", {"file": str(doc)}, mode="preview", cards=[c])
    assert prev["status"].startswith("PREVIEW") and "Jane Public" in prev["output"]
    assert scrub.inspect(doc, [])                                      # nothing changed by the preview
    done = agent.run("office-scrub", {"file": str(doc)}, cards=[c])
    assert done["status"] == "DONE and verified", done["answer"]
    assert scrub.inspect(doc, []) == []
    agent.undo(done["run_id"], cards=[c])
    assert ("properties", "creator", "Jane Public") in scrub.inspect(doc, [])


def test_discover_prefers_trusted_and_skips_drafts():
    cs = [_card(id="scrub-a", title="remove names from office files"),
          _card(id="scrub-b", title="remove names from office files", draft=True, reviewed=False)]
    hits = agent.discover("remove names from a word file", cards=cs)
    assert [h["tool"] for h in hits] == ["scrub-a"]
    assert len(agent.discover("remove names", cards=cs, include_drafts=True)) == 2


def test_discover_keeps_two_letter_words_like_tv():
    # 2026-10-19: "screen tv" lost "tv" (words under three letters were dropped) and found the wrong tools
    cs = [_card(id="hdmi-diag", title="Check the laptop and the TV"),
          _card(id="tui-attach", title="Talk to a window on the screen")]
    assert [h["tool"] for h in agent.discover("tv", cards=cs)] == ["hdmi-diag"]
    assert agent.discover("screen tv", cards=cs)[0]["tool"] == "hdmi-diag" or \
        {h["tool"] for h in agent.discover("screen tv", cards=cs)} == {"hdmi-diag", "tui-attach"}
    assert agent.discover("the and of", cards=cs) == []                    # stop words still match nothing


def test_a_tool_name_spelled_with_underscores_or_case_is_found():
    # 2026-10-19: Gemma asked for 'thermal_profile' after discover said 'thermal-profile', and gave up
    cs = [_card(id="thermal-profile", title="cooling"), _card(id="hdmi-diag", title="TV")]
    assert agent._find_card("thermal_profile", cs)["id"] == "thermal-profile"
    assert agent._find_card("Thermal Profile", cs)["id"] == "thermal-profile"
    with pytest.raises(agent.Refused) as e:
        agent._find_card("thermal-profil", cs)              # not the same name: refused, with the nearest one named
    assert "Did you mean 'thermal-profile'" in str(e.value)
    with pytest.raises(agent.Refused) as e:
        agent._find_card("quantum-flux", cs)
    assert "NEXT: call discover" in str(e.value)


def test_a_cards_headline_is_the_first_line_of_the_answer():
    # 2026-10-19: Gemma ran thermal-profile, read past "profile: balanced" on line 3, and said the tool needs a choice
    out = "ok: True\nprofile: balanced\nprofiles: {...}\n"
    card = {"headline": "The cooling profile is {profile}.", "answer_lines": 15}
    rec = agent._journal({"tool": "thermal-profile", "run_id": "20261019-080817-1c487d", "output": out},
                         "DONE", ["NEXT: x"], card)
    assert rec["answer"][0] == "ANSWER: The cooling profile is balanced."
    assert rec["answer"][1].startswith("DONE: thermal-profile")
    # a field the output does not carry: no headline at all, never a half-filled sentence
    assert agent.headline("The TV is {tv_state}.", out) == ""
    assert agent.headline(None, out) == ""
    # keys with spaces, as hdmi-status prints them ("TV on cable : NO")
    hdmi = "TV on cable : NO\nTV active   : False   topology: internal\n"
    assert agent.headline("TV on the HDMI cable: {tv_on_cable}. TV active as a screen: {tv_active}.", hdmi) == \
        "TV on the HDMI cable: NO. TV active as a screen: False."


def test_discover_description_says_the_catalogue_is_behind_it():
    from fieldkit import mcp
    d = next(t for t in mcp.TOOLS if t["name"] == "discover")["description"]
    assert d.startswith("START HERE") and "NOT" in d and "BEFORE you ever say Fieldkit cannot" in d
    for words in ("HDMI", "cooling", "Word"):
        assert words in d


def test_mcp_marks_only_reading_tools_read_only():
    from fieldkit import mcp
    marks = {t["name"]: t["annotations"]["readOnlyHint"] for t in mcp.TOOLS}
    assert {n for n, ro in marks.items() if ro} == {"discover", "describe", "readiness", "build_harness_status",
                                                    "build_harness_briefs"}
    assert marks["run"] is False and marks["undo"] is False and marks["build_harness_submit"] is False
    listed = mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]
    assert all("annotations" in t for t in listed)


def test_system_changes_need_the_owner_even_when_reversible(tmp_path):
    c = _card(safety="reversible", effects=["registry"], modes={"preview": ["+", "--dry"]},
              entry=[PY, "-c", "import sys; print('would set', sys.argv[1:])"])
    prev = agent.run("t", {}, mode="preview", cards=[c])
    assert prev["answer"][-1].startswith("NEXT: show this preview to the owner")
    with pytest.raises(agent.Refused, match=r"changes the system \(registry\)"):
        agent.run("t", {}, cards=[c])
    assert agent.run("t", {}, approve=True, cards=[c])["ok"]


def test_undo_runs_the_cards_own_undo_command(tmp_path):
    flag = tmp_path / "state.txt"
    c = _card(safety="reversible", effects=["registry"],
              entry=[PY, "-c", f"import pathlib; pathlib.Path(r'{flag}').write_text('applied')"],
              modes={"undo": [PY, "-c", f"import pathlib; pathlib.Path(r'{flag}').write_text('original')"]})
    rec = agent.run("t", {}, approve=True, cards=[c])
    assert flag.read_text() == "applied"
    out = agent.undo(rec["run_id"], cards=[c])
    assert flag.read_text() == "original" and out["answer"][0].startswith("UNDO COMMAND ran")
    with pytest.raises(agent.Refused, match="already undone"):
        agent.undo(rec["run_id"], cards=[c])


def test_every_real_card_input_name_is_text_and_discover_answers():
    """2026-10-27 (job 07 over MCP): `name: yes` / `name: on` read as YAML booleans and discover crashed on every call
    (bool + str). Every input name on every real card is a string, and discover over the real cards answers."""
    cards = cardmod.all_cards()
    bad = [(c["id"], i.get("name")) for c in cards for i in c.get("inputs") or [] if not isinstance(i.get("name"), str)]
    assert bad == []
    assert agent.discover("copy a folder", cards=cards)



def test_journal_keeps_long_lines_and_spills_the_full_output():
    long = "x" * 3000
    rec = {"run_id": "journal-spill-test", "tool": "t", "output": long, "full_output": (long + "\n") * 60}
    text = "\n".join(agent._journal(rec, "DONE", [], {})["answer"])
    assert long in text and "full output" in text
