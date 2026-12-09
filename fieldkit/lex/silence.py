"""fieldkit lex silence: what a reply did not answer, deterministically (plan G9.13).

    fieldkit lex silence --asked FILE --reply FILE [--reply FILE2 ...] [--json]

FILE is plain text: what you wrote (the points you raised) and what the other side answered, one reply per file, oldest
first. No model, no network, nothing is stored. It reports, per point you raised: resolved, refused, partial or ignored;
which evasion tactics the reply uses (the registry in evasion.py, with the counter-moves); and, over several replies,
the points left unanswered twice or more ("ignored once is an oversight, twice is a choice").

A point is a question, a demand or request, or a legal point (it cites an Act, section or regulation). The match is by
shared content words, so it is a first pass for a person to check, never a verdict: the report says so. The semantic
pass (a model) is separate and never run here. Exit codes: 0 fine, 2 bad usage, 3 at least one point ignored or refused.
"""
import argparse
import json
import re
import sys
from pathlib import Path

from .evasion import PLAYBOOK, keyword_sweep

STOP = set("""a about above after again all also am an and any are as at be been before being below between both but by can could did do
does doing down during each few for from further had has have having he her here hers him his how i if in into is it its just me more most
my no nor not of off on once only or other our out over own same she should so some such than that the their them then there these they this
those through to too under until up us very was we were what when where which while who whom why will with would you your please kindly
dear regards sincerely thanks thank yours faithfully hello hi""".split())
ASK = re.compile(r"\?|\b(please|kindly)\s+(provide|confirm|send|state|explain|clarify|disclose|supply|return|refund|respond|answer|advise|let)\b"
                 r"|\bI\s+(require|request|demand|ask|need|expect|am requesting)\b|\b(you must|you are required to|provide me|confirm (that|whether|in writing)|"
                 r"within \d+ (working |business |calendar )?days?)\b", re.I)
LEGAL = re.compile(r"\b(Act\s+\d{4}|section\s+\d+|s\.\s?\d+|regulations?\s+\d+|schedule\s+\d+|paragraph\s+\d+|SI\s+\d{4})\b", re.I)
REFUSE = re.compile(r"\b(unable to|cannot|can't|will not|won't|decline|not able to|no obligation|not obliged|we do not accept|not (possible|permitted)|refuse)\b", re.I)


def sentences(text):
    text = re.sub(r"[ \t]+", " ", text.replace("\r", ""))
    parts = re.split(r"(?<=[.?!])\s+|\n\s*\n|\n(?=\s*(?:[-*]|\d+[.)])\s)", text)
    return [" ".join(p.split()) for p in parts if len(p.split()) >= 4]


def stem(w):
    w = w.lower()
    for suf in ("ing", "ed", "es", "s", "ly"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def content(text):
    return {stem(w) for w in re.findall(r"[A-Za-z][A-Za-z'\-]{2,}|\d+", text) if w.lower() not in STOP}


def propositions(asked):
    """-> [{id, type, text}]: the questions, demands and legal points in what was written."""
    out = []
    for s in sentences(asked):
        typ = "legal_point" if LEGAL.search(s) else ("question" if "?" in s else "demand" if ASK.search(s) else None)
        if typ and len(content(s)) >= 2:
            out.append({"id": len(out) + 1, "type": typ, "text": s})
    return out


def audit(prop, reply):
    """-> (resolution, best matching sentence or '', overlap) of one point against one reply."""
    want = content(prop["text"])
    best, score = "", 0.0
    for s in sentences(reply):
        have = content(s)
        if not have:
            continue
        o = len(want & have) / len(want)
        if o > score:
            best, score = s, o
    if score >= 0.5:
        return ("refused" if REFUSE.search(best) else "resolved"), best, round(score, 2)
    if score >= 0.25:
        return ("refused" if REFUSE.search(best) else "partial"), best, round(score, 2)
    return "ignored", "", round(score, 2)


def analyse(asked, replies):
    props = propositions(asked)
    turns = []
    age = {p["id"]: 0 for p in props}
    for n, reply in enumerate(replies, 1):
        rows = []
        for p in props:
            res, hit, score = audit(p, reply)
            age[p["id"]] = age[p["id"]] + 1 if res == "ignored" else 0
            rows.append({"point": p["id"], "resolution": res, "overlap": score, "answered_by": hit[:200]})
        tactics = []
        low = reply.lower()
        for t in keyword_sweep(reply):
            prof = PLAYBOOK[t]
            tactics.append({"tactic": t.value, "name": prof.name, "severity": prof.severity,
                            "matched": [k for k in prof.keyword_patterns if k in low][:3],
                            "legal_implication": prof.legal_implication, "counter_moves": list(prof.counter_moves)})
        turns.append({"reply": n, "points": rows, "tactics": sorted(tactics, key=lambda x: -x["severity"])})
    last = turns[-1]["points"] if turns else []
    ignored = [r["point"] for r in last if r["resolution"] == "ignored"]
    persistent = [pid for pid, a in age.items() if a >= 2]
    refused = [r["point"] for r in last if r["resolution"] == "refused"]
    rate = round(100 * len(ignored) / len(props)) if props else 0
    return {"points": props, "turns": turns, "ignored": ignored, "refused": refused, "persistent_silences": persistent,
            "ignored_rate_percent": rate, "verdict": "HIGH" if persistent or rate >= 60 else "MODERATE" if ignored or refused else "LOW",
            "caveat": "word-overlap first pass for a person to check; not a legal conclusion; the semantic pass is separate"}


def render(rep):
    out = [f"POINTS RAISED: {len(rep['points'])}   IGNORED IN THE LAST REPLY: {len(rep['ignored'])} ({rep['ignored_rate_percent']}%)   "
           f"VERDICT: {rep['verdict']}"]
    by = {p["id"]: p for p in rep["points"]}
    for t in rep["turns"]:
        out.append(f"\nREPLY {t['reply']}")
        for r in t["points"]:
            out.append(f"  [{r['resolution'].upper():8}] point {r['point']} ({by[r['point']]['type']}): {by[r['point']]['text'][:110]}")
        for x in t["tactics"]:
            out.append(f"  TACTIC (severity {x['severity']}): {x['name']}  matched: {', '.join(x['matched'])}")
            out.append(f"    counter: {x['counter_moves'][0]}")
    if rep["persistent_silences"]:
        out.append(f"\nPERSISTENT SILENCE (unanswered in two or more replies, a choice not an oversight): points {rep['persistent_silences']}")
    out.append(f"\nNOTE: {rep['caveat']}.")
    out.append("NEXT: check each flagged point by eye, then answer in writing quoting it; keep the dated copy.")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fieldkit lex silence", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--asked", required=True, help="text file: what you wrote (the points you raised)")
    ap.add_argument("--reply", required=True, action="append", help="text file: one reply, oldest first (repeat for a thread)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        asked = Path(a.asked).read_text(encoding="utf-8", errors="replace")
        replies = [Path(r).read_text(encoding="utf-8", errors="replace") for r in a.reply]
    except OSError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    rep = analyse(asked, replies)
    if not rep["points"]:
        print("no questions, demands or legal points found in the asked text.\nNEXT: pass the message you wrote, in plain text.")
        return 2
    print(json.dumps(rep, ensure_ascii=False) if a.json else render(rep))
    return 3 if (rep["ignored"] or rep["refused"]) else 0


if __name__ == "__main__":
    sys.exit(main())
