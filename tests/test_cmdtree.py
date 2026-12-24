"""No command reaches a person, a file or a shell unless it exists (plan P9, 2026-11-12): the live command tree and
`fieldkit cmd check`."""
import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

from fieldkit.autopilot import inbox, toolrouter
from fieldkit.core import cmdtree
from fieldkit.lifecycle import brieflint

ROOT = Path(__file__).resolve().parents[1]
INCIDENT = "gorilla ALL=(root) NOPASSWD: /opt/fk/.venv/bin/python -m fieldkit leakgate *"


def test_the_incident_sudoers_line_fails_with_the_real_command():
    f = cmdtree.check(INCIDENT)
    assert len(f) == 1 and f[0]["kind"] == "verb" and f[0]["word"] == "leakgate"
    assert "fieldkit build-harness leakgate" in f[0]["suggest"]
    assert "did you mean: fieldkit build-harness leakgate" in cmdtree.describe(f[0])


def test_real_commands_pass_in_every_shape():
    ok = [
        "fieldkit build-harness leakgate TASK",
        "gorilla ALL=(root) NOPASSWD: /opt/fk/.venv/bin/python -m fieldkit build-harness leakgate *",
        "python3 -m fieldkit task start BRIEF.md --on peer",
        "sudo -n .venv/bin/python -m fieldkit doctor --lean",
        "bash -c 'cd /x && fieldkit emerge status firefox'",
        "& 'C:\\fk\\fieldkit.exe' sync --apply",
        "C:\\fk\\.venv\\Scripts\\python.exe -m fieldkit cmd check --file x",
        "$ fieldkit inbox add TITLE WHY \"fieldkit tools find words\"",
        "fieldkit peers link send text --to X",          # hand-routed sub-verb: not in the parser, never judged
        "fieldkit --version",
    ]
    for line in ok:
        assert cmdtree.check(line) == [], line


def test_unknown_things_fail():
    bad = {
        "fieldkit nosuchverb x": "verb",
        "fieldkit task strat X": "choice",
        "bash -c 'fieldkit nonesuch'": "verb",
        "fieldkit inbox add T W 'fieldkit nonesuch go'": "verb",
        "\"C:\\fk\\fieldkit.exe\" leakgate": "verb",
    }
    for line, kind in bad.items():
        f = cmdtree.check(line)
        assert f and f[0]["kind"] == kind, line
    assert cmdtree.check("fieldkit doctor --nosuchflag")[0]["kind"] == "flag"


def test_prose_is_not_a_command_and_a_wrong_example_may_say_so():
    assert cmdtree.check("Gorilla fieldkit is a set of tools; the fieldkit tools run offline") == []
    assert cmdtree.check("`fieldkit leakgate` does not exist", skip_negated=True) == []
    assert cmdtree.check("`fieldkit leakgate` does not exist") != []


def test_the_committed_tree_is_the_live_one():
    live = cmdtree.render(cmdtree.generate())
    assert cmdtree.TREE_FILE.read_text(encoding="utf-8") == live, \
        "fieldkit/core/cmdtree.json is stale: python -m fieldkit.core.cmdtree write"


def test_check_is_fast():
    import time
    cmdtree._CACHE.clear()
    # Best of three cold runs: one slow tick on a loaded CI runner must not fail it.
    best = 1e9
    for _ in range(3):
        cmdtree._CACHE.clear()
        t0 = time.perf_counter()
        cmdtree.check(INCIDENT)
        best = min(best, time.perf_counter() - t0)
    assert best < 0.1


def test_the_docs_rules_skills_cards_and_generated_lines_name_real_commands():
    bad = cmdtree.named_command_findings(ROOT)                   # the same reader the push gate uses
    assert not bad, "\n".join(bad[:30])


def test_every_card_entry_is_a_real_command():
    cards = yaml.safe_load((ROOT / "fieldkit/desk/tools.yaml").read_text(encoding="utf-8"))["tools"]
    bad = []
    for c in cards:
        e = c.get("entry") or []
        if "-m" in e and "fieldkit" in e[e.index("-m") + 1:e.index("-m") + 2]:
            line = " ".join(["fieldkit"] + [str(x) for x in e[e.index("-m") + 2:]])
            bad += [f"{c['id']}: {cmdtree.describe(f)}" for f in cmdtree.check(line, flags=False)]
    assert not bad, "\n".join(bad[:20])


def test_inbox_add_refuses_a_command_that_does_not_exist(tmp_path, monkeypatch):
    monkeypatch.setattr(inbox, "INBOX", tmp_path / "inbox")
    r = inbox.add("T", "why", INCIDENT, kind="hardline", explain=dict(project="Fieldkit", plain="T", approve_effect="It runs.", leave_effect="It stays."))
    assert r["routed"] == "refused" and "build-harness leakgate" in r["why"]
    assert not (tmp_path / "inbox").exists() or not list((tmp_path / "inbox").glob("*.json"))


def not_unknown(cmd):
    r = toolrouter.route(cmd)
    return r is None or r["route"] != "unknown-fieldkit-command"


def test_the_tool_router_refuses_an_unknown_verb_and_allows_a_real_one():
    r = toolrouter.route("fieldkit leakgate foo")
    assert r and r["route"] == "unknown-fieldkit-command" and "build-harness leakgate" in r["use"]
    assert toolrouter.route("fieldkit build-harness leakgate foo") is None
    # a quoted message is no command; on Windows git commit routes to the guard (heavy work), never to this check
    assert not_unknown("git commit -m 'the fieldkit nosuch thing'")
    assert not_unknown("git commit -m \"fieldkit nosuch thing\"")                 # the quoted text starts with the word
    assert toolrouter.route("bash -c 'fieldkit nosuch thing'")                        # but bash -c is one


def test_a_brief_with_an_unknown_command_is_refused():
    found = brieflint.lint("PLAN ITEM: P9\nrun `fieldkit leakgate TASK` first", root=str(ROOT))
    assert any(sev == "refuse" and "leakgate" in m for sev, m in found)
    quoted = brieflint.lint("PLAN ITEM: P9\n`fieldkit leakgate` does not exist (the incident)", root=str(ROOT))
    assert not any("does not exist" in m and sev == "refuse" and "cmd check" in m for sev, m in quoted)


def test_the_command_line_exit_codes():
    def run(*a):
        return subprocess.run([sys.executable, "-m", "fieldkit", "cmd", *a], cwd=ROOT, capture_output=True, text=True)
    bad = run("check", INCIDENT)
    assert bad.returncode == 3 and "build-harness leakgate" in bad.stdout
    assert run("check", "fieldkit doctor --lean").returncode == 0
    j = json.loads(run("check", "--json", INCIDENT).stdout)
    assert j["ok"] is False and j["findings"][0]["word"] == "leakgate"


def test_a_verb_newer_than_the_tree_is_not_refused_as_unknown(monkeypatch):
    """P114 (I-90, 2026-12-12): `fieldkit override` was refused as unknown because cmdtree.json predated it. The live
    parser is the truth for a top-level verb, so a stale tree must not refuse a real command."""
    stale = json.loads(json.dumps(cmdtree.tree()))
    stale["v"].pop("override", None)
    monkeypatch.setattr(cmdtree, "tree", lambda path=None: stale)
    for cmd in ("fieldkit override --help", "python -m fieldkit override --help", "fk override --help"):
        assert not_unknown(cmd), cmd
    assert not not_unknown("fieldkit nosuchverbxyz foo")                       # a verb in neither place stays refused


def test_every_short_name_works_after_fieldkit_too(monkeypatch):
    # one name space (owner, 2026-12-21): 93 calls of one audited week were refused as "no such fieldkit command"
    # although fk knew the name; an unknown word is still refused
    from fieldkit import aliases, cli
    assert cmdtree.verb_refusal("fieldkit master") == "" and cmdtree.verb_refusal("fieldkit what my disk is full") == ""
    assert "unknown verb" in cmdtree.verb_refusal("fieldkit nosuchverbzz")
    assert aliases.fk_only("master") and not aliases.fk_only("ship") and not aliases.fk_only("nosuchverbzz")
    seen = []
    monkeypatch.setattr(aliases, "main", lambda argv=None, run=None: seen.append(argv) or 0)
    assert cli.main(["master", "--help"]) == 0 and seen == [["master", "--help"]]


def test_cmd_check_reads_a_short_name_line_the_way_the_launcher_does(monkeypatch, capsys):
    from fieldkit import aliases
    table = {"profile": {"run": "models profile"}, "leak": {"run": "leakgate"}}
    monkeypatch.setattr(aliases, "load_all", lambda *a, **k: (table, {}))
    assert cmdtree.find("fk profile use crunch", fk=True)[0]["argv"] == ["models", "profile", "use", "crunch"]
    f = cmdtree.check("fk profil show", fk=True)                        # a name the launcher does not have
    assert len(f) == 1 and f[0]["kind"] == "short name" and "fk profile" in f[0]["suggest"]
    f = cmdtree.check("fk leak x", fk=True)                             # the name exists, its command does not
    assert len(f) == 1 and f[0]["word"] == "leakgate"
    assert cmdtree.check("fk help", fk=True) == [] and cmdtree.check("fk --json", fk=True) == []
    assert cmdtree.find("the fk tools are short", fk=True) == []        # prose: no command position
    assert cmdtree.find("fk profile show") == []                        # a document scan reads fk lines only when asked
    assert cmdtree.main(["check", "fk profil show"]) == 3               # before: "none found: nothing was judged"
    assert "unknown short name" in capsys.readouterr().out


def test_a_blanked_quote_is_a_plain_word_not_a_quote_mark():
    # relapse audit 2026-12-21: `grep -rn "x" fieldkit tests` read as `grep -rn "" fieldkit tests` made the folder
    # name look like a call that follows a quote; the blank must carry no quote mark
    out = cmdtree._unquoted('grep -rn "x" fieldkit tests')
    assert '"' not in out and "'" not in out
    assert out == "grep -rn __ fieldkit tests"


def test_a_wrong_sub_verb_of_a_hand_routed_verb_is_found(monkeypatch):
    # G18.7: `plan` hands `master` to masterplan's own parser; its sub-verbs were declared nowhere, so a typo passed
    from fieldkit import aliases
    monkeypatch.setattr(aliases, "load_all", lambda *a, **k: ({"master": {"run": "plan master"}}, {}))
    f = cmdtree.check("fk master lefft", fk=True)
    assert len(f) == 1 and f[0]["word"] == "lefft" and "fieldkit plan master left" in f[0]["suggest"]
    assert cmdtree.check("fk master left", fk=True) == []
    assert cmdtree.check("fieldkit plan rows") == []                    # a choice with no parser of its own still passes


def test_a_plain_choice_beside_a_deepened_one_passes():
    leaf = {"v": {}, "f": {}, "c": ["left"], "open": False}
    t = {"v": {"plan": {"v": {"master": leaf}, "f": {}, "c": ["master", "masters"], "open": False}}, "f": {}, "c": [],
         "open": False}
    assert cmdtree.check_argv(["plan", "masters"], t) is None          # a choice, close to a deepened one: no finding
    assert cmdtree.check_argv(["plan", "master", "lefft"], t)["word"] == "lefft"


def test_reading_a_command_starts_no_program(monkeypatch):
    """`onestart` reads its words by hand: each build of the tree ran it for real, nine programs, 7.7 s (2026-12-24)."""
    import threading

    from fieldkit import cli
    went_on, beside = [], []

    def other_gate():
        beside.append(subprocess.run([sys.executable, "-c", ""]).returncode)

    def by_hand(argv):
        other = threading.Thread(target=other_gate)              # another gate of the same push goes on
        other.start()
        other.join()
        subprocess.Popen(["no-such-program"])
        went_on.append(argv)

    before = subprocess.Popen.__init__
    monkeypatch.setattr(cli, "main", by_hand)
    assert cmdtree._capture(["onestart"]) is None and went_on == [] and beside == [0]
    assert subprocess.Popen.__init__ is before


def test_yaml_is_read_by_the_fast_reader_with_the_same_answer(monkeypatch):
    import yaml

    from fieldkit.core.settings import load_yaml
    text = "a: [1, yes, 2026-12-24]\nb: |\n  two\n  lines\n"
    assert load_yaml(text) == yaml.safe_load(text)
    used = []

    class Fast(yaml.SafeLoader):
        def __init__(self, stream):
            used.append(1)
            super().__init__(stream)

    monkeypatch.setattr(yaml, "CSafeLoader", Fast, raising=False)
    assert load_yaml("a: 1") == {"a": 1} and used == [1]


def test_no_module_reads_yaml_with_the_slow_reader():
    """2026-12-24: 195 modules did; one push check spent 7 of its 8 seconds there (G18.19).
    Under another name (_y, a function that gives the module) it hid in the refresh of the roadmap page: half its work."""
    may = {"fieldkit/core/settings.py", "fieldkit/repair/ps_compat_check.py"}   # one names it, one runs alone
    slow = {f.relative_to(ROOT).as_posix() for f in (ROOT / "fieldkit").rglob("*.py")
            if ".safe_load(" in f.read_text(encoding="utf-8", errors="replace")}
    assert slow <= may, "read it with fieldkit.core.settings.load_yaml: " + ", ".join(sorted(slow - may)[:5])


def test_a_docstring_is_read_without_the_code_below_it():
    from fieldkit import aliases
    assert aliases._docstring('"""One\n\n    fieldkit a b   does it\n"""\nthis is not python') == "One\n\nfieldkit a b   does it"
    assert aliases._docstring("'single'\nx = 1\n") == "single"
    assert aliases._docstring('x = """not the docstring"""\n') == ""


def test_reading_the_tree_starts_no_program(monkeypatch):
    import subprocess
    import sys
    from fieldkit import cli
    from fieldkit.core import cmdtree as tree
    ran = []
    monkeypatch.setattr(cli, "main", lambda argv: ran.append(subprocess.Popen([sys.executable, "-c", ""]).wait()))
    assert tree._capture(["x"]) is None and ran == []


def test_the_help_of_a_module_is_read_without_the_code_below_it():
    from fieldkit import aliases
    assert aliases._docstring('''"""One line."""\ndef broken(:\n''') == "One line."
