"""G19.508: the cost line of a loop names WHICH programs it started, so a costly round says which call to take out."""
from fieldkit import proc
from fieldkit.hog import registry


def test_a_start_is_counted_under_its_program_and_first_plain_words():
    assert proc.what_of((["git", "-C", "C:/x", "rev-parse", "HEAD"],)) == "git rev-parse"
    assert proc.what_of((["C:\\Program Files\\GitHub\\gh.exe", "pr", "view", "12", "--json", "state"],)) == "gh pr view"
    assert proc.what_of((["python", "-m", "fieldkit", "ship", "push"],)) == "python fieldkit ship"
    assert proc.what_of(("git status --short",)) == "git status"
    assert proc.what_of(()) == "?"


def test_the_names_are_bounded_and_the_rest_counts_as_other(monkeypatch):
    monkeypatch.setattr(proc, "started_what", {})
    monkeypatch.setattr(proc, "WHAT_KEYS", 2)
    for cmd in (["git", "log"], ["git", "log"], ["gh", "pr"], ["tzutil"], ["where"]):
        proc._count((cmd,))
    assert proc.started_what == {"git log": 2, "gh pr": 1, "other": 2}


def test_the_cost_line_names_the_programs_started_since_the_last_line(monkeypatch):
    monkeypatch.setattr(proc, "started_what", {"git rev-parse": 7, "gh pr view": 2})
    monkeypatch.setattr(registry, "_WHAT_SEEN", {"git rev-parse": 3})
    assert registry.starts_what() == {"starts_what": {"git rev-parse": 4, "gh pr view": 2}}
    assert registry.starts_what() == {}                            # nothing started since: no empty field in the line
    row = {"starts_what": {"git log": 5, "gh pr view": 9, "git status": 1, "where": 1}}
    assert registry.most_started(row) == ", most often gh pr view 9, git log 5, git status 1"
    assert registry.most_started({}) == ""


def test_every_start_through_the_module_is_counted_by_name(monkeypatch):
    monkeypatch.setattr(proc, "started_what", {})
    proc._prepare({}, (["git", "rev-parse", "HEAD"],))
    assert proc.started_what == {"git rev-parse": 1}


def test_the_rest_line_names_the_programs(monkeypatch):
    last = {"name": "keeper tick", "cpu_s": 57, "kids_cpu_s": 49, "procs": 592, "starts_what": {"git rev-parse": 300}}
    monkeypatch.setattr(registry, "loops", lambda: [last])
    monkeypatch.setattr(registry, "rest_left", lambda name, now=None, cores=None: 74)
    assert "592 programs it started, most often git rev-parse 300)" in registry.rest_line("keeper tick")


def test_each_part_names_the_programs_it_started(monkeypatch):
    # 2026-12-28: look_between 333 starts and "gh pr view 32" stood in one line, and nobody could say which rule made the call
    what = {"git log": 1}
    monkeypatch.setattr(proc, "started_what", what)
    monkeypatch.setattr(registry, "_PART_WHAT", {})
    monkeypatch.setattr(registry, "_WHAT_SEEN", {})
    registry._what_to("start", what)
    what.update({"gh pr view": 3, "git log": 2})
    registry._what_to("refill", what)
    what.update({"gh pr view": 5})
    registry._what_to("job_truth", what)
    registry._what_to("quiet", what)
    assert registry.what_parts() == {"what_parts": {"start": {"git log": 1}, "refill": {"gh pr view": 3, "git log": 1},
                                                    "job_truth": {"gh pr view": 2}}}
    assert "what_parts" in registry._named_parts()
