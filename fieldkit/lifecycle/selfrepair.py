"""No repair job that Fieldkit starts by itself costs money before the fault is proven, and each one is told to the person.

2026-12-31: three paid jobs in one night repaired keeper rules that had not failed: the detector read every refusal as a
crash. The owner: "we can't have a system that runs amok ... draining the user wallet".

review() stands at the keeper's one door for model jobs. Four questions, answered from files the keeper has already read:
is it really broken, does it matter, is nobody repairing it, has this alarm been right before. A no or an unknown starts
nothing. started() keeps the review as a .yaml (data) and a .md (words); round_end() tells the person once per round and,
when a job ends, whether the fault was real. A false alarm shuts its kind until the detector's file is changed, and becomes a
lesson (`fk rsi mistakes collect`). The words are data: selfrepair.yaml. `fk rsi repairs` shows the list."""
import hashlib
import json
import os
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENDED = ("done", "failed", "blocked", "died", "stopped")
TOLD = "told the person about the repair jobs it started by itself"
AGAIN_S = 7 * 86400              # not measured: the same fault back within a week was not repaired; a person looks, no second job
EXPLAINED = re.compile(r"\b(false alarm|nothing to (?:do|change|fix)|already (?:done|merged|fixed)|no change (?:is )?needed)\b", re.I)
VERDICT = re.compile(r"^\W*(false alarm|real)\b", re.I)
BRIEF = ("\n\nFIRST prove the fault yourself, before you change anything. Fieldkit started this job by itself, and the person "
         "pays for it.\n- Not broken: change nothing. Report `done` with a note that begins `FALSE ALARM:` and says what "
         "raised it.\n- Broken: repair it. Report with a note that begins `REAL:` and says in plain words what was wrong.\n")


def table():
    from ..core import filecache
    import yaml
    return filecache.load(ROOT / "fieldkit" / "lifecycle" / "selfrepair.yaml", yaml.safe_load)


def folder():
    from . import keeper
    return keeper.state_dir() / "selfrepair"


def _read(name, empty):
    try:
        return json.loads((folder() / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty


def _write(name, data):
    folder().mkdir(parents=True, exist_ok=True)
    (folder() / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


# ---- is it really broken: each proof -> (True or False, what was seen) ------------------------------------------------

def crashed_twice(p, key, ctx, facts):
    """The rule's last two diary lines are both a crash. A refusal, a limit or a finding is the rule at work."""
    from ..cookbook import watch
    from . import keeper
    rule, mine = key.rsplit(":", 1)[-1], []
    for line in watch.tail(keeper.state_dir() / "keeper.jsonl"):
        try:
            a = json.loads(line)
        except ValueError:
            continue
        if a.get("rule") == rule:
            mine.append(str(a.get("what") or ""))
    last = mine[-2:]
    if len(last) == 2 and all(w.startswith(watch.CRASH) for w in last):
        return True, f"the part `{rule}` stopped with an error in its last two rounds: {last[-1][:160]}"
    return False, f"the part `{rule}` did not stop with an error twice in a row; its last line: {(last or ['none'])[-1][:160]}"


def work_left(p, key, ctx, facts):
    tid = key.split(":", 1)[-1]
    left = p.work_left(ctx["led"].get(tid) or {"id": tid})
    return bool(left), f"job {tid} left work behind: {left}" if left else f"job {tid} left no unfinished work"


def said_by_git(p, key, ctx, facts):
    line = str(facts.get("line") or "")
    return bool(line), f"read from git in this round: {line[:200]}" if line else "git was not read in this round"


def left_out(numbers):
    """Of these changes, those the merge step's last run left out because a check of their own failed. GitHub's list of a
    change does not show a separately started proof run; the merge step reads it. 2026-12-31: read as merges standing still."""
    from ..cookbook import watch
    from . import keeper
    last = "\n".join(watch.tail(keeper.state_dir() / "batch-run.log")).rsplit("== run started", 1)[-1]
    return [n for n in numbers if f"LEFT #{n}: its own CI is red" in last]


def merges_stand(p, key, ctx, facts):
    """Finished changes are open, and no group of them is being tested right now (a slow test run is not a stall)."""
    prs = ctx.get("prs") or []
    waiting = [x["number"] for x in prs if x.get("number") in set(facts.get("queue") or ())]
    tested = [x["number"] for x in prs if str(x.get("headRefName")).startswith("night/")
              and ctx["ci"](x.get("headRefOid") or "")[0] == "pending"]
    if tested:
        return False, f"a group of changes (pull request {tested[0]}) is being tested right now, so work is moving"
    if not waiting:
        return False, "no finished change is waiting any more"
    if len(red := left_out(waiting)) == len(waiting):
        return False, f"nothing stands still: a check of change {red[0]} failed, and that change needs its own repair"
    return True, f"{len(waiting)} finished change(s) wait, nothing is being tested, and nothing went in for {facts.get('min')} minutes"


def no_result(p, key, ctx, facts):
    t = ctx["led"].get(key.split(":")[1]) or {}
    if m := EXPLAINED.search(str(t.get("note") or "")):
        return False, f"the job explained why there is nothing to show: \"{m.group(0)}\""
    return True, f"job {t.get('id')} says done; GitHub has no change of it, and no check of its result passed"


def change_is_red(p, key, ctx, facts):
    head = key.rsplit(":", 1)[-1]
    if ctx["ci"](head)[0] == "red":
        return True, "its tests on GitHub have failed"
    clash = any(x.get("headRefOid") == head and x.get("mergeStateStatus") == "DIRTY" for x in ctx.get("prs") or [])
    return clash, "it clashes with newer work" if clash else "its tests have not failed and it clashes with nothing: it only waits"


def sent_back(p, key, ctx, facts):
    prs, number = ctx.get("prs") or [], facts.get("pr")
    if prs and number not in {x.get("number") for x in prs}:
        return False, f"change {number} is not open any more"
    return bool(number), f"change {number} was sent back: {facts.get('why')}"


PROOFS = {f.__name__: f for f in (crashed_twice, work_left, said_by_git, merges_stand, no_result, change_is_red, sent_back)}


# ---- the other questions ------------------------------------------------------------------------------------------------

def _sha(rel):
    try:
        return hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()
    except OSError:
        return ""


def nobody_on_it(kind, key, ctx):
    """-> (True or False, what was seen): no job of ours for this fault, now or this week, and no open change names it."""
    for r in _read("open.json", []) + _read("ended.json", []):
        if r["key"] == key and ctx["now"] - r["at"] < AGAIN_S:
            return False, f"a job for this fault was already started on {time.strftime('%d %b at %H:%M', time.localtime(r['at']))}"
    if kind["id"] == "broken-rule":
        name = re.sub(r"[^a-z0-9]+", " ", key.rsplit(":", 1)[-1].lower())
        for pr in ctx.get("prs") or []:
            if name in re.sub(r"[^a-z0-9]+", " ", f"{pr.get('title')} {pr.get('headRefName')}".lower()):
                return False, f"a repair is already on its way: pull request {pr['number']}"
    return True, "no other job and no open change is for this fault"


def alarm_was_right(kind):
    held = _read("shut.json", {}).get(kind["id"])
    if held and held["sha"] == _sha(kind["detector"]):
        return False, f"its last alarm was false ({held['record']}), and the part that raised it has not been repaired since"
    return True, "no false alarm of this kind is open"


def kind_of(rule, key, t):
    return next((k for k in t["kinds"] if k["rule"] == rule and re.search(k["key"], key)), None)


def review(p, rule, key, ctx, facts=None):
    """-> {"go", "why", "kind", "checks"}. It never raises: a question that cannot be answered is a no."""
    try:
        t = table()
        for n in t["never"]:
            if re.search(n["key"], key):
                return {"go": False, "why": n["why"]}
        kind = kind_of(rule, key, t)
        if kind is None:
            return {"go": False, "why": "nobody has written down how to prove this fault or why it matters"}
        checks = []
        for question, ask in (("Is it really broken?", lambda: PROOFS[kind["proof"]](p, key, ctx, facts or {})),
                              ("Does it matter?", lambda: (True, kind["serves"])),
                              ("Is nobody repairing it already?", lambda: nobody_on_it(kind, key, ctx)),
                              ("Has this alarm been right?", lambda: alarm_was_right(kind))):
            ok, seen = ask()
            if not ok:
                return {"go": False, "why": seen}
            checks.append({"question": question, "evidence": seen})
        return {"go": True, "why": "", "kind": kind, "checks": checks}
    except Exception as e:  # noqa: BLE001 - fail closed: no proof, no job
        return {"go": False, "why": f"the check itself could not run ({type(e).__name__}: {str(e)[:80]})"}


# ---- the record and the message -----------------------------------------------------------------------------------------

def ask_for_verdict(rev, brief):
    """The job proves the fault first and says REAL or FALSE ALARM. Only in a brief the keeper wrote itself."""
    path = Path(brief)
    if rev["kind"]["asks_verdict"] and BRIEF not in path.read_text(encoding="utf-8"):
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(BRIEF)


def user():
    return os.environ.get("USERNAME") or os.environ.get("USER") or "friend"


def fault_lines(r, n, words):
    k = r["kind"]
    out = [words["fault"].format(n=n, fault=k["fault"]), words["you"].format(**k), words["project"].format(**k),
           words["where"].format(**k), words["checked"]]
    out += [words["check"].format(**c) for c in r["checks"]]
    return out + [words["cost"].format(**r), words["review"].format(path=r["review"])]


def start_message(rows, words):
    n = len(rows)
    head = [words["start"].format(user=user(), count=n, jobs="job" if n == 1 else "jobs"),
            words["who"].format(rule=", ".join(sorted({r["rule"] for r in rows}))), words["why"].format(count=n)]
    return head + [ln for i, r in enumerate(rows, 1) for ln in fault_lines(r, i, words)] + [words["open"]]


def end_message(r, words):
    out = [words["end"].format(user=user(), fault=r["kind"]["fault"]), words[r["verdict"]],
           words["said"].format(note=r["note"] or "nothing"), words["took"].format(**r)]
    if r["verdict"] == "FALSE ALARM":
        out.append(words["stopped"])
    return out + [words["review"].format(path=r["review"]).strip()]


def _order(brief):
    """The words the job was given; the job has started, so a brief that cannot be read is said and stops nothing."""
    try:
        return Path(brief).read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        return f"(the order could not be read: {type(e).__name__})"


def _keep(r, lines, brief=""):
    """The same record twice: .yaml for a program, .md for a person."""
    import yaml
    folder().mkdir(parents=True, exist_ok=True)
    md = Path(r["review"])
    md.with_suffix(".yaml").write_text(yaml.safe_dump(r, sort_keys=False, allow_unicode=True), encoding="utf-8")
    with open(md, "a", encoding="utf-8", newline="\n") as f:
        f.write("\n\n".join(x.strip() for x in lines) + "\n\n" + (f"## The order the job was given\n\n{brief}\n\n" if brief else ""))


def started(rev, rule, key, tid, brief, ctx, spent, limit, model):
    """Keep the review of a job that has just started; round_end() tells it."""
    name = f"{time.strftime('%Y%m%d-%H%M%S', time.localtime(ctx['now']))}-{rev['kind']['id']}-{tid[-6:]}.md"
    r = {"id": tid, "rule": rule, "key": key, "at": ctx["now"], "kind": rev["kind"], "checks": rev["checks"], "model": model,
         "spent": spent, "limit": limit, "review": str((folder() / name).resolve()), "told": False}
    _keep(r, start_message([r], table()["message"]), _order(brief))
    _write("open.json", _read("open.json", []) + [r])


def verdict(r, t):
    note = str(t.get("note") or "")
    if m := VERDICT.match(note):
        return m.group(1).upper()
    if t.get("status") != "done":
        return "NO RESULT"
    return "NOT SAID" if r["kind"]["asks_verdict"] else "DONE"


def _end(r, t, words):
    from . import watch
    t0, t1 = watch._t(t.get("at")) or r["at"], watch._t(t.get("reported")) or r["at"]
    r.update(verdict=verdict(r, t), note=str(t.get("note") or "")[:600], pr=t.get("pr") or "", minutes=max(0, round((t1 - t0) / 60)))
    if r["verdict"] == "FALSE ALARM":
        shut = _read("shut.json", {})
        shut[r["kind"]["id"]] = {"sha": _sha(r["kind"]["detector"]), "record": Path(r["review"]).name}
        _write("shut.json", shut)
        from ..method import lessons
        lessons.add(f"{r['kind']['id']}: a paid self-repair job was a false alarm ({r['key']}). {r['note']}", session="self-repair")
    lines = end_message(r, words)
    _keep(r, ["## How it ended", *lines])
    return lines


def _gone(r, t):
    return t.get("status") in ENDED or (not t and time.time() - r["at"] > AGAIN_S)      # out of the ledger: ended too


def _ends(rows, led, words):
    """-> the lines for the jobs of `rows` that have ended; each is moved from the open list to the ended one."""
    ended = [r for r in rows if _gone(r, led.get(r["id"]) or {})]
    told = [_end(r, led.get(r["id"]) or {}, words) for r in ended]
    if ended:
        _write("ended.json", (_read("ended.json", []) + ended)[-200:])      # not measured: weeks of jobs at four a day
        _write("open.json", [r for r in rows if r not in ended])
    return [ln for part in told for ln in ("", *part)]


def round_end(led):
    """Once per keeper round -> the lines for the person ([] = nothing new). A round with no such job reads one small file."""
    rows = _read("open.json", [])
    if not rows:
        return []
    words, new = table()["message"], [r for r in rows if not r["told"]]
    lines = start_message(new, words) if new else []
    if new:
        rows = [dict(r, told=True) for r in rows]
        _write("open.json", rows)
    lines += _ends(rows, led, words)
    if lines:
        lines = lines if lines[0] else lines[1:]
        _write("message.json", lines)
    return lines


def last_message():
    return _read("message.json", [])


def report(as_json=False):
    """`fk rsi repairs`: the jobs Fieldkit started by itself, and how many were needed."""
    now, old, shut = _read("open.json", []), _read("ended.json", []), _read("shut.json", {})
    false = sum(r["verdict"] == "FALSE ALARM" for r in old)
    if as_json:
        return json.dumps({"running": now, "ended": old, "false_alarms": false, "shut": shut}, ensure_ascii=False, indent=1)
    out = [f"Repair jobs I started by myself: {len(now)} running, {len(old)} ended, {false} of those were false alarms (goal: 0)."]
    for r in now + old[::-1][:8]:
        out.append(f"  {time.strftime('%d %b %H:%M', time.localtime(r['at']))}  {r.get('verdict', 'running'):11}  {r['kind']['fault']}")
        out.append(f"      {r['review']}")
    out += [f"  SHUT: {k} starts no job until the part that raised the false alarm is changed ({v['record']})" for k, v in shut.items()
            if not alarm_was_right({"id": k, "detector": next(x["detector"] for x in table()["kinds"] if x["id"] == k)})[0]]
    return "\n".join([*out, "NEXT: fk rsi"])
