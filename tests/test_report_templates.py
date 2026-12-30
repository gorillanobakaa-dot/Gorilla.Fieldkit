"""G15.47: pre-filled reports in seven languages (fieldkit/reports/fill.py, sitrep/templates, capture/report_triggers.yaml)."""
import pytest

from fieldkit import reports, sitrep
from fieldkit.capture import workflows
from fieldkit.lifecycle import aarwake
from fieldkit.reports import fill

LANGS = ("en", "de", "ro", "es", "it", "pt", "fr")
FACTS = {"hours": 24, "tasks": {"done": [{"title": "Fix the parser", "on": "here", "pr": "http://x/pull/3", "id": "T1"}],
                                  "running": [{"title": "Build the docs", "on": "here", "id": "T2"}], "blocked": [], "died": [],
                                  "failed": [], "not-started": []},
         "prs": [], "merged": [], "inbox": [{"n": 1, "title": "Decide: ship it?"}], "sessions": [], "defects": {"open": 3},
         "builds": [], "ideas": [], "progress": {}, "watchers": [], "net": {}, "tidy": {}}
MERGES = [{"time": "2026-12-16 01:06", "title": "Pre-filled reports", "sha": "abc1234"}]


@pytest.fixture(autouse=True)
def _offline(monkeypatch, tmp_path):
    monkeypatch.setattr(fill, "merges", lambda hours, cwd=None: list(MERGES))
    monkeypatch.setattr(fill, "_stamp", lambda t: tmp_path / f"last-{t}.txt")
    from fieldkit.github import kpi
    monkeypatch.setattr(kpi, "saved_line", lambda: "")


def test_every_type_has_every_heading_in_seven_languages():
    gaps = []
    for t, rows in reports.translations().items():
        for sec in reports.types()[t]["sections"] + [{"heading": reports.types()[t]["title"]}]:
            for lang in LANGS[1:]:
                if not rows.get(sec["heading"], {}).get(lang):
                    gaps.append(f"{t}:{sec['heading']}:{lang}")
    for en, by in sitrep.headings().items():
        gaps += [f"sitrep:{en}:{l}" for l in LANGS if l not in by]
    assert not gaps, f"missing headings: {gaps}"
    assert set(reports.translations()) == {"brief", "order", "state", "aar"}


def test_every_template_sentence_exists_in_every_language():
    gaps = [g for t in ("aar", "brief", "order", "state") for g in fill.missing(t)]
    assert not gaps, f"missing sentences: {gaps}"


@pytest.mark.parametrize("t", ["aar", "brief", "order", "state", "sitrep"])
@pytest.mark.parametrize("lang", LANGS)
def test_draft_passes_check_with_only_writer_slots_left(t, lang):
    r = fill.finish(t, lang, f=FACTS, stamp=False)
    assert r["check"]["ok"], (t, lang, r["check"]["problems"], r["text"])
    wants = {"aar": 4, "brief": 1, "order": 3, "state": 1, "sitrep": 0}[t]
    assert len(r["slots"]) == wants
    assert all(reports.WRITE in l for l in r["slots"])
    assert r["text"].count(reports.WRITE) == wants           # nothing else is left to write
    if wants:
        assert any("writer slot" in w for w in r["check"]["warnings"])


def test_facts_are_filled_by_script():
    text = fill.draft("aar", "en", 24, FACTS)
    assert "Pre-filled reports" in text and "01:06" in text and "Fix the parser" in text and "ship it" in text


def test_headings_follow_the_language_and_parse_back():
    text = fill.draft("aar", "ro", 24, FACTS)
    assert "## Ce s-a întâmplat" in text and reports.detect(text) == "aar"
    assert "What happened" not in text


def test_unfilled_hint_still_fails_the_check():
    assert reports.check("<!-- report: aar -->\n## What was planned\n- FILL: x\n", "aar")["ok"] is False


@pytest.mark.parametrize("since,hours", [("2h", 2), ("1d", 24), ("30m", 0.5)])
def test_since_words(since, hours):
    assert fill.hours_since("aar", since) == pytest.approx(hours)


def test_since_defaults_to_last_report_of_that_type():
    assert fill.hours_since("aar") == 24.0
    fill.mark("aar", now=1000.0)
    assert fill.hours_since("aar", now=1000.0 + 7200) == pytest.approx(2.0)
    assert fill.hours_since("brief", now=1000.0 + 7200) == 24.0
    with pytest.raises(ValueError):
        fill.hours_since("aar", "soon")


@pytest.mark.parametrize("phrase,want", [
    ("after action report", "aar"), ("debrief me", "aar"), ("what did you do", "aar"), ("ce ai făcut", "aar"),
    ("raportează", "aar"), ("raporteaza", "aar"), ("qué hiciste", "aar"), ("cosa hai fatto", "aar"),
    ("was hast du gemacht", "aar"), ("qu'as-tu fait", "aar"),
    ("brief me", "brief"), ("explică-mi", "brief"), ("explica-mi", "brief"),
    ("sitrep", "sitrep"), ("situation report", "sitrep"), ("what's going on", "sitrep"), ("unde suntem", "sitrep"),
    ("status", "sitrep"), ("order", "order"), ("ordin", "order"), ("ordre de travail", "order"),
    ("Cosa hai fato", "aar"),                                  # a typo
])
def test_trigger_phrases_map_to_their_type(phrase, want):
    assert workflows.report_type(phrase)[0] == want
    assert f"fieldkit sitrep gather --type {want}" in workflows.report_line(phrase)


@pytest.mark.parametrize("phrase", ["fix the bug in the parser", "what is the weather", "please do this in order to win a race",
                                    "", "merge the pull request"])
def test_non_report_phrases_map_to_none(phrase):
    assert workflows.report_type(phrase) is None and workflows.report_line(phrase) == ""


# ---- the keeper rule: one draft per milestone, never two, no model -------------------------------------------------
def _ctx(now, led=None):
    return {"now": now, "led": led or {}, "wake": [], "dry": False, "actions": []}


def test_keeper_writes_one_draft_per_milestone_and_starts_no_model(tmp_path):
    class P:
        repo = str(tmp_path)

    written = []
    w = lambda path, f: written.append(path) or "text"          # noqa: E731
    st = {}
    none = lambda h: []                                           # noqa: E731
    assert aarwake.rule_milestone_aar(P, {}, st, _ctx(1000.0), none, w) == []     # first pass: learns the state only
    st["main"] = {"state": "red"}
    assert aarwake.rule_milestone_aar(P, {}, st, _ctx(1100.0), none, w) == []     # red alone is no milestone
    st["main"] = {"state": "green"}
    c = _ctx(1200.0)
    acts = aarwake.rule_milestone_aar(P, {}, st, c, none, w)
    assert len(acts) == 1 and len(written) == 1
    assert c["wake"][0]["state"] == "AAR"                                          # said once; wake states exclude AAR
    c2 = _ctx(1300.0)
    assert aarwake.rule_milestone_aar(P, {}, st, c2, none, w) == [] and len(written) == 1 and not c2["wake"]
    led = {"T9": {"status": "done"}}
    assert len(aarwake.rule_milestone_aar(P, {}, st, _ctx(1400.0, led), none, w)) == 1
    assert aarwake.rule_milestone_aar(P, {}, st, _ctx(1500.0, led), none, w) == [] and len(written) == 2
    many = lambda h: [{}] * 3                                                       # noqa: E731
    assert len(aarwake.rule_milestone_aar(P, {"batch_min": 3}, st, _ctx(1600.0, led), many, w)) == 1


def test_a_draft_nobody_filled_takes_the_next_milestones_and_no_second_one_is_written(tmp_path):
    """2026-12-24: 587 drafts in nine days, none ever filled, each one read the whole plan history."""
    class P:
        repo = str(tmp_path)

    written = []

    def w(path, f):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("facts\n[WRITE] why\n", encoding="utf-8")
        return written.append(path) or "text"
    none = lambda h: []                                           # noqa: E731
    st, led = {"aar": {"done": [], "main": "", "at": 1.0, "green_n": 0}}, {"T1": {"status": "done"}}
    assert len(aarwake.rule_milestone_aar(P, {}, st, _ctx(100_000.0, led), none, w)) == 1
    led["T2"] = {"status": "done"}
    c = _ctx(101_000.0, led)
    assert aarwake.rule_milestone_aar(P, {}, st, c, none, w) == [] and not c["wake"] and len(written) == 1
    assert written[0].read_text(encoding="utf-8").count("job_done:T2") == 1
    assert aarwake.rule_milestone_aar(P, {}, st, _ctx(102_000.0, led), none, w) == []
    assert written[0].read_text(encoding="utf-8").count("job_done:T2") == 1             # noted once
    written[0].write_text("facts\nbecause\n", encoding="utf-8")                          # filled: the next one is new
    led["T3"] = {"status": "done"}
    assert len(aarwake.rule_milestone_aar(P, {}, st, _ctx(103_000.0, led), none, w)) == 1 and len(written) == 2
    led["T4"] = {"status": "done"}
    assert len(aarwake.rule_milestone_aar(P, {}, st, _ctx(190_000.0, led), none, w)) == 1   # a new day, a new draft


def test_an_old_job_is_never_new_again_however_many_there_are(tmp_path):
    """2026-12-30: 500 of 1,454 done jobs were remembered; 950 were noted again at every round, in a draft of 3 MB."""
    class P:
        repo = str(tmp_path)

    draft = tmp_path / "draft.md"
    draft.write_text("facts\n[WRITE] why\n", encoding="utf-8")
    led = {f"T{i}": {"status": "done"} for i in range(1454)}
    st = {"aar": {"done": ["main_green:1", "job_done:GONE"], "main": "", "at": 1.0, "green_n": 0, "draft": [str(draft), 100.0]}}
    run = lambda now: aarwake.rule_milestone_aar(P, {}, st, _ctx(now, led), lambda h: [], None)     # noqa: E731
    assert run(200.0) == []
    size = draft.stat().st_size
    assert size < 400 and "and 1449 more" in draft.read_text(encoding="utf-8"), "a note names a few and counts the rest"
    assert run(300.0) == [] and draft.stat().st_size == size, "nothing is new at the second round"
    assert "job_done:GONE" not in st["aar"]["done"] and "main_green:1" in st["aar"]["done"]


def test_keeper_rule_is_registered_and_never_a_model_state():
    from fieldkit.lifecycle import keeper
    cfg = keeper.load()
    assert "milestone_aar" in keeper.RULES and cfg["rules"]["milestone_aar"]["enabled"]
    assert "AAR" not in cfg["rules"]["wake"]["states"]


def test_sitrep_sentences_exist_in_every_language():
    """G15.47: a French or German sitrep must not fall back to English sentences."""
    import re
    from pathlib import Path
    import yaml
    data = yaml.safe_load((Path(__file__).resolve().parents[1] / "fieldkit" / "sitrep" / "gather_phrases.yaml")
                          .read_text(encoding="utf-8"))
    en = data["en"]
    for lang in ("de", "ro", "es", "it", "pt", "fr"):
        missing = sorted(set(en) - set(data.get(lang) or {}))
        assert not missing, f"{lang} lacks sitrep sentences: {missing}"
        for key, text in data[lang].items():
            assert set(re.findall(r"{(\w+)}", text)) == set(re.findall(r"{(\w+)}", en[key])), f"{lang}.{key} slots"


def test_a_request_for_tests_is_not_answered_with_the_recorded_commands_of_a_local_run():
    """G19.90: tests run in GitHub CI; the recorded recipe (release builds, whole-tree builds) stays as history."""
    line = workflows.offer_line("run all the tests")
    assert "skills/fieldkit-ship/SKILL.md" in line and "historical" in line
