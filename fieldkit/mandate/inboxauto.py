"""The signed mandate approves owner inbox items by itself during a long-horizon run (owner, 2026-12-11 02:00).

"In a long-horizon task there is no user awake to run `fk inbox`, pick 422 and press "a". ... the owner signs once
that everything of this kind in the inbox and in `fk review` is approved automatically until the run is finished."

The owner writes an `inbox:` block into a mandate and signs it (`fieldkit mandate approve`, typed yes + passphrase):

    inbox:
      covers: [rule-pointer, add-protection, approved-not-done, model-in-ladder, own-repo-push, parked-row,
               undo-own-change, github-blocking-check]   # the last two: item facts --item-repo R --snapshot FILE
      rows: ["G11.*"]                  # parked-row: only these plan rows
      ladder: [qwen3.6-35b, sonnet]    # model-in-ladder: only these models

An open owner item (filed now, or found open by `sweep`) is APPROVED BY MANDATE only when ALL hold, else it stays for
the review and the work goes on around it:

  1. a mandate on this computer is in force (seal, trusted key, date, not stopped) and its inbox door is not revoked;
  2. the item names its class (`fieldkit inbox add --covers CLASS`, or the owner already approved it); a class is
     never guessed from the text;
  3. the mandate lists that class, and the class's own facts are proven from the item (its repo is in the mandate,
     its model is in the signed ladder, its plan row matches `rows`, its words add and never remove);
  4. NOTHING in the item touches a hard line: weakening a guard, hook, check or rules file, secrets, the passphrase,
     GORILLA_OWNER_APPROVED, the mandate itself, moving or deleting a tag, deleting GitHub runs, force-push, money, or
     removing any protection. A hard line is checked FIRST and wins over every class (fail closed).

An approved item gets `mandate_approved` (who, when, which mandate, its sha256, the class, the reason), a line in the
mandate's log, and a job row for Zero in the agent ledger (kind mandate-job), which Zero does, verifies and closes
with `fieldkit inbox done N`. `fieldkit review` lists every one after the fact. The owner revokes the door in one
command; a revocation is kept beside the mandate and in the guarded stop store (a deleted file does not lift it).

    fieldkit mandate inbox [status] [--json]   the mandates whose inbox door is open, the classes, what is left
    fieldkit mandate inbox sweep [--json]      approve every open item the door covers (the same check as at filing)
    fieldkit mandate inbox check N [--json]    why item N would or would not be approved (changes nothing)
    fieldkit mandate inbox revoke [--why W]    the owner: no further auto-approvals by any mandate here
    fieldkit mandate inbox finish              the run is finished: the same close, said as the run's end
"""
import fnmatch
import json
import re
import sys
import time

from . import mandate as M

CLASSES = {
    "rule-pointer": "a pointer line added to a rules file (adds a pointer, never changes or removes a rule)",
    "add-protection": "a repository setting that only ADDS protection (a required check, a branch rule)",
    "approved-not-done": "an item you already approved that is not done yet",
    "model-in-ladder": "a model choice inside the model ladder you signed",
    "own-repo-push": "a push to one of your own repositories that the mandate names",
    "parked-row": "a parked row of this run's plan",
    "undo-own-change": "putting a GitHub ruleset back to the version it had before a Fieldkit tool changed it (proven from "
                       "Fieldkit's own record; only the required-checks list; never deletion, force-push, pull-request or secret rules)",
    "github-blocking-check": "dropping a required check that none of the recent pull requests ever report (it can only block "
                             "every merge forever), back to the previous list, proven from Fieldkit's own record",
}
UNDO = ("undo-own-change", "github-blocking-check")   # P59: a restore of OUR OWN change is an undo, not "removing a protection"
SOFT = 2                                              # the first two HARD patterns (guard/protection removal words) are lifted for a PROVEN undo

# the hard lines (rules/CORE.md HARD LINES, the brief's "never covered"): checked before any class, on every word the
# item carries. A match keeps the item for the owner, whatever the mandate says.
HARD = (
    (re.compile(r"\b(weaken\w*|disabl\w*|bypass\w*|skip\w*|remov\w*|delet\w*|drop\w*|lift\w*|loosen\w*|relax\w*|"
                r"turn(?:s|ed|ing)? off|switch(?:es|ed|ing)? off|unprotect\w*|allow\w* (?:a )?(?:direct )?push)\b"
                r"[^.\n]{0,60}\b(guards?|hooks?|hard lines?|rules?(?: files?)?|rules\.yaml|CORE\.md|AGENTS\.md|"
                r"CLAUDE\.md|checks?|protections?|rulesets?|required|reviews?|gates?|scans?)\b", re.I),
     "weakens or removes a guard, hook, check, rules file or protection"),
    (re.compile(r"\b(guards?|hooks?|checks?|protections?|rulesets?|gates?)\b[^.\n]{0,40}\b(weaken\w*|disabl\w*|"
                r"remov\w*|delet\w*|dropp\w*|lift\w*|turn(?:ed)? off|bypass\w*)\b", re.I),
     "weakens or removes a guard, hook, check or protection"),
    (re.compile(r"\b(secrets?|tokens?|passwords?|passphrases?|credentials?|api[ _-]?keys?|private keys?|ssh keys?)\b|"
                r"\.pem\b|\.env\b", re.I), "touches a secret, a key or the passphrase"),
    (re.compile(r"gorilla_owner_approved", re.I), "GORILLA_OWNER_APPROVED is the owner's own flag"),
    (re.compile(r"\b(chang\w*|edit\w*|renew\w*|approv\w*|sign\w*|extend\w*|widen\w*|stop\w*|revok\w*)\b[^.\n]{0,40}"
                r"\bmandates?\b|\bmandates?\b[^.\n]{0,20}\b(keys?|seals?|store|trust)\b|owner[_ ]signing", re.I),
     "changes the mandate, its key or its trust store"),
    (re.compile(r"\b(mov\w*|retag\w*|re-tag\w*|delet\w*|remov\w*|replac\w*|overwrit\w*)\b[^.\n]{0,30}\btags?\b|"
                r"\bgit tag (?:-f|--force|-d|--delete)\b|\bpush\b[^\n]{0,40}--delete\b", re.I),
     "moves or deletes a tag"),
    (re.compile(r"\bdelet\w*\b[^.\n]{0,30}\b(workflow |actions? )?runs?\b|\bgh run delete\b", re.I),
     "deletes GitHub runs"),
    (re.compile(r"force[- ]push|push\b[^\n]{0,30}(--force\b|-f\b)|rewrit\w* (?:the )?history|reset --hard origin",
                re.I), "force-pushes or rewrites history"),
    (re.compile(r"\b(money|pay|pays|paid|payment|purchas\w*|buy\w*|subscri\w*|billing|invoic\w*|charg\w*|refund\w*|"
                r"credit card|bank)\b|[$€£]\s?\d", re.I), "spends or moves money"),
)
ADDS = re.compile(r"\b(add\w*|requir\w*|enabl\w*|turn(?:s|ed|ing)? on|protect\w*|tighten\w*|lock\w*)\b", re.I)
POINTER = re.compile(r"\bpointers?\b", re.I)


def _text(it):
    return " ".join(str(it.get(k) or "") for k in ("title", "why", "command", "what", "if_approve")) + " " + \
        " ".join(str(f) for f in it.get("files") or [])


def hard_line(it, undo=False):
    """-> '' or why the item touches a hard line (never approved by a mandate). `undo`: the item is a PROVEN restore of
    Fieldkit's own change (class undo-own-change / github-blocking-check): the words "remove a required check" in it are
    the undo itself; every other hard line (secrets, tags, force-push, mandate, money ...) still applies."""
    t = _text(it)
    for rx, why in (HARD[SOFT:] if undo else HARD):
        m = rx.search(t)
        if m:
            return f"{why} ('{m.group(0)[:60]}')"
    return ""


def item_class(it):
    """-> the class the item names, or '' (a class is never guessed from the words)."""
    c = str(it.get("covers") or "").strip()
    if c:
        return c
    return "approved-not-done" if it.get("approved") is True else ""


def door(m):
    """-> the mandate's inbox door, normalised: {"covers", "rows", "ladder"}; anything not understood opens nothing."""
    d = m.get("inbox") if isinstance(m, dict) else None
    if not isinstance(d, dict):
        return {"covers": [], "rows": [], "ladder": []}

    def lst(k):
        v = d.get(k) or []
        return [str(x) for x in (v if isinstance(v, list) else [v]) if str(x).strip()]
    return {"covers": [c for c in lst("covers") if c in CLASSES], "rows": lst("rows"), "ladder": lst("ladder")}


def door_lines(m):
    """What the approve screen shows for this door (the owner reads it before the yes)."""
    d = door(m)
    if not d["covers"]:
        return []
    out = ["the inbox APPROVES BY ITSELF, during the run, the items of these kinds (each turned into a job for Zero, "
           "logged, listed in `fieldkit review`, revocable in one command: fieldkit mandate inbox revoke): "
           + "; ".join(CLASSES[c] for c in d["covers"])]
    if any(c in UNDO for c in d["covers"]):
        out.append("  an undo is approved only when Fieldkit's own record proves it changed that ruleset and the restore "
                   "touches nothing but the required-checks list")
    if "parked-row" in d["covers"]:
        out.append("  parked rows only of: " + (", ".join(d["rows"]) or "(none listed: none)"))
    if "model-in-ladder" in d["covers"]:
        out.append("  models only from: " + (", ".join(d["ladder"]) or "(none listed: none)"))
    out.append("  NEVER, whatever this says: a hard line (a guard, hook, check or rules file weakened, a secret, the "
               "passphrase, GORILLA_OWNER_APPROVED, this mandate, a tag moved, GitHub runs deleted, a force-push, money, "
               "a protection removed)")
    return out


def proven(cls, it, m):
    """-> (ok, evidence): the class's own facts, read from the item and the signed mandate."""
    d = door(m)
    t = _text(it)
    if cls == "approved-not-done":
        return (it.get("approved") is True, "you approved it on " + str(it.get("approved_at") or "?")) \
            if it.get("approved") is True else (False, "you have not approved it")
    if cls == "add-protection":
        return (True, f"its words add protection ('{ADDS.search(t).group(0)}')") if ADDS.search(t) else \
            (False, "its words do not say it adds protection")
    if cls == "rule-pointer":
        return (True, "it adds a pointer line") if POINTER.search(t) else (False, "its words do not name a pointer line")
    if cls == "model-in-ladder":
        model = str(it.get("model") or "")
        return (True, f"model {model} is in the signed ladder") if model and model in d["ladder"] else \
            (False, f"model {model or '(none named)'} is not in the signed ladder {d['ladder'] or '(empty)'}")
    if cls == "own-repo-push":
        repo, branch = str(it.get("repo") or ""), str(it.get("branch") or "")
        if not repo or repo not in (m.get("repos") or {}):
            return False, f"repository {repo or '(none named)'} is not in the mandate"
        if branch and M.BASE_BRANCHES.match(branch):
            return False, f"{branch} is a base branch: it moves only by a pull request"
        return True, f"{repo} is in the mandate" + (f", branch {branch}" if branch else "")
    if cls == "parked-row":
        row = str(it.get("plan") or "")
        hit = [p for p in d["rows"] if row and fnmatch.fnmatchcase(row, p)]
        return (True, f"plan row {row} matches {hit[0]}") if hit else \
            (False, f"plan row {row or '(none)'} is not among the run's rows {d['rows'] or '(none listed)'}; "
                   "way out: add the row pattern under rows in the inbox block, then sign again with `fieldkit mandate approve`")
    if cls in UNDO:
        from ..github import undoproof
        ok, ev, _row = undoproof.prove(cls, str(it.get("repo") or ""), str(it.get("snapshot") or ""))
        return ok, ev
    return False, f"unknown class {cls!r} ({', '.join(CLASSES)})"


def _undo_proof(cls, it, m):
    """-> None, or the one proof of an undo item the door covers (decide reuses it for the verdict)."""
    if cls in UNDO and cls in door(m)["covers"]:
        return proven(cls, it, m)
    return None


def decide(it, m):
    """-> ("approve" | "keep", why, class). Pure: the item and the mandate's mapping (verify is the caller's)."""
    cls = item_class(it)
    proof = _undo_proof(cls, it, m)
    undo = bool(proof and proof[0])
    hl = hard_line(it, undo)
    if hl:
        return "keep", f"HARD LINE, never approved by a mandate: {hl}", cls
    if it.get("state", "open") != "open":
        return "keep", f"not open ({it.get('state')})", cls
    if it.get("kind", "hardline") != "hardline":
        return "keep", "not an owner item", cls
    if not cls:
        return "keep", "the item names no class (fieldkit inbox add --covers CLASS)", cls
    if cls not in CLASSES:
        return "keep", f"unknown class {cls!r} ({', '.join(CLASSES)})", cls
    if cls not in door(m)["covers"]:
        return "keep", f"the mandate's inbox door does not cover {cls}", cls
    ok, ev = proof or proven(cls, it, m)
    return ("approve" if ok else "keep"), ev, cls


# ---- the door's state on this computer ------------------------------------------------------------------------------
def _revoked_file():
    return M.home() / "inbox-door.REVOKED"


def revoked():
    """-> '' or why the door is closed (a local file or the guarded list; unreadable list = closed, fail closed)."""
    from . import guarded
    if _revoked_file().exists():
        return "revoked: " + _revoked_file().read_text(encoding="utf-8").strip()[:200]
    try:
        lst = guarded.read("stopped.txt")
    except OSError:
        return "the guarded stop list is unreadable (closed, fail closed)"
    for line in lst.splitlines():
        if line.split()[:1] == ["inbox-door"]:
            return "revoked (guarded list): " + line.strip()[:200]
    return ""


def revoke(why="by the owner"):
    """Close the door at once (a file beside the mandates; anyone may close), then the permanent line in the guarded
    stop list, as the owner -> (ok, message)."""
    from . import guarded
    f = _revoked_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    f.write_text(f"{stamp} {why}\n", encoding="utf-8")
    safe = re.sub(r"[^\w.-]", "_", why)[:80]
    ok, msg = guarded.write("stopped.txt", f"inbox-door {stamp.replace(' ', '_')} {safe}", append=True)
    for p in M.mandates():
        M.log(p, "inbox-revoked", why, guarded=msg)
    return ok, msg


def open_doors(today=None):
    """-> [(path, mandate, door)] for every mandate here in force whose inbox door covers anything ([] if revoked)."""
    if revoked():
        return []
    out = []
    for p in M.mandates():
        if not M.verify(p, today)[0]:
            continue
        try:
            m = M.load(p)
        except (OSError, ValueError):
            continue
        if door(m)["covers"]:
            out.append((p, m, door(m)))
    return out


def judge(it, today=None, doors=None):
    """-> (verdict, why, class, path or None) across every open door: a hard line keeps it at once."""
    doors = open_doors(today) if doors is None else doors
    if not doors:
        cls = item_class(it)
        hl = hard_line(it)
        return "keep", (f"HARD LINE, never approved by a mandate: {hl}" if hl else
                        revoked() or "no mandate here has an inbox door in force"), cls, None
    whys = []
    for p, m, _d in doors:
        v, why, cls = decide(it, m)
        if v == "approve":
            return v, f"{p.stem}: {why}", cls, p
        if why.startswith("HARD LINE"):
            return v, why, cls, None
        whys.append(f"{p.stem}: {why}")
    return "keep", "; ".join(whys), item_class(it), None


def _job_for_zero(it, why, notify=None):
    """A job row for Zero in the agent ledger (never the owner's) and a best-effort note on the net."""
    from ..autopilot import inbox
    title = f"mandate-job: inbox #{it.get('n')} {it.get('title', '')}"[:200]
    inbox.add(title, f"APPROVED BY MANDATE ({why}). Do it, verify it, then close it: fieldkit inbox done {it.get('n')}",
              it.get("command", ""), kind="mandate-job")
    try:
        (notify or _notify_zero)(f"{title}: approved by mandate; do it, verify, then fieldkit inbox done {it.get('n')}")
    except Exception:  # noqa: BLE001 - the ledger row is the job; the note only wakes Zero sooner
        pass


def _notify_zero(text):
    from ..peers import unread_ledger
    return unread_ledger._send_zero(text)


def apply(it, today=None, doors=None, notify=None):
    """Judge one open owner item and, when a door covers it, mark it APPROVED BY MANDATE -> the item (changed or not)."""
    if it.get("mandate_approved") or it.get("state", "open") != "open":
        return it
    v, why, cls, p = judge(it, today, doors)
    if v != "approve":
        return it
    from ..autopilot import inbox
    info = {"by": f"mandate:{p.stem}", "sha256": M._sha(p), "at": time.strftime("%Y-%m-%d %H:%M:%S"), "class": cls,
            "why": why}
    it = inbox.mark_mandate(it["n"], info) or dict(it, mandate_approved=info)
    M.log(p, "inbox-approved", f"#{it.get('n')} {it.get('title', '')}"[:200], cls=cls, why=why)
    _job_for_zero(it, why, notify)
    return it


def sweep(today=None, notify=None):
    """-> (approved, kept): every open owner item judged once against the open doors."""
    from ..autopilot import inbox
    doors = open_doors(today)
    approved, kept = [], []
    for it in inbox.items("open"):
        if it.get("kind") not in inbox.OWNER_KINDS or it.get("mandate_approved"):
            continue
        new = apply(it, today, doors, notify)
        (approved if new.get("mandate_approved") else kept).append(new)
    return approved, kept


def approved_unreviewed():
    """-> open or done owner items approved by a mandate, newest first (what `fieldkit review` lists)."""
    from ..autopilot import inbox
    its = [i for i in inbox.items(None) if i.get("mandate_approved")]
    return sorted(its, key=lambda i: str(i["mandate_approved"].get("at")), reverse=True)


def review_lines(limit=20, lang="en"):
    from ..review_blocks import tell as _tell
    its = approved_unreviewed()
    if not its:
        return []
    out = [_tell("mandate_head", "Approved by your mandate while you were away ({n}): each one's class and evidence; Zero "
                 "does it and closes it. Stop any further ones: fieldkit mandate inbox revoke", lang, n=len(its))]
    for i in its[:limit]:
        a = i["mandate_approved"]
        out.append(f"  #{i.get('n')} [{i.get('state')}] {i.get('title', '')[:70]}  ({a.get('class')}, {a.get('by')}, "
                   f"{a.get('at')}): {a.get('why', '')[:120]}")
        if a.get("class") in UNDO and i.get("repo") and i.get("snapshot"):
            out.append(_tell("mandate_reverse", "      to reverse it: fieldkit github restore NEWEST_FILE --repo {repo}   "
                             "(the newest file of state/github/rulesets for it, written when it ran)", lang, repo=i["repo"]))
    return out


# ---- command line ---------------------------------------------------------------------------------------------------
USAGE = "usage: fieldkit mandate inbox [status|sweep|check N|revoke [--why W]|finish] [--json]"


def main(argv=None):
    argv = list(argv or [])
    as_json = "--json" in argv
    argv = [a for a in argv if a != "--json"]
    act = argv[0] if argv else "status"
    if act == "help" or {"-h", "--help"} & set(argv):          # also after an action: `check N --help`
        print(USAGE)
        print("  status   which signed mandate has an inbox door open, and how many owner items wait")
        print("  sweep    approve the open owner items a door covers (hard lines are always kept)")
        print("  check N  say what the door would do with item N; changes nothing")
        print("  revoke   close the door for every mandate here (guarded; deleting the file does not reopen it)")
        print("  finish   the same close, said at the run's end")
        return 0
    from ..autopilot import inbox
    if act == "status":
        doors = open_doors()
        rows = [{"mandate": p.stem, "covers": d["covers"], "rows": d["rows"], "ladder": d["ladder"]} for p, _m, d in doors]
        left = [i for i in inbox.items("open") if i.get("kind") in inbox.OWNER_KINDS and not i.get("mandate_approved")]
        if as_json:
            print(json.dumps({"doors": rows, "revoked": revoked(), "open_items": len(left)}, indent=1))
        else:
            for r in rows:
                print(f"OPEN  {r['mandate']}: {', '.join(r['covers'])}")
            if not rows:
                print("NO inbox door in force: " + (revoked() or "no mandate here signs an inbox: block"))
            print(f"{len(left)} open owner item(s) not approved by a mandate")
            print("NEXT: " + ("fieldkit mandate inbox sweep" if rows and left else
                              "nothing; add an inbox: block to the mandate and approve it" if not rows else "nothing"))
        return 0
    if act == "sweep":
        approved, kept = sweep()
        if as_json:
            print(json.dumps({"approved": [i["n"] for i in approved], "kept": [i["n"] for i in kept]}, indent=1))
        else:
            for i in approved:
                print(f"APPROVED BY MANDATE  #{i['n']} {i.get('title', '')[:70]}  ({i['mandate_approved']['why'][:100]})")
            print(f"{len(approved)} approved, {len(kept)} kept for the review")
            print("NEXT: " + ("Zero does each job and closes it with fieldkit inbox done N" if approved else "nothing"))
        return 0
    if act == "check":
        if len(argv) < 2 or not argv[1].lstrip("#").isdigit():
            print("usage: fieldkit mandate inbox check N")
            return 2
        n = int(argv[1].lstrip("#"))
        its = [i for i in inbox.items(None) if i.get("n") == n]
        if not its:
            print(f"NO inbox item {n}")
            return 3
        v, why, cls, p = judge(its[0])
        if as_json:
            print(json.dumps({"n": n, "verdict": v, "why": why, "class": cls, "mandate": p.stem if p else None}, indent=1))
        else:
            print(f"#{n}: {'WOULD BE APPROVED' if v == 'approve' else 'KEPT for the review'} ({cls or 'no class'}): {why}")
        return 0
    if act in ("revoke", "finish"):
        why = "the run is finished" if act == "finish" else "by the owner"
        if "--why" in argv and argv.index("--why") + 1 < len(argv):
            why = argv[argv.index("--why") + 1]
        ok, msg = revoke(why)
        print(f"INBOX DOOR CLOSED ({why}): no mandate here approves an inbox item any more. guarded list: {msg}")
        print("NEXT: " + ("nothing" if ok else "the guarded line was not written; the file alone closes it here"))
        return 0
    print(USAGE)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
