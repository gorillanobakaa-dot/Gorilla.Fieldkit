"""The DON'T / DO list (owner 2026-12-22): the experience of the audit reaches every harness, and stays checked."""
from pathlib import Path

import io
import json

from fieldkit.autopilot import toolrouter
from fieldkit.cookbook import skeleton
from fieldkit.method import lessons, mistakes

ROOT = Path(__file__).resolve().parent.parent
GOOD = {"id": "guard.x", "dont": "a", "cost": "b", "do": "c", "proof": "AGENTS.md"}


def why(*rules):
    return " | ".join(f["why"] for f in mistakes.dont_check(list(rules), root=ROOT, projects=[]))


def test_the_list_in_the_repository_is_sound_and_every_project_links_it():
    assert mistakes.dont_check() == []
    assert len(mistakes.dont_load()) >= 30
    assert len(sorted((ROOT / "projects").glob("*/project.yaml"))) >= 6
    assert "`fk dont`" in (ROOT / "AGENTS.md").read_text(encoding="utf-8")


def test_a_rule_with_a_gap_is_a_finding():
    assert why(GOOD) == ""
    assert "proof tests/not_there.py is not a file" in why(dict(GOOD, proof="tests/not_there.py"))
    assert why(dict(GOOD, proof="open: the gate is not built")) == ""
    assert "cost is blank" in why(dict(GOOD, cost=" "))
    assert "do is blank" in why(dict(GOOD, do=""))
    assert "AREA.short-name" in why(dict(GOOD, id="nowhere.x"))
    assert "duplicate id" in why(GOOD, GOOD)


def test_a_project_that_does_not_link_the_list_is_a_finding(tmp_path):
    (tmp_path / "projects" / "newone").mkdir(parents=True)
    f = tmp_path / "projects" / "newone" / "project.yaml"
    f.write_text("id: newone\ncookbook:\n  - {repo: fieldkit, path: projects/newone/cookbook.yaml}\n", encoding="utf-8")
    found = mistakes.dont_check([], root=tmp_path, projects=[f])
    assert [x["id"] for x in found] == ["newone"] and "does not link fieldkit/method/dont.yaml" in found[0]["why"]
    f.write_text(f.read_text(encoding="utf-8") + "  - {repo: fieldkit, path: fieldkit/method/dont.yaml}\n", encoding="utf-8")
    assert mistakes.dont_check([], root=tmp_path, projects=[f]) == []


def test_a_harness_front_page_without_the_link_is_a_finding(tmp_path):
    found = {x["id"] for x in mistakes.dont_check([], root=tmp_path)}       # an empty tree: no page names it
    assert found == set(mistakes.DONT_LINKED)
    for d in mistakes.DONT_LINKED:
        (tmp_path / d).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / d).write_text("see `fk dont`\n", encoding="utf-8")
    assert mistakes.dont_check([], root=tmp_path) == []


def test_a_new_project_is_born_with_the_link():
    made = skeleton.files("newone", "New One", "a purpose", "acme/NewOne", "newone")
    assert any(mistakes.DONT_REF in text for name, text in made.items() if name.endswith("project.yaml"))


def test_fk_dont_shows_one_line_each_and_whole_rules_for_words(capsys):
    assert lessons.main(["dont"]) == 0
    out = capsys.readouterr().out
    assert "guard.judge-the-action" in out and "NEXT: fk dont AREA" in out and "COST" not in out
    assert lessons.main(["dont", "port"]) == 0
    out = capsys.readouterr().out
    assert "port.measure-first" in out and "  DON'T  " in out and "  DO     " in out and "  PROOF  " in out
    assert lessons.main(["dont", "zzz-no-such-word"]) == 0
    assert "no rule holds" in capsys.readouterr().out


def test_the_lessons_check_reads_the_list(monkeypatch, capsys):
    monkeypatch.setattr(mistakes, "dont_load", lambda path=None: [dict(GOOD, do="")])
    monkeypatch.setattr(lessons, "check", lambda *a, **k: [])
    monkeypatch.setattr(lessons, "conduct_check", lambda *a, **k: [])
    monkeypatch.setattr(mistakes, "check", lambda *a, **k: [])
    assert lessons.main(["check"]) == 3
    assert "do is blank" in capsys.readouterr().out


# ---- the list reaches a MODEL by itself (owner 2026-12-22: "it is made for the models, not for a command") ------------
def test_a_model_about_to_change_a_guard_file_is_shown_the_rules_once(tmp_path):
    first = mistakes.dont_hint("C:\\repo\\fieldkit\\autopilot\\hardlines.py", "s1", seen_dir=tmp_path)
    assert first.startswith("DON'T / DO before you change this file (guard, hook, code;")   # code: every file of the package
    assert "(guard.judge-the-action)" in first and "(hook.pay-per-command)" in first and "(port." not in first
    assert " DO: " in first and "fk dont guard" in first
    assert mistakes.dont_hint("/repo/fieldkit/autopilot/hardlines.py", "s1", seen_dir=tmp_path) == "", "once per session"
    assert mistakes.dont_hint("/repo/fieldkit/autopilot/hardlines.py", "s2", seen_dir=tmp_path), "another session sees it"
    later = mistakes.dont_hint("/repo/fieldkit/autopilot/hardlines.py", "s1", seen_dir=tmp_path,
                               now=lambda: __import__("time").time() + 7 * 3600)
    assert later, "after six hours again: a compacted session forgot"


def test_any_other_file_costs_nothing_and_says_nothing(tmp_path):
    for f in ("README.md", "C:/work/app/src/main.py", "", None):
        assert mistakes.dont_hint(f, "s1", seen_dir=tmp_path) == ""
    assert list(tmp_path.iterdir()) == []
    assert mistakes.dont_hint("fieldkit/autopilot/say.py", "s1", seen_dir=tmp_path / "f", path=tmp_path / "gone.yaml") == ""


def test_every_area_has_its_paths_and_its_words_and_a_port_gets_the_port_rules(tmp_path):
    head = mistakes._dont_head()
    assert set(head["when_editing"]) == set(mistakes.AREAS) == set(head["when_words"])
    assert "(port.measure-first)" in mistakes.dont_hint("rust/gorilla-audit/src/main.rs", "s", seen_dir=tmp_path)
    assert "(ci.test-what-changed)" in mistakes.dont_hint(".github/workflows/tests.yml", "s", seen_dir=tmp_path)
    assert "(rules.one-source)" in mistakes.dont_hint("AGENTS.md", "s", seen_dir=tmp_path)


def test_a_model_about_to_change_code_gets_the_code_rules_and_a_trim_brief_too(tmp_path):
    """Owner 2026-12-23: what clean code and pruning mean reaches every model at its first edit, unasked."""
    py = mistakes.dont_hint("fieldkit/size/find.py", "s", seen_dir=tmp_path)
    assert py.startswith("DON'T / DO before you change this file (code;") and "(code.every-change-says-its-lines)" in py
    rs = mistakes.dont_hint("rust/gorilla-audit/src/main.rs", "t", seen_dir=tmp_path)
    assert "(code.standard-library-first)" in rs and "(port.measure-first)" in rs
    assert mistakes.dont_hint("C:/work/app/src/main.py", "s", seen_dir=tmp_path) == "", "another program: nothing"
    assert mistakes.dont_hint("docs/plan/rows/G1.md", "s", seen_dir=tmp_path) == ""
    brief = mistakes.dont_brief("Prune the size tool: remove dead code")
    assert brief.startswith("DON'T / DO for this job (code;") and "(code.switched-off-code-leaves)" in brief
    assert len([r for r in mistakes.dont_load() if r["id"].startswith("code.")]) >= 10


def test_a_brief_gets_the_rules_its_words_call_for():
    block = mistakes.dont_brief("Port the session reader to Rust and add a keeper loop")
    assert block.startswith("DON'T / DO for this job (loop, port;") and "(port.one-tool-one-change)" in block
    assert "(loop.never-wait-on-one)" in block and "(guard." not in block
    assert mistakes.dont_brief("Fix a typo in the German greeting") == ""
    assert "(gate.seconds-not-minutes)" in mistakes.dont_brief("files: fieldkit/method/preflight.yaml")


def test_a_new_program_starts_from_the_causes_already_paid_for(tmp_path):
    """Owner 2026-12-30: when a new program or harness is designed, what we found is a list of things to do and not to do."""
    rows = mistakes.design()
    assert {g for g, *_ in rows} == {"memory", "processor", "disk", "months", "a new computer"} and all(r for *_, r in rows)
    shown = "\n".join(mistakes.dont_lines(["design"]))
    assert all(q in shown and i in shown and r["do"] in shown for _, q, i, r in rows)
    for brief in ("Build a new harness for printers", "Add a new command that reads the plan"):
        assert "BEFORE YOU DESIGN" in mistakes.dont_brief(brief) and rows[1][1] in mistakes.dont_brief(brief)
    assert "BEFORE YOU DESIGN" not in mistakes.dont_brief("Port the session reader to Rust")
    f = tmp_path / "fieldkit" / "method" / "dont.yaml"
    f.parent.mkdir(parents=True)
    f.write_text('design:\n  memory:\n    - ["Is it small?", loop.gone]\nrules:\n  - id: loop.x\n    dont: a\n', encoding="utf-8")
    assert [x["id"] for x in mistakes.design_check(f)] == ["loop.gone"] and "loop.gone" in mistakes.dont_gate(tmp_path)


def test_every_project_designs_from_the_same_list():
    from fieldkit.cookbook import registry, schema, skeleton
    for f in sorted(registry.PROJECTS.glob("*/cookbook.yaml")):
        called = {s.get("shared") for p in schema.load(f)["procedures"] for s in p["steps"]}
        assert "github/design" in called, f"{f.parent.name}: its change procedure has no step github/design"
    assert "github/design" in skeleton.files("toy", "Toy", "a toy", "o/toy", "toy")["cookbook.yaml"]


def test_the_tool_call_hook_puts_the_rules_in_front_of_the_edit(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FIELDKIT_AUTOPILOT_STATE", str(tmp_path))
    monkeypatch.setattr(toolrouter, "verdict", lambda call: None)
    monkeypatch.setattr(toolrouter, "_room", lambda call: "")
    call = {"session_id": "s9", "hook_event_name": "PreToolUse", "tool_name": "Edit", "cwd": str(tmp_path),
            "tool_input": {"file_path": str(tmp_path / "fieldkit" / "lifecycle" / "keeper.py"), "old_string": "a",
                           "new_string": "b"}}
    assert toolrouter.hook(io.StringIO(json.dumps(call))) == 0
    ctx = json.loads(capsys.readouterr().out)["hookSpecificOutput"]["additionalContext"]
    assert "DON'T / DO before you change this file (loop" in ctx and "(loop.looking-is-not-acting)" in ctx
    assert toolrouter.hook(io.StringIO(json.dumps(call))) == 0
    assert capsys.readouterr().out == "", "the second edit of the session is not told again"
    assert toolrouter.dont_hint(dict(call, tool_name="Bash", tool_input={"command": "ls fieldkit/lifecycle"})) == ""


def test_the_worker_and_the_reviewer_get_the_rules_of_the_areas_the_brief_names():
    from fieldkit.lifecycle import roles, tasks
    brief = "Port the session reader to Rust and add a keeper loop"
    block = mistakes.dont_brief(brief).strip()
    assert block and block in tasks.full_brief(brief, "T-1") and block in roles.reviewer_prompt(brief, "done", "PASS")
    plain = "Fix a typo in the German greeting"
    assert "DON'T / DO" not in tasks.full_brief(plain, "T-1") + roles.reviewer_prompt(plain, "done", "PASS")


def test_the_push_gate_reads_the_branchs_own_list_and_names_the_bad_rule(tmp_path):
    """2026-12-23, PR 2723: a rule in an area that does not exist reached CI and cost a whole red run."""
    assert mistakes.dont_gate(ROOT) == ""
    assert mistakes.dont_gate(tmp_path) == ""                       # a repository with no such list: nothing to judge
    (tmp_path / "fieldkit" / "method").mkdir(parents=True)
    (tmp_path / "AGENTS.md").write_text("x", encoding="utf-8")
    rule = '  - id: limit.x\n    dont: "a"\n    cost: "b"\n    do: "c"\n    proof: AGENTS.md\n'
    (tmp_path / "fieldkit" / "method" / "dont.yaml").write_text("rules:\n" + rule, encoding="utf-8")
    said = mistakes.dont_gate(tmp_path)
    assert "limit.x: id must be AREA.short-name" in said
    from fieldkit.method import shippreflight
    gate = next(g for g in shippreflight.load() if g["id"] == "dont-list")
    assert gate["fn"] == "fieldkit.method.mistakes:dont_gate"
    assert shippreflight.wakes(gate, ["fieldkit/method/dont.yaml"]) and not shippreflight.wakes(gate, ["README.md"])


def test_a_plan_row_named_as_proof_is_still_the_proof_after_the_row_is_done(tmp_path):
    # 2026-12-28 12:11: 16 green changes were refused together because one of them moved a row a rule named
    (tmp_path / "docs/plan/done").mkdir(parents=True)
    (tmp_path / "docs/plan/done/G1.2.md").write_text("row", encoding="utf-8")
    assert mistakes.proof_there(tmp_path, "docs/plan/rows/G1.2.md")
    assert not mistakes.proof_there(tmp_path, "docs/plan/rows/G1.3.md")          # in neither folder: still refused
    assert not mistakes.proof_there(tmp_path, "tests/G1.2.md")                   # only a plan row follows its move
    found = mistakes.dont_check([dict(GOOD, proof="docs/plan/rows/G1.2.md")], root=tmp_path, projects=[])
    assert not [x for x in found if "not a file" in x["why"]]


def test_a_change_that_removes_a_rules_proof_file_wakes_the_dont_gate_alone(tmp_path):
    # G19.510 step 3: the single change is refused at its own push, not only when joined in a batch
    from fieldkit.method import shippreflight
    gate = next(g for g in shippreflight.load() if g["id"] == "dont-list")
    assert shippreflight.wakes(gate, ["tests/test_batch.py"]) and shippreflight.wakes(gate, ["docs/plan/rows/G1.md"])
    found = mistakes.dont_check([dict(GOOD, proof="tests/gone.py")], root=tmp_path, projects=[])
    assert [x for x in found if "not a file" in x["why"]]
