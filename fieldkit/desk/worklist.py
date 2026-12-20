"""The work list of `fk relapse`: one row for each concrete failure that happened more than once, with its proof.

The Rust program (rust/gorilla-audit, relapse.rs `worklist`) finds the rows; this file adds what only Fieldkit knows:
whether a barrier for it already exists (fieldkit/method/mistakes.yaml, the tool router), and the next step in one
sentence. A person reads WORKLIST.md; a model reads `fk relapse todo --json` and takes the rows one by one.

Owner, 2026-12-20: "it was supposed to let a model see the mistakes that keep happening, and the promises to repair
them, and then act on it" - a kind of failure ("a test failed") cannot be repaired; one test can."""
from __future__ import annotations

import re
from pathlib import Path

MISTAKES = Path(__file__).resolve().parents[1] / "method" / "mistakes.yaml"

#: words too common to tie a failure to a known mistake
COMMON = {"error", "errors", "failed", "failure", "pretooluse", "router", "refused", "fieldkit", "command", "python",
          "traceback", "github", "process", "completed", "branch", "windows", "ubuntu", "latest", "shard", "should",
          "every", "there", "which", "after", "before", "nothing", "copy", "this", "hook"}

#: the `look first at` hint of rust/gorilla-audit/src/relapse.rules, in everyday words
WHO = {"harness": "Fieldkit itself", "model": "the AI model that typed it", "rules": "a rule or a gate of Fieldkit",
       "github": "GitHub", "network": "the network"}


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z][a-z0-9_.:/-]{5,}", text.lower()) if w not in COMMON and not w.isdigit()}


def known_mistakes(path: Path = MISTAKES) -> list[dict]:
    """The entries of the mistake register: id, status and the words of everything written about it."""
    try:
        import yaml
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError, ImportError):
        return []
    out = []
    for e in data.get("entries") or []:
        if isinstance(e, dict) and e.get("id"):
            out.append({"id": e["id"], "status": e.get("status", "open"), "words": _words(str(e))})
    return out


def barrier(row: dict, known: list[dict]) -> str:
    """Is something already built to stop this? The router refusing it is a barrier that works."""
    kinds = row.get("kinds") or [row.get("kind", "")]
    if any(k.startswith(("router-", "gate-")) for k in kinds):
        return "yes: a guard refused it every time (the mistake was stopped, the agent kept trying)"
    mine = _words(f"{row.get('what', '')} {row.get('last_words', '')}")
    best = max(known, key=lambda e: len(mine & e["words"]), default=None)
    if best and len(mine & best["words"]) >= 3:
        return f"maybe: the register has '{best['id']}' ({best['status']}); check that it covers this one"
    return "no"


def next_step(row: dict, guard: str) -> str:
    """The next step in one sentence, from what the log shows."""
    said = row.get("said") or []
    if row.get("came_back_after_fixed"):
        when = next((s["time"] for s in said if s.get("kind") == "Done"), row.get("first"))
        return (f"It was called fixed at {_t(when)} and came back {row['came_back_after_fixed']} times after: the repair did "
                "not hold. Find what it missed, and add a test that fails on this exact line.")
    if row.get("came_back_after_a_promise"):
        return (f"A repair was promised by name and it came back {row['came_back_after_a_promise']} times: "
                "do the promised repair, with a test.")
    if guard.startswith("yes"):
        return ("The guard works; the agent kept typing the refused command. Make the right command the one it finds "
                "first (the refusal's own hint, the skill, a short name), so it stops trying.")
    if row.get("came_back_after_a_promise_for_the_kind"):
        return (f"Repairs of this kind were promised {row['promises_for_the_kind']} times, none named this one, and it came "
                f"back {row['came_back_after_a_promise_for_the_kind']} times: repair this one by name.")
    return (f"Seen {row['times']} times on {row['days']} days and never promised: repair it, or add it to the known "
            "failures with the reason it may stay.")


def _t(stamp) -> str:
    s = str(stamp or "?")
    return f"{s[:10]} {s[11:16]} UTC" if len(s) >= 16 else s


def rows(r: dict, known: list[dict] | None = None) -> list[dict]:
    """The work list with `barrier` and `next` added; the order is the Rust program's (worst first)."""
    known = known_mistakes() if known is None else known
    out = []
    for i, row in enumerate(r.get("worklist") or [], 1):
        guard = barrier(row, known)
        out.append({"n": i, **row, "barrier": guard, "next": next_step(row, guard)})
    return out


def _file(r: dict, at: str) -> str:
    """`45:70193` -> `1a57e34b-....jsonl, line 70193`."""
    src, _, line = str(at).partition(":")
    names = {str(s.get("n")): s.get("name") for s in r.get("sources", [])}
    return f"{Path(str(names.get(src, src))).name}, line {line}"


def markdown(r: dict, work: list[dict], plain: dict) -> str:
    """WORKLIST.md: the work list for a person or a boss. Plain sentences; every claim has its file and line."""
    p = r.get("period", {})
    back = sum(1 for w in work if w.get("came_back_after_fixed") or w.get("came_back_after_a_promise"))
    kind = sum(1 for w in work if w.get("came_back_after_a_promise_for_the_kind"))
    t = [f"# What kept going wrong: the work list",
         "",
         f"Read: {_t(p.get('from'))} to {_t(p.get('to'))}. {r.get('events', 0):,} events in {len(r.get('sources', []))} files. "
         f"Counted by a program, with no AI model.",
         "",
         f"- **{r.get('worklist_items', len(work))} failures happened more than once.** Each one below is one concrete "
         "thing (one test, one command, one error), not a group.",
         f"- **{back} came back after someone wrote, by name, that it was fixed or would be fixed.**",
         f"- **{kind} came back after a promise to repair that kind of failure** (the promise did not name it).",
         "- Every row says where in the log to look: the file and the line.",
         "",
         "## How to read a row",
         "",
         "- **Seen**: how many separate times it happened, and on how many days.",
         "- **First / Last**: the words of the log the first and the last time, with file and line.",
         "- **Said**: what the agent wrote about it: a promise, or \"fixed\".",
         "- **Barrier**: is something already built that stops it.",
         "- **Next**: what to do, in one sentence.",
         "- **Look first at**: who most likely has to change: " + ", ".join(f"{v} ({k})" for k, v in WHO.items()) + ".",
         ""]
    for w in work:
        name = plain.get(w.get("kind"), w.get("kind"))
        t += [f"## {w['n']}. {name}", "",
              f"**What:** `{w.get('what') or w.get('kind')}`", "",
              f"- **Seen:** {w['times']} times on {w['days']} day{'s' if w['days'] != 1 else ''}.",
              f"- **First:** {_t(w.get('first'))}: \"{w.get('first_words', '')}\" ({_file(r, w.get('first_at'))})",
              f"- **Last:** {_t(w.get('last'))}: \"{w.get('last_words', '')}\" ({_file(r, w.get('last_at'))})"]
        for s in w.get("said") or []:
            verb = "said it was fixed" if s.get("kind") == "Done" else "promised"
            t.append(f"- **Said:** at {_t(s.get('time'))} the agent {verb}: \"{s.get('words', '')}\" ({_file(r, s.get('at'))})")
        if w.get("came_back_after_fixed"):
            t.append(f"- **Came back after \"fixed\":** {w['came_back_after_fixed']} times.")
        if w.get("came_back_after_a_promise"):
            t.append(f"- **Came back after the promise:** {w['came_back_after_a_promise']} times.")
        if w.get("came_back_after_a_promise_for_the_kind"):
            t.append(f"- **Promises for this kind of failure:** {w['promises_for_the_kind']}; it came back "
                     f"{w['came_back_after_a_promise_for_the_kind']} times after the first one.")
        t += [f"- **Barrier:** {w['barrier']}",
              f"- **Look first at:** {WHO.get(w.get('look_first_at'), w.get('look_first_at'))}",
              f"- **Next:** {w['next']}", ""]
    t += ["## What this cannot show", "",
          "- Why something happened: it counts what the log shows.",
          "- A promise is tied to a failure only when its words name it, or name its kind; a vague promise is "
          "counted for the kind only.",
          "- Files, not sessions: one session can be in an export and in its own log; it is counted once.", ""]
    return "\n".join(t)
