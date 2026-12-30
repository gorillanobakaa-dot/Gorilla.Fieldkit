"""G19.521: Fieldkit's own load is said in megabytes and programs, beside the 4 GB laptop it is written for."""
from fieldkit.who import footprint

MB = 1024 * 1024
A, B = 2_000_000_001, 2_000_000_002


def row(pid, ppid, name, cmd="", mb=10, create=100.0):
    return {"pid": pid, "ppid": ppid, "name": name, "cmd": cmd, "bytes": mb * MB, "create": create}


def table():
    return [row(A, 1, "claude.exe", "claude --resume", mb=300),
            row(B, 1, "pythonw.exe", "pythonw -m fieldkit keeper run", mb=60, create=90.0),
            row(A + 10, A, "bash.exe", "bash -c git status", mb=5, create=110.0),
            row(A + 11, A + 10, "git.exe", "git status", mb=7, create=111.0),
            row(A + 12, A, "python.exe", "python -m fieldkit ship ci-wait 1", mb=40, create=112.0),
            row(A + 13, 1, "gorilla-hook.exe", "gorilla-hook", mb=2),
            row(A + 14, 1, "explorer.exe", "explorer", mb=500)]


def by_group(r):
    return {g["group"]: g for g in r["rows"]}


def test_g19_521_three_groups_in_megabytes_and_programs():
    r = footprint.groups(table())
    g = by_group(r)
    assert (g[footprint.OWN]["count"], round(g[footprint.OWN]["mb"])) == (3, 102)
    assert (g[footprint.AI]["count"], round(g[footprint.AI]["mb"])) == (1, 300)
    assert (g[footprint.ASKED]["count"], round(g[footprint.ASKED]["mb"])) == (2, 12)


def test_g19_521_a_program_of_nobody_is_in_no_group():
    r = footprint.groups(table())
    assert sum(g["count"] for g in r["rows"]) == 6                     # explorer.exe is counted nowhere


def test_g19_521_the_line_measures_against_the_old_laptop_not_this_one():
    r = footprint.groups(table())
    assert r["old_mb"] == 4096 and round(r["old_share"], 1) == 2.5
    assert "3 program(s), 102 MB" in r["line"] and "4 GB laptop" in r["line"] and "2 %" in r["line"]
    assert round(footprint.groups(table(), old_mb=2048)["old_share"], 1) == 5.0


def test_g19_521_an_ai_session_in_a_folder_called_fieldkit_is_not_fieldkit():
    t = [row(A, 1, "claude.exe", "claude --cwd C:/Scripts/Fieldkit", mb=300),
         row(A + 1, 1, "notepad.exe", "notepad C:/Scripts/Fieldkit/README.md", mb=9)]
    g = by_group(footprint.groups(t))
    assert g[footprint.OWN]["count"] == 0 and g[footprint.AI]["count"] == 1


def test_g19_521_a_reused_parent_number_makes_no_child():
    t = [row(A, 1, "codex.exe", "codex", mb=100, create=500.0),         # started AFTER the program that names it as parent
         row(A + 1, A, "git.exe", "git gc", mb=8, create=100.0)]
    g = by_group(footprint.groups(t))
    assert g[footprint.ASKED]["count"] == 0 and g[footprint.AI]["count"] == 1


def test_g19_521_every_agent_counts_not_one_vendor():
    for name in ("codex.exe", "kiro-cli", "gorilla-opencode.exe", "ollama"):
        g = by_group(footprint.groups([row(A, 1, name, name, mb=50)]))
        assert g[footprint.AI]["count"] == 1, name


def test_g19_521_the_memory_answer_carries_the_groups(monkeypatch):
    from fieldkit.who import answers, started
    monkeypatch.setattr(started, "live_table", table)
    monkeypatch.setattr(answers, "loaded_models", lambda cfg=None: [])
    r = answers.memory(3)
    assert r["fieldkit"]["own_count"] == 3 and r["fieldkit"]["line"].startswith("FIELDKIT ITSELF: 3 program(s)")


def test_g19_521_over_the_written_budget_names_the_three_largest():
    r = footprint.groups(table(), budget_mb=80)
    assert round(r["over_mb"]) == 22 and "80 MB" in r["budget_line"] and "OVER by 22 MB" in r["budget_line"]
    assert [g["pid"] for g in r["largest"]] == [B, A + 12, A + 13]
    assert [round(g["mb"]) for g in r["largest"]] == [60, 40, 2]


def test_g19_521_within_the_budget_says_how_much_is_left():
    r = footprint.groups(table(), budget_mb=150)
    assert r["over_mb"] == 0 and "within it, 48 MB to spare" in r["budget_line"]


def test_g19_521_the_budget_is_the_number_already_written_for_a_4_gb_laptop():
    from fieldkit.hog import budget
    assert footprint.written_budget() == budget.limits(ram=4096 * MB)["total_mb"] > 0
    assert footprint.groups(table())["budget_mb"] == footprint.written_budget()


def test_g19_521_alarm_names_three_largest_in_megabytes_when_over():
    r = footprint.groups(table(), budget_mb=50)
    assert r["over_mb"] > 0
    w = footprint.alarm_words(r)
    assert "over by" in w and "pythonw.exe 60 MB" in w and "%" not in w


def test_g19_521_alarm_is_silent_within_budget():
    r = footprint.groups(table(), budget_mb=5000)
    assert r["over_mb"] == 0
    assert footprint.alarm_words(r) == ""


def test_g19_521_idle_waits_are_counted_by_kind_largest_first():
    t = table() + [row(A + 20, A, "python.exe", "python -m fieldkit zero listen", mb=90, create=120.0)]
    w = footprint.groups(t, budget_mb=0)["waits"]
    assert [x["kind"] for x in w] == ["zero listen", "ci-wait"] and w[0]["count"] == 1 and round(w[0]["mb"]) == 90


def test_a_listener_started_as_a_module_is_counted_as_zero_listen():
    t = table() + [row(A + 21, A, "python.exe", "python -m fieldkit.zero.listen", mb=70, create=121.0)]
    w = footprint.groups(t)["waits"]
    assert [x["kind"] for x in w] == ["zero listen"] and w[0]["count"] == 1
