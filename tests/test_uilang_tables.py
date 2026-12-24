"""G17.50: a words table lacking a language, a word, or a {blank}, or adding a language outside the five, fails."""
from fieldkit.core import uilang, uilang_tables as t

GOOD = {c: {"hi": "x {name}", "bye": "y"} for c in uilang.LANGUAGES}


def test_every_listed_table_is_complete():
    assert t.check() == {}


def test_a_complete_table_passes():
    assert t.problems(GOOD) == []


def test_a_missing_language_a_missing_word_other_blanks_and_a_sixth_language_fail():
    assert any("whole language" in p for p in t.problems({k: v for k, v in GOOD.items() if k != "pt"}))
    assert any("no word for bye" in p for p in t.problems({**GOOD, "ro": {"hi": "x {name}"}}))
    assert any("other blanks" in p for p in t.problems({**GOOD, "it": {"hi": "x {nome}", "bye": "y"}}))
    assert any("outside the five" in p for p in t.problems({**GOOD, "de": GOOD["en"]}))
    assert any("not in English" in p for p in t.problems({**GOOD, "es": {**GOOD["es"], "extra": "z"}}))


def test_the_baseline_may_only_shrink_and_every_table_is_listed(tmp_path):
    words = tmp_path / "fieldkit" / "a" / "words.yaml"
    words.parent.mkdir(parents=True)
    words.write_text("en: {hi: x}\n", encoding="utf-8")
    assert "not in uilang_tables" in t.check(tmp_path, {})["fieldkit/a/words.yaml"][0]
    assert t.check(tmp_path, {"baseline": ["fieldkit/a/words.yaml"]}) == {}
    words.write_text("\n".join(f"{c}: {{hi: x}}" for c in uilang.LANGUAGES), encoding="utf-8")
    assert "take it out" in t.check(tmp_path, {"baseline": ["fieldkit/a/words.yaml"]})["fieldkit/a/words.yaml"][0]


def test_find_offers_only_the_five():
    from fieldkit.desk import findlist
    rows = findlist.export()
    assert {k.split(":")[1] for k in rows if k.startswith("lang:")} <= set(uilang.LANGUAGES)
    assert "lang:ro" in rows and "lang:de" not in rows
    doc = {"name": "X", "english_name": "X", "say": {"title": "x"}}
    offered = {}
    findlist.speak(offered, {"ro": doc, "de": doc})              # a sixth table on disk stays out of the menu
    assert set(offered) == {"lang:ro"}


def test_every_screen_a_person_reads_has_a_table_its_code_reads(tmp_path):
    assert t.screens() == {}
    assert {"fk", "next", "master", "progress", "review", "sitrep", "hog", "update", "doctor", "undo", "install"} <= set(
        t._yaml(t.LIST)["screens"])
    (tmp_path / "a.py").write_text("x = 'a_words.yaml'\n", encoding="utf-8")
    (tmp_path / "a_words.yaml").write_text("en: {}\n", encoding="utf-8")
    assert "empty" in t.screens(tmp_path, {"tables": []})["(list)"] and "empty" in t.screens(tmp_path, {"screens": {}})["(list)"]
    row = {"table": "a_words.yaml", "code": "a.py"}
    assert t.screens(tmp_path, {"tables": ["a_words.yaml"], "screens": {"s": row}}) == {}
    assert "no table" in t.screens(tmp_path, {"screens": {"s": {**row, "table": "b_words.yaml"}}})["s"]
    assert "not in `tables`" in t.screens(tmp_path, {"tables": [], "screens": {"s": row}})["s"]
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    assert "never reads" in t.screens(tmp_path, {"tables": ["a_words.yaml"], "screens": {"s": row}})["s"]


def test_a_screen_speaks_the_chosen_language_and_falls_back_to_english():
    from fieldkit.core import doctor, next as nxt
    d = {"kind": "BLOCKED", "why": "w", "choices": ["a"]}
    assert nxt.lines(d, "ro")[0].startswith("BLOCAT") and nxt.lines(d, "en")[0].startswith("BLOCKED")
    assert nxt.lines(d, "xx")[0].startswith("BLOCKED")
    r = {"family": "debian", "pipeline": "", "rows": [{"ok": True, "kind": "k", "name": "n", "detail": "d"}],
         "install": [], "ok": True, "next": "x"}
    assert doctor.lines(r, "pt")[-2] == "PRONTO" and doctor.lines(r, "en")[-2] == "READY"


def test_a_pipe_gets_english_whatever_was_chosen(monkeypatch):
    from fieldkit.core import uilang
    monkeypatch.setenv("FIELDKIT_LANG", "ro")
    assert uilang.screen() == "en"          # the test's stdout is no terminal


def test_progress_review_and_the_captured_screen_speak_the_chosen_language(monkeypatch):
    from fieldkit import plan_progress as pp, review
    c = {"total": 5, "done": 2, "open": 3, "dropped": 0, "added": 1, "done_added": 0, "done_original": 2, "removed": 0}
    r = {"plan": "p", "started": "d", "started_rows": 4, "started_done": 1, "now": c, "commit": "abc", "table": [], "stages": [],
         "window": {"per_day": -1.5, "hours": 24, "added": 1, "done": 2}}
    assert pp.render(r, None, "ro")[0].startswith("PROGRES:") and pp.render(r, None, "en")[0].startswith("PROGRESS:")
    assert pp.next_line({"stages": [], "window": r["window"]}, "es") == "NEXT: no queda nada en este plan"
    monkeypatch.setenv("FIELDKIT_SCREEN_LANG", "ro")        # what `fk master` hands its captured child
    assert review._w("kept") == "Rămâne în așteptare."
    monkeypatch.delenv("FIELDKIT_SCREEN_LANG")
    assert review._w("kept") == "Kept waiting."


def test_sitrep_next_line_holds_the_real_path():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "fieldkit" / "cli.py").read_text(encoding="utf-8")
    assert 'f"\\nNEXT: fill it in, then python -m fieldkit sitrep check {a.out}"' in src


def test_hog_findings_say_the_same_in_english_and_speak_the_chosen_language(monkeypatch):
    from fieldkit.hog import rules
    monkeypatch.setattr(uilang, "screen", lambda wanted=None: "en")
    facts = {"ram": {"used": 7 * rules.GB, "total": 8 * rules.GB}, "procs": [], "t": 0,
             "disks": [{"path": "C:", "free": rules.GB, "total": 100 * rules.GB}],
             "table": [[1, 0, 100.0, "boss.exe", 1], [2, 1, 200.0, "conhost.exe", 5 * rules.MB]]}
    cfg = {"ram_act_pct": 95, "ram_warn_pct": 80, "top_n": 3, "disk_act_free_pct": 5, "disk_warn_free_pct": 10,
           "pileup_classes": {"conhost": "conhost"}, "pileup_max_children": 0, "pileup_stale_h": 1, "pileup_stale_min": 99}
    found = rules.ram(facts, cfg) + rules.disk(facts, cfg) + rules.pileup(facts, cfg)
    assert [f["check"] for f in found] == ["ram", "disk", "pileup"] and all(f.get("w") for f in found)
    assert all(rules._words(f, "en") == f["line"] for f in found)         # the English table is the English line
    monkeypatch.setattr(uilang, "screen", lambda wanted=None: "ro")
    assert rules.said(found[0]).startswith("RAM 7.0/8.0 GB (88%); cei mai mari")
    assert "părinte dispărut" in rules.said(found[2])
    monkeypatch.setattr(uilang, "screen", lambda wanted=None: "pt")
    assert "disco C:" in rules.said(found[1])
    assert rules.said({"line": "x", "w": None}) == "x"
    assert "RAM 7.0/8.0 GB (88%); top" in rules.summary(found)


def test_review_pages_and_the_page_line_speak_the_chosen_language(monkeypatch):
    from fieldkit import pager, review, review_view
    e = {"type": "inbox", "title": "T", "raw": {}, "ref": "#1", "what": "w", "command": "", "if_approve": "a", "if_leave": "b",
         "group": "goal", "plan": "", "words": ""}
    monkeypatch.setattr(uilang, "screen", lambda wanted=None: "ro")
    assert "NU e măsurat" in "\n".join(review_view.impact_page(e))
    assert "NOT measured" in "\n".join(review_view.impact_page(e, "en"))
    assert any(l.startswith("Scopul principal: decizii") for l in review.render([e], None))
    assert pager._w("end", i=1, n=2).startswith("-- SFÂRȘIT")
    monkeypatch.setattr(uilang, "screen", lambda wanted=None: "en")
    assert review.render([e], None)[0].startswith("THE MAIN GOAL") and pager._w("end", i=1, n=2) == "-- THE END: page 1 of 2 · b = back, q = leave --"


def test_a_table_is_parsed_once_and_english_never_opens_it(monkeypatch, tmp_path):
    from fieldkit.hog import rules
    t = tmp_path / "w.yaml"
    t.write_text("en: {a: x}\nro: {a: y}\n", encoding="utf-8")
    n = []
    from fieldkit.core import settings
    orig = settings.load_yaml
    monkeypatch.setattr(settings, "load_yaml", lambda text: n.append(1) or orig(text))
    uilang._TABLES.clear()
    assert [uilang.say(t, "a", "ro") for _ in range(20)] == ["y"] * 20 and len(n) == 1
    monkeypatch.setattr(uilang, "words", lambda table: n.append(2) or {})
    monkeypatch.setattr(uilang, "screen", lambda wanted=None: "en")
    f = {"line": "L", "w": ["ram", {}], "numbers": {}}
    n.clear()
    assert rules.said(f) == "L" and n == []


def test_the_page_written_to_disk_is_english_and_a_screen_reads_its_table_once(monkeypatch, tmp_path):
    from fieldkit import review
    from fieldkit.core import settings
    e = {"type": "inbox", "title": "T", "raw": {}, "ref": "#1", "what": "w", "command": "", "if_approve": "a", "if_leave": "b",
         "group": "goal", "plan": "", "words": ""}
    monkeypatch.setattr(uilang, "screen", lambda wanted=None: "ro")
    monkeypatch.setattr(review, "entries", lambda root=None: [dict(e) for _ in range(20)])
    monkeypatch.setattr(review, "page_path", lambda root=None: tmp_path / "REVIEW.md")
    table = review.TABLE.read_text(encoding="utf-8")
    parses = []                                               # only the review table: the settings files differ per computer
    orig = settings.load_yaml
    monkeypatch.setattr(settings, "load_yaml", lambda text: parses.append(text == table) or orig(text))
    uilang._TABLES.clear()
    assert review.write_page() == tmp_path / "REVIEW.md"
    assert "THE MAIN GOAL" in (tmp_path / "REVIEW.md").read_text(encoding="utf-8")
    assert sum(parses) == 1                                   # once a process, not once a sentence
    said = review.render(review.entries(), None)
    assert said[0].startswith("SCOPUL PRINCIPAL")
    assert review._tr("It is closed as approved; nothing is run, there is no command.").startswith("Se închide ca aprobat")


def test_the_impact_page_says_the_fixed_approve_and_leave_sentences_in_one_language(monkeypatch):
    from fieldkit import review, review_view
    e = {"type": "inbox", "title": "T", "raw": {}, "ref": "#1", "command": "fk x",
         "if_approve": review.approve_words({"command": "fk x"}),
         "if_leave": review._inbox().words_for({"title": "T"})["if_leave"]}
    monkeypatch.setattr(uilang, "screen", lambda wanted=None: "ro")
    page = "\n".join(review_view.impact_page(e))
    assert "Se închide ca aprobat" in page and "terminalul tău: fk x." in page
    assert "Rămâne deschis și este arătat din nou" in page
    assert "fără dată" in page.splitlines()[0] and "undated" not in page
    english = "\n".join(review_view.impact_page(e, "en"))      # what --json prints, whatever the screen speaks
    assert e["if_approve"] in english and e["if_leave"] in english and "undated" in english.splitlines()[0]
    assert "fără dată" in review_view.row({**e, "type": "idea"})


def test_a_command_of_several_lines_and_the_pick_prompt_speak_the_chosen_language(monkeypatch):
    from fieldkit import review
    monkeypatch.setattr(uilang, "screen", lambda wanted=None: "ro")
    said = review._tr(review.approve_words({"command": "line1\nline2"}))
    assert said.startswith("Se închide ca aprobat") and said.endswith("terminalul tău: line1\nline2.")
    asked = []
    review.answer({1: {"ref": "#1"}}, "?", ask=lambda p: asked.append(p) or ("1" if p == "?" else "p"), say=lambda s: None)
    assert asked == ["?", "Pentru #1 [a/p/f]: "]


def test_hog_leaks_pileup_fixes_and_churn_speak_the_chosen_language(monkeypatch):
    from fieldkit.hog import churn, leaks, rules
    monkeypatch.setattr(uilang, "screen", lambda wanted=None: "ro")
    k = {"console_hosts": {"count": 50, "empty": [1]}, "duplicates": {"link-listener": {"keep": 1, "spare": [2], "count": 2}},
         "orphans": list(range(30)), "zombies": []}
    found = leaks.findings(k)
    assert all(rules._words(f, "en") == f["line"] for f in found)         # the English table is the English line
    assert rules.said(found[0]).startswith("50 gazde de consolă") and "una e permisă" in rules.said(found[1])
    res = {"k": k, "findings": found, "stopped": [{"class": "a", "pid": 1}]}
    assert leaks.line(res, "ro").startswith("scurgeri: WARN") and leaks.line(res).startswith("leaks: WARN")
    assert leaks.check_failed(res, None, "ro")[1] == "50 gazde de consolă > leak_console_hosts_warn 40"
    assert leaks.check_failed(res)[1] == "50 console hosts > leak_console_hosts_warn 40"
    facts = {"t": 0, "table": [[1, 0, 100.0, "claude.exe", 1], [2, 1, 200.0, "conhost.exe", 5 * rules.MB]]}
    cfg = {"pileup_classes": {"conhost": "conhost"}, "pileup_max_children": 0, "pileup_stale_h": 1, "pileup_stale_min": 99,
           "pileup_fixes": [["^claude(\\.exe)?$", "Claude", "restart Claude Desktop", "fix_claude"]]}
    pile = rules.pileup(facts, cfg)[0]
    assert "repornește Claude Desktop" in rules.said(pile) and "1 console" in rules.said(pile)
    res = {"event": "Stop", "rc": 0, "secs": 1.0, "children": [(1, "a", "b")]}
    assert churn.hooks_lines([res], None, "ro")[0].split()[2:5] == ["0", "sec", "1.00"] and "copii" in churn.verdict([res], None, "ro")[0]
    assert "children" in churn.hooks_lines([res])[0]


def test_the_run_report_page_speaks_the_chosen_language_and_its_csv_stays_english(monkeypatch, tmp_path):
    import json

    from fieldkit.flow import report
    (tmp_path / "checkpoint.json").write_text(json.dumps({"a": {"status": "ok", "rc": 0}}), encoding="utf-8")
    monkeypatch.setattr(uilang, "pick", lambda wanted=None, env=None: "ro")
    report.write(tmp_path)
    assert (tmp_path / "report.md").read_text(encoding="utf-8").startswith("# Raportul rulării")
    assert (tmp_path / "report.csv").read_text(encoding="utf-8").startswith("step,status,rc,evidence")


def test_the_reasons_and_idea_lines_of_the_review_speak_the_chosen_language_and_logic_keeps_english(monkeypatch):
    from fieldkit import review, review_view
    monkeypatch.setattr(uilang, "screen", lambda wanted=None: "ro")
    it = {"command": "sudo x"}
    assert review.owner_hand(it) == "its command needs your typing or never ends"          # logic and journals: English
    assert review.owner_hand(it, True) == "comanda lui cere să tastezi tu sau nu se termină niciodată"
    assert review.left_to_owner({"command": ""}, True) == "nu e nicio comandă de rulat"
    r = {"id": "I-1", "status": "accepted", "brief": "b", "plan_id": "P5", "partly": [], "built": ""}
    assert review.idea_said(r)[0] == "Aprobat: I-1 este acum punctul P5 din plan. Un agent îl va prelua."
    assert review_view.dry_problem({"command": "x", "type": "idea"}, True) == "o idee nu poartă niciodată o comandă"
    assert review_view.dry_problem({"command": "x", "type": "idea"}) == "an idea never carries a command"
    from fieldkit import inboxmsg
    assert inboxmsg.advice({"command": "fk x", "n": 1}) == ("a", "Apasă a: aprobă și rulează comanda arătată mai jos.")
    assert inboxmsg.pinned({"command": "fk x", "n": 1, "title": "T"})[1].endswith("a aprob · f renunț · q înapoi")
    monkeypatch.setattr(uilang, "screen", lambda wanted=None: "en")
    assert inboxmsg.advice({"command": "fk x", "n": 1})[1] == "Press a: it approves and runs the command shown below."
    assert review.idea_said(r)[0] == "Approved: I-1 is now plan item P5. An agent will pick it up."


def test_a_cookbook_say_block_holds_all_four_languages_or_none():
    import glob
    import yaml
    from fieldkit.cookbook import schema
    for f in glob.glob("projects/*/cookbook.yaml"):
        for p in yaml.safe_load(open(f, encoding="utf-8"))["procedures"]:
            for s in p["steps"]:
                assert set(s.get("say") or schema.SAY_LANGS) == set(schema.SAY_LANGS), (f, s["id"])
    s = {"id": "A", "does": "x", "say": {"es": "y"}}
    assert any("all four" in x for x in schema._step_problems("w", s, {}, set()))
    assert not any("all four" in x for x in schema._step_problems("w", {**s, "say": dict.fromkeys(schema.SAY_LANGS, "y")}, {}, set()))


def test_the_cookbook_page_speaks_the_chosen_language_and_english_reads_no_table(monkeypatch):
    from fieldkit.cookbook import schema
    doc = {"project": "p", "procedures": [{"id": "a", "title": "T", "steps": [
        {"id": "S1", "does": "Do it.", "say": dict(es="Hazlo.", it="Fallo.", pt="Faça.", ro="Fă-o."), "run": "fieldkit x",
         "check": "fieldkit y", "systems": ["linux"], "next": None, "enforced_by": ["hook"]}]}]}
    assert "Do it." in schema.text(doc) and "Done when this exits 0" in schema.text(doc)
    ro = schema.text(doc, lang="ro")
    assert "Fă-o." in ro and "Gata când aceasta se termină cu 0" in ro and "Do it." not in ro
    monkeypatch.setattr(schema, "WORDS", schema.WORDS.with_name("missing.yaml"))   # English must not need the table
    assert "Start: `fieldkit cookbook next p a`" in schema.text(doc, lang="en")


def test_the_firefox_words_are_english_in_a_pipe_and_chosen_at_a_terminal(monkeypatch):
    from fieldkit.firefox import words
    monkeypatch.delenv("FIELDKIT_SCREEN_LANG", raising=False)
    assert words.say("names_count", "names: {n} problem(s)", n=2) == "names: 2 problem(s)"
    monkeypatch.setenv("FIELDKIT_SCREEN_LANG", "ro")
    assert words.say("names_count", "names: {n} problem(s)", n=2) == "nume: 2 problemă/probleme"


def _told():
    """[(file, table, key, English)] of every fixed sentence whose English stays in the code: the _tell calls, REASONS, DRY."""
    import ast
    import importlib
    from pathlib import Path

    from fieldkit import review, review_blocks, review_view
    root, out = Path(uilang.__file__).resolve().parents[1], []
    own = {root / "hog" / "churn.py": "churn_words.yaml", root / "hog" / "leaks.py": "findings_words.yaml"}
    for path in sorted(root.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        if path not in own and "review_blocks import tell as _tell" not in text:
            continue
        table = path.with_name(own[path]) if path in own else review_blocks.TABLE
        module = "fieldkit." + ".".join(path.relative_to(root).with_suffix("").parts)
        for n in ast.walk(ast.parse(text)):
            if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "_tell":
                e = n.args[1]
                english = e.value if isinstance(e, ast.Constant) else getattr(importlib.import_module(module), e.id)
                out.append((path.name, table, n.args[0].value, english))
    return out + [("reasons", review.TABLE, k, v) for k, v in {**review.REASONS, **review_view.DRY}.items()]


def test_the_english_in_the_code_is_the_english_of_the_table_and_no_word_is_left_unused():
    from fieldkit import review_blocks
    told = _told()
    assert {"autoaccept.py", "counsel.py", "models.py", "modelpolicy.py", "inboxauto.py", "lessons.py", "research_due.py",
            "vision_check.py", "leaks.py", "churn.py", "reasons"} <= {f for f, *_ in told}
    assert [(f, k) for f, table, k, english in told if uilang.words(table)["en"].get(k) != english] == []
    assert set(uilang.words(review_blocks.TABLE)["en"]) == {k for _, table, k, _ in told if table == review_blocks.TABLE}


def test_every_words_key_named_in_the_code_of_a_page_is_in_its_table():
    """`say` prints a bare key when the word is missing: that is no error, so only this test sees it."""
    import re
    from pathlib import Path
    root = Path(uilang.__file__).resolve().parents[1]
    for code, table in (("review.py", "review_words.yaml"), ("review_view.py", "review_words.yaml"),
                        ("inboxmsg.py", "review_words.yaml"), ("autopilot/goal.py", "autopilot/goal_words.yaml"),
                        ("academic/record.py", "academic/record_words.yaml"), ("career/pack.py", "career/pack_words.yaml"),
                        ("evidence/render.py", "evidence/render_words.yaml"), ("vision_check.py", "vision_words.yaml"),
                        ("analytics/classify.py", "analytics/classify_words.yaml")):
        named = set(re.findall(r"""\b_?w\(["'](\w+)["'][,)]""", (root / code).read_text(encoding="utf-8")))
        assert named and named - set(uilang.words(root / table)["en"]) == set(), code


def test_the_blocks_of_the_review_speak_the_chosen_language_and_english_opens_no_table(monkeypatch):
    from fieldkit import research_due, vision_check
    from fieldkit.lifecycle import autoaccept, counsel, modelpolicy, models
    from fieldkit.mandate import inboxauto
    from fieldkit.method import lessons
    row = {"id": "A-1", "at": "t", "accepted": True, "kind": "k", "item": "i", "author": "x", "why": ["w"], "rewind": "fk undo"}
    monkeypatch.setattr(counsel, "summary", lambda rs=None: {
        "review": {"calls": 2, "models": {"m": 2}}, "advise": {"calls": 1, "models": {"m": 1}, "advisor_calls": 0}})
    monkeypatch.setattr(modelpolicy, "escalations", lambda days=1, now=None: [
        {"at": "t", "rung": "r", "model": "m", "job": "j", "why": "w", "cost": 5}])
    monkeypatch.setattr(modelpolicy, "wishes", lambda days=1, now=None: [
        {"at": "t", "model": "m", "title": "j", "why_refused": "w"}])
    monkeypatch.setattr(models, "unavailable_models", lambda now=None, data=None: {
        "m": {"until": float("inf"), "source": "s", "reason": "r"}})
    monkeypatch.setattr(inboxauto, "approved_unreviewed", lambda: [{"n": 1, "state": "open", "title": "T", "mandate_approved": {}}])
    monkeypatch.setattr(research_due, "status", lambda root=None, today=None: {"due": True, "last": None, "age": None})
    hit = [{"rule": "R", "why": "W", "goal": "G"}]
    say = {"autoaccept": lambda **k: autoaccept.lines([row], **k), "counsel": counsel.lines, "policy": modelpolicy.wish_lines,
           "models": models.unavailable_lines, "mandate": inboxauto.review_lines, "research": research_due.review_lines,
           "vision": lambda **k: vision_check.warning_lines(hit, **k),
           "lessons": lambda **k: [lessons._cause("S", 2, s, "g", k.get("lang", "en")) for s in ("gate", "missing", "none")]}
    ro = {name: "\n".join(f(lang="ro")) for name, f in say.items()}
    opened = []
    monkeypatch.setattr(uilang, "words", lambda table: opened.append(table) or {})
    en = {name: "\n".join(f()) for name, f in say.items()}
    assert opened == [] and all(en[n] and en[n] != ro[n] for n in say)
    assert ro["autoaccept"].startswith("1 decizii pe care sistemul") and "  ACCEPTAT  " in ro["autoaccept"]
    assert "un model mai puternic a verificat o lucrare terminată (m 2)" in ro["counsel"] and "niciuna nu a avut" in ro["counsel"]
    assert "cost 5 unități" in ro["policy"] and "INDISPONIBIL  m  până când proprietarul" in ro["models"]
    assert ro["vision"] == 'LUCREAZĂ ÎMPOTRIVA SCOPULUI TĂU: R - W Scop: "G"' and "văzut de 2 ori" in ro["lessons"]
    assert en["vision"] == 'WORKS AGAINST YOUR GOAL: R - W Goal: "G"'


def test_the_review_asks_each_block_for_the_language_of_the_screen_and_a_file_for_english(monkeypatch):
    from fieldkit import review
    from fieldkit.lifecycle import counsel
    asked = []
    monkeypatch.setattr(counsel, "lines", lambda rs=None, lang="en": asked.append(lang) or [])
    monkeypatch.setattr(uilang, "screen", lambda wanted=None: "ro")
    review.counsel_lines()
    with review.english():
        review.counsel_lines()
    assert asked == ["ro", "en"]


def test_the_inbox_card_speaks_the_chosen_language_whole(monkeypatch):
    from fieldkit import inboxmsg
    it = {"n": 7, "kind": "hardline", "title": "T", "why": "W I-999.", "command": "fk x", "added": "D", "state": "open"}
    monkeypatch.setattr(uilang, "screen", lambda wanted=None: "en")
    english = inboxmsg.message(dict(it))
    for lang in ("es", "it", "pt", "ro"):
        monkeypatch.setattr(uilang, "screen", lambda wanted=None, c=lang: c)
        said = inboxmsg.message(dict(it))
        same = {inboxmsg.strip(a)[1].strip() for a, b in zip(english, said) if a == b}
        assert len(said) == len(english) and same == {"", "T: W I-999.", "W I-999.", "fk x"}, lang    # only the item's own words
    text = "\n".join(inboxmsg.strip(x)[1] for x in said)
    assert "1. CE APEȘI:  a" in text and "Revizuirea nu rulează nimic; comanda de rulat după aceea este: fk x." in text
    assert "tip: doar tu poți face asta" in text and "Elementul 7: T" in text
    parses = []
    from fieldkit.core import settings
    orig = settings.load_yaml
    monkeypatch.setattr(settings, "load_yaml", lambda text: parses.append("kind_hardline" in text) or orig(text))
    uilang._TABLES.clear()
    inboxmsg.message(dict(it))
    assert sum(parses) == 1                                   # the inbox table once a process, not once a word
    monkeypatch.setattr(uilang, "screen", lambda wanted=None: "en")
    monkeypatch.setattr(uilang, "pick", lambda wanted=None, env=None: "ro")
    assert inboxmsg.message(dict(it)) == english              # a pipe reads English whole, whatever the person chose


def test_a_refusal_of_the_review_speaks_the_chosen_language_and_json_stays_english(monkeypatch):
    from fieldkit import review
    said = []
    monkeypatch.setattr(uilang, "screen", lambda wanted=None: "ro")
    monkeypatch.setattr(review, "entries", lambda root=None: [])
    monkeypatch.setattr(review, "say_error", said.append)
    assert review.main(["--show", "#9"]) == 1 and review.main(["--show", "#9", "--json"]) == 1
    assert said == ["fieldkit review: nimic din ce așteaptă nu se numește #9", "fieldkit review: nothing waiting is called #9"]


def test_hog_leaks_check_speaks_the_chosen_language_and_json_stays_english(monkeypatch, capsys):
    from fieldkit import hog
    from fieldkit.hog import leaks
    k = {"console_hosts": {"count": 1, "empty": []}, "duplicates": {}, "orphans": [], "zombies": []}
    monkeypatch.setattr(leaks, "sweep", lambda act=False, cfg=None: {"k": k, "findings": [], "stopped": []})
    monkeypatch.setattr(uilang, "screen", lambda wanted=None: "ro")
    assert hog.main(["leaks", "--check"]) == 0
    out = capsys.readouterr().out
    assert "NEXT: nimic de făcut" in out and "verificarea scurgerilor: PASS" in out
    assert hog.main(["leaks", "--json", "--check"]) == 0
    assert "leaks check: PASS" in capsys.readouterr().out


def _pages():
    """{name: text} of the pages Fieldkit writes to a file for a person, in the language `uilang.pick` answers."""
    from fieldkit import vision_check
    from fieldkit.academic import record
    from fieldkit.analytics import classify
    from fieldkit.autopilot import goal
    from fieldkit.career import pipeline
    from fieldkit.evidence import render
    fault = {"fault": "missing_citations", "label": "Claims without a citation", "evidence": "E", "check": None}
    todo, report = [], {"at": "T", "searched": 0, "results_seen": 0, "new_jobs": 0, "errors": [], "shortlist": [], "human_actions": []}
    for key, blanks in (("t_key", {"site": "S", "url": "U"}), ("t_queries", {}), ("t_advert", {"job": "J"})):
        pipeline._to_do(report, todo, key, **blanks)
    assert report["human_actions"][1] == "the profile has no queries: add queries: [{what, where}] to profile.yaml"   # latest.json
    recs = [{"type": "lane", "lane": "L", "sources_tried": ["S"], "basis": {"evidence": "B", "tier": "1"}},
            {"type": "claim", "lane": "L", "n": 1, "claim": "C", "urls": ["U"]}]
    result = {"counts": {"lanes": 1, "claims": 1, "urls": 1, "doctrine": "D"}, "notes": [],
              "findings": [{"where": "L claim 1", "rule": "r", "message": "m"}, {"where": "L", "rule": "r", "message": "m"}]}
    hit = {"rule": "R", "test": 1, "why": "W", "fix": "F", "match": "M", "goal": "G"}
    return {
        "goal": goal.render_md({"id": "g", "objective": "O", "criteria": [
            {"id": "c", "run": "x"}, {"id": "d", "judge": "agent", "question": "Q"}]}),
        "record": "\n".join(record.markdown({"updated": "T", "entries": [{"module": "M", "file": "f", "conduct_breach": True, "faults": [
            fault, {**fault, "fault": "x", "label": "Own"}]}]})),
        "career": pipeline._page(report, todo),
        "evidence": render.to_markdown(render.blocks(recs, result, lang=render._page_lang("r.md"))),
        "analytics": classify.report_md([{"jobs": 2, "runs": 1, "status": "handed-off", "kind": "k", "repos": {"o/r": 2},
                                          "norm": "E"}], {"engine": "e"}, {"o/r": {"run_id": 5}}),
        "vision": vision_check.report([{"id": "I-1", "title": "T", "hits": [hit]}], {"file": "V"}, uilang.pick())}


def test_the_pages_written_to_a_file_speak_the_chosen_language(monkeypatch):
    from fieldkit.evidence import render
    pages = {}
    for code in uilang.LANGUAGES:
        monkeypatch.setattr(uilang, "pick", lambda wanted=None, env=None, c=code: c)
        pages[code] = _pages()
    for name, english in pages["en"].items():
        assert len({p[name] for p in pages.values()}) == 5, name              # five languages, five different pages
        assert {len(p[name].splitlines()) for p in pages.values()} == {len(english.splitlines())}, name
    en, ro = pages["en"], pages["ro"]
    assert "- **c** : `x` in `.`, expects exit 0" in en["goal"] and "`x` în `.`, așteaptă ieșire 0" in ro["goal"]
    assert "- usage window: no limit $ per 5 h" in en["goal"] and "- **Afirmații fără citare** (1x: M)" in ro["record"]
    assert "- Own" in ro["record"]                                          # a fault with no words keeps its own label
    assert "- J: deschide anunțul" in ro["career"] and "queries: [{what, where}]" in ro["career"]
    assert "0 claim(s) hold, 1 unsupported" in en["evidence"] and "FĂRĂ DOVADĂ: r" in ro["evidence"]
    assert "| 2 | 1 | handed-off | k | r 2 | `E` |" in en["analytics"] and "| predat |" in ro["analytics"]
    assert "I-1 CONFLICT - T" in en["vision"] and "încalcă testul 1: G" in ro["vision"]
    assert render._page_lang("r.docx") == "ro" and render._page_lang("r.pdf") == "en"      # the PDF writer's letters have no ș


def test_the_english_labels_of_the_marks_record_are_the_ones_of_its_table():
    from pathlib import Path

    from fieldkit.academic import record
    said = uilang.words(Path(record.__file__).with_name("record_words.yaml"))["en"]
    assert {k: said.get(k) for k, *_ in record.FAULTS} == {k: label for k, label, *_ in record.FAULTS}


def test_the_meanings_of_the_special_words_in_a_card_speak_the_chosen_language(monkeypatch):
    from fieldkit import inboxmsg, review
    from fieldkit.autopilot import inbox
    text = "mandate P12 PR 7 UAC gh CI DACL conhost EC Compile mode"
    terms = [meaning for _, meaning in inbox.JARGON]
    monkeypatch.delenv("FIELDKIT_LANG", raising=False)
    assert [x.strip() for x in inboxmsg.glossary(text)[:len(terms)]] == terms
    monkeypatch.setenv("FIELDKIT_SCREEN_LANG", "ro")
    told = [x.strip() for x in inboxmsg.glossary(text)[:len(terms)]]
    assert not set(told) & set(terms) and "CI = testele automate de pe GitHub" in told
    assert set(terms) <= {v for k, v in uilang.words(review.TABLE)["en"].items() if k.startswith("s_term_")}
