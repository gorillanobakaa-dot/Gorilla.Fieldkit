"""The full-screen `fk inbox` index (owner, 2026-12-01), driven by fake keys on Windows and Linux. Fixture stores only."""
import io
import json
import time

import pytest

from inbox_labels import LABELS  # noqa: E402

from fieldkit import ideas, inbox_index, review
from fieldkit.autopilot import inbox

from test_review import PLAN, RAN, env  # noqa: F401



CMD = "fieldkit ship gh-release v1"


@pytest.fixture
def box(env):  # noqa: F811
    inbox.add("Oldest thing", "first", CMD, kind="hardline", explain=LABELS)
    inbox.add("Reboot the laptop", "it is stuck", "fieldkit sync", kind="hardline", explain=LABELS)
    inbox.add("Newest\x1b[2J thing", "third", kind="hardline", explain=LABELS)
    return env


def _index(root, keys=(), size=(80, 24)):
    out, it = io.StringIO(), iter(keys)
    ix = inbox_index.Index(lambda: next(it), out, root=root, size=lambda: size)
    return ix, out


def _states():
    return {i["n"]: (i["state"], i.get("approved")) for i in inbox.items(None)}


def _frame(out):
    return out.getvalue().split("\x1b[H")[-1]


def test_newest_first_with_the_keys_on_screen_and_item_text_cannot_draw(box):
    ix, out = _index(box, ["q"])
    ix.loop()
    shown = _frame(out)
    assert shown.index("Newest") < shown.index("Reboot") < shown.index("Oldest")
    assert "[at the laptop] Reboot" in shown and "a approve" in shown and "q quit" in shown
    assert "\x1b[2J" not in out.getvalue() and not RAN.calls


def test_enter_reads_one_item_and_q_returns_to_the_same_place(box):
    ix, out = _index(box, ["j", "down", "enter", "pgdn", "pgdn", "q", "q"])
    ix.loop()
    text = out.getvalue()
    assert CMD in text and "IF YOU DO IT, IF YOU SKIP IT" in text and "Press a" in text  # G15.30 message format
    assert ix.sel == 2 and "> " in _frame(out) and set(_states().values()) == {("open", None)}


def test_a_long_list_scrolls_and_pages(env):  # noqa: F811
    for i in range(40):
        inbox.add(f"item number {i}", f"why {i}", kind="hardline", explain=LABELS)
    ix, out = _index(env, ["pgdn", "pgdn", "pgdn", "q"], size=(60, 12))
    ix.loop()
    assert ix.sel > 15 and ix.top > 0 and f"item number {39 - ix.sel}" in _frame(out)


def test_a_runs_the_command_and_stays_on_the_result(box):
    ix, out = _index(box, ["end", "a", "q", "q"])
    ix.loop()
    assert RAN.calls == [CMD] and _states()[1] == ("done", True)
    assert [e["raw"]["n"] for e in ix.items] == [3, 2]


def test_at_the_laptop_stays_open_until_d(box):
    ix, _ = _index(box, ["j", "a", "q", "q"])
    ix.loop()
    assert _states()[2] == ("open", True) and not RAN.calls
    ix, _ = _index(box, ["j", "d", "q"])
    ix.loop()
    assert _states()[2] == ("done", True) and not RAN.calls


def test_f_forgets_the_marked_batch_only(box):
    ix, _ = _index(box, [" ", " ", "f", "q"])
    ix.loop()
    assert _states() == {1: ("open", None), 2: ("done", False), 3: ("done", False)} and not RAN.calls


@pytest.mark.parametrize("answer", [["n"], ["enter"], ["a"], ["esc"]])
def test_approve_all_does_nothing_without_a_second_A(box, answer):
    ix, out = _index(box, ["A", *answer, "q"])
    ix.loop()
    assert "Press A again = YES to these 3" in out.getvalue() and "1 command(s) will run" in out.getvalue()
    assert set(_states().values()) == {("open", None)} and not RAN.calls


@pytest.mark.parametrize("yes", ["y", "A"])
def test_approve_all_with_a_second_key(box, yes):
    ix, _ = _index(box, ["A", yes, "q", "q"])
    ix.loop()
    assert RAN.calls == [CMD]
    assert _states() == {1: ("done", True), 2: ("open", True), 3: ("open", True)}


def test_a_command_changed_after_it_was_shown_is_not_approved(box):
    ix, _ = _index(box)
    shown = ix.items[-1]
    path = next(inbox.INBOX.glob("0001-*.json"))
    path.write_text(json.dumps(dict(json.loads(path.read_text(encoding="utf-8")), command="fieldkit sync")),
                    encoding="utf-8")
    ix.decide("a", [shown])
    assert _states()[1] == ("open", None) and not RAN.calls and "changed" in "\n".join(ix.log)


@pytest.mark.parametrize("chunk,keys", [
    ("\x1b[A\x1b[B", ["up", "down"]), ("\x1b[5~\x1b[6~", ["pgup", "pgdn"]), ("\x1b", ["esc"]), ("\r", ["enter"]),
    ("jk A", ["j", "k", " ", "A"]), ("\x1b[1;5C", []),
])
def test_linux_key_bytes(chunk, keys):
    assert inbox_index.parse(chunk) == keys


def test_windows_arrow_keys_are_two_reads():
    reads = iter(["\xe0", "H", "\x00", "Q", "\r", "\x1b", "a"])
    got = [inbox_index.windows_key(lambda: next(reads)) for _ in range(5)]
    assert got == ["up", "pgdn", "enter", "esc", "a"]


def test_no_terminal_means_no_index_and_no_screen_codes(box, monkeypatch):
    assert not inbox_index.usable(io.StringIO())
    monkeypatch.setattr(review, "can_ask", lambda: False)
    said = []
    review.answer_inbox(root=box, say=said.append, text=["INBOX"], index=True)
    assert said == ["INBOX", review.NOT_ASKED]


def test_the_index_replaces_the_prompt_only_when_the_terminal_can_draw(box, monkeypatch):
    monkeypatch.setattr(review, "can_ask", lambda: True)
    monkeypatch.setattr(inbox_index, "run", lambda root, say, only="": ["index"])
    monkeypatch.setattr(inbox_index, "usable", lambda: True)
    assert review.answer_inbox(root=box, text=["INBOX"], index=True) == ["index"]
    monkeypatch.setattr(inbox_index, "usable", lambda: False)
    asked = []
    review.answer_inbox(root=box, ask=lambda p: asked.append(p) or "", say=lambda *_: None, text=["INBOX"], index=True)
    assert asked


@pytest.fixture
def both(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(review, "FRESH_DAYS", 10 ** 6)         # these fixtures carry fixed dates
    for title, command in (("Old release", CMD), ("New reboot", "fieldkit sync")):
        inbox.add(title, "why", command, kind="hardline", explain=LABELS)
    for path, added in zip(sorted(inbox.INBOX.glob("*.json")), ("2026-01-01 10:00:00", "2026-01-03 10:00:00")):
        it = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps(dict(it, added=added)), encoding="utf-8")
    ideas.add("Middle\x1b[2J idea", "does a thing", root=env, now=time.mktime((2026, 1, 2, 10, 0, 0, 0, 0, -1)))
    (env / "docs").mkdir(exist_ok=True)
    (env / "docs" / "HARNESS-PLAN.md").write_text(PLAN, encoding="utf-8")
    return env


def _review(root, keys):
    out, it = io.StringIO(), iter(keys)
    ix = inbox_index.Index(lambda: next(it), out, root=root, size=lambda: (100, 30), view=inbox_index.ReviewView())
    return ix, out


def _idea(root):
    return ideas.listing(root=root)[0]["status"]


def test_review_lists_ideas_and_inbox_together_newest_first(both):
    ix, out = _review(both, ["q"])
    ix.loop()
    shown = _frame(out)
    assert shown.index("New reboot") < shown.index("[idea] Middle") < shown.index("Old release")
    assert "d done" in shown and "p keep" not in shown and "\x1b[2J" not in out.getvalue()


def test_review_reads_an_idea_and_p_and_d_change_nothing(both):
    ix, out = _review(both, ["j", "enter", "p", "d", "p", "q"])
    ix.loop()
    assert "IF YOU APPROVE IT" in out.getvalue() and "does a thing" in out.getvalue()
    assert _idea(both) == "parked" and set(_states().values()) == {("open", None)} and not RAN.calls


def test_review_decision_puts_keys_first_and_explains_terms(env):
    from fieldkit import inboxmsg

    item = {
        "n": 7, "kind": "decision", "title": "Keep the receipt", "why": "Keep evidence from CI.",
        "options": [{"key": "1", "label": "Save the receipt", "result": "Keep proof from PR 123.", "recommended": True},
                    {"key": "2", "label": "Defer", "result": "Ask again later.", "recommended": False}],
    }
    lines = inbox_index.ReviewView(env).detail({"type": "inbox", "raw": item})
    style, first = inboxmsg.strip(lines[0])
    assert style == "press" and "Press 1 or 2" in first and "Enter = 1" in first
    text = "\n".join(review.paint(lines, False))
    assert text.count("Press 1 or 2") == 1 and "Save the receipt" in text
    assert "CI = the automatic tests on GitHub" in text and "PR = a proposed code change on GitHub" in text
    assert "Source record: fk inbox show 7" in text


def test_review_a_accepts_an_idea_and_shows_the_next_command(both):
    ix, _ = _review(both, ["j", "a", "q", "q"])
    ix.loop()
    assert _idea(both) == "accepted" and "brief: " in "\n".join(ix.log)
    assert [e["type"] for e in ix.items] == ["inbox", "inbox"] and not RAN.calls


def test_review_f_forgets_an_idea(both):
    ix, _ = _review(both, ["j", "f", "q"])
    ix.loop()
    assert _idea(both) == "forgotten" and set(_states().values()) == {("open", None)}


@pytest.mark.parametrize("answer,yes", [(["n"], False), (["A"], True), (["down", "y"], True)])
def test_review_approve_all_counts_and_needs_a_second_A(both, answer, yes):
    ix, out = _review(both, ["A", *answer, "q", "q"])
    ix.loop()
    assert "1 idea(s) become plan rows" in out.getvalue()
    assert _idea(both) == ("accepted" if yes else "parked") and bool(RAN.calls) == yes


def test_review_uses_the_index_only_when_the_terminal_can_draw(both, monkeypatch):
    seen = {}
    monkeypatch.setattr(inbox_index, "run", lambda root, say, view, intro: seen.update(view=view) or ["index"])
    monkeypatch.setattr(inbox_index, "usable", lambda: True)
    assert review.review(root=both, say=lambda *_: None) == ["index"]
    assert isinstance(seen["view"], inbox_index.ReviewView)
    monkeypatch.setattr(inbox_index, "usable", lambda: False)
    asked = []
    assert review.review(root=both, ask=lambda p: asked.append(p) or "", say=lambda *_: None) == [] and asked


def test_a_resized_window_is_redrawn_without_a_key_press(env):  # noqa: F811
    size = [(40, 24)]
    keys = inbox_index.Keyboard(size=lambda: size[0], ready=lambda t: True, read=lambda: ["q"])
    size[0] = (120, 30)
    assert keys() == "resize" and keys() == "q"

    out, steps = io.StringIO(), iter(["resize", "q"])

    def key():
        k = next(steps)
        if k == "resize":
            size[0] = (120, 30)
        return k
    size[0] = (40, 24)
    inbox.add("A title far too long for a window of forty columns, end", "w", kind="hardline", explain=LABELS)
    ix = inbox_index.Index(key, out, root=env, size=lambda: size[0])
    ix.loop()
    assert "forty columns, end" in _frame(out) and "forty columns, end" not in out.getvalue().split("\x1b[H")[1]


class _NoItems(inbox_index.InboxView):
    def entries(self, root):
        return []


def test_an_approved_idea_is_said_in_words_with_the_brief_dimmed():
    said = review.idea_said({"id": "I-43", "status": "accepted", "plan_id": "P51", "brief": "b/P51.md",
                             "partly": [], "built": ""})
    assert said == ["Approved: I-43 is now plan item P51. An agent will pick it up.", "brief: b/P51.md"]
    out = io.StringIO()
    ix = inbox_index.Index(lambda: "enter", out, size=lambda: (80, 24), view=_NoItems())
    ix.show_result(said, {said[1]}, {said[1]})
    import re  # G15.49: dim is the theme's muted colour now, a different colour from the body text
    text = out.getvalue()
    body = re.search(r"(\x1b\[[0-9;]*m)Approved: I-43", text)
    brief = re.search(r"(\x1b\[[0-9;]*m)brief: b/P51\.md", text)
    assert body and brief and brief.group(1) != body.group(1) and "Enter back to the list" in text


def test_only_an_explicit_claim_closes_an_idea_a_mention_is_partly_built():
    idea = {"id": "I-43", "date": "2026-12-01 01:14", "title": "One audit tool", "why": "w", "what": "w"}
    mention = ("#773", "g/i43", "audit: one fk audit (I-43)", "2026-12-01")
    older = ("#12", "One audit tool", "builds idea I-43", "2026-10-01")
    assert ideas.find_built(idea, [mention, older]) == ("", ["#773"])
    assert ideas.find_built(idea, [("#800", "t", "closes idea I-43", "2026-12-02")]) == ("#800", [])
    assert ideas.find_built(idea, [("#801", "one  audit tool", "x", "2026-12-02")]) == ("#801", [])
    assert ideas.find_built(dict(idea, why="already built in PR #769"), []) == ("#769", [])


def test_merged_work_reads_each_pull_requests_own_commits():
    log = "".join("\x1f".join(c) + "\x1e\n" for c in (
        ("m", "base side", "2026-12-01", "Merge pull request #7 from a/b\n\nthe title"),
        ("side", "base", "2026-12-01", "work (I-43)"),
        ("base", "", "2026-11-30", "start")))

    def run(cmd, **kw):
        return type("R", (), {"returncode": 0, "stdout": log if "log" in cmd else "sha"})()
    [(pr, title, text, day)] = ideas.merged_work(".", run=run)
    assert (pr, title, day) == ("#7", "the title", "2026-12-01") and "(I-43)" in text and "start" not in text


def test_approving_a_built_idea_makes_no_plan_item(env, monkeypatch):  # noqa: F811
    e = ideas.add("A thing", "why", root=env)
    monkeypatch.setattr(ideas, "_owner_only", lambda: None)
    monkeypatch.setattr(ideas, "merged_work", lambda *a, **k: [("#9", "A thing", "", "9999-01-01")])
    [r] = ideas.set_status([e["id"]], "accepted", env)
    assert not r["brief"] and r["built"] == "#9"
    assert review.idea_said(r) == [f"Already built (PR #9): {e['id']} is closed, no new plan item."]
    assert review.idea_said(dict(r, built="installed program X"))[0].startswith("Already built (installed program X)")

def test_review_says_why_and_still_shows_the_list_when_the_full_screen_fails(both, monkeypatch):
    def broken(*a, **kw):
        raise OSError("no screen")
    monkeypatch.setattr(inbox_index, "run", broken)
    monkeypatch.setattr(inbox_index, "usable", lambda: True)
    said = []
    assert review.review(root=both, ask=lambda p: "", say=said.append) == []
    shown = "\n".join(said)
    assert "New reboot" in shown and "no full-screen view: it failed (OSError: no screen)" in shown


# ---- G15.50: highlight only the words, never edge to edge ------------------------------------------------------
def _painted(frame):
    """-> visible length of every run painted with a background colour (SGR 48)."""
    import re
    return [len(m.group(1)) for m in re.finditer(r"\x1b\[[0-9;]*48;[0-9;]*m([^\x1b]*)\x1b\[", frame)]


def test_no_painted_run_reaches_the_screen_edge_at_width_160(box, monkeypatch):
    monkeypatch.setattr("fieldkit.ui.theme.enabled", lambda *a, **k: True)
    for keys in (["q"], ["enter", "q", "q"]):
        ix, out = _index(box, keys, size=(160, 30))
        ix.loop()
        frame = out.getvalue()
        assert "\x1b[K" not in frame
        runs = _painted(frame)
        assert runs and max(runs) <= 80


def test_a_heading_paints_its_words_plus_one_space_each_side(box, monkeypatch):
    import re
    monkeypatch.setattr("fieldkit.ui.theme.enabled", lambda *a, **k: True)
    ix, out = _index(box, ["enter", "pgdn", "pgdn", "pgdn", "pgdn", "pgdn", "q", "q"], size=(160, 30))
    ix.loop()
    assert re.search(r"48;[0-9;]*m 3. WHAT IT IS \x1b\[", out.getvalue())


def test_inbox_and_review_are_one_list_with_the_same_keys(both):
    """Owner 2026-12-26: two commands, two key sets, and nobody knew which one approves."""
    inbox_list, _ = _index(both, ["q"])
    review_list, _ = _review(both, ["q"])
    assert inbox_list.view.keys == review_list.view.keys == inbox_index.KEYS
    assert inbox_list.view.view_keys == review_list.view.view_keys and inbox_list.view.actions == review_list.view.actions
    frames = []
    for ix, out in (_index(both, ["q"]), _review(both, ["q"])):
        ix.loop()
        frames.append(_frame(out).split("-" * 20)[-1])
    assert frames[0] == frames[1] and "a approve" in frames[0], "the key line under the list is the same line"


def test_one_key_answers_the_selected_request_without_opening_it(both):
    ix, out = _review(both, ["f", "q"])
    first = ix.items[0]["ref"]
    ix.loop()
    assert first not in [e["ref"] for e in ix.items], "answered from the list, it left the list"
    assert "IF YOU APPROVE IT" not in out.getvalue(), "the request was never opened"


def test_a_key_that_does_nothing_says_so_in_the_list_and_inside_a_request(both):
    ix, out = _review(both, ["x", "enter", "z", "q", "q"])
    before = (_idea(both), _states())
    ix.loop()
    shown = out.getvalue()
    assert "[ x ] does nothing here" in shown and "[ z ] does nothing here" in shown
    assert (_idea(both), _states()) == before and not RAN.calls


def test_d_on_an_idea_changes_nothing_and_says_why(both):
    ix, out = _review(both, ["j", "d", "q"])
    assert ix.items[1]["type"] == "idea"
    ix.loop()
    assert _idea(both) == "parked" and "is an idea: a = build it, f = forget it" in out.getvalue()
