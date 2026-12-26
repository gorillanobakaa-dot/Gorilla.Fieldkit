"""Workers do the work, the reviewer only judges it (HARNESS-PLAN I5 and I7).

    worker_model(explicit)          the model a job runs on: the explicit one, else the default in roles.yaml;
                                    an expensive model (Opus, Fable) is refused for a worker unless allowed
    review(task, result, accept)    the reviewer sees ONLY the task and the result (small context) and the output of
                                    the job's acceptance command; -> a verdict of exactly one of three kinds:
                                      pass          the acceptance command passed and the reviewer agrees
                                      send_back     the mistake explained, the worker goes again
                                      fix_itself    the worker failed twice: the reviewer repairs it (fix_itself())
    The acceptance command decides first. A failing command is never overruled by the reviewer's words; a passing
    one still needs the reviewer's `VERDICT: PASS`. No verdict line = send back (fail closed).

A task is done on a passing verdict only (lifecycle/tasks.py gate; autopilot/goal.py _end_job).
"""
import os
import re
import shlex
import subprocess
import sys
from fieldkit import proc as fkproc
import time
from pathlib import Path
from fieldkit.core.settings import load_yaml


KINDS = ("pass", "send_back", "fix_itself")
DATA = Path(__file__).with_name("roles.yaml")
LINE = re.compile(r"^\s*VERDICT:\s*(PASS|SEND_BACK|FIX_ITSELF)\b[ :-]*(.*)$", re.M | re.I)


def load(path=None):
    """-> the roles data. A missing or broken file is an error with the path, never defaults made up."""
    import yaml                                       # lazy: the hooks import kept() and must load no YAML parser
    p = Path(path or DATA)
    try:
        d = load_yaml(p.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as e:
        raise ValueError(f"roles data unreadable: {p}: {e}") from e
    for part, keys in (("worker", ("default", "allowed", "expensive")), ("reviewer", ("model",)),
                       ("verdict", ("worker_failures_before_fix",))):
        miss = [k for k in keys if k not in (d.get(part) or {})]
        if miss:
            raise ValueError(f"roles data {p}: {part} lacks {', '.join(miss)}")
    return d


def _tier(model, names):
    m = (model or "").lower()
    return any(n in m for n in names)


def worker_model(explicit=None, data=None, allow_expensive=False, difficulty=None):
    """-> the model id the worker runs on. Raises ValueError for a worker on an expensive model."""
    d = data or load()
    w = d["worker"]
    if not explicit and difficulty:                    # P78: jobmodel.decide is the one place a level picks a model
        from . import jobmodel, modelnames
        dec = jobmodel.decide({"difficulty": difficulty})
        if not dec["refused"]:
            return modelnames.canonical(dec["model"])
    if not explicit:                                   # P78: the active profile's executor, else roles.yaml's default
        try:
            from . import profiles
            explicit = profiles.worker_default()
        except Exception:
            explicit = None
    model = (explicit or w["default"]).strip()
    if _tier(model, w["expensive"]) and not allow_expensive:
        from . import modelexception                  # G10.5: the owner's `models allow` is the --allow-expensive yes
        if modelexception.active(model):
            from . import modelnames
            return modelnames.canonical(model)
        raise ValueError(f"{model} is a reviewer model (roles.yaml worker.expensive): a worker uses "
                         f"{'/'.join(w['allowed'])}; --allow-expensive overrides it for one task")
    return model


def reviewer_model(data=None):
    return (data or load())["reviewer"]["model"]


UNFINISHED = "unfinished"      # the waiter's time ran out before the command ended: not a pass, never a failure (G14.47)


def _while_it_moves(cmd, timeout=None, **kw):
    """Run it to its end. `timeout` counts only seconds with no progress at all: tests that take an hour on an old laptop
    are slow, not stuck."""
    return fkproc.run_idle(cmd, idle=timeout, **kw) if timeout else fkproc.run(cmd, **kw)


def run_acceptance(cmd, cwd=None, run=_while_it_moves, timeout=None):
    """-> (ok, text): the job's acceptance command; the exit code decides, its tail is the evidence. ok is True, False,
    None (no command) or UNFINISHED: only the waiter gave up, the command said nothing, so nothing is failed."""
    if not cmd:
        return None, "no acceptance command"
    import shutil
    import tempfile
    # Every run gets its own pytest temp folder: on Windows, parallel pytest runs share pytest-of-USER/pytest-current
    # and one run's cleanup fails "Access denied" on another's, so a merged, green change was sent back (2026-12-20).
    base = tempfile.mkdtemp(prefix="fk-accept-")
    env = dict(os.environ)
    env["PYTEST_ADDOPTS"] = (env.get("PYTEST_ADDOPTS", "") + f' --basetemp="{os.path.join(base, "t")}"').strip()
    try:
        # Windows: shlex (POSIX) eats the backslashes of C:\... paths; CreateProcess parses the string itself
        r = run(cmd if os.name == "nt" else shlex.split(cmd), cwd=cwd, capture_output=True, text=True, timeout=timeout,
                env=env)
    except subprocess.TimeoutExpired:
        return UNFINISHED, f"acceptance command not finished: nothing moved for {timeout} s, and it never said it failed"
    except (OSError, ValueError) as e:
        return False, f"acceptance command could not finish: {type(e).__name__}: {e}"
    finally:
        shutil.rmtree(base, ignore_errors=True)
    out = ((r.stdout or "") + (r.stderr or "")).strip()
    return r.returncode == 0, f"exit {r.returncode}\n{out[-6000:]}"


def kept(text, words=None):
    """A job's report, or its reviewer's answer, as it is stored: whole up to report.max_words. A longer one loses its
    middle and says so, never its last `ROWS: X=done` line, which the slot filler needs (cut at 300 characters until
    2026-12-22: the verdicts of four jobs in one night were lost and their finished rows started again)."""
    text = str(text or "")
    words = int(words or load()["report"]["max_words"])
    if len(text.split()) <= words and len(text) <= words * 40:         # one endless word is no report
        return text
    rows = re.findall(r"ROWS:[^\n]*", text)[-1:]
    return middle_out(text, words, " ".join(rows[0].split()[:words // 2]) if rows else None)


def ends(text, head=120, tail=360):
    """`text` in one line of its start and its end, with how much lies between (an error's start is often its cause)."""
    text = " ".join(str(text or "").split())
    if len(text) <= head + tail:
        return text
    return f"{text[:head]} [... {len(text) - head - tail} characters left out ...] {text[-tail:]}"


def middle_out(text, words, end=None):
    """`text` in at most `words` words: its start and its end (or `end`), and in between how much was left out."""
    text = str(text or "")
    at = [m.span() for m in re.finditer(r"\S+", text)]
    if len(at) > words:
        last = text[at[len(at) - words // 2][0]:] if end is None else end
        first = max(1, words - len(last.split()) - 8)
        text = f"{text[:at[first - 1][1]]}\n[... {len(at) - first - len(last.split())} words left out here ...]\n{last}"
    size = words * 40
    if len(text) > size:
        text = f"{text[:size // 2]}\n[... {len(text) - size} characters left out here ...]\n{text[-(size // 2):]}"
    return text


def whole(task, result, data=None):
    """-> the task and the report as the reviewer gets them: inside its prompt, whole."""
    d = data or load()
    return middle_out(task, int(d["reviewer"]["max_task_words"])), kept(result, d["report"]["max_words"])


def reviewer_prompt(task, result, accept_text, data=None):
    """The whole context the reviewer gets: the whole task, the whole report, what the acceptance command said."""
    from ..method import mistakes
    known = mistakes.dont_brief(task)                  # what the worker was told not to do, so both hold the same list
    task, result = whole(task, result, data)
    return ("You are the REVIEWER, in a fresh small context. You did not do this work. Judge the result against the "
            "task and the acceptance output. Do not redo the work; read files only if you must.\n"
            "The task and the report below are complete. Read both from the first word to the last before you judge. "
            "Where a line says that words were left out, open the file named under TASK FILE and read it whole, never "
            "only its first or last lines.\n\n"
            + (f"{known.strip()}\n\n" if known else "") +
            f"TASK:\n{task}\n\nRESULT:\n{result}\n\n"
            f"ACCEPTANCE COMMAND OUTPUT:\n{accept_text}\n\n"
            "Answer with one line for each thing the task asks for: done, not done, or not shown, and where you see it. "
            f"Explain each mistake as fully as the worker needs to repair it (up to {(data or load())['report']['max_words']} words in all).\n"
            "End with exactly one line: `VERDICT: PASS <why>`, or `VERDICT: SEND_BACK <the mistake, so the worker "
            "can fix it>`.")


def parse(text):
    """-> (kind, why) from the last VERDICT line, or (None, '')."""
    m = LINE.findall(text or "")
    if not m:
        return None, ""
    k, why = m[-1]
    return k.lower(), why.strip()


def decide(accept_ok, review_kind, review_why, failures, data=None):
    """The verdict from the facts; no model in here. accept_ok: True/False/None (no command). failures: worker
    rounds already failed. -> {kind, why}."""
    need = int((data or load())["verdict"]["worker_failures_before_fix"])
    if accept_ok == UNFINISHED:
        return {"kind": "not_finished", "why": "the acceptance command did not finish in the time the waiter gave it: "
                                              "not failed, not passed, the job is not sent back"}
    if accept_ok is not False and review_kind == "pass":
        return {"kind": "pass", "why": review_why or "acceptance passed and the reviewer agrees"}
    if accept_ok is False:
        why = "the acceptance command failed" + (f"; reviewer: {review_why}" if review_why else "")
    elif review_kind is None:
        why = "the reviewer gave no verdict line"
    else:
        why = review_why or "sent back"
    kind = "fix_itself" if int(failures) + 1 >= need else "send_back"
    return {"kind": kind, "why": kept(why)}


ASK_AGAIN = ("Your reading is over: start no other command. From what you have read, write the review the task asked you for "
             "and end with exactly one line: `VERDICT: PASS <why>` or `VERDICT: SEND_BACK <the mistake>`.")


def _wall(minutes):
    """The clock of a reviewer in seconds; 0 = none: the run is stopped only when it gives no sign of life."""
    return float(minutes) * 60 or None


def review(task, result, accept=None, failures=0, claude=None, cwd=None, run=_while_it_moves, data=None):
    """-> {kind, why, accept_ok, usd}. `claude` is autopilot.run.claude (injected in tests)."""
    d = data or load()
    ok, text = run_acceptance(accept, cwd, run=run, timeout=d["verdict"].get("accept_timeout_s"))
    if ok == UNFINISHED:                                # no reviewer is paid for a command that has not answered
        return dict(decide(ok, None, "", failures, d), accept_ok=ok, usd=None, reviewer="")
    if claude is None:
        from ..autopilot.run import claude
    r = d["reviewer"]
    out = claude(reviewer_prompt(task, result, text, d), cwd=cwd, max_turns=int(r["turns"]),
                 timeout=_wall(r["wall_minutes"]), model=r["model"], role="reviewer")
    res = out.get("result") if isinstance(out.get("result"), dict) else {}
    said = str(res.get("result", "") or out.get("stdout", ""))
    kind, why = parse(said)
    if kind is None and res.get("session_id"):         # its turns ran out while it read: it answers from what it has read,
        out = claude(ASK_AGAIN, cwd=cwd, max_turns=2, timeout=_wall(r["wall_minutes"]), model=r["model"],
                     role="reviewer", resume=res["session_id"])          # or a finished job is done again for nothing
        more = out.get("result") if isinstance(out.get("result"), dict) else {}
        said = str(more.get("result", "") or out.get("stdout", ""))
        kind, why = parse(said)
        res = dict(more, total_cost_usd=(res.get("total_cost_usd") or 0) + (more.get("total_cost_usd") or 0))
    body = LINE.sub("", said).strip()
    if kind == "send_back" and body:                   # the worker gets the whole review, not only its last line
        why = f"{why}\n\nTHE WHOLE REVIEW:\n{body}"
    v = decide(ok, kind, why, failures, d)
    v.update(accept_ok=ok, usd=res.get("total_cost_usd"), reviewer=r["model"])
    return v


def verdict_from_checks(checks, failures, data=None):
    """The goal path: a job's own checks already ran (verdicts PASS/FAIL). -> {kind, why}, no model."""
    bad = [f"{c.get('id')}: {c.get('why')}" for c in checks if c.get("verdict") != "PASS"]
    if not bad:
        return {"kind": "pass", "why": f"{len(checks)} check(s) passed"}
    return decide(False, None, "; ".join(bad), failures, data)


POINT_ASK = ("Then end with one line for each numbered point of the review: `POINT n: REPAIRED <what you changed>` or "
             "`POINT n: REASON <why it is not repaired>`.\n")
POINT = re.compile(r"^\s*(\d+)[.)]\s", re.M)
ANSWER = re.compile(r"^\s*POINT\s+(\d+)\s*:\s*(REPAIRED|REASON)\b\s*(.*)$", re.M | re.I)


def review_points(text):
    """G19.171: the numbered points of a review -> [int]."""
    return sorted({int(n) for n in POINT.findall(text or "")})


def point_answers(said):
    """-> {point: (REPAIRED|REASON, text)} from the reviewer's `POINT n: REPAIRED|REASON text` lines."""
    return {int(n): (k.upper(), t.strip()) for n, k, t in ANSWER.findall(said or "")}


def unanswered(points, answers):
    return [n for n in points if n not in answers or not (answers[n][1] or answers[n][0] == "REPAIRED")]


def _git(run, cwd, *a):
    return run(["git", "-C", str(cwd), *a], capture_output=True, text=True, timeout=1800)  # waiter: this call alone gives up


def _push(run, cwd, sha):
    """-> '' when the repair is on the pull request, else why not."""
    r = run([sys.executable, "-m", "fieldkit", "ship", "push", "--auto", "--repo", str(cwd)],
            capture_output=True, text=True, timeout=1800)  # waiter: this call alone gives up
    return "" if r.returncode == 0 else f"the repair {sha[:9]} is committed but not pushed: {(r.stderr or r.stdout)[-200:]}"


def commit_repair(cwd, run=fkproc.run, who="reviewer"):
    """G19.171: commit what the reviewer changed in the job's folder and push it to the job's pull request.
    -> (sha, why): sha '' with why 'nothing was changed' (no file differs), or a reason it could not be saved."""
    try:
        st = _git(run, cwd, "status", "--porcelain")
        if st.returncode or not st.stdout.strip():
            return "", (f"NOT CHECKED: git status failed: {(st.stderr or '').strip()[:200]}" if st.returncode
                        else "nothing was changed")
        _git(run, cwd, "add", "-A")
        c = _git(run, cwd, "commit", "-m", f"Repair by the {who} after the worker failed twice (G19.171)")
        sha = _git(run, cwd, "rev-parse", "HEAD").stdout.strip()
        bad = f"the repair could not be committed: {(c.stderr or c.stdout).strip()[:200]}" if c.returncode else _push(run, cwd, sha)
        return ("", bad) if bad else (sha, "")
    except (OSError, subprocess.SubprocessError) as e:
        return "", f"NOT CHECKED: git could not run: {e}"


def _saved(base, said, points, commit, cwd):
    """The repair after acceptance passed: pushed, and each point answered, or not a pass. -> the verdict dict."""
    sha, bad = (commit or commit_repair)(cwd)
    open_pts = unanswered(points, point_answers(said)) if sha else []
    why = (f"the reviewer's repair is not a pass: {bad}" if not sha else
           f"repair {sha[:9]} pushed, but no answer for point(s) {', '.join(map(str, open_pts))} of the review" if open_pts
           else f"the reviewer fixed it, commit {sha[:9]} is pushed, and the acceptance command passed")
    return dict(base, kind="pass" if sha and not open_pts else "fix_itself", commit=sha, why=why)


def _after(base, ok, text, check, said, points, commit, cwd):
    """What the acceptance command said after the repair. UNFINISHED is a third value, truthy."""
    if ok is not True:
        return dict(base, kind="not_finished" if ok == UNFINISHED else "fix_itself",
                    why=text if ok == UNFINISHED else f"the reviewer's fix did not pass acceptance: {text}")
    if check:                                           # the goal path: its own checks, no pull request
        return dict(base, kind="pass", why="the reviewer fixed it and the acceptance command passed")
    return _saved(base, said, points, commit, cwd)


def fix_itself(task, result, why, accept=None, cwd=None, claude=None, run=_while_it_moves, data=None, check=None,
               commit=None):
    """The worker failed twice: the reviewer model repairs the work itself, then the acceptance command decides.
    `check` (a callable -> (ok, text)) replaces the acceptance command (the goal path re-runs the job's own checks).
    G19.171: with a pull request (no `check`) a pass also needs the repair committed and pushed (`commit(cwd)` ->
    (sha, why)), a file changed, and each numbered point of the review answered.
    -> {kind: pass | fix_itself, why, usd, commit, repair_report}. Never passes on its own word."""
    d = data or load()
    if claude is None:
        from ..autopilot.run import claude
    r = d["reviewer"]
    task, result = whole(task, result, d)
    points = review_points(why)
    ask = POINT_ASK * bool(points)
    out = claude(f"The worker failed this task twice. Fix it yourself, in the working tree, then stop.\n{ask}\nTASK:\n"
                 f"{task}\n\nLAST RESULT:\n{result}\n\n"
                 f"WHAT IS WRONG:\n{why}\n", cwd=cwd, max_turns=int(r["turns"]) * 4,
                 timeout=_wall(r["wall_minutes"]), model=r["model"], role="reviewer")
    res = out.get("result") if isinstance(out.get("result"), dict) else {}
    said = str(res.get("result", "") or out.get("stdout", ""))
    ok, text = check() if check else run_acceptance(accept, cwd, run=run, timeout=d["verdict"].get("accept_timeout_s"))
    base = {"usd": res.get("total_cost_usd"), "accept_ok": ok, "commit": "", "repair_report": said[-3000:],
            "last_review": str(why)[-3000:]}
    return _after(base, ok, text, check, said, points, commit, cwd)


def stamp():
    return time.strftime("%Y-%m-%d %H:%M:%S")
