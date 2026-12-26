"""fieldkit lex thread: a whole exchange of letters as one running state (plan G19.186).

    fieldkit lex thread --me FILE --them FILE [--me FILE --them FILE ...] [--judged FILE] [--json]

Give the messages in the order they were sent: --me is one you wrote, --them is one reply, each a plain text file.
`lex silence` reads one message against its replies; this keeps the state of the whole exchange, the way a careful
lawyer keeps a list: every point you raised, in which message, and what became of it.

    OPEN      raised, not answered yet (or answered only in part)
    ANSWERED  resolved, or refused in so many words (a refusal is an answer you can act on)
    IGNORED   skipped by two or more replies: once is an oversight, twice is a choice

It ends with the list for your next message: the points still unanswered, word for word.

No model, no network, nothing is stored. The match is by shared content words (silence.py), so it is a first pass for a
person to check, never a verdict. --judged FILE lets a reader (you, or an AI that read the letters) correct it: a JSON
object {"3": {"resolution": "resolved", "why": "they sent the certificate"}} with resolution one of resolved, refused,
partial, ignored. A corrected point is marked as judged by a reader.
Exit codes: 0 fine, 2 bad usage, 3 at least one point ignored twice or refused.
"""
import argparse
import json
import sys
from pathlib import Path

from .. import readable
from . import silence
from .evasion import PLAYBOOK, keyword_sweep

ANSWERS = ("resolved", "refused")
JUDGE = ("resolved", "refused", "partial", "ignored")
SAME = 0.6          # a point of a later message that shares this much with an older one is that point, raised again
CAVEAT = "word-overlap first pass for a person to check; not a legal conclusion; a reader's judgment goes in with --judged"


class _Turn(argparse.Action):
    """Keeps --me and --them in the order they were typed."""

    def __call__(self, parser, ns, value, option=None):
        ns.turns = [*(getattr(ns, "turns", None) or []), ("me" if option == "--me" else "them", value)]


def _known(points, text):
    """-> the older, still unanswered point that `text` raises again, or None."""
    want = silence.content(text)
    for p in points:
        have = silence.content(p["text"])
        if p["answer"] is None and want and len(want & have) / len(want) >= SAME:
            return p
    return None


def _raised(points, text, message):
    for new in silence.propositions(text):
        old = _known(points, new["text"])
        if old:
            old["raised_again_in"].append(message)
            continue
        points.append({"id": len(points) + 1, "type": new["type"], "text": new["text"], "raised_in": message,
                       "raised_again_in": [], "answer": None, "answered_in": None, "answered_by": "",
                       "ignored_in": [], "partial_in": [], "judged": ""})


def _tactics(text):
    low = text.lower()
    rows = [{"tactic": t.value, "name": PLAYBOOK[t].name, "severity": PLAYBOOK[t].severity,
             "matched": [k for k in PLAYBOOK[t].keyword_patterns if k in low][:3],
             "counter_moves": list(PLAYBOOK[t].counter_moves)} for t in keyword_sweep(text)]
    return sorted(rows, key=lambda x: -x["severity"])


def _replied(points, text, reply):
    """One reply against every point still unanswered. A partial answer keeps the point open."""
    for p in points:
        if p["answer"] is not None:
            continue
        res, hit, _ = silence.audit(p, text)
        if res in ANSWERS:
            p.update(answer=res, answered_in=reply, answered_by=hit[:200])
        else:
            p["ignored_in" if res == "ignored" else "partial_in"].append(reply)
    return {"reply": reply, "tactics": _tactics(text)}


def status(p):
    if p["answer"] is not None:
        return "answered"
    return "ignored" if len(p["ignored_in"]) >= 2 else "open"


def _corrected(p, res, why):
    """One point takes the reader's word: answered, back to open, or ignored (counted as skipped twice)."""
    p["judged"] = str(why or "judged by a reader")
    p["answer"] = res if res in ANSWERS else None
    if res == "ignored":
        p["ignored_in"] = [*p["ignored_in"], *["reader"] * max(0, 2 - len(p["ignored_in"]))]


def judge(points, judged):
    """A reader's corrections. -> '' when applied, else what is wrong with them."""
    by = {str(p["id"]): p for p in points}
    for key, row in judged.items():
        res = row.get("resolution") if isinstance(row, dict) else None
        if key not in by or res not in JUDGE:
            return f"point {key}: there is no such point, or its resolution is not one of {', '.join(JUDGE)}"
        _corrected(by[key], res, row.get("why"))
    return ""


def run(turns, judged=None):
    """turns: [("me" | "them", text)], oldest first -> the state of the exchange (or {"error": words})."""
    points, replies, mine = [], [], 0
    for who, text in turns:
        if who == "me":
            mine += 1
            _raised(points, text, mine)
        else:
            replies.append(_replied(points, text, len(replies) + 1))
    bad = judge(points, judged or {})
    if bad:
        return {"error": bad}
    for p in points:
        p["status"] = status(p)
    pick = lambda s: [p["id"] for p in points if p["status"] == s]   # noqa: E731
    return {"messages": mine, "replies": replies, "points": points, "open": pick("open"), "answered": pick("answered"),
            "ignored": pick("ignored"), "refused": [p["id"] for p in points if p["answer"] == "refused"],
            "next_message": [p["text"] for p in points if p["status"] != "answered"], "caveat": CAVEAT}


def _line(p):
    notes = [f"your message {p['raised_in']}"]
    if p["raised_again_in"]:
        notes.append("raised again in " + ", ".join(str(n) for n in p["raised_again_in"]))
    if p["ignored_in"]:
        notes.append("skipped by reply " + ", ".join(str(n) for n in p["ignored_in"]))
    if p["partial_in"]:
        notes.append("answered in part by reply " + ", ".join(str(n) for n in p["partial_in"]))
    if p["answer"]:
        notes.append(f"{p['answer']} in reply {p['answered_in']}" if p["answered_in"] else p["answer"])
    if p["judged"]:
        notes.append(f"judged by a reader: {p['judged']}")
    return f"  point {p['id']} ({p['type']}; {'; '.join(notes)}): {p['text'][:110]}"


def render(st):
    by = {p["id"]: p for p in st["points"]}
    out = [f"YOUR MESSAGES: {st['messages']}   REPLIES: {len(st['replies'])}   POINTS: {len(st['points'])}   "
           f"OPEN: {len(st['open'])}   ANSWERED: {len(st['answered'])}   IGNORED TWICE OR MORE: {len(st['ignored'])}"]
    for title, key in (("IGNORED TWICE OR MORE (a choice, not an oversight)", "ignored"), ("OPEN", "open"), ("ANSWERED", "answered")):
        if st[key]:
            out += ["", title, *(_line(by[i]) for i in st[key])]
    for r in st["replies"]:
        for x in r["tactics"]:
            out.append(f"\nTACTIC in reply {r['reply']} (severity {x['severity']}): {x['name']}  matched: {', '.join(x['matched'])}"
                       f"\n    counter: {x['counter_moves'][0]}")
    if st["next_message"]:
        out += ["", "FOR YOUR NEXT MESSAGE (repeat each point word for word, numbered, with the date you first raised it):"]
        out += [f"  {n}. {t}" for n, t in enumerate(st["next_message"], 1)]
    out += ["", f"NOTE: {st['caveat']}.",
            "NEXT: check each flagged point by eye; answer in writing, quoting it; keep the dated copies."]
    return "\n".join(out)


def _read(a):
    """-> (turns, judged) from the files, or raises OSError / ValueError with plain words."""
    turns = [(who, Path(f).read_text(encoding="utf-8", errors="replace")) for who, f in a.turns]
    judged = json.loads(Path(a.judged).read_text(encoding="utf-8")) if a.judged else {}
    if not isinstance(judged, dict):
        raise ValueError("--judged must hold one JSON object: {\"3\": {\"resolution\": \"resolved\", \"why\": \"...\"}}")
    return turns, judged


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fieldkit lex thread", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--me", action=_Turn, dest="turns", help="text file: a message you wrote (repeat, in the order sent)")
    ap.add_argument("--them", action=_Turn, dest="turns", help="text file: a reply you got (repeat, in the order sent)")
    ap.add_argument("--judged", help="JSON file: a reader's corrections, point number -> {resolution, why}")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not a.turns or a.turns[0][0] != "me":
        readable.err("error: start with a message of your own.\nNEXT: fieldkit lex thread --me mine.txt --them theirs.txt")
        return 2
    try:
        turns, judged = _read(a)
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    st = run(turns, judged)
    if st.get("error") or not st["points"]:
        print("error: " + (st.get("error") or "no questions, demands or legal points found in your messages."), file=sys.stderr)
        return 2
    print(json.dumps(st, ensure_ascii=False) if a.json else render(st))
    return 3 if (st["ignored"] or st["refused"]) else 0


if __name__ == "__main__":
    sys.exit(main())
