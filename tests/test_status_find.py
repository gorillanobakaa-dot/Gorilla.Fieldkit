"""E10 test 2 (owner as the ADHD/layman tester, 2026-12-11): `fk status` leads to the status, not to a leak check.
Where the words are found (goals.yaml), the status page (sitrep with a plan block), and the placeholder echo."""
import pytest

from fieldkit import plan_progress
from fieldkit.desk import finder, findlist
from fieldkit.sitrep import gather

REPORT = {"started": "2026-12-08 04:31", "started_rows": 50, "window": {"per_day": -4.0},
          "now": {"total": 110, "done": 60, "dropped": 10, "open": 40, "added": 60, "removed": 0,
                  "done_original": 45, "done_added": 15}}


def goals():
    return findlist.read_yaml(findlist.ROOT / "fieldkit" / "desk" / "goals.yaml")["goals"]


@pytest.mark.parametrize("phrase", ["status", "how far", "how are we doing", "what is left", "what is done", "jobs running",
                                    "stare", "cat mai e", "unde suntem", "ce s-a facut"])
def test_status_words_lead_to_the_sitrep_first(phrase):
    assert phrase in goals()["sitrep"] or phrase in goals()["command:plan progress"] or phrase in goals()["command:task status"]
    assert phrase in goals()["sitrep"] or phrase in goals()["command:task status"]


@pytest.mark.parametrize("phrase", ["progress", "how much is done", "percent done", "progres", "cat s-a facut"])
def test_progress_words_lead_to_the_plan_progress(phrase):
    assert phrase in goals()["command:plan progress"]


def test_the_status_alias_runs_the_sitrep_with_its_progress_block():
    aliases = findlist.read_yaml(findlist.ROOT / "fieldkit" / "desk" / "aliases.yaml")
    assert "sitrep gather --render" in str(aliases["aliases"]["status"]["run"]) if "aliases" in aliases \
        else "sitrep gather --render" in str(aliases["status"]["run"])


def test_percent_lines_say_overall_first_rows_and_added_rows():
    p = plan_progress.percent_lines(REPORT)
    assert (p["all"], p["first"], p["added"], p["live"], p["left"]) == (60, 90, 25, 100, 40)
    empty = dict(REPORT, now=dict(REPORT["now"], total=0, dropped=0, added=0))
    assert plan_progress.percent_lines(empty)["added"] == 0                      # no division by zero


def facts(**kw):
    t = {k: [] for k in ("running", "blocked", "died", "done", "failed", "not-started")}
    return dict({"at": "2026-12-11 18:00", "hours": 24, "tasks": t, "prs": [], "merged": [], "sessions": [], "builds": [],
                 "inbox": [], "ideas": [], "defects": {}, "watchers": [], "net": {}, "tidy": {}}, **kw)


def test_the_status_page_has_the_percent_and_the_problem_lines():
    p = plan_progress.percent_lines(REPORT)
    text = gather.build_text(facts(progress=p, tasks=dict(facts()["tasks"], died=[{"title": "Job X", "id": "abcdef123456"}])))
    assert "60% of the plan is done: 60 of 100 rows, 40 left." in text
    assert "Of the first rows 90% are done; of the added rows 25%." in text and "shrinking by 4 rows a day" in text
    assert "Died with no report: Job X" in text and "Look at the log of: Job X." in text
    assert "What I need from you" in text and "Where we started" in text
    assert "% of the plan" not in gather.build_text(facts())                     # no plan facts: no plan lines


def test_the_status_page_speaks_romanian_too():
    assert "60% din plan e gata" in gather.build_text(facts(progress=plan_progress.percent_lines(REPORT)), lang="ro")


def test_a_label_printed_by_a_page_is_not_a_search():
    assert finder.is_placeholder(["TASK:", "the", "build-harness", "task"])
    assert not finder.is_placeholder(["status"]) and not finder.is_placeholder(["task:", "x"]) and not finder.is_placeholder([])
    assert "fk status" in finder.placeholder_hint(["TASK:"])
    assert finder.main(["--", "TASK:", "the", "build-harness", "task"]) == 2


def test_a_page_never_prints_a_label_a_person_would_type_back():
    said = finder.page({"id": "x", "title": "Does x", "entry": ["fieldkit", "x"], "safety": "read-only",
                        "inputs": [{"name": "task", "help": "the build-harness task"},
                                   {"name": "deep", "flag": "--deep", "help": "look deeper"}]})
    assert "TASK" not in said and "--deep: look deeper" in said and "the build-harness task" in said


# ---- findings 5-8 (the menu runs things, plain how-to pages, typed commands, a source that never answers) -----------

def test_a_tool_that_only_reads_is_shown_from_its_page_and_one_that_changes_is_not():
    rows = findlist.export()
    assert rows["tool:sitrep"][6]["start"] == ["show"]                       # finding 5 and 8: "Show it now", gather
    shown = [k for k, v in rows.items() if k.startswith("tool:") and len(v) > 6 and v[6].get("start") == ["show"]]
    assert len(shown) > 20
    changing = {t["id"] for t in findlist.read_yaml(findlist.ROOT / "fieldkit" / "desk" / "tools.yaml")["tools"]
                if t.get("safety") != "read-only"}
    explicit = set(findlist.read_yaml(findlist.ROOT / "fieldkit" / "desk" / "goals.yaml")["start"])   # `looks` says why
    assert not [k for k in shown if k.removeprefix("tool:") in changing - explicit]
    asks = {t["id"] for t in findlist.read_yaml(findlist.ROOT / "fieldkit" / "desk" / "tools.yaml")["tools"]
            if any(i.get("required") for i in t.get("inputs") or []) or set(t.get("effects") or []) - {"reads-files"}}
    assert not [k for k in shown if k.removeprefix("tool:") in asks - explicit]     # nothing to type, nothing but files
    assert rows["tool:thermal-monitor"][6]["start"] == ["1"]                  # it changes things: preview, then a yes


def test_the_menu_runs_the_sitrep_as_gather_render_not_check():
    how = findlist.read_yaml(findlist.ROOT / "fieldkit" / "desk" / "goals.yaml")["start"]["sitrep"]
    assert how["inputs"] == {"action": "gather", "render": True} and how["looks"] is True


def test_the_sitrep_goal_says_shows_not_checks():
    assert findlist.read_yaml(findlist.ROOT / "fieldkit" / "desk" / "goals.yaml")["does"]["sitrep"].startswith("Shows")


def test_how_to_use_a_command_is_plain_text_not_argparse(capsys):
    assert finder.read("command:plan progress", "en") == 0
    said = capsys.readouterr().out
    assert "Type:  fieldkit plan progress" in said and "More detail, for someone technical" in said
    assert "usage:" not in said and "--json" not in said and "options:" not in said


def test_a_source_that_never_answers_is_named_and_the_rest_comes_back(monkeypatch):
    import time as clock
    monkeypatch.setenv("FIELDKIT_SOURCE_S", "0.2")

    import threading
    release = threading.Event()                 # the source that never answers waits on this, so the test can end its thread

    def inbox():
        release.wait(5)
    began = clock.monotonic()
    try:
        slow = gather._try(inbox)
    finally:
        release.set()
    assert clock.monotonic() - began < 2 and "timed out" in slow["error"] and "inbox" in slow["error"]
    assert gather._try(lambda: 7) == 7
    assert "error" in gather._try(lambda: 1 / 0)


def test_each_source_says_what_it_reads(monkeypatch, capsys):
    monkeypatch.setattr(gather, "SAY_STEPS", True)

    def tasks():
        return []
    gather._try(tasks)
    assert "reading jobs..." in capsys.readouterr().err


def test_ctrl_c_in_fk_is_one_plain_line_and_130(monkeypatch, capsys):
    """E10 test 2, finding 9: an interrupt never prints a traceback."""
    from fieldkit import aliases

    def interrupted(argv, run):
        raise KeyboardInterrupt
    monkeypatch.setattr(aliases, "_entry", interrupted)
    assert aliases.main(["status"]) == 130
    err = capsys.readouterr().err
    assert "Stopped. Nothing was changed." in err and "Traceback" not in err


def test_github_that_could_not_be_read_is_said_once_and_never_as_zero():
    """E10 test 2, finding 10: gh failed, and the report said 0 merged and printed the error twice."""
    bad = {"error": "gh: not a git repository"}
    text = gather.build_text(facts(prs=bad, merged=bad))
    assert text.count("GitHub could not be read") == 1 and "0 pull requests merged" not in text
    assert "pull requests not read" in text and "pull requests ?" not in text    # a question mark is an open question (owner test 2)


def test_gh_always_runs_in_fieldkits_own_folder(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    seen = []

    def run(cmd, **kw):
        seen.append(kw.get("cwd"))
        return type("R", (), {"returncode": 0, "stdout": "[]", "stderr": ""})()
    gather.prs(run=run)
    gather.merged(run=run)
    assert seen == [str(gather.REPO)] * 2 and (gather.REPO / "fieldkit").is_dir()


def test_a_task_for_the_owner_says_do_and_a_choice_says_decide():
    both = [{"n": 1, "title": "Verify the account", "do": True}, {"n": 2, "title": "Which engine", "do": False}]
    text = gather.build_text(facts(inbox=both))
    assert "Do: Verify the account (inbox [1])." in text and "Decide: Which engine (inbox [2])." in text


def test_the_menu_prompt_says_what_to_type_in_every_language_and_no_path_line():
    """E10 test 2, finding 11: the owner needs specific instructions, and a file path is noise."""
    for code, doc in findlist.languages().items():
        assert doc["say"]["prompt"].strip().endswith(":") and len(doc["say"]["prompt"]) > 30, code
    assert "Type a number" in (findlist.ROOT / "rust/fieldkit-find/src/lib.rs").read_text(encoding="utf-8")
    assert "where_from(" not in finder.main.__code__.co_names


def test_every_language_says_pick_and_only_with_their_slots():
    """E10 test 2, findings 11 and 14: every menu line is an instruction, and a wrong number lists the right ones."""
    for code, doc in findlist.languages().items():
        assert "{n}" in doc["say"]["pick"] and "{row}" in doc["say"]["pick"] and ": " in doc["say"]["pick"], code
        assert "{numbers}" in doc["say"]["only"], code


def test_cards_that_only_look_say_they_only_read():
    """E10 test 2, finding 20: `web search` said "It can change things on this computer" when it only reads."""
    import re
    cards = {c["id"]: c for c in findlist.read_yaml(findlist.ROOT / "fieldkit" / "desk" / "tools.yaml")["tools"]}
    looks = [i for i in cards if re.search(r"^web-(search|browsers|doctor)$|-(show|list|status)$", i)]
    assert "web-search" in looks
    assert [i for i in looks if cards[i].get("safety") != "read-only"] == []
    assert finder.page(cards["web-search"]).endswith("It only reads.")


def test_a_web_search_names_what_ran_and_why_fewer_results():
    """E10 test 2, findings 24 and 25: no headless browser was opened, and 6 of 10 asked for needs a reason."""
    from fieldkit.web import cli
    said = cli.searched_with({"via": "gorilla-web", "engine": "DuckDuckGo"})
    assert "no browser opened" in said and "Gorilla Web" in said and "DuckDuckGo" in said
    assert "no browser" not in cli.searched_with({"via": "http", "engine": "brave"})


def test_the_hot_card_says_both_halves_the_temperature_and_the_fan(tmp_path, capsys, monkeypatch):
    """E10 test 2, finding 18: the card promised the fan and showed only the temperature."""
    from fieldkit.desk import findstart
    from fieldkit.thermal import sensors
    status = tmp_path / "status.txt"
    status.write_text("ts=1;mode=auto;cpu=70;max=72;load=10;fan=0x40;rpm=4760", encoding="utf-8")
    assert sensors.fan_speed(path=status, hwmon=str(tmp_path / "none")) == 4760
    hw = tmp_path / "hwmon" / "hwmon0"
    hw.mkdir(parents=True)
    (hw / "fan1_input").write_text("1200\n", encoding="utf-8")
    assert sensors.fan_speed(path=tmp_path / "absent.txt", hwmon=str(tmp_path / "hwmon")) == 1200
    assert sensors.fan_speed(path=tmp_path / "absent.txt", hwmon=str(tmp_path / "none")) is None
    from fieldkit import admission
    monkeypatch.setattr(admission, "temperature", lambda: 73.0)
    for rpm, line in ((4760, "The fan turns at 4,760 RPM."), (None, "this computer does not report it")):
        monkeypatch.setattr(findstart, "fan_rpm", lambda rpm=rpm: rpm)
        assert findstart.heat(findstart.SAY) == 0
        said = capsys.readouterr().out
        assert "73 degrees" in said and line in said


def test_the_plain_tool_list_is_one_line_per_tool_a_to_z(capsys):
    """E10 test 2, finding 16: one plain list of the tools available here."""
    assert finder.plain_tools() == 0
    lines = [l for l in capsys.readouterr().out.splitlines() if l and not l.startswith(("\n", "NEXT")) and " tools. NEXT" not in l]
    names = [l.split()[0] for l in lines]
    assert len(names) > 50 and names == sorted(names) and "thermal-monitor" in names
    assert finder.plain_tools(as_json=True) == 0


def test_do_it_now_on_a_search_asks_which_words_first():
    """E10 test 2, finding 21: a card that needs an input asks for it, never runs with a placeholder."""
    from fieldkit.desk import findstart
    assert findstart.starts()["web-search"] == {"ask": {"query": "words"}}


def test_every_language_names_the_a_to_z_list_and_the_menu_prompt_is_labelled():
    """Zero's order: a menu entry for every tool A-Z, and a prompt a layman cannot mistake for PowerShell."""
    for code, doc in findlist.languages().items():
        assert doc["say"]["alltools"] and doc["say"]["allhead"].endswith(":"), code
    text = (findlist.ROOT / "rust/fieldkit-find/src/main.rs").read_text(encoding="utf-8")
    assert "Fieldkit menu > " in text and "Screen::All(" in text


def test_every_language_tells_the_person_to_press_the_key_after_typing():
    import re
    key = re.compile(r"Enter|Intro|Invio|Entr[ée]e|Entrata|Entrada|Retorn|Invie")
    for code, lang in findlist.languages().items():
        for kind in ("file", "folder", "where", "words", "address"):
            text = (lang.get("say") or {}).get(kind)
            if text:
                assert len(key.findall(text)) >= 2, (code, kind)


@pytest.mark.parametrize("typed,words", [
    ([], ["gather", "--render"]),
    (["17h"], ["gather", "--render", "--hours", "17"]),
    (["17", "h"], ["gather", "--render", "--hours", "17"]),
    (["last", "17", "hours"], ["gather", "--render", "--hours", "17"]),
    (["30m"], ["gather", "--render", "--hours", "1"]),
    (["2d"], ["gather", "--render", "--hours", "48"]),
    (["--hours", "17"], ["gather", "--render", "--hours", "17"]),
    (["sessions"], ["roundup"]),
    (["gather", "--json"], ["gather", "--json"]),
])
def test_fk_sitrep_takes_natural_forms_and_alone_is_the_page(typed, words):
    from fieldkit import aliases
    assert aliases.sitrep_words(typed) == words


def test_a_wrong_word_for_a_person_shows_examples_never_the_usage_dump(monkeypatch, capsys):
    from fieldkit import cli
    monkeypatch.setenv("FIELDKIT_PLAIN_USAGE", "1")
    for argv in (["sitrep", "--hours", "17x"], ["sitrep", "bogus"]):
        with pytest.raises(SystemExit) as stop:
            cli.build_parser().parse_args(argv)
        assert stop.value.code == 2
        seen = capsys.readouterr().err
        assert "usage:" not in seen and "invalid choice" not in seen
        assert "fk sitrep --hours 17" in seen and "fk sitrep sessions" in seen
    monkeypatch.delenv("FIELDKIT_PLAIN_USAGE")
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["sitrep", "bogus"])
    assert "usage:" in capsys.readouterr().err                  # programs keep the raw text


def test_a_long_thing_to_do_is_still_said_as_a_thing_to_do():
    """Cut to the word limit, "Do: ..." must not turn into the sentence of a yes/no question."""
    line = gather.ask_line(lambda key, **k: f"{key} {k.get('title', '')}",
                           {"title": "go " * 30, "n": 3, "why": "Because", "if_approve": "It runs", "do": True})
    assert line.startswith("ask_do go") and len(line.split()) == gather.ASK_WORDS
