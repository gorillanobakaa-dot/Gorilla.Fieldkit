"""Keeper rule milestone_aar (G15.47): a draft after-action review at each milestone, no model.

A milestone is: main turned green after red, a batch of merges (batch_min or more new merges into main since the last
draft), or a side job reported done. The rule writes ONE draft (fieldkit sitrep gather --type aar, facts filled, writer
slots marked) per milestone key, never two, and says it once in Zero's hook file through the wake finding (state AAR is
not in the wake `states`, so no job is ever started for it). Slow or silent is not a milestone: nothing here acts on time.
"""
import time
from pathlib import Path

DAY_S = 24 * 3600
OTHER_KEYS = 100                      # main_green and batch keys: each is made once, the last ones are enough
NAMED = 5                             # a note names this many milestones and counts the rest


def _dir(p):
    return Path(getattr(p, "repo", None) or ".") / "state" / "zero"


def _head(p):
    """-> the sha of main (from git's files, else one git call), or "" when unknown (then nothing is skipped)."""
    from ..core import installed
    from ..reports import fill
    repo = getattr(p, "repo", None)
    known = installed.commit_of(repo, "refs/remotes/origin/main") if repo else None
    return known or (fill._git(["rev-parse", "--verify", "-q", "origin/main"], repo) or "").strip()


def milestones(st, ctx, cfg, merges_since, head=""):
    """-> [key] new milestones. st is the keeper state; merges_since(hours) -> list of merges (injected for tests)."""
    a = st.setdefault("aar", {"done": [], "main": "", "at": 0, "green_n": 0})
    keys = []
    now_main = (st.get("main") or {}).get("state") or ""
    if a.get("main") == "red" and now_main == "green":
        a["green_n"] = int(a.get("green_n", 0)) + 1
        keys.append(f"main_green:{a['green_n']}")
    if now_main:
        a["main"] = now_main
    seen = set(a["done"])
    for tid, t in (ctx.get("led") or {}).items():
        if t.get("status") == "done" and f"job_done:{tid}" not in seen:
            keys.append(f"job_done:{tid}")
    if a.get("at") and not (head and a.get("quiet") == [head, a["at"]]):
        # a batch: counted from the last draft, never from the clock alone. G17.53: when main did not move since a
        # look that found too few merges, the count cannot have grown: no git question this round.
        hours = max(0.1, (ctx["now"] - float(a["at"])) / 3600)
        n = len(merges_since(hours))
        if n >= int(cfg.get("batch_min", 3)):
            keys.append(f"batch:{int(ctx['now'])}")
        elif head:
            a["quiet"] = [head, a["at"]]
    return [k for k in keys if k not in a["done"]]


def _open_draft(a, now):
    """-> the path of today's draft while nobody has filled it, else None. A draft covers everything since the last
    finished review, so a second one beside it says the same again: 587 were written in nine days, each read the whole
    plan history (300 MB), and none was ever filled (2026-12-24)."""
    path, at = a.get("draft") or ("", 0)
    if not path or now - at >= DAY_S:
        return None
    try:
        with open(path, encoding="utf-8") as f:                    # line by line: a draft had grown to 3 MB
            return Path(path) if any("[WRITE]" in line for line in f) else None
    except OSError:
        return None


def _remember(a, keys, led):
    """Record `keys` as said. A job is remembered for as long as the ledger holds it: with the last 500 of 1,454 kept,
    950 old jobs were new again at every round and were written into the draft each time (2026-12-30)."""
    have = list(dict.fromkeys(a["done"] + keys))
    jobs = [k for k in have if k.startswith("job_done:") and k.partition(":")[2] in led]
    a["done"] = [k for k in have if not k.startswith("job_done:")][-OTHER_KEYS:] + jobs


def _names(keys):
    return ", ".join(keys[:NAMED]) + (f" and {len(keys) - NAMED} more" if len(keys) > NAMED else "")


def _noted(a, keys, now, led):
    """True when no new draft is due: no milestone, or an unfilled draft waits (noted in it, nobody is woken again)."""
    if not keys:
        return True
    draft = _open_draft(a, now)
    if not draft:
        return False
    with open(draft, "a", encoding="utf-8") as f:
        f.write(f"<!-- milestone {time.strftime('%H:%M', time.localtime(now))}: {_names(keys)} -->\n")
    _remember(a, keys, led)
    a["at"] = now
    return True


def _new(p, cfg, st, ctx, merges_since):
    """-> the new milestones. A test hands in its own list of merges; then main's commit is not asked for."""
    from ..reports import fill
    if merges_since:
        return milestones(st, ctx, cfg, merges_since)
    return milestones(st, ctx, cfg, lambda h: fill.merges(h, getattr(p, "repo", None)), head=_head(p))


def rule_milestone_aar(p, cfg, st, ctx, merges_since=None, write=None):
    """-> [act]. One draft for every milestone found in this pass; each key is recorded so it is never drafted twice."""
    from ..lifecycle import keeper
    from ..reports import fill
    if ctx.get("chore") not in (None, "milestone_aar"):
        return []                                     # another chore has this round; asked before anything is learned
    a = st.setdefault("aar", {"done": [], "main": "", "at": 0, "green_n": 0})
    first, led = not a.get("at"), ctx.get("led") or {}
    keys = _new(p, cfg, st, ctx, merges_since)
    if first:                                         # the first pass only learns the state: old done jobs are history
        a["at"] = ctx["now"]
        a["done"] = [f"job_done:{t}" for t, v in led.items() if v.get("status") == "done"]
        return []
    if ctx.get("dry") or _noted(a, keys, ctx["now"], led):
        return []
    keeper.own_turn(ctx, "milestone_aar")
    stamp = time.strftime("%Y%m%d-%H%M", time.localtime(ctx["now"]))
    path = _dir(p) / f"aar-draft-{stamp}.md"
    try:
        text = (write or _write)(path, fill)
    except Exception as e:  # noqa: BLE001 - a failed draft is said, and tried again next pass (keys not recorded)
        return [keeper._act("milestone_aar", keys[0], f"draft AAR not written: {type(e).__name__}", False)]
    _remember(a, keys, led)
    a["at"], a["draft"] = ctx["now"], [str(path), ctx["now"]]
    ctx["wake"].append({"key": f"aar:{keys[0]}", "state": "AAR",
                        "line": f"draft after-action review written ({', '.join(keys)[:80]}): {path}",
                        "next": f"fill each [WRITE] line, then fieldkit sitrep check {path} --type aar"})
    return [keeper._act("milestone_aar", keys[0], f"draft AAR for {len(keys)} milestone(s): {path}")]


def _write(path, fill):
    r = fill.finish("aar", "en", stamp=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(r["text"].rstrip("\n") + "\n", encoding="utf-8")
    return r["text"]
