# Version: 1.0.0 · updated 26-10-18-17-50
"""The owner inbox: everything an unattended run needs the owner for, collected for ONE sitting, never mid-run.

Owner, 2026-10-18: approvals batched for when the owner is awake (publish, leak-gate dispositions, decision records,
changes to protections). A run (or its model) adds an item with the full context and the exact command; the run
goes on with whatever does not depend on it. The owner reads and acts with:

    fieldkit review                                the owner answers inbox items AND parked ideas once
    fieldkit inbox list | show N | done N [note]   items in <autopilot state>/inbox/*.json
    fieldkit publish [--repo DIR] [--dry-run]       pushes only; a release is `fieldkit ship gh-release`/`release`

publish runs OUTSIDE autopilot (the credential is reachable only there): it shows what would leave this machine,
runs the privacy checks, and pushes only after the owner types yes at a real terminal.
"""
from fieldkit import asking
import json
import os
import re
import shutil
import textwrap
import subprocess
from fieldkit import proc as fkproc
import sys
import time
from pathlib import Path

from . import hardlines

INBOX = hardlines.STATE / "inbox"


def _refresh():
    """state/REVIEW.md follows every inbox change; it never breaks the change."""
    try:
        from .. import review
        review.refresh()
    except Exception:  # noqa: BLE001
        pass


#: the plain-words block every owner item carries (owner, 2026-12-13: item 450 could not be understood by a lay reader)
EXPLAIN = ("project", "touches", "plain", "approve_effect", "drop_effect", "leave_effect", "ties_to", "recommend",
           "owner_only_because", "pros", "cons", "story", "worst_case", "undo", "refuses")
OPTIONAL = ("pros", "cons", "refuses")    # only a real trade-off has them (2-3 bullets, ";" between)
REQUIRED = tuple(k for k in EXPLAIN if k not in OPTIONAL)   # G15.50: what a, f and doing nothing do; what it ties you to
TOUCHES = ("program", "build and tests", "GitHub", "this computer", "accounts")
#: reasons that are not a reason: Zero can log in and is not refused, so Zero does it (owner, 2026-12-13)
ZERO_REASON = r"(?i)no github login|not logged in to github|mandate (?:refused|refusal)|refused by the mandate"
FACTS = ("covers", "repo", "branch", "model", "snapshot", "platform", "made_on", "check")   # what inboxauto proves a class from (inbox add --covers ...)
OWNER_KINDS = ("hardline", "roadblock")   # roadblock: one yes/no (G15.46); owner, 2026-11-01: "zero owner steps, zero inbox" - only a HARD LINE reaches him


def ledger_file():
    return INBOX.parent / "agent-ledger.jsonl"


PLATFORMS = ("windows", "linux", "macos")
#: a program that exists on one system only (G11.45): a command using it fails elsewhere and "opens a file" instead of doing work
ONE_SYSTEM = re.compile(r"(?i)(?:^|[\s;&|(])(?:notepad(?:\+\+)?|explorer|start|cmd|powershell|pwsh|xdg-open|open|osascript)(?:\.exe)?(?=$|[\s;&|)])")
ONE_SYSTEM_PATH = re.compile(r"(?i)(?:^|[\s\"'])(?:[a-z]:[\\/]|/home/|/users/)")
#: text inside quotes is an argument (a title, a reason), never a program to run
QUOTED = re.compile(r"\"[^\"]*\"|'[^']*'")


def system_name(plat=None):
    plat = plat or sys.platform
    return "windows" if plat.startswith("win") else "macos" if plat == "darwin" else "linux"


def one_system_problem(command, platform=""):
    """-> why `command` may not be filed (it names a program of one system and no --platform was given), or ''."""
    if platform or not str(command or "").strip():
        return ""
    command = str(command)
    m = ONE_SYSTEM.search(QUOTED.sub('""', command)) or ONE_SYSTEM_PATH.search(command)
    if not m:
        return ""
    word = m.group(0).strip(" ;&|(\"'")
    return (f"COMMAND uses {word!r}, which exists on one system only, so approving it would fail on the others (or only open a file "
            "and do no work). Put the work in a fieldkit command, so the command does the job; if it truly is for one system, "
            "add --platform windows|linux|macos.")


READ_ONLY = re.compile(r"^\s*(?:fieldkit|fk)\s+(?:zero\s+(?:check|rollcall)|status|show|list)\b[^;&|]*$", re.I)


def read_only_problem(command):
    """-> why `command` may not be the approved action (it only reads status, so pressing A changes nothing), or ''.
    Inbox 481 (2026-12-14): the owner approved giving a job GitHub access and got `fieldkit zero check`, a roll call."""
    if not READ_ONLY.match(str(command or "")):
        return ""
    return (f"COMMAND {str(command).strip()!r} only reads status, so approving it would not do what the owner approves. "
            "Put the approved action in the command (the fieldkit command that does the work), or file it without a COMMAND "
            "if an agent acts on the answer.")


#: a command that opens the review again: run from the review it would read the keyboard a second time and crash
#: (inbox 511, 2026-12-15: `fk review` as the command, then `a` ended in EOFError). One segment of a command line.
REVIEW_AGAIN = re.compile(r"^\s*(?:python\d*(?:\.exe)?\s+-m\s+)?(?:\S*[\\/])?(?:fieldkit|fk)(?:\.exe)?\s+"
                          r"(?:review|ideas\s+review|inbox(?:\s+(?:review|show)\b.*)?)\s*$", re.I)
ROW_COMMAND = re.compile(r"(?:^|[;&|]\s*)(?:\S*[\\/])?(?:fieldkit|fk)(?:\.exe)?\s+(?:plan\s+row|row)\s+([A-Z]{1,3}\d+(?:\.\d+)*[a-z]?)\b",
                         re.I | re.M)


def review_again_problem(command):
    """-> why `command` may not be filed (it runs the review inside the review), or ''."""
    for seg in re.split(r"[;&|]+", str(command or "")):
        if REVIEW_AGAIN.match(seg):
            return (f"COMMAND {seg.strip()!r} opens the review, and the review runs an approved command inside itself: "
                    "two screens would read one keyboard and crash. File the action the owner approves (the command "
                    "that does the work), or no COMMAND if the owner only reads.")
    return ""


def plan_row_problem(command, root=None):
    """-> why `command` may not be filed (`fieldkit plan row ID` names a row that is in neither the plan nor docs/plan/rows:
    inbox 513 filed `fieldkit plan row G13.3`, which exits 1 "no row"), or ''."""
    ids = [m.group(1) for m in ROW_COMMAND.finditer(str(command or ""))]
    if not ids:
        return ""
    try:
        from .. import plan, planclose, planrows
        known = set(plan.items(planrows.plan_text(plan.PLAN, root or plan.ROOT))) | set(planrows.load(root or plan.ROOT))
        known |= planclose.closed_ids(root or plan.ROOT)
    except Exception:  # noqa: BLE001 - the plan is a check, never a stop
        return ""
    missing = [i for i in ids if i not in known]
    return (f"COMMAND names plan row {', '.join(missing)}, which is not in the plan or in docs/plan/rows, so the command "
            "would fail with 'no row'. Use a row id that exists (fk rows lists them).") if missing else ""


REPO_FLAG = re.compile(r"(?:--repo|-R)[ =]+([\w.-]+/[\w.-]+)")


def _repo_state(slug):
    """-> "own", "found", "missing" or "unknown" (G17.80: inbox 648 named a repository that answers 404)."""
    try:
        out = fkproc.run(["git", "remote", "-v"], capture_output=True, text=True).stdout
        if re.search(r"github\.com[:/]" + re.escape(slug) + r"(?:\.git)?\s", out, re.I):
            return "own"
        r = fkproc.run(["gh", "api", "repos/" + slug, "--jq", ".id"], capture_output=True, text=True)
        if r.returncode == 0:
            return "found"
        return "missing" if "404" in (r.stderr + r.stdout) else "unknown"
    except Exception:  # noqa: BLE001 - no network or no gh: a check, never a stop
        return "unknown"


def repo_problem(command, state=None):
    """-> why `command` may not be filed (a `--repo OWNER/NAME` that is not this project's remote and answers 404), or ''."""
    for slug in dict.fromkeys(REPO_FLAG.findall(str(command or ""))):
        if (state or _repo_state)(slug) == "missing":
            return (f"COMMAND names repository {slug}, which does not exist on GitHub (404), so approving it could only "
                    "fail. Use this project's own remote (git remote -v) and file it again.")
    return ""


def command_unknown(command):
    """-> '' or what is wrong with the fieldkit commands in `command` (every verb, sub-verb and flag is looked up in the
    live command tree, fieldkit/core/cmdtree.json). A command that does not exist must never reach the owner."""
    try:
        from ..core import cmdtree
        return "; ".join(cmdtree.describe(f) for f in cmdtree.check(command or ""))
    except Exception:  # noqa: BLE001  the tree is a check, never a stop
        return ""


def _by_mandate(item):
    """An owner item a signed mandate's inbox door covers is APPROVED BY MANDATE at once and becomes a job for Zero
    (fieldkit/mandate/inboxauto.py, owner 2026-12-11). Never breaks the filing: any doubt leaves the item open."""
    try:
        from ..mandate import inboxauto
        return inboxauto.apply(item)
    except Exception:  # noqa: BLE001 - fail closed: the item simply waits for the review
        return item


def mark_mandate(n, info):
    """Record a mandate's approval on owner item n (it stays open until Zero has done it: `done` closes it)."""
    for p in sorted(INBOX.glob(f"{int(n):04d}-*.json")):
        it = json.loads(p.read_text(encoding="utf-8"))
        it.update(mandate_approved=info)
        p.write_text(json.dumps(it, indent=1, ensure_ascii=False), encoding="utf-8")
        _refresh()
        return it
    return None


#: words a person new to computers, or reading in a second language, cannot know (owner, 2026-12-11: "Recommended: let
#: it warn instead of refuse" on item 433 made sense to nobody, not even translated). Checked on the words the owner
#: reads first: the title (the question), `what`, and every option.
PLAIN_BANNED = ((r"(?i)\b(?:on|to|into|from|off) main\b|\bmain branch\b", "main"),
                (r"(?i)\bpush(?:es|ed|ing)?\b", "push"), (r"\bCI\b", "CI"), (r"(?i)\bflaky\b", "flaky"),
                (r"(?i)\bmandate\b", "mandate"), (r"(?i)\bmerg(?:e|es|ed|ing)\b", "merge"),
                (r"\bPRs?\b|(?i:\bpull request)", "PR"), (r"(?i)\bbranch(?:es)?\b", "branch"),
                (r"(?i)\bcommit(?:s|ted)?\b", "commit"), (r"(?i)\brepos?\b", "repo"),
                (r"(?i)\bhooks?\b", "hook"), (r"(?i)\bgates?\b", "gate"), (r"(?i)\blease\b", "lease"),
                (r"(?i)\bledger\b", "ledger"), (r"(?i)\bworktree", "worktree"), (r"(?i)\brebase", "rebase"),
                (r"(?i)\bcmdtree\b", "cmdtree"), (r"(?i)\brouter\b", "router"), (r"(?i)\be2e\b", "e2e"),
                (r"(?i)\bregex", "regex"), (r"(?i)\bstderr|stdout\b", "stdout"),
                (r"\b(?:fix|feat|chore)/[\w.-]+", "a branch name"), (r"\b[A-Z]{1,2}\d+[a-z]?(?:\.\d+)?\b", "a plan code"))
#: the longest sentence the owner is shown in a decision (a person with ADHD, or reading in a second language)
PLAIN_WORDS = 20


def plain_problems(text):
    """-> what makes `text` hard to read for a lay person: banned words, sentences over PLAIN_WORDS words. [] = plain."""
    text = " ".join(str(text or "").split())
    out = [f"'{name}' is a word a lay person cannot know" for pattern, name in PLAIN_BANNED if re.search(pattern, text)]
    for sentence in re.split(r"(?<=[.;!?]) +", text):
        if len(sentence.split()) > PLAIN_WORDS:
            out.append(f"a sentence of {len(sentence.split())} words (at most {PLAIN_WORDS}): {sentence[:60]}...")
    return out


def parse_options(specs, recommended=""):
    """'LABEL|RESULT' strings -> [{"key": "1", "label", "result", "recommended"}]. Keys are 1, 2, 3 ... in order.
    `recommended`: the key of the option Enter picks (default: the first). -> (options, problem or "")."""
    out = []
    for k, spec in enumerate(specs or (), 1):
        label, _, result = str(spec).partition("|")
        if not label.strip() or not result.strip():
            return [], f"option {k} needs 'WHAT YOU CHOOSE|WHAT THEN HAPPENS', got {spec!r}"
        out.append({"key": str(k), "label": " ".join(label.split()), "result": " ".join(result.split()),
                    "recommended": False})
    if not out:
        return [], ""
    if len(out) < 2 or len(out) > 9:
        return [], f"a decision has 2 to 9 options, got {len(out)}"
    pick = str(recommended or "1")
    if pick not in {o["key"] for o in out}:
        return [], f"--recommended {pick} is not one of the options 1-{len(out)}"
    for o in out:
        o["recommended"] = o["key"] == pick
    return out, ""


def option_answer(it, words):
    """The owner typed an option's key (or chose it on the screen) -> that option's words; anything else unchanged."""
    for o in it.get("options") or ():
        if str(words or "").strip() == o["key"]:
            return f"{o['key']}: {o['label']}"
    return words


def recommended(it):
    return next((o for o in it.get("options") or () if o.get("recommended")), None)


def _plan_row_ids(root):
    """-> every row id the plan knows: its row files, its closed plans and the rows of the old tables."""
    from .. import planclose, planrows
    ids = set(planrows.load(root)) | planclose.closed_ids(root or planrows.ROOT)
    for rel in planrows.PLANS:
        ids |= set(planrows.table_rows(planrows.plan_text(rel, root)))
    return ids


def command_problem(command, root=None):
    """G15.31 -> why an item's COMMAND cannot work (not in the command tree, a plan row that does not exist, the
    review itself), else "". Checked before filing so the owner is never shown a command that fails."""
    cmd = str(command or "").strip()
    if not cmd:
        return ""
    m = re.match(r"^(fieldkit|fk)\s+(.*)$", cmd)
    if not m:
        return ""
    rest = m.group(2).split()
    if rest[:1] == ["review"]:
        return "the command is the review itself: the review never runs the review (it needs a person at the keyboard)"
    try:
        import shlex
        from .. import planrows
        from ..core import cmdtree
        from ..gdocs import checks
        words = checks._tokens(cmd)[1:]
        if m.group(1) == "fk":                 # a short name is read the way the launcher reads it, never as a verb
            full = cmdtree.fk_argv(words)
            if full is None and not cmdtree.fk_page(words[0]):
                return f"the command does not exist: fk has no short name '{words[0]}' (fk help lists them)"
            words = full or []
        if words:
            bad = checks.check_command("fieldkit " + shlex.join(words))
            if bad:
                return f"the command does not exist in the command tree: {bad}"
            needs = cmdtree.args_check(words)
            if needs:
                return "the command is not complete: " + "; ".join(needs)
            rest = words
        if rest[:2] == ["plan", "row"] and len(rest) > 2 and planrows.ID.match(rest[2]):
            if rest[2] not in _plan_row_ids(root):
                return f"the plan has no row {rest[2]}"
    except Exception:          # a broken checker never blocks filing
        return ""
    return ""

#: fixture texts the tests file; one reaching the owner's real inbox is a test leak (item 601, 2026-12-19)
TEST_TITLES = ("reboot the laptop",)
REAL_INBOX = INBOX


def auto_story(title, why):
    """THE STORY from the job the agent runs in (FIELDKIT_JOB_DIR, set by the harness); "" when no job is known.
    Only facts the harness holds: the job id, the item's own title and why. The agent adds the rest with --story."""
    d = os.environ.get("FIELDKIT_JOB_DIR")
    if not d:
        return ""
    job = Path(d)
    job = job.parent if job.name == "work" else job
    return (f"Filed by an agent working in job {job.name} (folder state/jobs/{job.name}). It was doing this job when it hit: {title}. "
            f"What it reported: {' '.join(str(why).split())}. What it already tried and the job's own title: "
            f"not stated by the filer (not verified); the job folder holds its brief and log.")


def leak_reason(title, why):
    """-> why this call must not touch the owner's REAL inbox, or "". A pytest run, or a known fixture text, writing to
    the real state fails closed: tests and screenshot renders use a temporary inbox (FIELDKIT_ALLOW_REAL_INBOX=1 is for
    the owner's own check)."""
    if INBOX != REAL_INBOX or os.environ.get("FIELDKIT_ALLOW_REAL_INBOX") == "1":
        return ""
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return "a test is running and the inbox is the owner's real one"
    if " ".join(str(title).lower().split()) in TEST_TITLES:
        return "the text is a known test fixture (it reached the real inbox as item 601)"
    return ""


PLACE_WORD = re.compile(r"(?<![./\\\w])settings?\b(?![./\\]\w)", re.I)   # the word, not a file such as .claude/settings.json
PLACE_GIVEN = re.compile(r"https?://\S+|ms-settings:\S+|\bsettings?\s*(>|->|\u203a|\u2192)\s*\S+", re.I)
OWNER_TEST = re.compile(r"\b(test|try|tester)\b", re.I)
FK_CMD = re.compile(r"^\s*(?:fk|fieldkit|python -m fieldkit)\s+(.+?)\s*$")


def place_problem(*texts):
    """-> why an owner item that names "settings" gives no place, or "". The reader needs the direct link (for example
    https://github.com/settings/emails) or the exact Windows path (Settings > Privacy > General), and each tick's
    exact label (G17.10; owner 2026-12-19: "two ticks in GitHub settings" sent an autistic reader into nested menus)."""
    text = " ".join(str(t or "") for t in texts)
    if PLACE_WORD.search(text) and not PLACE_GIVEN.search(text):
        return ("the text names 'settings' but gives no place: add the direct link (for example "
                "https://github.com/settings/emails) or the exact path (Settings > Privacy > General), "
                "and the exact label of each tick, word for word")
    return ""


def tested_file():
    return INBOX.parent / "tester-passed.jsonl"


def mark_tested(command):
    """Record that `fk tester-path` ran COMMAND from an empty HOME and its output left no open question."""
    f = tested_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    with open(f, "a", encoding="utf-8") as h:
        h.write(json.dumps({"command": " ".join(str(command).split()), "at": time.strftime("%Y-%m-%d %H:%M:%S")}) + "\n")


def untested_problem(title, what, command):
    """-> why a test sent to the owner has not passed the tester path, or "" (G17.10: Zero sends no test before it
    passes). Only an owner item that is a test (title or what says test/try) and whose COMMAND is an fk command."""
    m = FK_CMD.match(str(command or ""))
    if not m or not OWNER_TEST.search(f"{title} {what}"):
        return ""
    want = " ".join(m.group(1).split())
    try:
        done = {json.loads(l).get("command") for l in tested_file().read_text(encoding="utf-8").splitlines() if l.strip()}
    except (OSError, ValueError):
        done = set()
    if want in done:
        return ""
    return (f"this test for the owner has not passed the tester path yet: run `fk tester-path \"{want}\"` first "
            "(it runs the command from an empty home and checks no question is left open), then add the item again")


RULE_WORDS = r"(?i)\b(rule|limit|check|guard|gate|hook|cap|ban)s?\b"
REFUSES_LINE = r"^\s*(\d+|none|no)\b"


def refuses_problem(title, what, refuses):
    """G19.205: an item that puts a rule, limit or check to the owner counts what of theirs it will refuse."""
    if re.search(RULE_WORDS, title) and not re.search(REFUSES_LINE, str(refuses or "")):
        return ("an item for a rule, limit or check must say, counted, which existing tools and files of the owner it "
                "refuses the day it lands and what happens to them (--refuses \"3 tools: ...\" or \"none: why\")")
    return ""


def add(title, why, command="", kind="approval", files=(), plan="", what="", if_approve="", if_leave="",
        options=(), recommend="", plain=False, explain=None, **facts):
    """`options`: 'LABEL|RESULT' strings make it a decision the owner answers with one key (owner, 2026-12-11); its
    title, `what` and options must pass plain_problems, and it carries no command (the agent reads the answer).
    `plain`: check the title and `what` even without options (`fieldkit inbox add --kind hardline` does)."""
    leak = leak_reason(title, why)
    if leak:
        raise ValueError("inbox add refused: " + leak + ". Point inbox.INBOX at a temporary folder.")
    facts.update({k: v for k, v in (explain or {}).items() if k in EXPLAIN})   # a dict: "plain" and "recommend" are also add() names
    opts, bad = parse_options(options, recommend)
    if kind in OWNER_KINDS and not bad and re.search(ZERO_REASON, str(facts.get("owner_only_because") or "")):
        return _route_to_zero(title, why, command, facts)
    if not bad and kind in OWNER_KINDS:
        bad = refuses_problem(title, what, facts.get("refuses")) or place_problem(title, why, what, if_approve, if_leave, command,
                            *(o["label"] + " " + o["result"] for o in opts)) or untested_problem(title, what, command)
    if not bad and opts and command:
        bad = "a decision with options carries no COMMAND: the agent reads the owner's answer and acts"
    if not bad and (opts or (plain and kind in OWNER_KINDS)):
        found = [f"{where}: {p}" for where, text in (("title", title), ("what", what), *(
                 (f"option {o['key']}", f"{o['label']}. {o['result']}") for o in opts)) for p in plain_problems(text)]
        if found:
            bad = ("not plain words for the owner (a lay person, maybe reading in a second language): " + "; ".join(found)
                   + ". Say what changes for them, in short everyday words; technical detail goes in WHY.")
    if not bad and kind in OWNER_KINDS and not (one_system_problem(command, str(facts.get("platform") or "")) or read_only_problem(command)):                      # G15.50: no owner item without its labels and effects
        miss = [n for n, v in (("KIND", kind), ("PROJECT", facts.get("project")), ("PLAIN line", facts.get("plain")),
                               ("yes effect (approve_effect)", facts.get("approve_effect")),
                               ("no effect (leave_effect)", facts.get("leave_effect"))) if not str(v or "").strip()]
        if miss:
            bad = "an owner item needs: " + ", ".join(miss) + " (fk inbox-explain writes them)"
        elif command:
            from fieldkit import review_view
            bad = review_view.prompt_problem(command)       # a command that would stop and ask is refused
    if bad:
        return {"n": 0, "routed": "refused", "kind": kind, "title": title, "command": command, "why": bad}
    return _add(title, why, command, kind, files, plan, what, if_approve, if_leave, opts, **facts)


def _add(title, why, command="", kind="approval", files=(), plan="", what="", if_approve="", if_leave="", options=(), **facts):
    """-> the item. Only kind "hardline" (rules/CORE.md HARD LINES) becomes an owner inbox item. Every other kind
    (approval, decision, report, paused, failed, net, ...) goes to the agent ledger (state/autopilot/agent-ledger.jsonl,
    `fieldkit inbox ledger`), read by Zero and the next agent, never by the owner: 2026-11-01/02 workers, ship push,
    goal reports and the net filed items the owner never needed (4 closed by Zero 22 in one night).
    An OPEN item with the same title is the same question: it is updated (why, command, `repeats`, `last`) instead of
    a new item (2026-10-28: 49 of 103 open items were "<peer> does not answer on the cable")."""
    facts.setdefault("made_on", system_name())
    bad = one_system_problem(command, str(facts.get("platform") or ""))
    if bad:
        return {"n": 0, "routed": "refused", "kind": kind, "title": title, "command": command, "why": bad}
    bad = read_only_problem(command)
    if bad:
        return {"n": 0, "routed": "refused", "kind": kind, "title": title, "command": command, "why": bad}
    bad = review_again_problem(command) or plan_row_problem(command) or repo_problem(command)
    if bad:
        return {"n": 0, "routed": "refused", "kind": kind, "title": title, "command": command, "why": bad}
    bad = command_unknown(command)
    if bad:
        return {"n": 0, "routed": "refused", "kind": kind, "title": title, "command": command,
                "why": "COMMAND names a fieldkit command that does not exist (P9, fieldkit cmd check): " + bad}
    if kind not in OWNER_KINDS:
        row = {"n": 0, "routed": "ledger", "kind": kind, "title": title, "why": why, "command": command,
               "files": list(files), "added": time.strftime("%Y-%m-%d %H:%M:%S"), "state": "ledger"}
        ledger_file().parent.mkdir(parents=True, exist_ok=True)
        with open(ledger_file(), "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        _refresh()
        return row
    INBOX.mkdir(parents=True, exist_ok=True)
    for p in sorted(INBOX.glob("*.json")):
        try:
            it = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if it.get("state") == "open" and it.get("title") == title:
            it.update(why=why, command=command or it.get("command", ""), repeats=int(it.get("repeats") or 1) + 1,
                      last=time.strftime("%Y-%m-%d %H:%M:%S"))
            it.update({k: v for k, v in (("plan", plan), ("what", what), ("if_approve", if_approve),
                                         ("if_leave", if_leave), ("options", list(options))) if v})
            it.update({k: str(v) for k, v in facts.items() if k in FACTS + EXPLAIN and v})
            p.write_text(json.dumps(it, indent=1, ensure_ascii=False), encoding="utf-8")
            _refresh()
            return _by_mandate(it)
    changed = " ".join(str(facts.get("changed") or "").split())
    how, old = asked_before(title)
    if how == "same" and not changed:       # an answered question is not asked twice: the asker gets the answer
        row = {"n": 0, "routed": "answered", "kind": kind, "title": title, "why": why, "command": command,
               "asked_before": answer_line(old), "added": time.strftime("%Y-%m-%d %H:%M:%S"), "state": "ledger"}
        _ledger_write(row)
        _refresh()
        return row
    if old and changed:
        why = f"Asked before ({answer_line(old)}). What changed since: {changed}. {why}"
    n = 1 + max([int(p.stem.split("-")[0]) for p in INBOX.glob("*.json") if p.stem.split("-")[0].isdigit()] or [0])
    item = {"n": n, "kind": kind, "title": title, "why": why, "command": command, "files": list(files),
            "added": time.strftime("%Y-%m-%d %H:%M:%S"), "state": "open"}
    item.update({k: v for k, v in (("plan", plan), ("what", what), ("if_approve", if_approve), ("if_leave", if_leave),
                                   ("options", list(options))) if v})
    item.update({k: str(v) for k, v in facts.items() if k in FACTS + EXPLAIN and v})
    item.update(words_for(item))                     # an owner item always carries plain words (2026-11-10)
    (INBOX / f"{n:04d}-{kind}.json").write_text(json.dumps(item, indent=1, ensure_ascii=False), encoding="utf-8")
    _refresh()
    return _by_mandate(item)


def words_for(it):
    """-> {what, if_approve, if_leave}: the item's own words, and for any it lacks, plain words built from its own fields
    (2026-11-10: 13 items showed "(no plain explanation was written for this item)" three times; the owner cannot
    decide what he cannot read). Never invented: the title, the why and the command are the item's."""
    why = " ".join(str(it.get("why") or "").split())
    cmd = str(it.get("command") or "").strip()
    what = it.get("what") or (f"{it.get('title', '')}: {why[:400]}".strip(": ") if why else str(it.get("title") or ""))
    appr = it.get("if_approve") or ("It is closed as approved. The review runs nothing"
                                     + (f"; the command to run afterwards is: {cmd}" if cmd else "") + ".")
    leave = it.get("if_leave") or "It stays open and is shown again at the next review; nothing else changes."
    return {"what": what, "if_approve": appr, "if_leave": leave}


def explain_missing(fields):
    """-> the EXPLAIN fields `fields` (a dict) lacks or fills wrongly, each with what is wrong. [] = explained."""
    out = [f"--{k.replace('_', '-')} is missing" for k in REQUIRED if not str(fields.get(k) or "").strip()]
    bad = [t for t in re.split(r"\s*,\s*", str(fields.get("touches") or "")) if t and t.lower() not in
           {x.lower() for x in TOUCHES}]
    if bad:
        out.append(f"--touches has {', '.join(bad)}; use one or more of: {', '.join(TOUCHES)} (comma between)")
    return out


def example_add():
    """ONE complete `inbox add` command with every required flag filled in, plus the allowed values (P54)."""
    return ("fieldkit inbox add \"TITLE in plain words\" \"WHY in one sentence\" --kind hardline --project Fieldkit "
            "--touches program --plain \"what this is, plain words\" --approve-effect \"what yes changes\" "
            "--drop-effect \"what f (drop) does\" --leave-effect \"what no leaves as is\" "
            "--ties-to \"what it ties you to\" --worst-case \"the worst that can happen\" "
            "--undo \"how to take it back\" --story \"why it came up\" --recommend \"yes, because ...\" "
            "--owner-only-because \"only the owner can sign this\"\n"
            f"  allowed --touches: {', '.join(TOUCHES)} (comma between); allowed --kind: hardline, roadblock")


def explained(it):
    return not explain_missing(it)


def _ledger_write(row):
    ledger_file().parent.mkdir(parents=True, exist_ok=True)
    with open(ledger_file(), "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def _route_to_zero(title, why, command, facts):
    """An item whose only reason is a missing GitHub login or a refusal by the mandate is not the owner's: Zero does it.
    One ledger row (routed "zero"); the review lists it under "Done for you"."""
    row = {"n": 0, "routed": "zero", "kind": "hardline", "title": title, "why": why, "command": command,
           "owner_only_because": str(facts.get("owner_only_because")), "added": time.strftime("%Y-%m-%d %H:%M:%S"),
           "state": "ledger", "for_zero": True}
    _ledger_write(row)
    _refresh()
    return row


#: how long a closed owner item still answers the same question (a changed fact asks again with --changed)
ANSWERED_DAYS = 30
_SMALL = frozenset("that this with from your yours have will must should needs need cannot when then than into over "
                   "each every some more most only also once owner agent agents item".split())


def _title_words(title):
    return {w for w in re.findall(r"[a-z][a-z0-9.\-]{3,}", str(title or "").lower()) if w not in _SMALL}


def _closed_owner_items(now=None):
    """Owner items closed in the last ANSWERED_DAYS days, newest first: the inbox folder and the archive beside it."""
    t, out = now or time.time(), []
    for d in (INBOX, INBOX.parent / "inbox-archive"):
        for p in sorted(d.glob("*.json")) if d.is_dir() else []:
            try:
                it = json.loads(p.read_text(encoding="utf-8"))
                when = time.mktime(time.strptime(str(it.get("done"))[:19], "%Y-%m-%d %H:%M:%S"))
            except (OSError, ValueError, AttributeError):
                continue
            if it.get("state") == "done" and it.get("kind") in OWNER_KINDS and 0 <= t - when <= ANSWERED_DAYS * 86400:
                out.append((when, it))
    return [it for _, it in sorted(out, key=lambda x: -x[0])]


def asked_before(title, now=None):
    """-> ("same", item): an owner item closed in the last ANSWERED_DAYS days under this very title;
    ("similar", item): one whose title shares 3 or more content words covering 60% of the shorter title;
    ("", None) otherwise. `_add` refuses only "same" (a program that files items cannot say what changed);
    `fieldkit inbox add` also stops on "similar", because an agent that types can. Measured on the real inbox, 2026-12-22: of 267 owner items 7 repeated a closed title and
    23 resembled one (the Google account for Antigravity: six items, answered each time)."""
    key, mine, like = " ".join(str(title or "").split()).casefold(), _title_words(title), None
    for it in _closed_owner_items(now):
        if " ".join(str(it.get("title") or "").split()).casefold() == key:
            return "same", it
        both = mine & _title_words(it.get("title"))
        if like is None and len(both) >= 3 and len(both) >= 0.6 * min(len(mine), len(_title_words(it.get("title")))):
            like = it
    return ("similar", like) if like else ("", None)


def answer_line(old):
    """One line: what the owner said to an earlier item, for the agent that asks again."""
    said = "yes" if old.get("approved") else "no" if old.get("approved") is False else "closed"
    note = " ".join(str(old.get("note") or old.get("answer") or "").split())
    return f"item {old.get('n')}, {said} on {str(old.get('done'))[:10]}" + (f": {note}" if note else "")


def done_for_you():
    """-> the ledger rows that went to Zero instead of the owner (shown under "Done for you")."""
    rows = []
    if ledger_file().is_file():
        for line in ledger_file().read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("routed") == "zero":
                rows.append(r)
    return rows


def ask_explain(it):
    """An open item without the block: ONE ledger line asks Zero to explain it (never twice). Never breaks a render."""
    try:
        if it.get("state") != "open" or explained(it) or it.get("explain_asked"):
            return
        for p in INBOX.glob(f"{int(it['n']):04d}-*.json"):
            cur = json.loads(p.read_text(encoding="utf-8"))
            if cur.get("explain_asked"):
                return
            _ledger_write({"n": 0, "routed": "ledger", "kind": "explain", "state": "ledger",
                           "title": f"Explain owner item {cur['n']} in plain words",
                           "why": f"Item {cur['n']} ({cur.get('title')}) has no plain explanation. Fill it: "
                                  f"fk inbox explain {cur['n']} --project P --touches T --plain W --approve-effect W "
                                  f"--drop-effect W --leave-effect W --ties-to W --worst-case W --undo W --story W --recommend W --owner-only-because W",
                           "command": f"fieldkit inbox explain {cur['n']}", "added": time.strftime("%Y-%m-%d %H:%M:%S")})
            cur["explain_asked"] = time.strftime("%Y-%m-%d %H:%M:%S")
            p.write_text(json.dumps(cur, indent=1, ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def explain(n, **fields):
    """Zero fills the plain-words block of OPEN item n. -> (item, "") or (None, what is wrong). Only these fields change."""
    for p in sorted(INBOX.glob(f"{int(n):04d}-*.json")):
        it = json.loads(p.read_text(encoding="utf-8"))
        if it.get("state") != "open":
            return None, f"item {n} is not open"
        it.update({k: " ".join(str(v).split()) for k, v in fields.items() if k in EXPLAIN and v})
        bad = explain_missing(it)
        if bad:
            return None, "; ".join(bad)
        p.write_text(json.dumps(it, indent=1, ensure_ascii=False), encoding="utf-8")
        _refresh()
        return it, ""
    return None, f"no inbox item {n}"


def explain_block(it):
    """The block shown FIRST for an item: what it is about, what it touches, both effects, Zero's advice."""
    out = ["WHAT THIS IS ABOUT"]
    if not explained(it):
        return out + ["  Not explained yet.", "  Zero was asked to explain it in plain words; ask Zero again if it stays so.", ""]
    for label, key in (("Project", "project"), ("Touches", "touches"), ("In plain words", "plain"),
                       ("If you press a (approve)", "approve_effect"), ("If you press f (drop)", "drop_effect"),
                       ("If you do nothing", "leave_effect"), ("Does it tie you to anything", "ties_to"),
                       ("Worst case", "worst_case"), ("Can it be undone", "undo"), ("The story", "story"),
                       ("Zero advises", "recommend"), ("Only you can, because", "owner_only_because"),
                       ("Pros", "pros"), ("Cons", "cons")):
        if it.get(key):
            out += _wrap(f"{label}: {it[key]}", "  ", "    ")
    return out + [""]


def migrate_legacy():
    """Open owner-inbox items of a kind that no longer reaches the owner (only OWNER_KINDS do, since 2026-11-01) move
    to the agent ledger, where Zero handles them; the file keeps them as state "moved". 2026-11-10: 13 items from
    10-31/11-01 (build failures, rate-limit pauses, a goal report, refused pushes) still sat in the owner's review.
    -> the items moved. Idempotent."""
    moved = []
    for p in sorted(INBOX.glob("*.json")) if INBOX.is_dir() else []:
        try:
            it = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if it.get("state") != "open" or it.get("kind") in OWNER_KINDS:
            continue
        row = dict(it, routed="ledger", state="ledger", moved_from=f"owner inbox #{it.get('n')}",
                   moved=time.strftime("%Y-%m-%d %H:%M:%S"))
        ledger_file().parent.mkdir(parents=True, exist_ok=True)
        with open(ledger_file(), "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        it.update(state="moved", note="moved to the agent ledger: its kind does not reach the owner")
        p.write_text(json.dumps(it, indent=1, ensure_ascii=False), encoding="utf-8")
        moved.append(it)
    if moved:
        _refresh()
    return moved


def items(state="open"):
    out = []
    for p in sorted(INBOX.glob("*.json")) if INBOX.is_dir() else []:
        try:
            it = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if state in (None, it.get("state")):
            out.append(it)
    return out


def keep_approved(n, answer="", needs_terminal=False, not_run=""):
    """The owner said yes: the item stays OPEN, marked approved; only `done` closes it. `needs_terminal`: its command
    asked questions when it ran, so it stays the owner's (review.owner_hand); else an agent does it. `not_run`: why the
    review did not start the command; kept on the item, so `fieldkit inbox show N --json` answers "I said yes and
    nothing happened" (2026-12-25: a session read `state: open` and told the owner the yes was lost)."""
    for p in sorted(INBOX.glob(f"{int(n):04d}-*.json")):
        it = json.loads(p.read_text(encoding="utf-8"))
        it.update(approved=True, answer=answer, approved_at=time.strftime("%Y-%m-%d %H:%M:%S"))
        if needs_terminal:
            it["needs_terminal"] = True
        if not_run:
            it["not_run"] = not_run
        p.write_text(json.dumps(it, indent=1, ensure_ascii=False), encoding="utf-8")
        _refresh()
        return it
    return None


def check_words(check, nt=os.name == "nt"):
    """-> the check as a list of words. On Windows shlex keeps the quotes around a quoted word, so a program path in
    quotes was never found and every such check said "could not run" (found by the push gate, 2026-12-25)."""
    import shlex
    words = shlex.split(str(check), posix=not nt)
    return [w[1:-1] if nt and in_quotes(w) else w for w in words]


def in_quotes(word):
    return len(word) > 1 and word[0] == word[-1] and word[0] in "\"'"


def check_problem(check, run=None):
    """An item may name a CHECK: a command that reads the result (a registry value, a service). '' when it exits 0 or
    there is none; else what is still missing. A check that cannot start is a finding, never a pass (G19.138)."""
    if not str(check or "").strip():
        return ""
    try:
        r = (run or fkproc.run)(check_words(check), capture_output=True, text=True, moving=True)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return f"the check `{check}` could not run ({e})"
    return "" if r.returncode == 0 else f"the check `{check}` answered exit {r.returncode}: {(r.stdout or r.stderr or '').strip()[:200]}"


def done(n, note="", approved=None, answer="", exit_code=0):
    """Close item n. A command that failed (exit_code not 0) never closes it: it stays open, says what failed
    and what to do next (owner idea I-124)."""
    for p in INBOX.glob(f"{int(n):04d}-*.json"):
        it = json.loads(p.read_text(encoding="utf-8"))
        if exit_code:
            it.update(state="open", failed=f"its command failed (exit {exit_code}) at {time.strftime('%Y-%m-%d %H:%M:%S')}",
                      next_step=f"fix the cause, run the command again, then `fk inbox done {int(n)}`")
            p.write_text(json.dumps(it, indent=1, ensure_ascii=False), encoding="utf-8")
            _refresh()
            return it
        unmet = check_problem(it.get("check"))
        if unmet:                                     # G19.138: a window that only opened is not the answer
            it.update(state="open", failed=f"its check does not pass yet at {time.strftime('%Y-%m-%d %H:%M:%S')}: {unmet}",
                      next_step=f"finish what the command opened, then `fk inbox done {int(n)}`")
            p.write_text(json.dumps(it, indent=1, ensure_ascii=False), encoding="utf-8")
            _refresh()
            return it
        it.update(state="done", done=time.strftime("%Y-%m-%d %H:%M:%S"), note=note)
        if approved is not None:
            it.update(approved=bool(approved), answer=answer)
        p.write_text(json.dumps(it, indent=1, ensure_ascii=False), encoding="utf-8")
        _refresh()
        return it
    raise KeyError(f"no inbox item {n}")


#: words an agent writes into an item that a person new to Fieldkit cannot know
JARGON = ((r"\bmandate\b", "mandate = your signed permission file for what agents may do alone"),
          (r"\bP\d+\b", "P and a number = a numbered job in the work plan"),
          (r"\bPR \d+\b|\bpull request\b", "PR = a proposed code change on GitHub"),
          (r"\bUAC\b", "UAC = the Windows 'allow this app?' box"),
          (r"\bgh\b", "gh = GitHub's command-line program"),
          (r"\bCI\b", "CI = the automatic tests on GitHub"),
          (r"\bDACL\b", "DACL = who may open a file"),
          (r"\bconhost\b", "conhost = the Windows console window"),
          (r"\bEC\b", "EC = the laptop's hardware controller"),
          (r"(?i)\bcompile mode\b", "Compile mode = fan setting, builds"))
#: words that mean a hand or an eye must be at the machine itself
AT_LAPTOP = (r"(?i)\bUAC\b|\belevat|\bas admin|\breboot|\brestart the (?:laptop|computer|pc)\b|\bunplug|\bplug (?:it|the|in)\b"
             r"|\bat the (?:laptop|keyboard|machine)\b|\bBIOS\b|\bphysical|\bfingerprint\b|\bsecurity key\b")
KINDS = {"hardline": "only you may do this", "roadblock": "a yes/no on something that slows the work"}


def _width():
    return max(40, min(shutil.get_terminal_size((80, 24)).columns, 80) - 1)


def _wrap(text, first="  ", rest=None):
    return textwrap.wrap(" ".join(str(text).split()), _width(), initial_indent=first,
                         subsequent_indent=first if rest is None else rest, break_long_words=False,
                         break_on_hyphens=False) or [first.rstrip()]


def _paragraphs(text, words):
    """-> the text as paragraphs of whole sentences, each at most `words` words (a longer sentence stands alone)."""
    out = []
    for sentence in re.split(r"(?<=[.;]) +", " ".join(str(text).split())):
        if out and len(out[-1].split()) + len(sentence.split()) <= words:
            out[-1] += " " + sentence
        elif sentence:
            out.append(sentence)
    return out


def _summary(text, words=45):
    first = (_paragraphs(text, words) or [""])[0].split()
    return " ".join(first[:words]) + (" ..." if len(first) > words else "")


def at_laptop(it):
    """True when the owner must be at the machine: the item says so (at_laptop), else its words do."""
    if "at_laptop" in it:
        return bool(it["at_laptop"])
    return bool(re.search(AT_LAPTOP, " ".join(str(it.get(k) or "") for k in ("title", "why", "what", "command"))))


TABLE = Path(__file__).with_name("inbox_words.yaml")


def _words():
    from fieldkit.core import uilang
    return uilang.words(TABLE)


def _w(key, **blanks):
    """One word of the inbox screens (inbox_words.yaml, G17.50) in the person's language; English in a pipe or a job. The
    table is parsed once per process, not once a word (a card says about 20 of them)."""
    from fieldkit.core import uilang
    return uilang.say(TABLE, key, uilang.screen(), **blanks)


def steps(it, here=False):
    """-> the plain steps for one item, from what the item has. `here`: read inside the index, where keys act."""
    out = [_w("go_laptop")] if at_laptop(it) else []
    out.append(_w("read_why"))
    from .. import review
    if here:
        if review.left_to_owner(it):
            out.append(_w("here_own"))
        elif it.get("command"):
            out.append(_w("here_cmd"))
        else:
            out.append(_w("here_answer"))
        return out + [_w("here_leave")]
    if review.left_to_owner(it):
        out.append(_w("own"))
        out.append(_w("own_done", n=it["n"]))
    elif it.get("command"):
        out.append(_w("cmd", n=it["n"]))
    else:
        out.append(_w("answer", n=it["n"]))
    out.append(_w("skip"))
    return out


def project_of(it):
    """The project an item belongs to; an item filed before projects were named is Fieldkit's."""
    return str(it.get("project") or "Fieldkit").strip() or "Fieldkit"


def for_project(its, name):
    """Only the items of one project (G15.50: 20 projects x 50 jobs); the name is matched without case."""
    want = str(name).strip().lower()
    return [i for i in its if project_of(i).lower() == want]


def lines(its):
    """The list: one short paragraph per item. The command and the rest are one item at a time (detail).

    Owner, 2026-12-01: the old output was "just a wall of text"; one line each was too little. A person and a small
    model read paragraphs of up to about 60 words."""
    if not its:
        return [_w("empty")]
    out = [_w("count", n=len(its))]
    groups = len({project_of(i).lower() for i in its}) > 1   # G15.50: grouped by project when there is more than one
    head = None
    its = sorted(its, key=lambda i: (project_of(i).lower(), i["n"])) if groups else its
    for it in its:
        if groups and project_of(it).lower() != head:
            head = project_of(it).lower()
            n = sum(1 for i in its if project_of(i).lower() == head)
            out += [f"== {project_of(it)} ({n}) ==  fk inbox list --project \"{project_of(it)}\"", ""]
        again = f"  (x{it['repeats']}, last {it.get('last')})" if int(it.get("repeats") or 1) > 1 else ""
        mark = _w("laptop_tag") if at_laptop(it) else ""
        if it.get("approved") and it.get("state") == "open":
            mark = _w("approved_tag") + mark
        out += _wrap(mark + it["title"] + again, f"[{it['n']}] ", "      ")
        kind = "DECIDE" if it.get("options") else "JOB"       # G15.50: kind, project, date on their own line
        out += [f"      {kind:<6} {project_of(it)[:16]:<16} {str(it.get('added') or '')[:10]}"]
        out += _wrap(_summary(it["why"]), "      ") + [""]
    out += [_w("read_one"), f"  fk inbox show {its[0]['n']}"]
    done = done_for_you()
    if done:
        out += ["", _w("done_for_you", n=len(done))]
        for r in done[-5:]:
            out += _wrap(r["title"], "  - ", "    ")
    return out


def choice_keys(it, here=False):
    """The one line that says how to answer a decision: the keys, and what Enter picks."""
    keys = " or ".join(o["key"] for o in it["options"])
    rec = recommended(it)
    if here:
        return _w("press_keys", keys=keys) + (_w("enter_rec", pick=rec["key"]) if rec else "")
    return _w("answer_run", n=it["n"], keys=keys)


def decision(it, here=False, show_keys=True):
    """A decision with options (owner, 2026-12-11): the question, then one numbered choice per option with what then
    happens, the recommended one marked, and the keys once. The agent's technical WHY comes last, for the curious."""
    ask_explain(it)
    out = [*explain_block(it), *_wrap(it["title"], ""), ""]
    if it.get("what") and not str(it["what"]).startswith(str(it["title"])):   # words_for's default repeats the title
        out += _wrap(it["what"], "") + [""]
    for o in it["options"]:
        out += _wrap(o["label"] + ("  " + _w("recommended") if o.get("recommended") else ""), f"  {o['key']}  ", "     ")
        out += _wrap(o["result"], "     ") + [""]
    if show_keys:
        out.append(choice_keys(it, here))
    if here:
        out += [_w("later_drop")]
    out += ["", _w("more_detail", n=it["n"])]
    for paragraph in _paragraphs(it["why"], 60):
        out += _wrap(paragraph)
    return out


ADMIN = re.compile(r"auditpol|Administrator|elevat|wevtutil sl|bcdedit|powercfg /", re.I)


def how_to_run(it, here, by_owner):
    """Where the command goes, step by step (owner 2026-12-14: "copy this line, copy and do what with it? Where do I
    paste it?"). A command the review runs says so and asks for no copy; one the owner runs gets every click."""
    cmd = it.get("command")
    if not cmd:
        return [_w("nothing_copy"), _w("by_hand")]
    if not by_owner:
        key = _w("press_a_now") if here else _w("run_then_a", n=it["n"])
        return [_w("nothing_copy"), *_wrap(_w("runs_for_you", how=key), "  ", "  "), "", cmd]
    if sys.platform == "win32":
        admin = bool(ADMIN.search(f"{it.get('title')} {it.get('why')} {cmd}"))
        open_it = _w("open_admin" if admin else "open_ps")
        paste = _w("paste_win")
    else:
        open_it = _w("open_term")
        paste = _w("paste_linux")
    steps = [open_it, _w("copy_line"), paste, _w("back_d") if here else _w("then_run", n=it["n"])]
    rows = [_w("copy_run")]
    for k, step in enumerate(steps, 1):
        rows += _wrap(step, f"  {k}. ", "     ")
    return rows + ["", cmd]


def detail(it, here=False):
    """One item, in parts with a blank line between them; the command is alone and unwrapped, so it pastes whole."""
    if it.get("options"):
        return decision(it, here)
    ask_explain(it)
    out = [*explain_block(it), _w("item", n=it["n"]) + (_w("at_laptop") if at_laptop(it) else ""), *_wrap(it["title"]), "",
           _w("why_needs", kind=_w("kind_" + it["kind"]) if "kind_" + it["kind"] in _words().get("en", {}) else it["kind"])]
    for paragraph in _paragraphs(it["why"], 60):
        out += _wrap(paragraph) + [""]
    out += [_w("what_to_do")]
    for k, step in enumerate(steps(it, here), 1):
        out += _wrap(step, f"  {k}. ", "     ")
    from .. import review
    done_it = _w("closed_cmd" if it.get("command") else "closed_plain")
    if review.held(it):
        done_it = _w("stays_open", n=it["n"])
    own = str(it.get("if_approve") or "")
    own = "" if "The review runs nothing" in own or review.held(it) else own   # the stored default: a typed `a` does run the command
    out += ["", _w("if_do"), *_wrap(own or done_it),
            "", _w("if_skip"), *_wrap(it.get("if_leave") or _w("leave_default")), ""]
    if here:
        out += [_w("if_forget"), *_wrap(_w("forget_text")), ""]
    out += how_to_run(it, here, review.held(it))
    text = f"{it['title']} {it['why']} {it.get('command') or ''}"
    words = [meaning for pattern, meaning in JARGON if re.search(pattern, text)]
    if words:
        out += ["", _w("words_head")] + [row for meaning in words for row in _wrap(meaning)]
    return out + ["", _w("when_done"), _w("press_d") if here else f"  fk inbox done {it['n']}"]


def _git(repo, *a):
    return fkproc.run(["git", "-C", str(repo), *a], capture_output=True, text=True)


def publish_plan(repo, release=None, notes=None, assets=()):
    """What would leave this machine -> {lines, blockers}."""
    repo = Path(repo)
    lines_, blockers = [], []
    br = _git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    rng, new = push_range(repo)
    ahead = _git(repo, "log", "--oneline", rng).stdout.strip().splitlines()
    lines_.append(f"repository {repo} branch {br}: {len(ahead)} commit(s) to push"
                  + (f" (a NEW branch: compared with {rng.split('..')[0]})" if new else ""))
    lines_ += [f"    {c}" for c in ahead[:20]]
    if _git(repo, "status", "--porcelain", "--untracked-files=no").stdout.strip():
        blockers.append("uncommitted changes: commit or set them aside first")
    if release:
        lines_.append(f"release {release}: notes {notes}, assets: {', '.join(Path(a).name for a in assets) or 'none'}")
        for a in assets:
            if not Path(a).is_file():
                blockers.append(f"asset missing: {a}")
        if notes and not Path(notes).is_file():
            blockers.append(f"release notes missing: {notes}")
        blockers += sums_blockers(assets)
    if new and br in ("main", "master", "HEAD"):
        blockers.append(f"{br} has no upstream: publish pushes branches, never a new main")
    return {"lines": lines_, "blockers": blockers, "branch": br, "ahead": ahead, "range": rng, "new": new}


def push_range(repo):
    """-> (git range of the commits that would leave, is_new_branch). A branch never pushed has no upstream
    (2026-10-22: publish refused all three of the day's new branches): it is compared with origin's default branch."""
    if _git(repo, "rev-parse", "--abbrev-ref", "@{u}").returncode == 0:
        return "@{u}..HEAD", False
    head = _git(repo, "symbolic-ref", "--short", "refs/remotes/origin/HEAD").stdout.strip() or "origin/main"
    return f"{head}..HEAD", True


def _sha256(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def write_sums(assets, out):
    """SHA256SUMS.txt for the release's files, from their bytes now (sha256sum format)."""
    lines = [f"{_sha256(a)}  {Path(a).name}" for a in assets if not Path(a).name.upper().startswith("SHA256SUMS")]
    Path(out).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return lines


def sums_blockers(assets):
    """A release ships a checksum file that matches what it ships (2026-10-18: the SHA256SUMS.txt beside build 2's
    files was build 1's; the page told users to check against it). No sums file, a file missing from it, a line
    for a file not uploaded, or a wrong hash: each one blocks."""
    sums = [a for a in assets if Path(a).name.upper().startswith("SHA256SUMS")]
    files = {Path(a).name: a for a in assets if a not in sums}
    if not files:
        return []
    if not sums:
        return ["no SHA256SUMS.txt among the assets (fieldkit publish --sums OUT writes it from the assets)"]
    out, listed = [], {}
    for line in Path(sums[0]).read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) >= 2:
            listed[parts[-1].lstrip("*")] = parts[0].lower()
    for name, path in files.items():
        if name not in listed:
            out.append(f"{Path(sums[0]).name} does not list {name}")
        elif listed[name] != _sha256(path):
            out.append(f"{Path(sums[0]).name} has the wrong hash for {name} (a file from another build?)")
    out += [f"{Path(sums[0]).name} lists {n}, which is not uploaded" for n in listed if n not in files]
    return out


#: the one way a release is made (`fieldkit publish --release` was a second one with fewer checks)
RELEASE_DOOR = ("releases go through `fieldkit ship gh-release TAG -- --title T --notes-file PAGE FILES` "
                "(or `fieldkit ship release vX.Y.Z` for a notes-driven release)")


def _final():
    from ..method import undo
    return undo.final_warning("publish") + "\n"


def _show_plan(plan, asked_here, say):
    """The whole plan, except when a short question follows: then it stands behind the word `list`."""
    if plan["blockers"] or not asked_here:
        for line in plan["lines"]:
            say(line)


def _show_check(chk, asked_here, say):
    if chk.returncode or not asked_here:
        say((chk.stdout or chk.stderr).strip()[-800:])


def _ask_send(plan, say):
    """-> the owner's yes (True/False); None when nobody can be asked."""
    if not sys.stdin.isatty():
        say("REFUSED: publish needs the owner typing yes at a real terminal")
        return None
    screen = ["", f"SEND branch {plan['branch']} to GitHub?", "", "The privacy check found nothing.", "",
              "Type list to read what is sent.", ""]
    return asking.yes(_final() + "Send this to GitHub? Type yes: ", screen, plan["lines"], say=say)


def publish(repo, release=None, notes=None, assets=(), dry_run=False, confirm=None, run=fkproc.run, say=print):
    """Push after the privacy checks and the owner's typed yes. -> exit code. It makes no release: releases have
    one entry point (RELEASE_DOOR), which checks CI, the tag and the release window; two doors disagreed."""
    import os
    if release:
        say(f"REFUSED: publish makes no release; {RELEASE_DOOR}")
        return 3
    if os.environ.get("FIELDKIT_AUTOPILOT") == "1":
        say("REFUSED: publish never runs inside an autopilot run (no credential there by design)")
        return 3
    if (run is subprocess.run or run is fkproc.run):
        from ..leakgate import status as _st
        if _st.gate_running():
            say("REFUSED: a leak gate is running; publishing goes to the network, so it waits until the gate has finished")
            return 3
    plan = publish_plan(repo, release, notes, assets)
    asked_here = confirm is None and not dry_run and sys.stdin.isatty()
    _show_plan(plan, asked_here, say)
    for b in plan["blockers"]:
        say(f"  BLOCKER: {b}")
    if plan["blockers"]:
        return 3
    chk = run([sys.executable, "-m", "fieldkit", "privacy", "push-check", str(repo), "--range", plan["range"]],
              capture_output=True, text=True)
    _show_check(chk, asked_here, say)
    if chk.returncode != 0:
        say("REFUSED: the privacy check found something (above)")
        return 3
    if dry_run:
        say("DRY RUN: nothing sent")
        return 0
    if confirm is None:
        confirm = _ask_send(plan, say)
        if confirm is None:
            return 3
    if not confirm:
        say("not sent")
        return 1
    r = run(["git", "-C", str(repo), "push", *(["-u"] if plan["new"] else []), "origin", plan["branch"]],
            capture_output=True, text=True)
    say((r.stdout + r.stderr).strip()[-600:])
    if r.returncode != 0:
        return r.returncode
    return 0
