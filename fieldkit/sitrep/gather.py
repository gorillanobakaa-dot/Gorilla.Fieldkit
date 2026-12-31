"""`fieldkit sitrep gather`: every fact a sitrep needs, collected by one deterministic command, no model (plan P34).

    fieldkit sitrep gather [--json] [--hours 24]                the facts
    fieldkit sitrep gather --render [--lang ro] [--order classic] [--md]   the facts in the sitrep shape, checked
    fieldkit sitrep gather --words                              one Haiku call turns the render into prose (optional)

Why (owner, 2026-11-12): a sitrep was written by the strongest model after a dozen of its own Bash calls, each of
which re-sent the whole conversation. The facts are in files and one `gh` call; the shape is already a template.
Here the harness reads the facts and fills the template the same way every time: 0 tokens. A model is called only
for `--words`, and counsel.prose_ask never lets that be above Haiku.

Every source is read on its own: one that fails is `{"error": ...}` in its slot and the rest still come back (an
unreachable GitHub, a missing state folder). A fact that could not be read is said, never left out silently.
"""
import functools
import json
import os
import re
import subprocess
from fieldkit import proc as fkproc
import sys
import threading
import time
from pathlib import Path
from fieldkit.core.settings import load_yaml


HERE = Path(__file__).parent
ENDED = ("done", "failed", "blocked", "died", "not-started")
TAG = re.compile(r"^(\[[A-Z0-9\-]+\]\s*)+#?\s*(\[[A-Z0-9\-]+\]\s*)?#?\s*")


#: gh reads the repository of the folder it runs in: always Fieldkit's own, whatever folder the person is in
REPO = Path(__file__).resolve().parents[2]
#: seconds one source may take (E10 finding 8: the menu sat on "One moment..." for minutes on a busy machine); a source
#: past it is named in its slot and the rest of the report comes back
SOURCE_S = 25.0
#: a person at the keyboard sees one line per source on stderr as it is read ("reading jobs...")
SAY_STEPS = False
NAMES = {"tasks": "jobs", "prs": "GitHub pull requests", "merged": "GitHub merges", "sessions": "sessions",
         "builds": "builds", "inbox": "inbox", "ideas": "ideas", "defects": "defects", "watchers": "watchers",
         "net": "the Zero net", "tidy": "repositories", "progress": "the plan"}


_LAST = [0]


def step(text):
    """The one progress line, replaced in place (owner test 2: 13 "reading..." lines before the report was noise)."""
    if SAY_STEPS:
        print("\r" + text.ljust(max(_LAST[0], len(text))), end="", file=sys.stderr, flush=True)
        _LAST[0] = len(text)


def step_done():
    """Wipe the progress line: nothing of it stays above the report."""
    if SAY_STEPS and _LAST[0]:
        print("\r" + " " * _LAST[0] + "\r", end="", file=sys.stderr, flush=True)
        _LAST[0] = 0


def source_seconds():
    try:
        return float(os.environ.get("FIELDKIT_SOURCE_S") or SOURCE_S)
    except ValueError:
        return SOURCE_S


def _try(fn, *a, **k):
    """One source, on its own: its value, or {"error": ...} when it failed or took longer than `source_seconds()`."""
    name = NAMES.get(fn.__name__, fn.__name__)
    step(f"reading {name}...")
    box = {}

    def work():
        try:
            box["v"] = fn(*a, **k)
        except Exception as e:  # noqa: BLE001 - one source failing never costs the others
            box["v"] = {"error": f"{type(e).__name__}: {str(e)[:160]}"}
    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(source_seconds())
    if t.is_alive():
        step(f"{name}: no answer after {source_seconds():g} s, left out")
        return {"error": f"timed out after {source_seconds():g} s ({name})"}
    return box["v"]


def plain(text):
    """`text` without the plan codes and bare PR numbers the sitrep check refuses (rules.yaml banned.plan_codes)."""
    from . import plan_codes
    for pat in plan_codes():
        text = re.sub(pat, "", text)
    text = re.sub(r"\(\s*\)|\[\s*\]", "", text)
    text = re.sub(r"\s*:(?:\s*:)+", ":", re.sub(r"\s+:", ":", text))    # G17.9: "Carry : : every" -> "Carry: every"
    text = re.sub(r",(?:\s*,)+", ",", re.sub(r"\s+,", ",", text))       # "Rows , , , x" -> "Rows, x"
    text = re.sub(r"(?<![\w-])-(?=[a-z])", "", text)                     # "-rules-x" left by a removed code -> "rules-x"
    return re.sub(r"\s{2,}", " ", text).strip(" :-")


WORDS_MAX = 18                                          # whole words only; a sentence holding a title stays under 25
CLAUSE = re.compile(r"(?<=[:;,])\s+|\s+[-\u2013\u2014]\s+|\s+(?=\()")


def short(title, n=70):
    """A title in whole words: when it is long it ends at a clause (never "gener..." or "br..."); the renderer wraps it.
    The first clause is always kept whole, however long (owner test 2: a cut word is a question the reader cannot answer)."""
    t = TAG.sub("", (title or "").strip().splitlines()[0] if (title or "").strip() else "")
    t = plain(t) or t
    if len(t) <= n:
        return t
    out = ""
    for part in CLAUSE.split(t):
        nxt = (out + " " + part).strip() if out else part
        if out and len(nxt) > (n if len(out) >= n // 2 else n + 40):     # too little said so far: one more clause
            break
        out = nxt
    out = out.rstrip(" ,;:-") or t
    return " ".join(out.split()[:WORDS_MAX]).rstrip(" ,;:-")   # never "page N of M,," in the report; a title is a few words, not a sentence of its own


@functools.lru_cache(maxsize=20000)
def _epoch(at):
    """-> the seconds of a ledger stamp (a ledger of 7,000 lines asks for the same stamps again and again), or None."""
    try:
        return time.mktime(time.strptime(at, "%Y-%m-%d %H:%M:%S"))
    except (ValueError, TypeError, OverflowError):
        return None


def _age_h(at, now):
    e = _epoch(at)
    return 1e9 if e is None else (now - e) / 3600


# ---- sources -------------------------------------------------------------------------------------------------------
def log_tail(path, n=3):
    from ..core import filecache
    try:
        lines = [l.rstrip() for l in filecache.tail_text(path, 1 << 16).splitlines() if l.strip()]      # a job log can be 100 MB
    except (OSError, TypeError, ValueError):
        return []
    return [l[:160] for l in lines[-n:]]


def _rows_in(text, tid, most=2):
    """-> the Board table lines of PLAN.md that name the task id (at most `most`), found in the whole text at once: with
    1,300 jobs the lines are not looked at one by one for each of them."""
    out, at = [], text.find(tid)
    while at >= 0 and len(out) < most:
        end = text.find("\n", at)
        end = len(text) if end < 0 else end
        line = text[text.rfind("\n", 0, at) + 1:end]
        if "|" in line:
            out.append(line.strip()[:200])
        at = text.find(tid, end)
    return out


def tasks(now=None, hours=24, alive=None, ledger=None, plan_file=None):
    """-> {"running": [...], "blocked": [...], "died": [...], "done": [...]} for the last `hours` (running always)."""
    from ..lifecycle import tasks as T
    now = now or time.time()
    led = {k: dict(v) for k, v in (ledger if ledger is not None else T.ledger()).items()}   # settle() on a copy
    T.settle(led, **({"alive": alive} if alive else {}))
    out = {"running": [], "blocked": [], "died": [], "done": [], "failed": [], "not-started": []}
    plan_text = None
    for t in led.values():
        st = t.get("status", "?")
        key = "running" if st == "started" else st
        if key not in out:
            continue
        if key != "running" and _age_h(t.get("reported") or t.get("at"), now) > hours:
            continue
        row = {k: t.get(k) for k in ("id", "status", "on", "model", "branch", "pr", "at", "note", "answer")
               if t.get(k)}
        row["title"] = short(t.get("title"))
        if key in ("running", "blocked", "died", "failed"):
            row["log_tail"] = log_tail(t.get("log"))
        if plan_text is None:
            try:
                from ..lifecycle import board
                plan_text = (Path(plan_file) if plan_file else board.plan_file()).read_text(encoding="utf-8")
            except (OSError, ValueError, ImportError):
                plan_text = ""
        row["board"] = _rows_in(plan_text, t["id"])
        out[key].append(row)
    return out


def ci_state(rollup):
    """-> "failing" | "pending" | "passing" | "none" from a gh statusCheckRollup list."""
    states = [(c.get("conclusion") or c.get("state") or c.get("status") or "").upper() for c in rollup or []]
    if not states:
        return "none"
    if any(s in ("FAILURE", "ERROR", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED") for s in states):
        return "failing"
    if any(s in ("PENDING", "IN_PROGRESS", "QUEUED", "WAITING", "EXPECTED", "") for s in states):
        return "pending"
    return "passing"


def prs(run=fkproc.run):
    r = run(["gh", "pr", "list", "--state", "open", "--limit", "30", "--json",
             "number,title,headRefName,statusCheckRollup"], capture_output=True, text=True, timeout=40, cwd=str(REPO))
    if r.returncode != 0:
        return {"error": "gh: " + ((r.stderr or r.stdout or "no answer").strip().splitlines() or ["?"])[0][:140]}
    return [{"number": p["number"], "title": short(p.get("title")), "branch": p.get("headRefName"),
             "ci": ci_state(p.get("statusCheckRollup"))} for p in json.loads(r.stdout or "[]")]


def merged(run=fkproc.run, now=None, hours=24):
    """-> the pull requests merged in the last `hours` (one gh call, only when a sitrep is asked for)."""
    now = now or time.time()
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - hours * 3600))
    r = run(["gh", "pr", "list", "--state", "merged", "--limit", "100", "--search", f"merged:>={since}", "--json",
             "number,title,mergedAt"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=40,
             cwd=str(REPO))
    if r.returncode != 0:
        return {"error": "gh: " + ((r.stderr or r.stdout or "no answer").strip().splitlines() or ["?"])[0][:140]}
    return [{"number": p["number"], "title": short(p.get("title"))} for p in json.loads(r.stdout or "[]")
            if (p.get("mergedAt") or since) >= since]


def sessions(now=None, hours=24, rows=None):
    """-> the visible desktop sessions active in the last `hours` (read from the app's records, nobody woken)."""
    from ..lifecycle import desktop
    now = now or time.time()
    return [{"id": s["id"], "title": short(s["title"] or "untitled"), "age_min": int((now - s["last"]) // 60)}
            for s in sorted(desktop.sessions() if rows is None else rows, key=lambda s: -s["last"])
            if not s["archived"] and now - s["last"] < hours * 3600]


def builds(root=None):
    """-> one row per emerge recipe that has a last report: {recipe, ok, at}."""
    from ..core import settings
    base = Path(root) if root else Path(settings.state_root()) / "state" / "emerge"
    out = []
    for p in sorted(base.glob("*/last-report.json")) if base.is_dir() else []:
        try:
            rep = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.append({"recipe": p.parent.name, "ok": rep.get("ok"),
                    "at": time.strftime("%Y-%m-%d %H:%M", time.localtime(p.stat().st_mtime))})
    return out


def inbox():
    from ..autopilot import inbox as I
    return [{"n": it.get("n") or it.get("id"), "title": short(it.get("title"), 90), "why": (it.get("why") or "")[:160],
             "if_approve": it.get("if_approve") or "", "if_leave": it.get("if_leave") or "",
             "do": not (it.get("options") or it.get("if_approve"))}
            for it in I.items("open")]


def ideas():
    from .. import ideas as I
    return [{"id": e["id"], "title": short(e["title"], 90)} for e in I.listing("parked")]


def defects():
    from .. import refusals
    today = time.strftime("%Y-%m-%d")
    live = [d for d in refusals.defects().values() if d.get("status") == "open"]
    return {"open": refusals.open_count(), "new_today": sum(1 for d in live if str(d.get("opened", "")).startswith(today)),
            "blocking": sum(1 for d in live if d.get("blocks"))}


def merged_today():
    """The one merges-today number: the KPI pass's own (no second count that could disagree). None when never read."""
    from ..github import kpi
    try:
        v = (kpi.saved() or {}).get("merged_today")
    except Exception:  # noqa: BLE001
        return None
    return v if isinstance(v, int) else None


def watchers():
    """-> the running `task watch` / `ci-wait` processes (Linux; empty elsewhere)."""
    if not sys.platform.startswith("linux"):
        return []
    r = fkproc.run(["ps", "-eo", "pid,args"], capture_output=True, text=True, timeout=10)
    return [{"pid": int(l.split(None, 1)[0]), "what": l.split(None, 1)[1][:100]} for l in r.stdout.splitlines()[1:]
            if re.search(r"fieldkit.*(task watch|ci-wait)", l) and "grep" not in l and "ps -eo" not in l]


def net(now=None):
    from ..zero import net as N
    n = N.load_net()
    roll = N.roll(n, now or time.time())
    rows = roll.get("rows") or []
    counts = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return {"zero": N.zero_of(n) or "", "epoch": n.get("epoch"), "stations": counts}


def tidy(repo=None):
    """-> {"verdict": "TIDY OK" | "TIDY N open", "open": [...]} from a fast read-only tidy status snapshot."""
    from ..core import settings
    from ..tidy import cli as tidy_cli, inventory as tidy_inv
    root = Path(repo) if repo else settings.state_root()
    data = tidy_inv.snapshot(root)
    return {"verdict": tidy_cli.headline(data["open"]), "open": data["open"]}


def progress(root=None):
    """The plan's own numbers, read by plan_progress (no new data source): % done overall and per kind of row."""
    from .. import plan_progress
    return plan_progress.percent_lines(plan_progress.report(root, every=None))


def github(now=None):
    """GitHub in one line from `fieldkit gh` (30 s cache, read-only): the verdict and the runner counts."""
    from ..github import ghnow
    res = ghnow.cached("@me", None, now) or ghnow.snapshot(now=now)
    ghnow.save(res, "@me", None)
    p = res.get("prs") or {}
    ci = {"red": "failing", "conflicting": "failing", "running": "pending", "waiting": "pending", "green": "passing",
          "no_ci": "none"}
    return {"verdict": res["verdict"], "runners": {k: [v["busy"], v["limit"], v["waiting"]]
                                                   for k, v in res["runners"].items()},
            "prs": {"open": p.get("open", 0), **{k: p.get(k, 0) for k in ci}},
            "pr_items": [{"number": x["number"], "title": short(x["title"]), "branch": "", "ci": ci.get(x["state"], "none")}
                         for x in p.get("items", [])]}


def slots():
    """G12.3: the one SLOTS line (lifecycle/slotfill.slots_line)."""
    from ..lifecycle import watch
    return watch.slots_line_safe() or None


def roadmap_line():
    """G19.504 step 2: where the owner's roadmap and plan copy are, from state/roadmaps.yaml (one line, read-only)."""
    from ..roadmap import cli
    outs = [cli.job_out(n, j) for n, j in cli.load_jobs().items()]
    outs = [o for o in outs if o.is_absolute()]
    return f"Roadmap and plan copy: {outs[0].parent}" if outs else None


def _roadmap_lines(f):
    x = f.get("roadmap")
    return [x] if isinstance(x, str) and x else []


def _roadmap_fact(kw, real):
    return kw.get("roadmap", _try(roadmap_line) if real else None)


def some(names, now=None, hours=24):
    """-> {name: its facts} for these sources and no other. 2026-12-31: the review draft uses five of them and asked for all
    twelve, among them the state of every work folder and the whole history of the plan: 24 seconds of a 2010 laptop."""
    now = now or time.time()
    read = {"tasks": lambda: _try(tasks, now, hours), "prs": lambda: _try(prs), "sessions": lambda: _try(sessions, now, hours),
            "inbox": lambda: _try(inbox), "defects": lambda: _try(defects)}
    out = {n: read[n]() for n in names}
    step_done()
    return out


def collect(now=None, hours=24, **kw):
    now = now or time.time()
    real = bool(kw.get("github"))              # only the real sitrep reads GitHub; injected facts never do
    out = {"at": time.strftime("%Y-%m-%d %H:%M", time.localtime(now)), "hours": hours,
           "tasks": _try(tasks, now, hours, **{k: kw[k] for k in ("alive", "ledger", "plan_file") if k in kw})}
    if real:                                   # from any folder: GitHub is read once, by the same door as `fk gh`
        out["github"] = _try(github, now)
        g = out["github"]
        ok = isinstance(g, dict) and "prs" in g
        out["prs"] = g["pr_items"] if ok else (g if isinstance(g, dict) else {"error": "GitHub was not read"})
        out["prs_counts"] = g["prs"] if ok else None
        out["merged"] = []
        out["merged_n"] = merged_today()
    else:
        out["prs"] = _try(prs, *([kw["run"]] if "run" in kw else []))
        out["merged"] = _try(merged, kw.get("run", fkproc.run), now, hours)
    out.update({"sessions": _try(sessions, now, hours, kw.get("session_rows")), "builds": _try(builds, kw.get("builds_root")),
                "inbox": _try(inbox), "ideas": _try(ideas), "defects": _try(defects),
                "progress": _try(progress, kw.get("progress_root")), "watchers": _try(watchers), "net": _try(net, now),
                "tidy": _try(tidy, kw.get("tidy_repo")),
                "slots": kw["slots"] if "slots" in kw else (_try(slots) if real else None),
                "roadmap": _roadmap_fact(kw, real)})
    step_done()
    return out


# ---- render: the facts into the sitrep shape, no model --------------------------------------------------------------
def phrases():
    return load_yaml((HERE / "gather_phrases.yaml").read_text(encoding="utf-8"))


def _say(ph, lang, key, **kw):
    t = (ph.get(lang) or {}).get(key) or ph["en"][key]
    return t.format(**kw)


def _n(x, key=None):
    if isinstance(x, dict) and "error" in x:
        return None
    return len(x[key] if key else x)


def not_read(f, say):
    """-> [one line] naming the sources that failed, or []; GitHub has a line of its own. The net line was missing from every
    sitrep and nothing said so (2026-12-24)."""
    lost = [NAMES[k] for k in ("tasks", "sessions", "builds", "inbox", "ideas", "defects", "progress", "watchers", "net", "tidy")
            if isinstance(f.get(k), dict) and "error" in f[k]]
    return [say("source_lost", names=", ".join(lost))] if lost else []


def ask_title(title):
    """An inbox title as the object of "Decide: ...": no second "Decide:", no question mark that splits the sentence."""
    t = re.sub(r"^\s*((decide|de decis)\s*:\s*)+((choose|alege)\s*:\s*)?|^\s*(choose|alege)\s*:\s*", "", str(title or ""), flags=re.I)
    return t.rstrip(" ?!.") or str(title or "")


ROW_CODE = re.compile(r"\b[A-Za-z]{1,2}\d+(?:\.\d+)*[a-z]?\b")          # g13.5, F17, Q10: an internal code, never for the owner
ASK_WORDS = 25                                                          # the sitrep rule: one sentence, 25 words at most


def _own_sentence(text):
    """The item's own first sentence, whole; "" when it has none or holds an internal code (never cut, never guessed)."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    first = re.split(r"(?<=[.!?])\s", t, maxsplit=1)[0].rstrip(" .!?;:") if t else ""
    return "" if ROW_CODE.search(first) else first


def ask_line(s, i):
    """One owner item by itself, in ONE whole sentence: what to do, what yes does, what no does, from the item's own plain
    fields (if_approve, if_leave). A missing field is said so; a sentence over the word limit points at the item instead of
    being cut (owner test 1, 2026-12-19: "because g13.5 needs a person at; yes: done as asked")."""
    if not any(str(i.get(k) or "").strip() for k in ("why", "if_approve", "if_leave")):    # a bare fact: the short form
        return s("ask_do" if i.get("do") else "ask", title=short(ask_title(i["title"]), 90), n=i["n"])
    own_yes, own_no = _own_sentence(i.get("if_approve")), _own_sentence(i.get("if_leave"))
    yes, no = own_yes or s("ask_yes_missing"), own_no or s("ask_no_missing")
    key = "ask_do_full" if i.get("do") else "ask_full"
    title = short(ask_title(i["title"]), 90)
    line = s(key, title=title, n=i["n"], yes=yes[0].lower() + yes[1:], no=no[0].lower() + no[1:])
    why = _own_sentence(i.get("why"))                    # the item's own reason, whole, only when it fits and holds no code
    brief = s("ask_long" if own_yes or own_no else "ask_bare", title=title, n=i["n"])
    tail = f"(inbox [{i['n']}])"
    if why:
        because = ", " + s("ask_because", why=why[0].lower() + why[1:])
        for cand in (line, brief):
            marked = re.sub(re.escape(tail) + r"( ?;)", lambda m: tail + because + m.group(1), cand, count=1)
            if len(marked.split()) <= ASK_WORDS:
                return marked
    if len(line.split()) <= ASK_WORDS:
        return line
    words = title.split()                                # too long: cut the title word by word until it fits
    while True:
        out = s("ask_do" if i.get("do") else "ask", title=" ".join(words), n=i["n"])
        if len(out.split()) <= ASK_WORDS or len(words) <= 1:
            return out
        words.pop()


def _cut(sentence, most):
    """One sentence as sentences of at most `most` words: it ends at its own ; - : or comma, else after `most` words."""
    parts = [sentence]
    for cut in (r"(?<=;)\s+|\s+(?=- )|(?<=:)\s+", r"(?<=,)\s+", r"\s+"):
        parts = [x for p in parts for x in (re.split(cut, p) if len(p.split()) > most else [p])]
    row = [parts[0]]
    for x in parts[1:]:
        if len(f"{row[-1]} {x}".split()) <= most:
            row[-1] += " " + x
        else:
            row.append(x)
    row = [x.removeprefix("- ") for x in row]
    row = row[:1] + [x[:1].upper() + x[1:] for x in row[1:]]
    return [x.rstrip(";:,") + "." for x in row[:-1]] + row[-1:]


ROWS_NAMED = re.compile(r"\b([Rr]ows?) %s(?:(?:,| and|) %s)*" % (ROW_CODE.pattern, ROW_CODE.pattern))


def rows_plain(line):
    """The line with a named plan row said in plain words: "row G19.250" -> "a plan row". 2026-12-28: the job-places
    line named the next row by its code, the page failed its own check and `fk sitrep` showed the person nothing."""
    return ROWS_NAMED.sub(lambda m: "a plan row" if m.group(1).lower() == "row" else "plan rows", str(line))


def fit(line, most=ASK_WORDS):
    """The line in sentences of at most `most` words. Other tools write some lines of this page (job slots, GitHub, the
    tidy check). 2026-12-24: two of them were 30 and 46 words long, the page failed its own check, and `fk status`
    showed the person nothing at all."""
    from . import _sentences
    return " ".join(x for sentence in _sentences(line) for x in _cut(sentence, most))


def fitted(sec):
    """Every section with its lines in short sentences. An ask keeps its one sentence: ask_line already counts its words."""
    return {h: lines if h == "What I need from you" else [fit(rows_plain(x)) for x in lines] for h, lines in sec.items()}


def running_jobs(f):
    """The running headless jobs of the facts, as hidden.job_row lines."""
    from . import hidden
    t = f.get("tasks")
    return [hidden.job_row(x) for x in t.get("running", [])] if isinstance(t, dict) and "error" not in t else []


def one_line(s, f, t, bad, prs_, inbox_):
    """The ONE line: every number the report shows later, in plain words, so nothing alarming first appears on the last page
    (owner test 2, finding 4). A number GitHub could not give is said "not read", never "?". Under the 25-word rule."""
    d = f["defects"] if isinstance(f.get("defects"), dict) else None
    c = f.get("prs_counts")
    n_prs = c["open"] if isinstance(c, dict) else (len(prs_) if isinstance(f["prs"], list) else None)
    ideas_ = len(f["ideas"]) if isinstance(f.get("ideas"), list) else 0
    kw = dict(run=len(t["running"]), bad=bad, prs=s("not_read") if n_prs is None else n_prs, inbox=len(inbox_), ideas=ideas_,
              defects=d["open"] if d else s("not_read"), new=d.get("new_today", 0) if d else 0,
              block=d.get("blocking", 0) if d else 0)
    n_merged = f["merged_n"] if isinstance(f.get("merged_n"), int) else None
    if n_merged is not None:
        line = s("one_line_merged", n=n_merged, **kw)
        if len(line.split()) <= 25:
            return line
    return s("one_line", **kw)


def zero_reason(res, s):
    """G19.512: the reason sentence for a zero merges count, or nothing. `s` is the phrase filler."""
    return [s("kpi_zero")] if res.get("merged_today") == 0 else []


def build_text(f, lang="en", order="ask-first"):
    """-> the markdown report (the seven headings, any language) for the facts `f`."""
    from . import heading, ORDER_ASK_FIRST, ORDER_CLASSIC
    ph = phrases()
    s = lambda k, **kw: _say(ph, lang, k, **{a: (plain(b) or b if a == "title" else b) for a, b in kw.items()})  # noqa: E731
    t = f["tasks"] if "error" not in f["tasks"] else {k: [] for k in ("running", "blocked", "died", "done", "failed",
                                                                          "not-started")}
    prs_ = f["prs"] if isinstance(f["prs"], list) else []
    inbox_ = f["inbox"] if isinstance(f["inbox"], list) else []
    bad = len(t["blocked"]) + len(t["died"]) + len(t["failed"])
    merged_ = f.get("merged") if isinstance(f.get("merged"), list) else []
    sess = f.get("sessions") if isinstance(f.get("sessions"), list) else []
    sec = {}
    sec["One line"] = [one_line(s, f, t, bad, prs_, inbox_)]
    sec["What I need from you"] = ([ask_line(s, i) for i in inbox_[:3]] or [s("ask_none")])
    sec["Where we started"] = [s("window", n=len(t["done"]) + bad + len(t["running"]), h=f["hours"])]
    n_merged = f["merged_n"] if isinstance(f.get("merged_n"), int) else (len(merged_) if merged_ else None)
    if n_merged is not None and (n_merged or sess):         # one number for merges, the KPI pass's own
        sec["Where we started"].append(s("window_more", prs=n_merged, sessions=len(sess), h=f["hours"]))
    happened = [s("t_" + k, title=x["title"], id=x["id"][-6:]) for k in ("done", "failed", "died", "blocked")
                for x in t[k]][:7]
    p = f.get("progress")
    if isinstance(p, dict) and "all" in p:
        sec["Where we started"].append(s("plan_start", rows=p["started_rows"], day=p["started"][:10]))
        sec["Where we started"].append(s("plan_pct", pct=p["all"], done=p["done"], live=p["live"], left=p["left"]))
        sec["Where we started"].append(s("plan_kinds", first=p["first"], added=p["added"]))
        sec["Where we started"].append(s("plan_trend_" + ("up" if p["per_day"] > 0 else "down"), n=format(abs(p["per_day"]), "g")))
    sec["What happened"] = happened or [s("nothing")]
    sec["What was achieved"] = [s("pr_of", title=x["title"], pr=x["pr"].rsplit("/", 1)[-1]) for x in t["done"]
                                if x.get("pr")][:5]
    sec["What was achieved"] += [s("pr_merged", n=p["number"], title=p["title"][:40]) for p in merged_[:5]]
    if len(merged_) > 5:
        sec["What was achieved"].append(s("merged_more", n=len(merged_) - 5))
    sec["What was achieved"] = sec["What was achieved"] or [s("nothing")]
    now_ = [s("t_running", title=x["title"], id=x["id"][-6:]) for x in t["running"]][:4]
    c = f.get("prs_counts")
    if isinstance(c, dict):
        now_.append(s("prs_counts", **c))
    else:
        now_ += [s("pr_" + p["ci"], n=p["number"], title=p["title"][:40]) for p in prs_[:5]]
    now_ += [s("session", title=x["title"][:40], age=x["age_min"]) for x in sess[:4]]
    # GitHub could not be read: said once, never as a 0 (E10 test 2, finding 10)
    failed = next((x for x in (f["prs"], f.get("merged")) if isinstance(x, dict) and "error" in x), None)
    if failed:
        now_.append(s("prs_unknown", why=failed["error"][:80]))
    now_ += [s("build_" + ("ok" if b["ok"] else "bad"), name=b["recipe"], at=b["at"]) for b in
             (f["builds"] if isinstance(f["builds"], list) else [])[:3]]
    if isinstance(f["net"], dict) and "stations" in f["net"]:
        now_.append(s("net", counts=", ".join(f"{v} {k.lower()}" for k, v in sorted(f["net"]["stations"].items()))
                      or "0"))
    if isinstance(f.get("slots"), str) and f["slots"]:
        now_.append(f["slots"])
    now_ += _roadmap_lines(f)
    now_ += not_read(f, s)
    if isinstance(f["watchers"], list) and f["watchers"]:
        now_.append(s("watchers", n=len(f["watchers"])))
    if isinstance(f.get("github"), dict) and "verdict" in f["github"]:
        now_.append(s("github", verdict=f["github"]["verdict"]))
    if isinstance(f.get("tidy"), dict) and "verdict" in f["tidy"]:
        now_.append(s("tidy", verdict=f["tidy"]["verdict"]))
    from ..github import kpi                          # G12.2: the KPI line of the last pass, no network
    res = kpi.saved()
    if res:                                           # short sentences, never one 44-word line (owner test 2, finding 8)
        q = lambda v: s("not_read") if v is None else v     # noqa: E731
        now_.append(s("kpi_goal", n=q(res.get("merged_today")), goal=res.get("goal")))
        now_.extend(zero_reason(res, s))              # G19.512: a zero says why and that it is one moment in time
        now_.append(s("kpi_machines", n=q(res.get("busy")), limit=res.get("limit")))
        now_.append(s("kpi_red", n=q(res.get("main_red_min"))))
        if res.get("top_blocker"):
            from ..github import findings                 # SABOTAGE: a roadblock line carries its finding id (R-xxxxxx)
            why = short(re.split(r"\s*\(", str(res["top_blocker"]), 1)[0], 80)
            fid = findings.roadblock_id("kpi", str(res["top_blocker"]).split(":")[0])
            now_.append(s("kpi_blocker", why=why).rstrip(".") + f" (finding {fid}).")
    sec["Where we are now"] = [s("numbers_key")] + (now_ or [s("nothing")])
    dd = f["defects"] if isinstance(f["defects"], dict) else {}
    left = [s("ideas", n=len(f["ideas"]))] if isinstance(f["ideas"], list) and f["ideas"] else []
    if dd.get("open"):
        left.append(s("defects", n=dd["open"], new=dd.get("new_today", 0), block=dd.get("blocking", 0)))
    left += [s("t_died_left", title=x["title"]) for x in t["died"]][:3]
    sec["What is left"] = left or [s("nothing")]
    run_ = running_jobs(f)
    sec["Hidden sessions"] = [s("hid", id=j["id"][-6:], rows=plain(j["rows"]) or j["rows"], state=j["state"],
                                pr=j["pr"].rsplit("/", 1)[-1]) for j in run_] or [s("hid_none")]
    sec = fitted(sec)
    out = []
    order_ = list(ORDER_CLASSIC if order == "classic" else ORDER_ASK_FIRST)
    order_.insert(order_.index("Where we are now") + 1, "Hidden sessions")
    for h in order_:
        out.append(f"# {heading(h, lang)}\n")
        for i, line in enumerate(sec[h], 1):
            out.append(f"{i}. {line}" if h in ("What happened", "What I need from you") else f"- {line}")
        out.append("")
    return "\n".join(out)


def render(f, lang="en", order="ask-first", md=False):
    """-> (text, check): the checked report. The check is sitrep.check; a FAIL is returned, never hidden."""
    from . import check, render as R
    text = build_text(f, lang, order)
    r = R(text, lang=lang, order=order, md=md)
    return ((r.get("text") if isinstance(r, dict) else r) or text), check(text, jobs=running_jobs(f))


def show(f, text, a):
    """The report on screen. At a person's console the asks come first with their keys, then the rest, paged "page N of M"
    from page 1; with no screen the exact fk inbox command stands under each ask."""
    from . import asks, heading
    from .. import pager
    items = (f.get("inbox") if isinstance(f.get("inbox"), list) else [])[:3]
    screen = False
    if items:
        try:
            from ..aliases import person_at_console
            screen = bool(person_at_console())
        except Exception:  # noqa: BLE001 - no console to ask at: print the commands
            screen = False
    cut = text.find(heading("Where we started", a.lang))
    if screen and cut > 0:
        print(text[:cut].rstrip("\n"))
        print("\n" + asks.word("keys"))
        asks.answer(items)
        text = text[cut:]
    pager.expect(text.rstrip("\n").split("\n"))
    print(text.rstrip("\n"))
    if items and not screen:
        print("\n".join(["", *asks.commands(items)]))


def numbers():
    """`fk sitrep numbers`: every number of the ONE LINE, what it is, which part it touches, what it does, its list."""
    data = load_yaml((HERE / "numbers.yaml").read_text(encoding="utf-8"))
    for d in data:
        print(f"{d['name'].upper()}\n  What: {d['what']}.\n  Part of Fieldkit: {d['part']}.\n  What it does: {d['effect']}.\n"
              f"  List them: {d['list']}\n")
    return 0


def alarm_line(hours, now=None):
    """The keeper's alarm ladder in one line, from its diary (no network); '' when it cannot be read."""
    try:
        from ..github import alarmladder
        return alarmladder.line((time.time() if now is None else now) - float(hours or 24) * 3600)
    except Exception:  # noqa: BLE001 - a report is never lost to its first line
        return ""


def first_line(a):
    """G19.229: the first line of the report: alarms raised, acted on, ignored. Printed unless --json; -> the line."""
    line = alarm_line(getattr(a, "hours", 24))
    if line and not getattr(a, "json", False):
        print(line)
    return line


def main(a):
    """cmd_sitrep's gather action: a is the argparse namespace."""
    global SAY_STEPS
    SAY_STEPS = bool(sys.stderr.isatty() or os.environ.get("FIELDKIT_STEPS")) and not getattr(a, "json", False)
    if getattr(a, "action", "") == "numbers":
        return numbers()
    f = collect(hours=getattr(a, "hours", 24), github=True)
    alarms = first_line(a)
    if getattr(a, "words", False):
        text = build_text(f, a.lang, a.order)
        from ..lifecycle import counsel
        r = counsel.prose_ask("Rewrite this status report as three short plain sentences for the owner, in language "
                              f"code {a.lang}. Keep every number. Add nothing.\n\n" + text)
        print(r["text"] if r["ok"] else f"(no prose: {r['why']})\n" + render(f, a.lang, a.order, a.md)[0])
        return 0
    if getattr(a, "render", False):
        text, chk = render(f, a.lang, a.order, a.md)
        if a.json:
            print(json.dumps({"text": text, "check": chk, "facts": f}, indent=1, ensure_ascii=False))
        elif not chk.get("ok"):                       # never shown raw: a gathered report passes its own check or says why
            print("The report failed its own check, so it is not shown:")
            print("\n".join("  " + p for p in chk.get("problems", [])[:8]))
            print("NEXT: fix the gatherer in fieldkit/sitrep/gather.py; never relax the check")
        elif getattr(a, "out", None):                 # the whole report in a file, never paged: the archive gate checks it
            with open(a.out, "w", encoding="utf-8") as fh:
                fh.write(text.rstrip("\n") + "\n")
            print(f"  wrote {a.out}\nNEXT: python -m fieldkit sitrep check {a.out}")
        else:
            show(f, text, a)
            print("NEXT: none, the report passed its check")
        return 0 if chk.get("ok") else 3
    print(json.dumps(dict(f, alarms=alarms), indent=1, ensure_ascii=False))
    return 0
