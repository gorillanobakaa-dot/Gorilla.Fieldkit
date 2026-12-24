"""The size of an answer to a person: the result, then at most four short points (owner, 2026-12-24).

People in general hold about four things in mind (Cowan, 2001; docs/research/WHY-FIELDKIT-EXISTS.md, part 2). A wall of
text loses a reader with ADHD, dyslexia or autism in the first second. The rule was written down and still forgotten, so
it is measured: when a person writes, the answer before it is counted, and an agent that wrote too much is told so
before it answers again. Nothing is blocked: a refused answer would only put a second text under the wall. A turn started
by a program (a finished job, another session) is not a person reading, and says nothing."""
import re

POINTS, WORDS = 4, 120
FENCE = re.compile(r"```.*?```", re.S)                     # a command to copy is not prose
POINT = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\S", re.M)


def measure(text) -> dict:
    """-> {"words", "points"}: points are the list lines, or the paragraphs when there is no list."""
    prose = FENCE.sub("", str(text or ""))
    listed = len(POINT.findall(prose))
    return {"words": len(re.findall(r"\w[\w'’-]*", prose)),
            "points": listed or len([p for p in re.split(r"\n\s*\n", prose) if p.strip()])}


def advice(text) -> str:
    """The line for an answer that was too much for a person, or ""."""
    m = measure(text)
    if m["words"] <= WORDS and m["points"] <= POINTS:
        return ""
    return (f"REPLY SIZE: your last answer had {m['words']} words and {m['points']} points; a person holds about {POINTS} "
            f"things (Cowan, 2001). Now: the result in one line, then at most {POINTS} short points, under {WORDS} words. "
            "Offer the rest; give it only when they ask for detail.")


def note(call, event) -> str:
    """For the hook that runs when a person writes: advice on the answer they just read. Never raises."""
    if event != "UserPromptSubmit":
        return ""
    try:
        from ..tokens.rotate import owner_turn
        from .ownercmd import _last_assistant_text
        return advice(_last_assistant_text(call["transcript_path"])) if owner_turn(call) else ""
    except Exception:  # noqa: BLE001 - advice must never break the session's hook
        return ""
