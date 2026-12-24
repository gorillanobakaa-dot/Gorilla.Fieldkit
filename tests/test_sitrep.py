"""The sitrep: a report a reader can take in a few seconds at a time, checked against written rules.

Every rule in rules.yaml has a test that breaks it on purpose and sees the check turn red, so a rule that
stops being enforced is caught here and not by the student.
"""
import json

from fieldkit import sitrep


def _report(**over):
    """A passing report, with one section replaced."""
    base = {
        "One line": ["The build is green and the two bugs are fixed."],
        "What I need from you": ["1. Say yes to the release."],
        "Where we started": ["- Two tests were red."],
        "What happened": ["1. Found the cause.", "2. Fixed it.", "3. Ran the suite."],
        "What was achieved": ["- The suite passes."],
        "Where we are now": ["- Waiting on you."],
        "What is left": ["- The release."],
    }
    base.update(over)
    return "\n".join(f"# {k}\n\n" + "\n".join(v) + "\n" for k, v in base.items())


def test_the_example_passes_and_renders_in_every_language():
    assert sitrep.check(sitrep.example())["ok"], sitrep.check(sitrep.example())["problems"]
    for lang in sitrep.LANGS:
        r = sitrep.render(sitrep.example(), lang=lang)
        assert r["ok"], (lang, r["problems"])
        assert sitrep.heading("What I need from you", lang) in r["text"]


def test_every_heading_exists_in_all_six_languages_and_english_is_the_key():
    hs = sitrep.headings()
    for name in sitrep.SECTIONS:
        assert set(hs[name]) == set(sitrep.LANGS), name
        assert hs[name]["en"] == name
    assert sitrep.doctor()["ok"]


def test_ask_first_is_the_default_order_and_classic_puts_asks_last():
    text = _report()
    first = sitrep.render(text)["text"].splitlines()
    classic = sitrep.render(text, order="classic")["text"].splitlines()
    assert first[0] == "One line" and first.index("What I need from you") < first.index("Where we started")
    assert classic.index("What I need from you") > classic.index("What is left")


def test_a_heading_in_another_language_is_understood():
    text = _report().replace("# What happened", "# Ce s-a întâmplat")
    assert sitrep.check(text)["ok"]


def test_missing_section_fails():
    text = _report().replace("# What is left\n\n- The release.\n", "")
    d = sitrep.check(text)
    assert not d["ok"] and any("missing section: 'What is left'" in p for p in d["problems"])
    assert sitrep.exit_code(d) == 3


def test_one_line_must_be_one_short_sentence_with_a_full_stop():
    long = " ".join(["word"] * 26) + "."
    assert any("26 words" in p for p in sitrep.check(_report(**{"One line": [long]}))["problems"])
    assert any("more than one sentence" in p for p in
               sitrep.check(_report(**{"One line": ["Done. Really done."]}))["problems"])
    assert any("full stop" in p for p in sitrep.check(_report(**{"One line": ["Status update"]}))["problems"])
    assert any("has 2 lines" in p for p in sitrep.check(_report(**{"One line": ["A.", "B."]}))["problems"])


def test_more_than_three_asks_fails_and_an_ask_is_one_sentence():
    many = [f"{i}. Do thing {i}." for i in range(1, 5)]
    assert any("4 asks" in p for p in sitrep.check(_report(**{"What I need from you": many}))["problems"])
    two = ["1. Say yes. Then say it again."]
    assert any("one ask, one sentence" in p for p in
               sitrep.check(_report(**{"What I need from you": two}))["problems"])


def test_long_sentence_idiom_abbreviation_emdash_and_italics_each_fail():
    long = "- " + " ".join(["word"] * 30) + "."
    assert any("30-word sentence" in p for p in sitrep.check(_report(**{"What is left": [long]}))["problems"])
    d = sitrep.check(_report(**{"What is left": ["- We will circle back on the rest."]}))
    assert any("idiom" in p and "circle back" in p for p in d["problems"])
    d = sitrep.check(_report(**{"What is left": ["- Three files, e.g. the README."]}))
    assert any("abbreviation" in p for p in d["problems"])
    d = sitrep.check(_report(**{"What is left": ["- The release — tomorrow."]}))
    assert any("banned mark" in p for p in d["problems"])
    d = sitrep.check(_report(**{"What is left": ["- The *release* tomorrow."]}))
    assert any("italics" in p for p in d["problems"])
    d = sitrep.check(_report(**{"What is left": ["- The **release** tomorrow."]}))
    assert d["ok"], d["problems"]


def test_idioms_in_the_other_five_languages_fail_too_whatever_the_heading_language():
    """2026-10-14: the English list alone left a Romanian or Spanish figure of speech standing."""
    for phrase in ("La sfârșitul zilei, merge.", "Al final del día funciona.", "Unterm Strich passt es.",
                   "No fim do dia funciona.", "In fin dei conti funziona."):
        d = sitrep.check(_report(**{"What is left": ["- " + phrase]}))
        assert any("idiom" in p for p in d["problems"]), phrase
    r = sitrep.rules()["banned"]
    for lang in ("es", "pt", "it", "de", "ro"):
        assert r.get(f"idioms_{lang}"), lang


def test_warnings_do_not_fail_but_are_said():
    eight = [f"{i}. Step {i}." for i in range(1, 9)]
    d = sitrep.check(_report(**{"What happened": eight}))
    assert d["ok"] and any("8 steps" in w for w in d["warnings"])
    d = sitrep.check(_report(**{"What is left": ["- Is the release ready?"]}))
    assert d["ok"] and any("question outside the asks" in w for w in d["warnings"])
    d = sitrep.check(_report(**{"What is left": ["- The UEFI setting."]}))
    assert d["ok"] and any("'UEFI' in capitals" in w for w in d["warnings"])
    d = sitrep.check(_report(**{"What is left": ["- The UEFI (the firmware menu) setting."]}))
    assert not d["warnings"], d["warnings"]


def test_an_ask_with_a_bare_command_is_warned_and_a_full_path_is_not():
    """2026-10-14, the owner: a command handed to a person carries its full path (from the Windows harness)."""
    d = sitrep.check(_report(**{"What I need from you": ["1. Run fieldkit sitrep doctor (inbox [7])."]}),
                     items={7: {"kind": "hardline"}})
    assert d["ok"] and any("bare command" in w for w in d["warnings"]), d
    d = sitrep.check(_report(**{"What I need from you": ["1. Run /opt/kit/bin/fieldkit sitrep doctor."]}))
    assert not any("bare command" in w for w in d["warnings"]), d["warnings"]


def test_a_failing_report_is_not_rendered():
    r = sitrep.render(_report(**{"One line": ["Status"]}))
    assert not r["ok"] and r["text"] == "" and r["problems"]


def test_template_has_the_seven_headings_in_the_asked_language():
    t = sitrep.template("de")
    for name in sitrep.SECTIONS:
        assert f"# {sitrep.heading(name, 'de')}" in t
    assert sitrep.template("en").index("# What I need from you") < sitrep.template("en").index("# Where we started")
    assert sitrep.template("en", "classic").index("# What I need from you") > \
        sitrep.template("en", "classic").index("# What is left")


def test_unknown_language_is_refused_not_guessed():
    r = sitrep.render(_report(), lang="xx")
    assert not r["ok"] and "unknown language" in r["problems"][0]


def test_a_report_never_hands_the_owner_a_command_without_an_open_inbox_item():
    """G11.33 (owner, 2026-12-10): an owner step shown only in chat dies unseen on some machine and stalls the long
    run. A command in an ask, or a command block anywhere, needs an open owner item cited as inbox [N]."""
    hard = {419: {"kind": "hardline"}}
    for ask in ("1. Sign the policy with `fk model-sign`.", "1. Run C:/kit/python.exe -m fieldkit models policy sign.",
                "1. Semnează politica la un terminal, cu comanda de mai jos."):
        d = sitrep.check(_report(**{"What I need from you": [ask]}), items={})
        assert not d["ok"] and any("inbox" in p and "hardline" in p for p in d["problems"]), (ask, d)
        assert sitrep.check(_report(**{"What I need from you": [ask[:-1] + " (inbox [419])."]}), items=hard)["ok"], ask
        d = sitrep.check(_report(**{"What I need from you": [ask[:-1] + " (inbox [418])."]}), items=hard)
        assert not d["ok"] and any("not an open owner item" in p for p in d["problems"]), ask
    block = "```powershell\ncd D:/kit; python -m fieldkit models policy sign --days 180\n```\n"
    assert not sitrep.check(block + _report(), items={})["ok"]
    assert sitrep.check(block + _report(**{"What is left": ["- The signature, inbox [419]."]}), items=hard)["ok"]
    assert sitrep.check(_report(), items={})["ok"]                  # no command handed over: no inbox needed


def test_owner_items_fail_closed_and_keep_only_owner_kinds(monkeypatch, tmp_path):
    from fieldkit.autopilot import inbox
    monkeypatch.setattr(inbox, "INBOX", tmp_path / "inbox")
    assert sitrep.owner_items() == {}
    (tmp_path / "inbox").mkdir()
    for n, kind, state in ((1, "hardline", "open"), (2, "hardline", "done"), (3, "ledger", "open")):
        (tmp_path / "inbox" / f"{n}.json").write_text(json.dumps({"n": n, "kind": kind, "state": state}),
                                                      encoding="utf-8")
    assert set(sitrep.owner_items()) == {1}
    monkeypatch.setattr(inbox, "items", lambda state="open": 1 / 0)
    assert sitrep.owner_items() == {}


def test_a_report_never_shows_the_owner_a_plan_code_or_a_bare_pr_number():
    """Owner memory "no internal codes to owner": F17, G11.45, row 40 and PR 1414 mean nothing to the owner."""
    for bad in ("- Finished G11.45 today.", "- Row 40 is done.", "- Merged PR 1414.", "- Fixed F17.", "- See #1414."):
        r = sitrep.check(_report(**{"What was achieved": [bad]}))
        assert not r["ok"] and any("internal code" in p for p in r["problems"]), bad
    # a machine tag, an operating system and a command in a code span are not plan codes
    ok = sitrep.check(_report(**{"What was achieved": ["- L15 and W10 both pass.", "- Ran `fieldkit gh pr 12` to look."]}))
    assert not any("internal code" in p for p in ok["problems"]), ok["problems"]


def test_a_report_in_british_spelling_fails_and_a_code_span_is_left_alone():
    """G11.45 memory british-english: US English in every report; commands and quoted names keep their spelling."""
    assert sitrep.check(_report())["ok"]
    bad = sitrep.check(_report(**{"Where we are now": ["- The organisation of the colour list is done."]}))
    assert not bad["ok"] and any("'organisation'" in p and "organization" in p for p in bad["problems"])
    assert any("'colour'" in p for p in bad["problems"])
    ok = sitrep.check(_report(**{"Where we are now": ["- The key `colour` stays as the file names it."]}))
    assert ok["ok"], ok["problems"]


def test_a_report_suggesting_what_the_owner_ruled_out_fails():
    """G15.3 memories no-onedrive-windows-dislike, own-browser-direct-search."""
    bad = sitrep.check(_report(**{"Where we are now": ["- I would back it up to OneDrive and use SearXNG."]}))
    assert not bad["ok"]
    assert any("'onedrive'" in p for p in bad["problems"]) and any("'searxng'" in p for p in bad["problems"])
    ok = sitrep.check(_report(**{"Where we are now": ["- The setting `onedrive` is read, never changed."]}))
    assert ok["ok"], ok["problems"]


def test_a_report_suggesting_the_antigravity_carbon_model_fails():
    """G15.3 memory antigravity-rotate-400k-no-carbon."""
    bad = sitrep.check(_report(**{"Where we are now": ["- I would run Antigravity Carbon for this row."]}))
    assert not bad["ok"] and any("'antigravity carbon'" in p for p in bad["problems"])


def test_a_report_showing_fk_review_fails():
    """G15.3 memory inbox-items-auditor-readable."""
    bad = sitrep.check(_report(**{"Where we are now": ["- Run fk review to see the items."]}))
    assert not bad["ok"] and any("'fk review'" in p for p in bad["problems"])


def test_a_report_suggesting_windowsappruntime_or_a_webview_fails():
    """G15.3 memories windowsappruntime-decision, own-browser-direct-search."""
    bad = sitrep.check(_report(**{"Where we are now": ["- Next I add WindowsAppRuntime and a WebView to the browser."]}))
    assert not bad["ok"]
    assert any("'windowsappruntime'" in p for p in bad["problems"]) and any("'webview'" in p for p in bad["problems"])


def test_a_report_proposing_w10_or_a_peer_job_fails():
    """G15.3 memories w10-final-goal-not-now, work-on-l15-only."""
    bad = sitrep.check(_report(**{"Where we are now": ["- Next we bake into OpenCode, then start it with --on peer."]}))
    assert not bad["ok"]
    assert any("'bake into opencode'" in p for p in bad["problems"]) and any("'--on peer'" in p for p in bad["problems"])


def test_a_code_span_in_an_ask_hands_over_a_command():
    assert sitrep._hands_over("Press `y`", {}) and not sitrep._hands_over("Say yes or no", {})
