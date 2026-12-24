# Version: 1.0.0 · updated 26-12-19-23-00
"""One helper for every error, refusal or "nothing here" message (owner 2026-12-19, plan item E10).

    say(happened, why, safe, next) -> str     the 4 parts, in this order, one short line each
    problems(text) -> [str]                   what in a printed message would leave a reader with a question

Rules are data: fieldkit/ui/message_rules.yaml. The sweep (`fieldkit tester-path`) runs problems() on the output
of every short name. A message built through say() passes by construction; one built by hand is judged by problems().
"""
import re
from pathlib import Path
from fieldkit.core.settings import load_yaml


RULES = Path(__file__).with_name("message_rules.yaml")


def rules():
    return load_yaml(RULES.read_text(encoding="utf-8"))


def say(happened, why, safe="nothing is lost", next="nothing to do"):
    """The 4 parts in order. `safe` and `next` default to the plain words that mean no worry and no task."""
    parts = [str(p).strip().rstrip(".") + "." for p in (happened, why, safe, next) if str(p).strip()]
    if len(parts) < 4 or not str(happened).strip() or not str(why).strip():
        raise ValueError("a message needs what happened and why; safe and next default to plain words")
    return "\n".join(parts)


def problems(text, rule=None, code=None):
    """-> [problem]. [] means the text leaves no open question, as far as a check can tell. `code` is the exit code when
    known: a command that ended well (0) may show a status word such as "missing" in a table; a refusal is still judged."""
    r = rule or rules()
    # a "not found" is a question only while nothing after it says what is lost and what to type
    closed = code == 0 or (re.search(r["next_words"], text) and re.search(r["safe_words"], text))
    out = [f"{b['name']}: {m.group(0).strip()[:70]}" for b in r["banned"] if not (b.get("fine_when_closed") and closed)
           for m in [re.search(b["re"], text)] if m]
    first = "\n".join(" ".join(ln.split()) for ln in text.splitlines() if ln.strip())[:400]
    if re.search(r["refusal_words"] if code == 0 else r["failure_words"], first):
        if not re.search(r["next_words"], text):
            out.append("no next step (say what to type, or 'nothing to do')")
        if not re.search(r["safe_words"], text):
            out.append("no word on whether anything is lost (say 'nothing is lost')")
    return out
