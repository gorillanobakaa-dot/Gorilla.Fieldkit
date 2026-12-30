"""fieldkit review (owner 2026-10-31): parked ideas and inbox items in one list, one answer. Fixture stores only."""
from types import SimpleNamespace

import pytest

from inbox_labels import LABELS  # noqa: E402

from fieldkit import ideas, review
from fieldkit.autopilot import inbox



NOW = 1798000000.0


class RAN:
    """Stands in for subprocess.run: the review runs an approved item's command, a test never does."""
    calls = []

    @classmethod
    def record(cls, cmd, **kw):
        import subprocess
        cls.calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "done\n", "")


@pytest.fixture
def env(tmp_path, monkeypatch):
    from fieldkit.buildh import task
    monkeypatch.setattr(inbox, "INBOX", tmp_path / "inbox")
    monkeypatch.setattr(review, "ROOT", tmp_path)
    monkeypatch.delenv("FIELDKIT_PAGES_DIR", raising=False)                # these tests read the pages under ROOT
    monkeypatch.setattr(review, "running_rows", lambda root=None: [])      # never the real task ledger
    monkeypatch.setattr(task, "owner_terminal", lambda: True)
    monkeypatch.setattr(review, "RUNNER", RAN.record)
    RAN.calls.clear()
    return tmp_path


def _seed(root):
    ideas.add("Idea one", "does one", root=root, now=NOW)
    inbox.add("Publish v1", "release is green", "fieldkit ship gh-release v1", kind="hardline", explain=LABELS)
    inbox.add("Which pack?", "pick one", kind="hardline", explain=LABELS)


def _ask(*a):
    it = iter(a)
    return lambda _p: next(it)


PLAN = """# plan
| P5 | Gorilla OpenCode can do everyday jobs on Windows and Linux: (a) a suite | x | y | PLANNED |
| W10 | Fieldkit is baked into Gorilla OpenCode | x | y | FINAL GOAL |

## Order

| phase | items | why |
|---|---|---|
| 7d. Basic work first | P5 | basics |
| 8. One system | W10 | last |
"""


def test_page_in_three_groups_in_plain_words(env):
    (env / "docs").mkdir()
    (env / "docs" / "HARNESS-PLAN.md").write_text(PLAN, encoding="utf-8")
    _seed(env)
    inbox.add("Toolbox size?", "why", plan="P5", what="Which tools ship inside the program.",
              if_approve="Zero builds the core pack.", if_leave="The build waits.", kind="hardline", explain=LABELS)
    inbox.add("Fan tray gone", "text mentions P9 only", what="w", if_approve="a", if_leave="l", kind="hardline", explain=LABELS)
    es = review.entries(env)
    assert [e["ref"] for e in es] == ["#3", "#1", "#2", "#4", "I-01"]       # main goal, everyday, ideas
    text = "\n".join(review.render(es, env))
    heads = [text.index(h) for _, h in review.GROUPS]
    assert heads == sorted(heads)
    assert "THE MAIN GOAL" in text and "Portage" in text and "W10" in text
    assert "P5 - Gorilla OpenCode can do everyday jobs on Windows and Linux" in text
    assert text.count("If you approve:") == len(es) and text.count("If you leave it:") == len(es)
    assert "1. Toolbox size?  [#3, plan row P5]" in text
    assert "(no plain explanation was written for this item)" not in text        # 2026-11-10: always plain words
    assert "It is closed as approved" in text
    assert text.index("fieldkit ship gh-release v1") > text.index("2. Publish v1")
    assert "Plan row: P5 - Gorilla" in text


def test_plan_is_inferred_from_text_when_no_field(env):
    (env / "docs").mkdir()
    (env / "docs" / "HARNESS-PLAN.md").write_text(PLAN, encoding="utf-8")
    inbox.add("P5b toolbox", "grows it", kind="hardline", explain=LABELS)
    assert review.entries(env)[0]["plan"] == "P5"


def test_pick_idea_and_inbox_item_approved_once(env):
    _seed(env)
    res = review.review(env, ask=_ask("1,3 a"), say=lambda *_: None, now=NOW)
    assert [r["status"] for r in res] == ["accepted", "approved"]
    assert [i["n"] for i in inbox.items("open")] == [2]
    done = inbox.items("done")[0]
    assert done["approved"] is True and done["note"] == "approved by the owner at a terminal"
    assert ideas.listing("accepted", env)[0]["plan_id"] == "P1"


def test_words_recorded_and_a_choice_needs_them(env):
    _seed(env)
    # 2026-11-02: agents can no longer file "choice" items (only kind hardline reaches the owner), so the rule
    # "a choice needs words" has no item left to apply to; the owner's words are still recorded as given
    review.review(env, ask=_ask("2 a: core embedded + media pack"), say=lambda *_: None, now=NOW)
    # 2026-12-01: no command means the owner does it: approved, words kept, still open
    it = [i for i in inbox.items("open") if i["n"] == 2][0]
    assert it["approved"] is True and it["answer"] == "core embedded + media pack"


def test_forget_dismisses_inbox_and_keeps_note_on_idea(env):
    _seed(env)
    review.review(env, ask=_ask("f: not now"), say=lambda *_: None, now=NOW)
    assert not inbox.items("open") and not ideas.listing("parked", env)
    assert inbox.items("done")[0]["note"].startswith("dismissed by the owner")
    assert inbox.items("done")[0]["approved"] is False
    assert ideas.listing("forgotten", env)[0]["note"] == "not now"


def test_enter_keeps_everything_waiting(env):
    _seed(env)
    assert review.review(env, ask=_ask(""), say=lambda *_: None, now=NOW) == []
    assert len(inbox.items("open")) == 2


def test_refused_when_not_an_owner_terminal(env, monkeypatch):
    from fieldkit.buildh import task
    _seed(env)
    monkeypatch.setattr(task, "owner_terminal", lambda: False)
    with pytest.raises(review.Refused):
        review.review(env, ask=_ask("a"), say=lambda *_: None)
    assert len(inbox.items("open")) == 2
    with pytest.raises(ideas.Refused):
        ideas.review(env, ask=_ask("a"), say=lambda *_: None)
    assert review.main([]) == 1


def test_the_page_is_rewritten_after_inbox_add_and_done(env):
    inbox.add("Need a yes", "because", "do it", kind="hardline", explain=LABELS)
    page = review.page_path(env)
    assert "Need a yes" in page.read_text(encoding="utf-8")
    inbox.done(1, "ok")
    assert "Nothing waits" in page.read_text(encoding="utf-8")


def test_open_writes_the_page_and_hands_it_to_the_viewer(env):
    _seed(env)
    got = []
    p = review.open_page(env, run=got.append)
    assert got == [str(p)] and "I-01" in p.read_text(encoding="utf-8")


def test_inbox_page_shows_owner_items_and_the_agent_ledger(env):
    inbox.add("Owner must sign", "hard line", "do-it --now", kind="hardline", explain=LABELS)
    inbox.add("Worker note", "agents handle it", "fieldkit doctor", kind="approval")
    text = review.inbox_page_path(env).read_text(encoding="utf-8")
    owner, _, agents = text.partition("## Handled by the agents")
    assert "Owner must sign" in owner and "hard line" in owner and "do-it --now" in owner
    assert "Worker note" in agents and "Worker note" not in owner
    got = []
    assert review.open_page(env, run=got.append, inbox=True) == review.inbox_page_path(env) and got


def test_a_row_the_owner_holds_is_never_shown_as_work_to_do(env):
    # 2026-11-10 (owner, angry): W10 (the final goal) was listed under "Rows not finished yet" and pushed as work
    (env / "docs").mkdir()
    (env / "docs" / "HARNESS-PLAN.md").write_text(PLAN.replace("| FINAL GOAL |", "| FINAL GOAL, not now |"),
                                                     encoding="utf-8")
    lines = review.where_we_are(env)
    todo = lines[:lines.index(next(x for x in lines if x.startswith("Held by the owner")))]
    assert any(x.startswith("  - P5 -") for x in todo) and not any("W10" in x for x in todo), lines
    assert any(x.startswith("  - W10 - ") and x.endswith("[held]") for x in lines), lines
    (env / "docs" / "HARNESS-PLAN.md").write_text(
        PLAN.replace("| FINAL GOAL |", "| FINAL GOAL, not now |").replace("| PLANNED |", "| DONE |"), encoding="utf-8")
    lines = review.where_we_are(env)
    assert lines[0] == "Where we are: no job is running now." and "W10" in lines[-1] and "[held]" in lines[-1]


def test_items_of_a_kind_that_no_longer_reaches_the_owner_move_to_the_ledger(env):
    # 2026-11-10: 13 items from 10-31/11-01 (build, paused, report, approval) still sat in the owner's review
    import json as _json
    inbox.INBOX.mkdir(parents=True, exist_ok=True)
    for n, kind in ((1, "build"), (2, "paused"), (3, "approval")):
        (inbox.INBOX / f"{n:04d}-{kind}.json").write_text(_json.dumps(
            {"n": n, "kind": kind, "title": f"old {kind}", "why": "w", "state": "open"}), encoding="utf-8")
    inbox.add("Publish v1", "release is green", "fieldkit ship gh-release v1", kind="hardline", explain=LABELS)
    es = review.entries(env)
    assert [e["title"] for e in es if e["type"] == "inbox"] == ["Publish v1"]
    assert {r["title"] for r in map(_json.loads, inbox.ledger_file().read_text().splitlines())} >= {"old build", "old paused", "old approval"}
    assert review.entries(env) == es                                          # idempotent


def test_an_item_without_words_is_explained_from_its_own_fields(env):
    import json as _json
    inbox.INBOX.mkdir(parents=True, exist_ok=True)
    (inbox.INBOX / "0007-hardline.json").write_text(_json.dumps(
        {"n": 7, "kind": "hardline", "title": "Tag v2", "why": "CI green on abc", "command": "fieldkit ship push --tag v2",
         "state": "open"}), encoding="utf-8")
    e = [x for x in review.entries(env) if x["ref"] == "#7"][0]
    assert e["what"] == "Tag v2: CI green on abc"
    assert "runs at once" in e["if_approve"] and "fieldkit ship push --tag v2" in e["if_approve"]
    assert e["if_leave"].startswith("It stays open")


def test_an_idea_already_built_as_a_plan_row_says_so_and_accepting_makes_no_new_row(env):
    # 2026-11-10: I-01/I-02 were built as P23/P24 and review still said "It becomes a row in the plan"
    import time as _t
    day = _t.strftime("%Y-%m-%d", _t.localtime(NOW))
    (env / "docs").mkdir(exist_ok=True)
    (env / "docs" / "HARNESS-PLAN.md").write_text(          # ids were reused: the old I-01 is P2, never this one
        PLAN + "| P2 | Old metrics (idea I-01, owner 2026-10-28) | x | y | DONE (PR #300) |\n"
        f"| P23 | One loop (idea I-01, owner {day}) | x | y | DONE (PR #412) |\n", encoding="utf-8")
    ideas.add("One loop", "does one", root=env, now=NOW)
    e = [x for x in review.entries(env) if x["ref"] == "I-01"][0]
    assert "ALREADY BUILT as plan row P23 (#412)" in e["what"] and "no new plan row" in e["if_approve"]
    r = ideas.set_status(["I-01"], "accepted", root=env, now=NOW)[0]
    assert r["plan_id"] == "P23" and r["brief"] is None


def test_where_we_are_names_what_is_running_not_the_order_table(env):
    # 2026-11-12: the line said "phase 7d ... P5" while P27/P9 were running
    (env / "docs").mkdir()
    (env / "docs" / "HARNESS-PLAN.md").write_text(PLAN, encoding="utf-8")
    lines = review.where_we_are(env, running=[("W10", "the one-command job")])
    assert lines[0] == "Where we are: 1 job(s) are running right now:" and "plan row W10" in lines[1]
    assert not any("P5" in x for x in lines), lines
    assert any("P5 -" in x for x in review.where_we_are(env, running=[]))


def test_inner_names_are_spelled_out_in_plain_words():
    t = review.plain("blocked by HARD LINE 3: P9 needs owner_steps", {"P9": "Counsel wiring"})
    assert "HARD LINE" not in t and "owner_steps" not in t and "plan row P9 (Counsel wiring)" in t


def test_a_defect_never_reaches_the_review(env):
    ideas.add("Real suggestion", "owner wants it", root=env, now=NOW)
    ideas.add("Stop kills the worker", "found broken", source="agent:zero", root=env, now=NOW, defect=True, costs="nothing-measured test")
    ideas.mark_defect("I-01", root=env)
    assert [e["raw"]["id"] for e in review.entries(env) if e["type"] == "idea"] == []
    ideas.add("Another suggestion", "owner wants it too", root=env, now=NOW)
    assert [e["raw"]["id"] for e in review.entries(env) if e["type"] == "idea"] == ["I-03"]
    assert "Stop kills" not in "\n".join(review.render(review.entries(env), env))
    assert [e["id"] for e in ideas.defects(env)] == ["I-01", "I-02"]
def test_an_approval_at_the_owners_terminal_runs_its_command_right_there(env):
    """Owner 2026-11-12: the review recorded 'a' and ran nothing; the owner then had to run the script by hand."""
    inbox.add("Allow local CI", "ruleset", "bash state/owner/x.sh", kind="hardline", explain=LABELS)
    out = []
    res = review.review(env, ask=_ask("a"), say=out.append, now=NOW)
    assert RAN.calls == ["bash state/owner/x.sh"]
    assert any(r.get("ran") == "ran" and r["rc"] == 0 for r in res)
    assert any("running now: bash state/owner/x.sh" in x for x in out) and any("result: exit 0" in x for x in out)
    row = (env / "state" / "review-ran.jsonl").read_text(encoding="utf-8")
    assert "bash state/owner/x.sh" in row and '"rc": 0' in row


def test_a_dismissal_and_a_kept_item_run_nothing(env):
    inbox.add("Allow local CI", "ruleset", "bash state/owner/x.sh", kind="hardline", explain=LABELS)
    review.review(env, ask=_ask("f"), say=lambda _x: None, now=NOW)
    inbox.add("Another", "ruleset", "bash state/owner/y.sh", kind="hardline", explain=LABELS)
    review.review(env, ask=_ask("p"), say=lambda _x: None, now=NOW)
    assert RAN.calls == []


def test_prose_in_the_command_field_is_not_run(env):
    inbox.add("Think", "why", "the owner decides which pack", kind="hardline", explain=LABELS)
    out = []
    review.review(env, ask=_ask("a"), say=out.append, now=NOW)
    assert RAN.calls == [] and any("not run" in x for x in out)
    it = inbox.items("open")[0]                       # the yes is kept, and so is why nothing ran (2026-12-25)
    assert it["approved"] is True and it["not_run"] == "not runnable"


def test_a_refusal_is_broken_between_words_in_a_person_s_window_and_one_line_in_a_pipe(monkeypatch):
    """G8.6: the owner-only refusal was one 189-column line, cut by an 80-column window."""
    import io
    import os
    from fieldkit import review

    class Tty(io.StringIO):
        def isatty(self):
            return True

    text = "fieldkit review: " + "only the owner, at a real terminal, answers the review; " * 3
    monkeypatch.setattr(review.shutil, "get_terminal_size", lambda fallback=(80, 24): os.terminal_size((80, 24)))
    window, pipe = Tty(), io.StringIO()
    review.say_error(text, window)
    review.say_error(text, pipe)
    assert len(window.getvalue().splitlines()) > 1 and all(len(l) <= 79 for l in window.getvalue().splitlines())
    assert pipe.getvalue() == text + "\n"


def test_an_approved_item_with_no_command_leaves_the_owners_list(env):
    # 2026-12-22: 14 of 14 open items were approved and were shown to the owner again at every review
    inbox.add("Let a job mend the guard", "a job may not edit it", kind="hardline", explain=LABELS)
    e = next(x for x in review.entries(env) if x["type"] == "inbox")
    said = []
    res = review.apply([e], "a", "", env, say=said.append)
    it = inbox.items("open")[0]
    assert res[0]["status"] == "approved-open" and it["approved"] is True and review.with_agents(it)
    assert any("Nothing more for you" in s for s in said)
    assert [x for x in review.entries(env) if x["type"] == "inbox"] == []          # never asked twice
    assert "You said yes to 1 more" in "\n".join(review.render_inbox(env))


def test_an_approved_item_for_the_owners_own_hand_stays_on_the_list(env):
    inbox.add("Plug the charger in", "the battery is at 3 percent", kind="hardline", explain=LABELS)
    e = next(x for x in review.entries(env) if x["type"] == "inbox")
    review.apply([e], "a", "", env, say=lambda *_: None)
    it = inbox.items("open")[0]
    assert it["approved"] is True and review.owner_hand(it) and not review.with_agents(it)
    assert len([x for x in review.entries(env) if x["type"] == "inbox"]) == 1


def test_a_command_that_asked_for_a_terminal_stays_the_owners(env):
    n = inbox.add("Sync it", "why", "fieldkit sync", kind="hardline", explain=LABELS)["n"]
    inbox.keep_approved(n, needs_terminal=True)
    assert review.owner_hand(inbox.items("open")[0]) and not review.with_agents(inbox.items("open")[0])
    inbox.keep_approved(inbox.add("Sync the other", "why", "fieldkit sync", kind="hardline", explain=LABELS)["n"])
    assert review.with_agents(inbox.items("open")[1])          # its command failed here: an agent repairs it


def test_a_closed_question_is_not_asked_twice(env):
    # 2026-12-22: "Sign in a Google account that Antigravity accepts" was answered as item 590 and came back as 623
    n = inbox.add("Sign in the cloud account", "the agent cannot", kind="hardline", explain=LABELS)["n"]
    inbox.done(n, "owner: the account exists")
    again = inbox.add("Sign in the  CLOUD account", "the agent cannot", kind="hardline", explain=LABELS)
    assert again["routed"] == "answered" and "the account exists" in again["asked_before"] and not inbox.items("open")
    new = inbox.add("Sign in the cloud account", "the agent cannot", kind="hardline", explain=LABELS, changed="the provider closed it")
    assert new["n"] == n + 1 and "What changed since: the provider closed it" in inbox.items("open")[0]["why"]


def test_an_answer_older_than_the_window_does_not_block_the_question(env):
    import time
    n = inbox.add("Sign in the cloud account", "w", kind="hardline", explain=LABELS)["n"]
    inbox.done(n, "ok")
    assert inbox.asked_before("Sign in the cloud account")[0] == "same"
    later = time.time() + (inbox.ANSWERED_DAYS + 1) * 86400
    assert inbox.asked_before("Sign in the cloud account", now=later) == ("", None)


def test_the_same_question_in_other_words_is_found_but_never_stops_a_program(env):
    n = inbox.add("Verify your free cloud account for the builder", "w", kind="hardline", explain=LABELS)["n"]
    inbox.done(n, "done")
    how, old = inbox.asked_before("Confirm your cloud account for the builder program")
    assert how == "similar" and old["n"] == n
    assert inbox.asked_before("Turn on the public pages")[0] == ""
    assert inbox.add("Confirm your cloud account for the builder program", "w", kind="hardline", explain=LABELS)["n"] == n + 1


def test_g18_24_an_item_with_no_command_offers_both_keys_and_d_is_never_a_yes(env):
    """L36: the card of an item with no command offered only "d done", and `d` closed it with no job for anybody. The
    card now shows both keys with what each does. `d` stays the owner's word that it is done (the screen tells them to
    press it after doing a step by hand) and never approves: on a question the owner means NO to, an approval would
    start the very work they refused. Its line says how to hand the work to an agent instead."""
    from fieldkit import inboxmsg
    inbox.add("Let a job mend the guard", "a job may not edit it", kind="hardline", explain=LABELS)
    it = inbox.items("open")[0]
    assert review.either_hand(it)
    keys = inboxmsg.pinned(it)[1]
    assert "a yes, an agent does it" in keys and "d I did it myself" in keys and "d done" not in keys
    key, said_first = inboxmsg.advice(it)
    assert key == "a" and "an agent does it" in said_first and "Press d" in said_first
    e = next(x for x in review.entries(env) if x["type"] == "inbox")
    said = []
    res = review.apply([e], "d", "", env, say=said.append)
    assert res[0]["status"] == "done" and inbox.items("open") == []
    assert not any(review.with_agents(x) for x in inbox.items(None))         # closed, and no agent was given the work
    assert "by you" in said[0] and "fk undo" in said[0] and "press a" in said[0]


def test_g18_24_an_item_for_the_owner_s_own_hand_keeps_its_one_key(env):
    from fieldkit import inboxmsg
    inbox.add("Restart the laptop", "the update needs it", kind="hardline", explain=LABELS)
    it = inbox.items("open")[0]
    assert not review.either_hand(it) and "d done" in inboxmsg.pinned(it)[1]
    e = next(x for x in review.entries(env) if x["type"] == "inbox")
    said = []
    review.apply([e], "d", "", env, say=said.append)
    assert said[0].endswith(" done")                                         # nothing about agents: it was never theirs


def test_the_next_rows_are_named_wherever_the_plan_keeps_them(env):
    """2026-12-24: the owner's screen listed five rows of docs/plan/rows, each with "(no title)"."""
    d = env / "docs" / "plan" / "rows"
    d.mkdir(parents=True)
    (d / "G7.6.md").write_text("---\nstate: OPEN\nplan: docs/P53-ACTION-PLAN.md\n---\nRelease both programs: the rest is detail.\n",
                               encoding="utf-8")
    assert review.plan_titles(env)["G7.6"] == "Release both programs"


# 2026-12-25: the owner said yes to two items and nothing happened. One command was PowerShell (`Start-Process ...`:
# "not a command a program can run"), the other asked for admin rights by one click and was printed as COPY THIS.
ADMIN = ("Start-Process -Verb RunAs -FilePath powershell.exe -ArgumentList "
         "'-NoProfile','-Command','Set-Service -Name X -StartupType Disabled'")
PS = ["C:/ps/powershell.exe", "-NoProfile", "-Command"]


def _windows(monkeypatch):
    """A Windows laptop with PowerShell, no Administrator window, the person at its own screen (on every CI system)."""
    from fieldkit import review_view
    monkeypatch.setattr(review_view, "SYSTEM", "win32")
    monkeypatch.setattr(review_view, "which", lambda name: "C:/ps/powershell.exe" if name == "powershell" else None)
    monkeypatch.setattr(review_view, "_is_admin", lambda: False)
    monkeypatch.setattr(inbox, "system_name", lambda: "windows")
    for k in ("SSH_CONNECTION", "SSH_CLIENT", "SSH_TTY"):
        monkeypatch.delenv(k, raising=False)
    return review_view


def test_an_approved_powershell_command_goes_to_powershell_and_closes(env, monkeypatch):
    _windows(monkeypatch)
    cmd = 'Start-Process "C:\\Tools\\handle64.exe"; Start-Process "C:\\Tools\\autorunsc64.exe"'
    inbox.add("Open two license windows", "a person presses Agree in each", cmd, kind="hardline", explain=LABELS, platform="windows")
    review.review(env, ask=_ask("a"), say=lambda _x: None, now=NOW)
    assert RAN.calls == [[*PS, cmd]]
    assert not inbox.items("open") and inbox.items("done")[0]["approved"] is True


def test_only_a_powershell_command_skips_cmd_exe(env, monkeypatch):
    view = _windows(monkeypatch)
    seen = []
    review._start(lambda cmd, **kw: seen.append((cmd, kw["shell"])), "Set-Service -Name X -StartupType Disabled", {})
    review._start(lambda cmd, **kw: seen.append((cmd, kw["shell"])), "bash state/owner/x.sh", {})
    assert seen == [([*PS, "Set-Service -Name X -StartupType Disabled"], False), ("bash state/owner/x.sh", True)]
    monkeypatch.setattr(view, "which", lambda name: "C:/bin/" + name)        # a program named like one: apt-get, ssh-keygen
    assert view.powershell("apt-get update") is None
    monkeypatch.setattr(view, "SYSTEM", "linux")
    monkeypatch.setattr(view, "which", lambda name: "/usr/bin/pwsh" if name == "pwsh" else None)
    assert view.powershell("Set-Service -Name X") is None and not review.runnable("Set-Service -Name X")


def test_a_command_that_needs_one_click_runs_when_the_person_is_at_the_screen(env, monkeypatch):
    _windows(monkeypatch)
    inbox.add("Switch a service off", "Windows asks for admin rights (UAC): one click", ADMIN, kind="hardline", explain=LABELS, platform="windows")
    it = inbox.items("open")[0]
    assert review.owner_hand(it) and review.click_here(it) and not review.held(it)
    review.review(env, ask=_ask("a"), say=lambda _x: None, now=NOW)
    assert RAN.calls == [[*PS, ADMIN]] and not inbox.items("open")


def test_a_one_click_command_is_left_alone_when_nobody_sits_at_the_screen(env, monkeypatch):
    _windows(monkeypatch)
    monkeypatch.setenv("SSH_CONNECTION", "10.77.0.2 50022 10.77.0.1 22")
    inbox.add("Switch a service off", "one click", ADMIN, kind="hardline", explain=LABELS, platform="windows")
    out = []
    review.review(env, ask=_ask("a"), say=out.append, now=NOW)
    it = inbox.items("open")[0]
    assert RAN.calls == [] and it["approved"] is True and any("COPY THIS" in x for x in out)


def test_typing_or_a_hand_at_the_laptop_still_stays_with_the_person(env, monkeypatch):
    view = _windows(monkeypatch)
    for title, cmd in (("Another user", "runas /user:Administrator cmd"),
                       ("Plug the charger in, then switch it off", ADMIN),
                       ("Sign in", ADMIN + "; gh auth login")):
        it = {"n": 1, "kind": "hardline", "title": title, "why": "why", "command": cmd}
        assert review.owner_hand(it) and not review.click_here(it) and review.held(it), title
    monkeypatch.setattr(view, "SYSTEM", "linux")
    assert not review.click_here({"n": 1, "kind": "hardline", "title": "t", "why": "w", "command": ADMIN})


RENEW = "fieldkit mandate renew owner-wide.yaml --days 46"


def _typed(monkeypatch, rc=0):
    seen = []

    def run(cmd, **kw):
        seen.append((cmd, kw))
        return SimpleNamespace(returncode=rc, stdout=None, stderr=None)
    monkeypatch.setattr(review, "RUNNER", run)
    for k in ("SSH_CONNECTION", "SSH_CLIENT", "SSH_TTY"):
        monkeypatch.delenv(k, raising=False)
    inbox.add("Say yes once", "one yes", RENEW, kind="hardline", explain=LABELS)
    return seen


def test_a_command_the_person_types_into_runs_attached_to_their_terminal(env, monkeypatch):
    seen = _typed(monkeypatch)
    review.review(env, ask=_ask("a"), say=lambda _x: None, now=NOW)
    assert [c for c, _ in seen] == [RENEW] and not {"stdin", "capture_output", "timeout"} & set(seen[0][1])
    assert not inbox.items("open")


def test_a_typing_command_that_is_refused_stays_approved_with_its_reason(env, monkeypatch):
    _typed(monkeypatch, rc=3)
    review.review(env, ask=_ask("a"), say=lambda _x: None, now=NOW)
    it = inbox.items("open")[0]
    assert it["approved"] is True and "code 3" in it["not_run"] and not it.get("needs_terminal")


def test_a_typing_command_is_never_started_without_the_person_at_the_terminal(env, monkeypatch):
    from fieldkit.buildh import task
    seen = _typed(monkeypatch)
    it = inbox.items("open")[0]
    monkeypatch.setattr(task, "owner_terminal", lambda: False)
    assert review.held(it) and not review.at_terminal(RENEW)
    monkeypatch.setattr(task, "owner_terminal", lambda: True)
    monkeypatch.setenv("SSH_CONNECTION", "10.77.0.2 50022 10.77.0.1 22")
    out = []
    review.review(env, ask=_ask("a"), say=out.append, now=NOW)
    assert seen == [] and any("COPY THIS" in x for x in out)
    assert review.ASKS_TERMINAL.search("REFUSED: renewing needs the owner typing yes at a real terminal")


def test_a_bare_inbox_asks_at_the_persons_terminal_and_lists_elsewhere(env, monkeypatch, capsys):
    from fieldkit import cli
    from fieldkit.buildh import task
    opened = []
    monkeypatch.setattr(review, "main", lambda args: opened.append(args) or 0)
    cli.main(["inbox"])
    cli.main(["inbox", "list"])
    assert opened == [[]]
    monkeypatch.setattr(task, "owner_terminal", lambda: False)
    cli.main(["inbox"])
    assert opened == [[]] and capsys.readouterr().out
