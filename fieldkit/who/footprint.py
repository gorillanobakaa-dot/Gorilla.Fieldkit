"""G19.521: what Fieldkit itself costs, in megabytes and programs, never in per cent of this computer.

Owner, 2026-12-28: "10%, 11% of my CPU and 30% of our memory ... that's way above of what an i5 or sub i5 processor
from 2011, 2012 ... can actually support." A share of a 64 GB laptop says nothing about a 4 GB one. So the memory
answer splits the running programs in three groups and sets Fieldkit's own group beside the old laptop it is built
for: megabytes, a count of programs, and that many megabytes as a share of OLD_MB.

Pure: `groups(table)` reads the rows `who.started.live_table()` already made; it starts no program.
"""
from __future__ import annotations

OLD_MB = 4096          # the laptop Fieldkit is written for (rules/CORE.md VISION 7: 2-4 GB), the yardstick, not a limit
MB = 1024 * 1024

# the AI programs a session runs as; every agent, not one vendor (a name is matched without .exe, lower case)
AGENTS = ("claude", "codex", "kiro", "kiro-cli", "opencode", "gorilla-opencode", "antigravity", "agy", "gemini",
          "lms", "lm studio", "ollama", "llama-server")

RUNS = ("-m fieldkit", "fieldkit.exe", "fk.exe", "bin/fieldkit", "bin/fk ")

OWN = "Fieldkit's own programs"
AI = "the AI programs"
ASKED = "commands the AI programs started"
ORDER = (OWN, AI, ASKED)


def _name(r):
    return (r.get("name") or "").lower().removesuffix(".exe")


def is_own(r) -> bool:
    """A program that is Fieldkit: it runs the fieldkit module or launcher, or it is the small hook helper.
    A folder called Fieldkit in the command is not enough: an AI session standing in that folder is not Fieldkit."""
    cmd, name = (r.get("cmd") or "").lower(), _name(r)
    return name in ("fieldkit", "fk") or name.startswith("gorilla-hook") or any(w in cmd for w in RUNS)


def _under_agent(r, by, agents) -> bool:
    """True when a parent, at any depth, is an AI program. A parent started after its child is a reused number."""
    seen, cur = set(), r
    while cur is not None and cur["pid"] not in seen:
        seen.add(cur["pid"])
        par = by.get(cur.get("ppid") or 0)
        if par is None or (par.get("create") or 0) > (cur.get("create") or 0):
            return False
        if par["pid"] in agents:
            return True
        cur = par
    return False


def group_of(r, by, agents) -> str:
    """-> the group of one program, "" for a program of nobody. An AI program first: it may stand in Fieldkit's folder."""
    if r["pid"] in agents:
        return AI
    if is_own(r):
        return OWN
    return ASKED if _under_agent(r, by, agents) else ""


def written_budget(old_mb=OLD_MB) -> float:
    """-> the megabytes fieldkit/hog/budget.yaml allows all of Fieldkit's background programs on the old laptop.
    The number is already written there (total_background_mb, scaled down on a small computer): no second number here."""
    from ..hog import budget
    return budget.limits(ram=int(old_mb) * MB)["total_mb"]


def against_budget(mine, own_mb, budget_mb) -> dict:
    """-> {"budget_mb", "over_mb", "largest": [three largest own programs], "budget_line"}; no budget -> empty words."""
    largest = [{"pid": r["pid"], "name": r.get("name") or "?", "mb": (r.get("bytes") or 0) / MB, "cmd": (r.get("cmd") or "")[:90]}
               for r in sorted(mine, key=lambda r: -(r.get("bytes") or 0))[:3]]
    if not budget_mb:
        return {"budget_mb": 0, "over_mb": 0.0, "largest": largest, "budget_line": ""}
    over = own_mb - budget_mb
    word = f"OVER by {over:.0f} MB" if over > 0 else f"within it, {-over:.0f} MB to spare"
    return {"budget_mb": budget_mb, "over_mb": max(0.0, over), "largest": largest,
            "budget_line": f"WRITTEN BUDGET for that laptop: {budget_mb:.0f} MB for all of Fieldkit's programs: {word}"}


def counted(table):
    """-> ({group: {group, count, mb}}, [Fieldkit's own rows]): every program of a group counted once."""
    by = {r["pid"]: r for r in table}
    agents = {r["pid"] for r in table if _name(r) in AGENTS}
    got = {g: {"group": g, "count": 0, "mb": 0.0} for g in ORDER}
    mine = []
    for r in table:
        g = group_of(r, by, agents)
        if not g:
            continue
        if g == OWN:
            mine.append(r)
        got[g]["count"] += 1
        got[g]["mb"] += (r.get("bytes") or 0) / MB
    return got, mine


WAITS = (("zero listen", "zero listen"), ("zero listen", "zero.listen"), ("ci-wait", "ci-wait"), ("task watch", "task watch"), ("hook server", "hookd"))


def idle_waits(mine) -> list:
    """-> [{kind, count, mb}] largest first: Fieldkit's own listeners and waits (G19.521 step 5), counted so the largest is repaired first."""
    got = {}
    for r in mine:
        cmd = (r.get("cmd") or "").lower()
        for kind, word in WAITS:
            if word in cmd:
                g = got.setdefault(kind, {"kind": kind, "count": 0, "mb": 0.0})
                g["count"] += 1
                g["mb"] += (r.get("bytes") or 0) / MB
                break
    return sorted(got.values(), key=lambda g: -g["mb"])


def groups(table, old_mb=OLD_MB, budget_mb=None) -> dict:
    """-> {"rows": [{group, count, mb}], "own_mb", "own_count", "old_mb", "old_share", "line"}."""
    budget_mb = written_budget(old_mb) if budget_mb is None else budget_mb
    got, mine = counted(table)
    own = got[OWN]
    share = 100.0 * own["mb"] / old_mb if old_mb else 0.0
    line = (f"FIELDKIT ITSELF: {own['count']} program(s), {own['mb']:.0f} MB; on the {old_mb / 1024:.0f} GB laptop it is "
            f"written for that is {share:.0f} % of all its memory")
    return {"rows": [got[g] for g in ORDER], "own_mb": own["mb"], "own_count": own["count"], "old_mb": old_mb,
            "old_share": share, "line": line, "waits": idle_waits(mine), **against_budget(mine, own["mb"], budget_mb)}


def alarm_words(g) -> str:
    """-> the plain alarm line when Fieldkit's own group is over its written budget, "" when within it (G19.521 step 4).
    Names the three largest programs; says megabytes and programs, never a share of this computer."""
    if not g.get("over_mb"):
        return ""
    big = ", ".join(f"{r['name']} {r['mb']:.0f} MB" for r in g["largest"])
    return (f"Fieldkit's own programs use {g['own_mb']:.0f} MB in {g['own_count']} programs; the written budget for the "
            f"{g['old_mb'] / 1024:.0f} GB laptop is {g['budget_mb']:.0f} MB, so it is over by {g['over_mb']:.0f} MB. "
            f"Largest: {big}.")
