# Version: 1.0.0 · updated 26-10-31-12-00
"""fieldkit review: ONE list of everything that waits on the owner, answered once (owner, 2026-10-31).

    fieldkit review            the owner's, at a real terminal: a full-screen list, newest first (Enter reads, a/p/f answer,
                               A approves all after y); where it cannot be drawn, the numbered list and one answer line
    fieldkit review --inbox    write state/INBOX.md (waiting items with why + command, and the agent ledger) and open it
    fieldkit review --open     write state/REVIEW.md (the same list) and open it in the default viewer
    fieldkit review --list     print the list, change nothing

`fieldkit ideas review` and `fieldkit inbox review` run the same code. The answer is one line:
`a` approve all, `p` or Enter keep all waiting, `f` forget/dismiss all, numbers (`1,3`) or both (`1,3 a`); words after a
colon are recorded as the owner's note (`2 a: core embedded + media pack`).

Approve on an idea = accepted (a plan id and a brief, as `ideas review`). Approve on an inbox item = done, note
"approved by the owner at a terminal: WORDS", field `approved` true, so the job or Zero waiting on it reads the answer.
Forget on an inbox item = done, "dismissed by the owner". An item of kind choice/decision (or with `choice` set) needs
words: they ARE the answer. An item's command is never run here. Owner terminal only (task.owner_terminal()).
state/REVIEW.md is rewritten on every inbox or ideas change.
"""
from fieldkit import asking
from . import review_view
import argparse
import contextlib
import contextvars
import json
import os
import re
import shutil
import subprocess
from fieldkit import proc as fkproc
import sys
from pathlib import Path

from . import ideas, parkswitch
from .core.settings import state_root

ROOT = ideas.ROOT
CHOICE_KINDS = ("choice", "decision")
NL = "\n"


def say_error(text, stream=None):
    """Print an error line to a person's window without it being cut: broken between words at the window's width
    (G8.6). A pipe or a log gets the one line it always got, so a script can still match it."""
    import textwrap
    stream = stream or sys.stderr
    if stream.isatty():
        width = shutil.get_terminal_size((80, 24)).columns - 1
        if width >= 20 and len(text) > width:
            text = textwrap.fill(text, width, subsequent_indent="  ", break_long_words=False, break_on_hyphens=False)
    print(text, file=stream)


class Refused(Exception):
    pass


def _pages(root=None):
    """The folder of the two pages. FIELDKIT_PAGES_DIR moves it for a caller that names no root (tests/conftest.py)."""
    moved = os.environ.get("FIELDKIT_PAGES_DIR") if root is None else None
    return Path(moved) if moved else state_root(root or ROOT) / "state"


def page_path(root=None):
    return _pages(root) / "REVIEW.md"


def _inbox():
    from .autopilot import inbox
    return inbox


def needs_words(it):
    return bool(it.get("choice") or it.get("options")) or it.get("kind") in CHOICE_KINDS


PLAN_REF = re.compile(r"\b([RLOCIWPZ]\d+)[a-z]?\b")
GROUPS = (("goal", "Main goal: decisions that move it"),          # the English heads; the screen reads g_<id> of review_words.yaml
          ("problem", "Everyday problems that came up"),
          ("idea", "New ideas (not in the plan until you accept)"))


def plan_titles(root=None):
    """-> {row id: plain title}, the row's first sentence cut at ':' or '(': docs/HARNESS-PLAN.md, and for every other row
    the master plan (2026-12-24: the owner's screen named five rows of docs/plan/rows and said "(no title)" to each)."""
    from . import masterplan, plan
    p = ideas.docs_root(root) / plan.PLAN
    out = {i: t[:140] for i, r in masterplan.entries(ideas.docs_root(root)).items()
           if (t := re.split(r"[:(]|\. ", " ".join(r["text"].split()).strip("*` "))[0].strip(" .*`"))}
    try:
        lines = p.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    seen = set()
    for line in lines:
        m = re.match(r"^\|\s*([RLOCIWPZ]\d+)\s*\|", line)
        if m and m.group(1) not in seen:
            seen.add(m.group(1))
            t = re.split(r"[:(]", plan._cells(line)[1])[0].strip(" .")
            out[m.group(1)] = t[:140]
    return out


def plan_of(it, titles):
    """The plan row an inbox item belongs to: its `plan` field, else a row id named in title/why, else ''."""
    if it.get("plan"):
        return str(it["plan"])
    for m in PLAN_REF.finditer(f"{it.get('title', '')} {it.get('why', '')}"):
        if m.group(1) in titles:
            return m.group(1)
    return ""


HARD_LINES = {"1": "the safety rule on pushing, merging and releasing", "2": "the safety rule against permanent deletes",
              "3": "the safety rule that protects the guard and hook files", "4": "the rule that only you give some approvals",
              "5": "the rule that keeps passwords and key files closed"}
JARGON = (("owner_steps", "the list of approval steps in your signed permission file"),
          ("mutate proof", "a test that is shown to fail when the code is broken"),
          ("fieldkit mutate", "the check that proves a test can fail"))


def plain(text, titles=None):
    """The item's own words with the harness's inner names spelled out: HARD LINE N, owner_steps, a bare plan row id
    (2026-11-12, owner: items must read in plain words). Nothing is invented; a name only gains its meaning."""
    t = str(text or "")
    t = re.sub(r"HARD LINE (\d)", lambda m: HARD_LINES.get(m.group(1), m.group(0)), t)
    for k, v in JARGON:
        t = t.replace(k, v)
    titles = titles or {}
    return re.sub(r"(?<!plan row )(?<![\w-])([RLOCIWPZ]\d+)\b(?! \()",
                  lambda m: f"plan row {m.group(1)} ({titles[m.group(1)][:60]})" if m.group(1) in titles else m.group(0), t)


#: older than this, a request is read by itself before a yes: the work under it has moved on (owner, 2026-12-24)
FRESH_DAYS = 7


def _day(now):
    """-> the day of the caller's clock (a number, a function or None), None = today."""
    import datetime
    at = now() if callable(now) else now
    return datetime.date.fromtimestamp(at) if at else None


def aside(e, built="", partly=(), today=None):
    """Why a yes to all leaves this request out, in a few words, or "" for a new one: it is old, the work is already
    built or in the plan, or part of it is. It can still be approved, alone, by a person who has read it."""
    import datetime
    if built:
        return _w("aside_plan" if built.startswith("ALREADY IN") else "aside_built")
    if partly:
        return _w("aside_partly", prs=", ".join(partly))
    try:
        day = datetime.date.fromisoformat(str(e.get("added") or e.get("date") or "")[:10])
    except ValueError:
        return _w("aside_no_date")
    days = ((today or datetime.date.today()) - day).days
    return _w("aside_old", days=days) if days > FRESH_DAYS else ""


def entries(root=None, now=None):
    """The page's items in page order (main-goal inbox items, everyday inbox items, parked ideas):
    [{"type", "group", "plan", "ref", "title", "what", "if_approve", "if_leave", "command", "words", "raw"}]."""
    titles = plan_titles(root)
    out = []
    ib = _inbox()
    ib.migrate_legacy()                               # 2026-11-10: only a kind that reaches the owner is his to answer
    for it in ib.items("open"):
        if it.get("kind") not in ib.OWNER_KINDS:
            continue
        if it.get("mandate_approved"):                # approved by the signed mandate: Zero's job, listed after the fact
            continue
        if with_agents(it):                           # the owner already said yes: an agent's job, never asked twice
            continue
        row = plan_of(it, titles)
        w = dict(ib.words_for(it))
        if w["if_approve"].startswith("It is closed as approved. The review runs nothing"):
            w["if_approve"] = approve_words(it)           # 2026-11-12: an approval runs its command, right there
        out.append({"type": "inbox", "group": "goal" if row else "problem", "plan": row, "ref": f"#{it['n']}",
                    "title": plain(it["title"], titles), "what": plain(w["what"], titles),
                    "if_approve": plain(w["if_approve"], titles), "if_leave": plain(w["if_leave"], titles), "command": it.get("command", ""), "words": needs_words(it),
                    "raw": it, "aside": aside(it, today=_day(now))})
    in_plan = ideas_in_plan(root)
    parked = ideas.listing("parked", root or ROOT)
    days = [str(e.get("date") or "")[:10] for e in parked if e.get("date")]
    work = ideas.merged_work(root or ROOT, min(days)) if days else []
    for e in parked:
        built = ideas.built_note(e)
        row = idea_row(in_plan, e)
        if row and not built:                         # 2026-11-10: I-01/I-02 were built as P23/P24 and still said
            built = (f"ALREADY BUILT as plan row {row['row']} ({row['pr']}): accepting it closes it as done"   # "becomes a row"
                     if row["pr"] else f"ALREADY IN THE PLAN as row {row['row']}: accepting it closes the idea")
        partly = []
        if not built:
            pr, partly = ideas.find_built(e, work)
            if pr:
                built = f"ALREADY BUILT in PR {pr}: accepting it closes it as done"
        appr = ("It is closed as done: the work is already merged; no new plan row and no brief are made."
                if built.startswith("ALREADY BUILT") else
                f"It is closed: plan row {row['row']} already carries it and stays as it is; no new row is made."
                if built else "It becomes a new row in the plan, with a brief a worker can start.")
        out.append({"type": "idea", "group": "idea", "plan": row["row"] if row else "", "ref": e["id"], "title": e["title"],
                    "what": e["what"]
                    + (f" {built}." if built else "")
                    + (f" PARTLY BUILT: merged PR {', '.join(partly)} names this idea." if partly else ""),
                    "if_approve": appr,
                    "if_leave": "It stays parked here; the running plan does not change.", "command": "", "words": False,
                    "raw": e, "aside": aside(e, built, partly, _day(now))})
    from . import vision_check                        # 2026-12-14 (G12.6): a brake against the goal is never shown unmarked
    for e in out:
        e["vision"] = vision_check.warning_lines(vision_check.gate(
            {"ref": e["ref"], "title": e["title"], "what": e["what"], "command": e["command"]}, root), **_in())
    out.sort(key=lambda e: [g for g, _ in GROUPS].index(e["group"]))
    return out


def ideas_in_plan(root=None):
    """-> {idea id: [{"row", "pr", "line"}]} for every plan row that names an idea ("idea I-01"), with the PR that merged it
    (plan.merged, or a DONE (PR #N) status) or "" when it is not built yet."""
    import re as _re
    from . import plan
    p = ideas.docs_root(root) / plan.PLAN
    if not p.is_file():
        return {}
    text = p.read_text(encoding="utf-8")
    st, mg = plan.items(text), plan.merged(ideas.docs_root(root))
    out = {}
    for line in text.splitlines():
        m = plan.ROW_ID.match(line)
        if not m:
            continue
        for idea in _re.findall(r"\bidea (I-\d+)", line):
            done = _re.search(r"PR (#\d+)", st.get(m.group(1), ""))
            out.setdefault(idea, []).append({"row": m.group(1), "line": line,
                                             "pr": (done and done.group(1)) or mg.get(m.group(1), "")})
    return out


def idea_row(in_plan, e):
    """The plan row for this idea: one that names its id AND its date (ids were reused: an October I-01 is row P2,
    the 2026-11-10 I-01 is P23), else None - never a guess."""
    day = str(e.get("date") or "")[:10]
    return next((r for r in in_plan.get(e["id"], []) if day and day in r["line"]), None)


def running_rows(root=None):
    """-> [(plan row id or "", job title)] of the jobs running now (the task ledger, a dead process not counted): the
    truth about what is being worked on, not a fixed order table (2026-11-12: the line said P5 while P27/P9 ran)."""
    try:
        from .lifecycle import tasks
        led = tasks.ledger()
        tasks.settle(led)
        return [(t.get("plan") or "", (t.get("title") or t["id"])[:90]) for t in led.values()
                if t.get("status") == "started"]
    except Exception:                                        # noqa: BLE001 - the review never fails on this line
        return []


def _t(titles, row):
    """A plan row's plain title, or the words for "(no title)" in the chosen language."""
    return titles.get(row) or _w("no_title")


def where_we_are(root=None, running=None):
    """Plain lines: what is running now (open plan rows with a live job), else the next open row; held rows apart."""
    from . import plan
    r = plan.next_(root or ROOT)
    if not r.get("ok"):
        return [_w("where_unreadable")]
    titles = plan_titles(root)
    running = running_rows(root) if running is None else running
    if running:
        out = [_w("where_running", n=len(running))]
        for row, title in running:
            out.append(f"  - {_w('row_title', row=row, title=_t(titles, row)) if row else _w('no_row')}: {title}")
    else:
        out = [_w("where_none")]
        opened = [i for ph in r["phases"] for i in ph["open"]][:5]
        if opened:
            out.append(_w("next_plan"))
            out += [f"  - {i} - {_t(titles, i)}" for i in opened]
    # 2026-11-10 (owner): a row the owner holds (W10, the final goal) is never shown as work to do
    held = [i for ph in r["phases"] for i in ph.get("held", [])]
    if held:
        out.append(_w("held_head"))
        out += [f"  - {i} - {_t(titles, i)} {_w('held_tag')}" for i in held]
    return out


def _press(e):
    """-> (key, sentence): what to press for one review item (G15.30: the first two seconds)."""
    if e.get("words"):
        return "a: words", _w("press_words")
    return "a", _w("press_approve")


def _cost_line(raw):
    """G19.551: what a parked idea costs the goal, on the item's first lines, when the cost holds a number."""
    c = raw.get("costs") or ""
    return ["!! Parked, and it costs the goal: " + c] if any(ch.isdigit() for ch in c) else []


def _item_lines(k, e, titles, root=None):
    """One review item as the numbered message of G15.30 (FM 101-5-2 style): press first, then how, then every term.
    Style marks (inboxmsg) are painted on a terminal and dropped everywhere else; the numbers still carry the order."""
    from . import inboxmsg as m
    ref = e["ref"] + (", " + _w("plan_row_ref", row=e["plan"]) if e["plan"] else "")
    key, said = _press(e)
    label = f"{k}. {e['title']}" if k is not None else e["title"]
    selection = f"{k} {key}" if k is not None else key
    raw = e.get("raw") or {}
    advice = raw.get("recommend")
    out = ["", m.HEAD + f"{label}  [{ref}]",
           m.PRESS + _w("what_to_press", sel=selection), m.PRESS + "      " + said]
    if advice:
        out.append(m.PRESS + _w("advises", advice=advice))
    out += _cost_line(raw)
    out.append(m.HOW + _w("how_h"))
    if e["command"]:
        out.append(m.HOW + _w("command", c=e["command"]))
    else:
        out.append(m.HOW + _w("read_request"))
    out.append(m.HEAD + _w("what_h"))
    pl = str(raw.get("plain") or "").strip()
    if pl:
        out.append(_w("one_sentence", pl=pl))
    out.append(_w("what_it_is", w=_tr(e["what"]) or _w("no_words")))
    out.append(m.HEAD + _w("where_h"))
    out.append(_w("reference", ref=e["ref"]))
    added = raw.get("added") or raw.get("date") or _w("unknown_date")
    if raw.get("n") is not None:
        out.append(_w("filed_by", added=added, n=raw["n"]))
    elif e.get("type") == "idea":
        out.append(_w("idea_recorded", added=added))
    if e["plan"]:
        from . import plan
        out.append(_w("plan_row", p=e["plan"], t=titles.get(e["plan"], _w("row_nf")), doc=plan.PLAN))
    if raw.get("files"):
        out.append(_w("files") + ", ".join(map(str, raw["files"])))
    if raw.get("why") and raw["why"] != e["what"]:
        out.append(_w("why_filed", why=raw["why"]))
    approve, leave = (_w("approve_up"), _w("leave_up")) if k is None else (_w("approve_lo"), _w("leave_lo"))
    out += [m.HEAD + _w("five_h"),
            f"   {approve}: {_tr(e['if_approve']) or _w('no_words')}",
            f"   {leave}: {_tr(e['if_leave']) or _w('no_words')}"]
    out.append(m.HEAD + _w("six_h"))
    out += m.glossary(" ".join(str(v or "") for v in
                              (e["title"], e["what"], raw.get("why"), e["command"])), root)
    out += [f"   !! {ln}" for ln in e.get("vision", [])]
    if e["words"]:
        out.append(_w("needs_choice_line"))
    return out


def paint(lines, color=None):
    """Lines with style marks -> text; colour only on a terminal (never in files, pipes or tests)."""
    from . import inboxmsg as m
    from .ui import theme as _theme
    color = _theme.enabled() if color is None else color
    out = []
    for ln in lines:
        for sub in str(ln).split("\n"):
            style, text = m.strip(sub)
            if style == "press" and color:           # the key letter sits in a high-contrast box (>= 7:1)
                from .ui import theme
                text = re.sub(r"\[ ([^\]]+) \]", lambda k: theme.sgr("key") + f" {k.group(1)} " + m.PAINT["press"], text, count=1)
            out.append(f"{m.PAINT[style]}{text}\x1b[0m" if style and color else text)
    return out


def accepted_by_harness():
    """-> (rows, lines): what the harness accepted by itself (I-04) that the owner has not reviewed yet, with the undo
    line of each. Shown, never answered: an acceptance stands unless the owner runs its undo line."""
    try:
        from .lifecycle import autoaccept
        rs = [r for r in autoaccept.unseen() if r.get("accepted")]
    except Exception:                                        # noqa: BLE001 - the review never fails on the ledger
        return [], []
    if not rs:
        return [], []
    head = [_w("accepted_head", n=len(rs))]
    return rs, head + autoaccept.lines(rs, **_in())[1:]


def mandate_lines():
    """What the signed mandate's inbox door approved by itself (2026-12-11): shown after the fact, never answered."""
    try:
        from .mandate import inboxauto
        return inboxauto.review_lines(**_in())
    except Exception:                                        # noqa: BLE001 - the review never fails on the door
        return []


def unavailable_models_lines():
    """P9: models the harness is not using now (out of budget or pinned by the owner), with the time they are back."""
    try:
        from .lifecycle import models
        ls = models.unavailable_lines(**_in())
    except Exception:                                        # noqa: BLE001 - the review never fails on this line
        return []
    return ([_w("models_head")]
            + [f"    {x}" for x in ls]) if ls else []


def counsel_lines():
    """P9: every stronger-model call the harness made (advisor, reviewer, tie-break, climb), from the counsel journal."""
    try:
        from .lifecycle import counsel
        return counsel.lines(**_in())
    except Exception:                                        # noqa: BLE001 - the review never fails on this line
        return []


def lessons_lines():
    """G11.23: the repeat-failure rate of CI (target 0) and every lesson seen twice without a gate."""
    try:
        from .method import lessons
        return lessons.review_lines(**_in())
    except Exception:                                        # noqa: BLE001 - the review never fails on this line
        return []


def premium_wish_lines():
    """I-56: premium models a worker start asked for and did not get (it ran on Sonnet instead), since yesterday."""
    try:
        from .lifecycle import modelpolicy
        return modelpolicy.wish_lines(**_in())
    except Exception:                                        # noqa: BLE001 - the review never fails on this line
        return []


def research_lines():
    """G17.6: the research page's citations, when their three-month check is due."""
    try:
        from . import research_due
        return research_due.review_lines(**_in())
    except Exception:                                        # noqa: BLE001 - the review never fails on this line
        return []


def render(es, root=None):
    from . import inboxmsg as m
    titles = plan_titles(root)
    out = [_w("goal"), _w("final"), ""] + where_we_are(root)
    _, aa = accepted_by_harness()
    if aa:
        out += [""] + aa
    ma = mandate_lines()
    if ma:
        out += [""] + ma
    ua = unavailable_models_lines()
    if ua:
        out += [""] + ua
    cl = counsel_lines()
    if cl:
        out += [""] + cl
    ll = lessons_lines()
    if ll:
        out += [""] + ll
    pw = premium_wish_lines()
    if pw:
        out += [""] + pw
    rl = research_lines()
    if rl:
        out += [""] + rl
    if not es:
        return out + ["", _w("nothing_waits")]
    out += ["", _w("n_wait", n=len(es))]
    k = 0
    for g, head in GROUPS:
        group = [e for e in es if e["group"] == g]
        out += ["", "=" * 60, f"{_w('g_' + g)} ({len(group)})", "=" * 60]
        if not group:
            out.append(_w("nothing_here"))
        for e in group:
            k += 1
            out += _item_lines(k, e, titles, root)
    out += ["", m.KEYS + _w("keys1"), m.KEYS + _w("keys2")]
    return out


def inbox_page_path(root=None):
    return _pages(root) / "INBOX.md"


def ledger_rows(limit=30):
    """-> the last `limit` rows of the agent ledger (items `fieldkit inbox add` routed away from the owner)."""
    import json
    rows = []
    f = _inbox().ledger_file()
    if f.is_file():
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    return rows[-limit:]


def render_inbox(root=None):
    """The owner's readable inbox: what waits on the owner (why + exact command), then what agents handled alone."""
    every = _inbox().items("open")
    its = [it for it in every if not with_agents(it)]
    out = ["# Inbox", "", "Rewritten on every inbox change. Read-only: answer at a terminal with `fieldkit review`.", "",
           f"## Waiting on you ({len(its)})", ""]
    if not its:
        out.append("Nothing waits for you.")
    if len(every) > len(its):
        out += ["", f"You said yes to {len(every) - len(its)} more; an agent does each and closes it: "
                + ", ".join(f"[{it['n']}]" for it in every if with_agents(it)) + ".", ""]
    for it in its:
        out += [f"### [{it['n']}] {it['title']}", f"- Kind: {it['kind']}, added {it.get('added', '')}",
                f"- Why: {it.get('why', '')}"]
        if it.get("command"):
            out += ["- Command:", "", f"      {it['command']}", ""]
    _, aa = accepted_by_harness()
    if aa:
        out += ["", "## Accepted by the harness (after-the-fact review)", ""] + [f"    {x}" for x in aa]
    rows = ledger_rows()
    out += ["", f"## Handled by the agents, no action from you ({len(rows)} latest)", "",
            "Only a hard line reaches you; everything else is filed here for Zero and the next agent.", ""]
    if not rows:
        out.append("Nothing filed.")
    for r in reversed(rows):
        out.append(f"- {r.get('added', '')} [{r.get('kind', '')}] {r.get('title', '')}: {str(r.get('why', ''))[:200]}")
        if r.get("command"):
            out.append(f"  - command: {r['command']}")
    return out


def write_inbox_page(root=None):
    """Rewrite state/INBOX.md. -> the path, or None (never breaks the change that triggered it)."""
    try:
        p = inbox_page_path(root)
        p.parent.mkdir(parents=True, exist_ok=True)
        with english():
            text = NL.join(render_inbox(root)) + NL
        p.write_text(text, encoding="utf-8", newline=NL)
        return p
    except Exception:  # noqa: BLE001
        return None


def write_page(root=None):
    """Rewrite state/REVIEW.md from the stores, always in English. -> the path, or None when it could not be written."""
    try:
        with english():
            body = paint(render(entries(root), root), False)
        text = "\n".join(["# Waiting on the owner", "",
                          "Written by `fieldkit review`; rewritten on every inbox or ideas change. Answer at a terminal: "
                          "`fieldkit review` (or double-click launchers/review.cmd, review.sh, review.command).", ""]
                         + body) + "\n"
        p = page_path(root)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
        return p
    except Exception:  # noqa: BLE001 - the page never breaks the change that triggered it
        return None


def refresh(root=None):
    write_inbox_page(root)
    return write_page(root)


def _owner_only():
    from .buildh import task
    if not task.owner_terminal():
        why = task.owner_terminal_why() or "not a person's terminal"
        raise Refused(_w("owner_only", why=why))


def split_answer(text):
    """'1,3 a: words' -> ('1,3 a', 'words')."""
    head, _, words = text.partition(":")
    return head, " ".join(words.split())


def approve_words(it):
    cmd = str(it.get("command") or "").strip()
    if owner_hand(it):
        return ("It stays open, marked APPROVED; nothing is run. You do it, then `fk inbox done N` closes it."
                + (f" Command to run yourself: {cmd}" if cmd else ""))
    if left_to_owner(it):
        return "It is marked APPROVED and leaves your list; nothing is run. An agent does it and closes it."
    return "It is closed as approved" + (f" and its command runs at once, here, in your terminal: {cmd}" if cmd
                                         else "; nothing is run, there is no command") + "."


def runnable(cmd):
    """True when the item's `command` is a command, not prose: its first word is a program on PATH or a file here."""
    import shlex
    if review_view.powershell(cmd):
        return True
    try:
        w = shlex.split(cmd, posix=os.name != "nt")
    except ValueError:
        return False
    if not w:
        return False
    return w[0] in ("cd", "bash", "sh", "fieldkit") or bool(shutil.which(w[0])) or Path(w[0]).expanduser().is_file()


#: a command that needs the owner's typing (passphrase, UAC, a login) or never ends: `a` prints it, never runs it
NEEDS_PERSON = re.compile(r"(?i)passphrase|password|\bUAC\b|\belevate|\brunas\b|\bsudo\b|\bread-host\b|\bread -[a-z]*p\b"
                          r"|\bssh-keygen\b|\bauth login\b|\brelease-publish\s+send\b|\bpause\b|\bship\s+doctor\b.*--loosen"
                          r"|\bget-content\b.*\s-wait\b|\btail\b.*\s(-[a-z]*f\b|--follow)|--follow\b|--forever\b|\bwatch\b"
                          r"|^\s*(?:fk|fieldkit)\s+review\b")      # G15.31: the review never runs itself (EOFError, nested)


#: a command the person types into (a typed yes, a passphrase): it runs attached to their terminal, never captured
TYPES_HERE = re.compile(r"(?i)\bmandate\s+(renew|approve)\b")


def at_terminal(cmd, env=None):
    """True when the command asks for typing and the person can type here: their own terminal, not over SSH."""
    from .buildh import task
    return bool(TYPES_HERE.search(cmd)) and not far(env) and task.owner_terminal()


def needs_typing(cmd):
    """True when `a` must not start the command: it needs typing that cannot reach it from this review."""
    if TYPES_HERE.search(cmd):
        return not at_terminal(cmd)
    return bool(NEEDS_PERSON.search(cmd))


def _review_again(cmd):
    from .autopilot import inbox
    return bool(inbox.review_again_problem(cmd))


#: the reasons in English for logic and journals (review_words.yaml holds the same words per language: r_*)
REASONS = {"r_laptop": "it is done at the laptop, by you", "r_terminal": "its command asks questions, so it needs your terminal",
           "r_typing": "its command needs your typing or never ends", "r_nocmd": "there is no command to run",
           "r_other": "it was made for {want} and this is {here}; do it on a {want} computer"}


def _said(key, said, **blanks):
    """A reason in English for logic and journals, or in the person's language when it is shown (said=True). English
    never opens the words table: `with_agents` asks for a reason per item at every inbox change (4 GB laptop)."""
    return _w(key, **blanks) if said else REASONS[key].format(**blanks)


def other_system(it, said=False):
    """-> one plain line when the item was made for another system than this one, else ''."""
    ib = _inbox()
    want = str(it.get("platform") or it.get("made_on") or "")
    here = ib.system_name()
    if want and want != here:
        return _said("r_other", said, want=want, here=here)
    return ""


def owner_hand(it, said=False):
    """-> why only the owner's own hand can finish this item (at the laptop, on another system, a command that needs
    typing or asked for a terminal), or "". Such an item stays on the owner's list after a yes."""
    ib = _inbox()
    cmd = str(it.get("command") or "").strip()
    if ib.at_laptop(it):
        return _said("r_laptop", said)
    if it.get("needs_terminal"):
        return _said("r_terminal", said)
    if not cmd:
        return ""
    other = other_system(it, said)
    if other:
        return other
    return _said("r_typing", said) if needs_typing(cmd) else ""


def left_to_owner(it, said=False):
    """-> why `a` must not run or close this item, or "". With no command the yes is the owner's whole part: the item
    stays open for an agent (with_agents), who does it and runs `fk inbox done N`."""
    why = owner_hand(it, said)
    if why or str(it.get("command") or "").strip():
        return why
    return "" if needs_words(it) else _said("r_nocmd", said)


#: words that say only "Windows asks for admin rights": with a one-click command they keep nothing for the hand
ELEVATION = re.compile(r"(?i)\bUAC\b|\belevat\w*|\bas admin\w*")


def far(env=None):
    """True when the person is not at this computer's own screen (an SSH session): a Windows prompt would open where
    nobody sits."""
    env = os.environ if env is None else env
    return any(env.get(k) for k in ("SSH_CONNECTION", "SSH_CLIENT", "SSH_TTY"))


def click_here(it, env=None):
    """True when all the item's command asks of the person is one click on a Windows prompt (`Start-Process -Verb
    RunAs`) and the person sits at this screen. 2026-12-25: such a command was printed as COPY THIS; the owner had
    said yes, saw nothing happen, and the service kept running."""
    cmd = str(it.get("command") or "")
    if review_view.system() != "win32" or not review_view.CLICK.search(cmd) or far(env):
        return False
    plain = {k: ELEVATION.sub("", str(it[k] or "")) for k in ("title", "why", "what") if k in it}
    return not owner_hand({**it, **plain, "command": review_view.CLICK.sub("", cmd)})


def held(it):
    """-> why a yes typed at this terminal must not run the item, or "": `left_to_owner`, minus the one click the
    person is here to give."""
    why = left_to_owner(it)
    return "" if why and click_here(it) else why


def either_hand(it):
    """G18.24: True when the item has no command, no yes yet and nothing in it says the owner's own hand: either the
    owner did it already (key d) or an agent should (key a). The item cannot tell which, so the screen offers both
    keys and says what each does (it offered only "d done", and `d` closed it with no job for anybody: finding L36)."""
    return (not str(it.get("command") or "").strip() and not owner_hand(it) and not it.get("approved")
            and not needs_words(it))


def with_agents(it):
    """True when the owner already said yes and nothing is left for the owner's own hand: an agent does the step and
    closes it (keeper rule approved_stale gives it to Zero). 2026-12-22: 14 of 14 open items were approved and were
    shown to the owner again at every review; the Google account question came back six times."""
    return bool(it.get("approved")) and it.get("state", "open") == "open" and not owner_hand(it)


ASKS_TERMINAL = re.compile(r"EOFError|\[y/N\]|\(y/n\)|Apply\?|Press Enter|real terminal", re.I)  # a command that wanted a person
APPROVAL = "review-approval.token"

def approval_env():
    """A one-shot token proving the approval came from fk review at the owner's terminal (read by `ship doctor --loosen
    --yes`). Written only when stdin is a real terminal; an agent's shell has none, so it gets no token. Logged."""
    import secrets
    from .buildh import task
    if not task.owner_terminal():
        return {}
    tok = secrets.token_hex(16)
    p = state_root(ROOT) / "state" / APPROVAL
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(tok, encoding="utf-8")
    except OSError:
        return {}
    return {"FK_REVIEW_APPROVED": tok}

RUNNER = None          # tests put a recorder here; None = subprocess.run


#: the files that read an answer and run its command: only a change in these makes an open review "old"
ANSWERS = ("fieldkit/review.py", "fieldkit/review_view.py", "fieldkit/inbox_index.py", "fieldkit/autopilot/inbox.py",
           "fieldkit/proc.py")


def old_answer_code():
    """-> why this review must not run a command now, or "". Being behind main is normal (main moves every few minutes);
    2026-12-24 the owner's yes was marked approved, ran nothing and left the list, because of 2 unrelated commits."""
    from .core import installed
    old = installed.running_behind()
    if not old:
        return ""
    r = fkproc.run(["git", "-C", str(ROOT), "diff", "--quiet", "HEAD", "origin/main", "--", *ANSWERS], capture_output=True)
    return old if r.returncode else ""


def not_now(e, said=False):
    """-> why the command of this item cannot run now, or "". Asked before the yes is recorded."""
    return review_view.dry_problem(e, said) or old_answer_code()


def _start(run, cmd, env):
    """Run one approved command. A PowerShell command goes to PowerShell, whole, never through cmd.exe."""
    argv = review_view.powershell(cmd)
    where = {"shell": not argv, "env": env, "cwd": str(state_root(ROOT))}
    if at_terminal(cmd):
        return run(argv or cmd, **where)  # waiter: the person is typing their yes and passphrase into it
    return run(argv or cmd, capture_output=True, text=True, timeout=1800, moving=True, stdin=subprocess.DEVNULL, **where)


def _outcome(r, cmd):
    """What the review keeps of a command that ran. One run at the terminal left no words here: say where they were."""
    said = {"ran": True, "rc": r.returncode, "tail": ((r.stdout or "") + (r.stderr or "")).strip()[-600:]}
    if r.returncode and at_terminal(cmd):
        said["why"] = f"ended with code {r.returncode}; its own words were on the screen"
    return said


def run_approved(raw, say=print, run=None):
    """An approval given at the owner's own terminal runs its command right there, in the same step (owner, 2026-11-12:
    "this is yet another example of bottleneck which has to be eliminated"; the review recorded 'a' and ran nothing, so
    the owner then ran state/owner/approved-2026-11-12.sh by hand). The caller (`review`) passed `_owner_only`, so this
    is the owner's terminal. Journaled in state/review-ran.jsonl; the result is shown. -> the journal row, or None."""
    import json
    import time
    run = run or RUNNER or fkproc.run
    cmd = str(raw.get("command") or "").strip()
    if not cmd:
        return None
    row = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "item": raw.get("n"), "command": cmd, "ran": False, "rc": None}
    if other_system(raw):
        say(_w("not_run_other", why=other_system(raw, True)))
        row["why"] = "made for another system"
    elif _review_again(cmd):
        say(_w("not_run_review"))
        row["why"] = "review inside review"
    elif not runnable(cmd):
        say(_w("not_run_cmd", cmd=cmd))
        row["why"] = "not runnable"
    else:
        cmd = review_view.with_yes(cmd)                 # owner's ONE approve answers every question (owner 2026-12-18)
        env = dict(os.environ, **approval_env())
        say(_w("running_now", cmd=cmd))
        try:
            r = _start(run, cmd, env)
            row.update(_outcome(r, cmd))
        except (OSError, subprocess.TimeoutExpired) as x:
            row.update(ran=True, rc=-1, tail=f"{type(x).__name__}: {x}")
        say(_w("result", rc=row["rc"]) + (f"\n{row['tail']}" if row["tail"] else ""))
    try:
        p = state_root(ROOT) / "state" / "review-ran.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return {"id": f"#{raw.get('n')}", "status": "ran" if row["ran"] else "not-run", "brief": None, "plan_id": None, "rc": row["rc"],
            "ran": row["ran"], "failed": bool(row["ran"] and row["rc"] != 0) or row.get("why") == "review inside review", "tail": row.get("tail", ""),
            "why": row.get("why", "")}


def idea_said(r):
    """What happened to one idea, in the owner's words (2026-12-01: "accepted as P51; brief ..." said nothing)."""
    if r["status"] != "accepted":
        return [_w("i_forgot", id=r["id"])]
    if r["brief"]:
        part = [_w("i_partly", prs=", ".join(r["partly"]))] if r["partly"] else []
        return [_w("i_approved", id=r["id"], plan=r["plan_id"]), *part,
                f"brief: {r['brief']}"]
    if r["built"]:
        where = f"PR {r['built']}" if r["built"].startswith("#") else r["built"]       # a URL or a program, as recorded
        return [_w("i_built", where=where, id=r["id"])]
    return [_w("i_in_plan", plan=r["plan_id"], id=r["id"])]


def _journal(verb, n):
    """One line in the action journal (fk undo) around a change to inbox item n: the owner's own act, so owner-only."""
    from .autopilot import inbox as ib
    from .method import undo
    return undo.record(verb, sorted(ib.INBOX.glob(f"{int(n):04d}-*.json")), journal=ib.INBOX.parent / "undo", n=n)

def apply(chosen, action, words, root=None, now=None, say=print, run=None):
    """Record one action ('a', 'f', or 'd' = done, inbox only) on the chosen entries. -> [result dicts]."""
    res = []
    ib = _inbox()
    idea_ids = [e["raw"]["id"] for e in chosen if e["type"] == "idea"]
    idea_ids = parkswitch.kept_ideas(idea_ids, action, root, say)     # one parked idea never stops the other approvals
    if idea_ids:
        status = "accepted" if action == "a" else "forgotten"
        for r in ideas.set_status(idea_ids, status, root, now, note=words):
            res.append(r)
            for line in idea_said(r):
                say(line)
    for e in chosen:
        if e["type"] != "inbox":
            continue
        n = e["raw"]["n"]
        typed = ib.option_answer(e["raw"], words)   # "2" on a decision = option 2's words (owner, 2026-12-11)
        ran = None
        if action == "d":
            with _journal("inbox-done", n):
                ib.done(n, "done by the owner" + (f": {typed}" if typed else ""))
            # G18.24: `d` is the owner's word that it is done, never a yes (a yes on a question answered NO would start
            # the refused work). Where an agent could have done it, the line says how to hand it over instead.
            say(_w("done_by_you" if either_hand(e["raw"]) else "done_plain", ref=e["ref"]))
            res.append({"id": e["ref"], "status": "done", "brief": None, "plan_id": None, "ran": None, "rc": None})
            continue
        if action == "a":
            if e["words"] and not typed:
                say(_w("needs_choice", ref=e["ref"]))
                continue
            why = held(e["raw"])
            if why and not owner_hand(e["raw"]):      # no command: the yes is the owner's whole part
                with _journal("inbox-keep", n):
                    ib.keep_approved(n, answer=typed)
                say(_w("approved_nothing", ref=e["ref"]))
                res.append({"id": e["ref"], "status": "approved-open", "brief": None, "plan_id": None, "ran": None, "rc": None})
                continue
            if why:
                with _journal("inbox-keep", n):
                    ib.keep_approved(n, answer=typed)
                say(_w("approved_open", ref=e["ref"], why=left_to_owner(e["raw"], True)))
                if str(e["raw"].get("command") or "").strip():
                    say(f"{_w('copy_not_run')}\n{e['raw']['command']}")
                say(f"{_w('when_done')}\n  fk inbox done {n}")
                res.append({"id": e["ref"], "status": "approved-open", "brief": None, "plan_id": None, "ran": None, "rc": None})
                continue
            bad = not_now(e, True)
            if bad:                                   # G15.50: a command that would fail is never run nor marked done
                say(_w("not_run", ref=e["ref"], bad=bad))
                res.append({"id": e["ref"], "status": "dry-check-failed", "brief": None, "plan_id": None, "ran": None, "rc": None})
                continue
            say(_w("approved", ref=e["ref"]) + (_w("you_chose", typed=typed) if e["raw"].get("options") else ""))
            ran = run_approved(e["raw"], say=say, run=run)       # run FIRST; only rc 0 closes (G15.28, idea I-124)
            rc = (ran or {}).get("rc")
            asks = bool(ran and ran.get("ran") and ASKS_TERMINAL.search(str(ran.get("tail") or "")))
            if ran and ran.get("ran") and rc == 0:
                with _journal("inbox-approve", n):
                    ib.done(n, "approved by the owner at a terminal" + (f": {typed}" if typed else ""), approved=True, answer=typed)
            elif ran is None:                            # no command: approving is the whole job
                with _journal("inbox-approve", n):
                    ib.done(n, "approved by the owner at a terminal" + (f": {typed}" if typed else ""), approved=True, answer=typed)
            else:
                with _journal("inbox-keep", n):
                    ib.keep_approved(n, answer=typed, needs_terminal=asks, not_run=ran.get("why", ""))
                if asks:
                    say(_w("asks_terminal", ref=e["ref"]))
                    say(f"{_w('copy_not_run')}\n{e['raw']['command']}")
                    say(f"{_w('when_done')}\n  fk inbox done {n}")
                elif ran.get("ran"):
                    tail = str(ran.get("tail") or "")[-300:]
                    say(_w("failed", ref=e["ref"], rc=rc) + (_w("last_lines", tail=tail) if tail else ""))
                    say(_w("repairs"))
                else:
                    say(_w("nothing_ran", ref=e["ref"]))
                    say(_w("agent_does"))
                res.append({"id": e["ref"], "status": "approved-open", "brief": None, "plan_id": None, "ran": None, "rc": rc})
                continue
        else:
            with _journal("inbox-deny", n):
                ib.done(n, "dismissed by the owner" + (f": {typed}" if typed else ""), approved=False, answer=typed)
            say(_w("dismissed", ref=e["ref"]))
        res.append({"id": e["ref"], "status": "approved" if action == "a" else "dismissed", "brief": None, "plan_id": None,
                    "ran": (ran or {}).get("status") if action == "a" else None, "rc": (ran or {}).get("rc")})
    if action == "a" and len([e for e in chosen if e["type"] == "inbox"]) > 1:
        said = {}
        for r in res:
            said[r["status"]] = said.get(r["status"], 0) + 1
        say(_w("summary", done=said.get("approved", 0), open=said.get("approved-open", 0), skipped=said.get("dry-check-failed", 0)))
    return res


def review(root=None, ask=asking.read, say=print, now=None):
    """The owner's single pass over everything waiting. -> list of results (empty when nothing changed)."""
    _owner_only()
    es = entries(root, now)
    write_page(root)
    from . import inbox_index
    full = bool(es) and inbox_index.usable()          # the same full-screen index as `fk inbox`; else the prompt below
    why = "" if full or not es else inbox_index.why_not() or _w("cannot_draw")
    screen = sys.stdout.isatty()                      # a person: titles first, the page behind `list`
    if not full:
        _show_page(es, root, screen, say)
    seen, accepted = accepted_by_harness()
    if seen:                                    # shown to the owner at their terminal: reviewed after the fact
        from .lifecycle import autoaccept
        autoaccept.mark_seen([r["id"] for r in seen])
    if full:
        try:
            return inbox_index.run(root, say, view=inbox_index.ReviewView(root), intro=accepted)
        except Exception as ex:  # noqa: BLE001  the review always shows something (2026-12-14)
            why = _w("it_failed", kind=type(ex).__name__, why=ex)
            es = entries(root, now)                   # what was answered before the failure is already recorded
            _show_page(es, root, screen, say)
    if not es:
        return []
    return _plain_list(es, why, screen, root, ask, say, now)


def _show_page(es, root, screen, say):
    """The whole page at once, except at a person's screen with something to ask."""
    if not (screen and es):
        say("\n".join(paint(render(es, root))))


def _plain_list(es, why, screen, root, ask, say, now):
    numbered = {i: e for i, e in enumerate(es, 1)}
    say(_w("plain_list", why=why))
    full = ""
    if screen:
        full = "\n".join(paint(render(es, root)))
        say("\n".join(asking.short(titles(numbered))))
    return answer(numbered, _w("review_prompt"), root, ask, say, now, full)


# English; a person at a terminal reads review_words.yaml (not_asked)
NOT_ASKED = "The owner answers these by running `fk inbox` in a terminal."


TABLE = Path(__file__).with_name("review_words.yaml")
_LANG = contextvars.ContextVar("review_lang", default=None)     # "en" while a FILE is written: a file is not a screen


def _w(key, **blanks):
    """One fixed sentence of an answer in the chosen language (review_words.yaml, G17.50); English in a pipe or a job."""
    from .core import uilang
    return uilang.say(TABLE, key, _LANG.get(), **blanks)


def _in():
    """The language a block of another module is asked for ({} = its default, English: a file, a pipe, a job)."""
    from .core import uilang
    lang = _LANG.get() or uilang.screen()
    return {} if lang == "en" else {"lang": lang}


@contextlib.contextmanager
def english():
    """What is rendered inside is English, whoever triggered it (state/REVIEW.md and INBOX.md are read by agents too)."""
    token = _LANG.set("en")
    try:
        yield
    finally:
        _LANG.reset(token)


def _tr(text, lang=None):
    """Fixed English sentences kept in an entry (its approve/leave words) said in the chosen language when drawn:
    each s_* key of the table is a template whose {blanks} are read back out of the text (a command may have several
    lines). `lang`: a page's own language, else the one of the screen."""
    from .core import uilang
    lang = lang or _LANG.get() or uilang.screen()
    if lang == "en" or not text:
        return text
    d = uilang.words(TABLE)
    for key, en in sorted(((k, v) for k, v in (d.get("en") or {}).items() if k.startswith("s_")), key=lambda kv: -len(kv[1])):
        rx = re.sub(r"\\\{(\w+)\\\}", r"(?P<\1>.+?)", re.escape(en))
        rx = rx[::-1].replace(")?+.", ")+.", 1)[::-1]            # the last blank takes all it can
        text = re.sub(rx, lambda m, k=key: uilang.say(TABLE, k, lang, **m.groupdict()), text, flags=re.DOTALL)
    return text


def pick_kind(chosen, ask):
    """After "1,3": what to do with those. -> "a", "p", "f", or "" when no answer was understood."""
    for _ in range(5):
        a = ideas.parse_choice(ask(_w("pick_prompt", refs=", ".join(e["ref"] for e in chosen))), 0)
        if a and a[0] in ("a", "p", "f"):
            return a[0]
    return ""


def all_of(chosen, kind, say):
    """A yes to every request at once takes the new ones; an old or already built one is named and left out."""
    left = [e for e in chosen if e.get("aside")] if kind == "a" else []
    for e in left:
        say(_w("left_out", ref=e["ref"], n=e["ref"].lstrip("#"), why=e["aside"]))
    return [e for e in chosen if e not in left]


def titles(numbered):
    """The first screen of the plain list: one short line per request (owner 2026-12-25: the question first)."""
    return ["", *[f"{k}. {e['title']}" for k, e in numbered.items()], "", "Type list to read them in full.", ""]


def _typed(prompt, ask, say, full):
    """One answer line; `list` shows the whole page and asks again."""
    said = asking.read(prompt, ask)
    while full and said.strip().lower() == "list":
        say(full)
        said = asking.read(prompt, ask)
    return said


def answer(numbered, prompt, root=None, ask=asking.read, say=print, now=None, full=""):
    """Ask once, parse, record: the one answer path of `fieldkit review` and `fk inbox`. numbered: {number: entry}."""
    top = max(numbered)
    for _ in range(5):
        head, words = split_answer(_typed(prompt, ask, say, full))
        c = ideas.parse_answer(head, top)
        if c and all(i in numbered for i in c[1] or ()):
            break
        say(_w("not_understood"))
    else:
        return []
    kind, ix = c
    chosen = list(numbered.values()) if ix is None else [numbered[i] for i in ix]
    if kind == "pick":
        kind = pick_kind(chosen, ask)
    elif ix is None and len(numbered) > 1:
        chosen = all_of(chosen, kind, say)
    if not kind:
        return []
    if kind == "p" or not chosen:
        say(_w("kept"))
        return []
    res = apply(chosen, kind, words, root, now, say)
    write_page(root)
    briefs = [r["brief"] for r in res if r.get("brief")]
    say(_w("next_start", brief=briefs[0]) if briefs else _w("next_jobs"))
    return res


def can_ask():
    """True only when a person sits at this terminal and sees the screen (the same guard as `fieldkit review`)."""
    from .buildh import task
    return bool(task.owner_terminal() and sys.stdout.isatty())


def no_answer_here():
    """True when a person may be reading this screen in a window that takes no answer: an AI program opened it."""
    from .buildh import task
    return bool(sys.stdout.isatty() and not task.owner_terminal())


def _only_print(text, numbered, say, one=False):
    """Nobody can answer here, or nothing waits: the page is printed and nothing is asked. A person who reads it in
    a window that takes no answer is told so FIRST (owner 2026-12-26); the page of `one` item says it itself. On a
    screen the LAST line says the page ended: the next key goes to the command line, not to the page (G19.175)."""
    told = bool(numbered) and no_answer_here()
    if told and not one:
        say(_w("not_here"))
    if text:
        say("\n".join(text))
    if numbered and not told:
        say(_w("not_asked"))
    if sys.stdout.isatty() and text:
        say(_w("page_end"))
    return []


def answer_inbox(n=None, root=None, ask=asking.read, say=print, text=None, key=None, index=False):
    """After `fk inbox` (all open items) or `fk inbox show N` (that one): the review's question, by item number.
    Without a person at the terminal it never asks. `index`: the full-screen list, when the terminal can draw it."""
    numbered = {e["raw"]["n"]: e for e in entries(root) if e["type"] == "inbox" and n in (None, e["raw"]["n"])}
    from . import pager
    if not numbered or not can_ask():
        return _only_print(text, numbered, say, one=n is not None)
    _owner_only()
    pager.fresh_page()                  # the question is never on a hidden page
    from . import inbox_index
    only, prompt = (None, "inbox_prompt") if n is None else (f"#{n}", "one_prompt")
    if (index or only) and inbox_index.usable():
        return inbox_index.run(root, say, only=only)
    try:
        return _ask_inbox(numbered, "\n" + _w(prompt), root, ask, say, text, key)
    except (EOFError, KeyboardInterrupt):
        say("\n" + _w("kept"))
        return []


def _ask_inbox(numbered, prompt, root, ask, say, text, key):
    """The question of `fk inbox` in plain lines: titles first at a person's screen, the page behind `list`."""
    from . import pager
    if text and sys.stdout.isatty():
        say("\n".join(asking.short(titles(numbered))))
        return answer(numbered, prompt, root, ask, say, full="\n".join(text))
    typed = pager.browse(text, ask, key or pager.read_key) if text else None
    if typed == "":
        say(_w("kept"))
        return []
    first = [typed] if typed else []
    return answer(numbered, prompt, root, lambda p: first.pop() if first else ask(p), say)


def one(ref, root=None, ask=asking.read, say=print):
    """`fk review 679` or `fk review I-153`: that request alone, one answer, then the end. The list never opens, so a
    key pressed twice has nothing else to approve (owner, 2026-12-24: the command for one request opened all of them)."""
    _owner_only()
    want = str(ref).lstrip("#").upper()
    e = next((e for e in entries(root) if e["ref"].lstrip("#").upper() == want), None)
    if e is None:
        raise Refused(_w("no_such", ref=ref))
    from . import inbox_index
    if inbox_index.usable():
        return inbox_index.run(root, say, only=e["ref"])
    page = "\n".join(paint(_item_lines(None, e, {}, root)))
    screen = sys.stdout.isatty()
    say("\n".join(asking.short(titles({1: e}))) if screen else page)
    if e["aside"]:
        say(_w("check_first", why=e["aside"]))
    return answer({1: e}, _w("one_prompt"), root, ask, say, full=page if screen else "")


def open_page(root=None, run=None, inbox=False):
    p = write_inbox_page(root) if inbox else write_page(root)
    if p is None:
        raise Refused(_w("no_page"))
    if run is not None:
        run(str(p))
    elif sys.platform == "win32":
        os.startfile(str(p))  # noqa: S606 - the owner's own page
    else:
        fkproc.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(p)])
    return p


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fieldkit review", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ref", nargs="?", metavar="N", help="only this one: 679 or I-130; no other request can be answered")
    ap.add_argument("--open", action="store_true", help="write state/REVIEW.md and open it")
    ap.add_argument("--inbox", action="store_true", help="write state/INBOX.md (waiting items + agent ledger) and open it")
    ap.add_argument("--list", action="store_true", help="print the list, change nothing")
    ap.add_argument("--project", help="only this project (with --list)")
    ap.add_argument("--kind", choices=["JOB", "DECIDE", "IDEA", "job", "decide", "idea"], help="only this kind (with --list)")
    ap.add_argument("--json", action="store_true", help="with --list or --show: machine output, no terminal needed")
    ap.add_argument("--keys", action="store_true", help="the key map and the command each key stands for")
    ap.add_argument("--show", metavar="REF", help="the 'if you say yes' page of one item (#12 or I-130)")
    a = ap.parse_args(argv)
    if a.json:
        with english():                              # a script reads it: every word English, the refusals too
            return _run(a)
    return _run(a)


def _show(a):
    """`fk review --show REF`: the page of one waiting item."""
    es = [e for e in entries() if e["ref"].lstrip("#") == a.show.lstrip("#")]
    if not es:
        raise Refused(_w("no_such", ref=a.show))
    print(json.dumps({"ref": es[0]["ref"], "page": review_view.impact_page(es[0], "en")}, ensure_ascii=False) if a.json
          else "\n".join(review_view.impact_page(es[0])))


def _list(a):
    """`fk review --list`: every waiting item, or those of one project or kind."""
    write_page()
    if a.json:
        print(json.dumps(review_view.as_json(entries(), a.project, a.kind), ensure_ascii=False))
        return
    from .ui import layout
    layout.show(*review_view.parts(entries(), a.project, a.kind))


def _ask_person(ref):
    """`fk review 679`: that one request. `fk review`: the whole list."""
    return one(ref) if ref else review()


def _run(a):
    """One parsed command -> the exit code. A refusal is said in the person's language."""
    try:
        if a.inbox or a.open:
            print(_w("opened", path=open_page(inbox=a.inbox)))
        elif a.show:
            _show(a)
        elif a.keys:
            from .ui import layout
            print("\n".join(layout.keymap()))
        elif a.list or a.project or a.kind:
            _list(a)
        else:
            _ask_person(a.ref)
        return 0
    except (Refused, ideas.Refused) as ex:
        say_error(f"fieldkit review: {ex}")
        print(_w("next_inbox"))
        return 1
    except (OSError, ValueError) as ex:
        say_error(_w("store_failed", why=ex))
        return 1


if __name__ == "__main__":
    sys.exit(main())
