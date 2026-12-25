"""The money half of fieldkit models scorecard: what a FINISHED job really cost, per way of starting it.

A run is one agent session, priced from the token counts in its log times prices.json, each message id once. A chain
is every try of the same work: the Fieldkit ledger's plan row or brief chain when there is one, and for every user the
same pull request, branch, first message or session title. The route per kind of task is the start with the lowest real
dollars per finished job. The owner's formulas are a cross-check under it. Formulas, thresholds, log fields and words
are data (scorecard.yaml). A number with no record behind it is n/a with NO_DATA or NO_PRICE, never a guess.
"""
import collections
import datetime as dt
import glob
import hashlib
import json
import os
import re
from pathlib import Path

NA = "n/a"
PRICE_KEYS = ("input", "output", "cache_read", "cache_write_5m", "cache_write_1h")


FAMILY = re.compile(r"(haiku|sonnet|opus|fable)-\d")


def price_file(path=None):
    """-> the parsed price file; the standalone copy carries its own beside this module."""
    here = Path(__file__).resolve().parent
    for p in [Path(path)] if path else [here / "prices.json", here.parent / "tokens" / "prices.json"]:
        if p.is_file():
            return json.loads(p.read_text(encoding="utf-8"))
    raise FileNotFoundError("prices.json not found next to scorecard_cost.py or in fieldkit/tokens")


def prices(path=None):
    """-> {model id: [dated price entries]}; a model listed by two providers keeps the first one's price."""
    out = {}
    for provider in price_file(path)["providers"].values():
        for name, entries in (provider.get("models") or {}).items():
            out.setdefault(name, entries)
    return out


def prices_date(path=None):
    """-> the newest day a price page was read."""
    return max((p.get("rechecked") or p.get("fetched") or "" for p in price_file(path)["providers"].values()), default="")


def family(model):
    m = FAMILY.match(str(model or ""))
    return m.group(1) if m else str(model or "unknown")


def price_of(table, model, at=None):
    """-> the price entry for a transcript's model name, or None (never a price from a similar model)."""
    name = str(model or "").lower().split("[")[0]
    if name not in table:
        name = name.rsplit("-", 1)[0] if name.rsplit("-", 1)[-1].isdigit() and len(name.rsplit("-", 1)[-1]) == 8 else name
    day = (at or "")[:10]
    for e in table.get(name) or ():
        if (not day or e.get("from", "") <= day) and (not day or day <= e.get("to", "9999")):
            return e
    return None


def tokens(usage):
    made = usage.get("cache_creation") or {}
    out = {"input": usage.get("input_tokens") or 0, "output": usage.get("output_tokens") or 0,
           "cache_read": usage.get("cache_read_input_tokens") or 0,
           "cache_write_5m": made.get("ephemeral_5m_input_tokens") or 0,
           "cache_write_1h": made.get("ephemeral_1h_input_tokens") or 0}
    rest = (usage.get("cache_creation_input_tokens") or 0) - out["cache_write_5m"] - out["cache_write_1h"]
    if rest > 0:                                        # an old record with no split: the cheaper, 5 minute write
        out["cache_write_5m"] += rest
    return out


def dollars(tok, price, fast=False):
    prompt = tok["input"] + tok["cache_read"] + tok["cache_write_5m"] + tok["cache_write_1h"]
    over = price.get("over")
    if over and prompt > over["prompt_tokens"]:
        price = dict(price, **{k: over[k] for k in PRICE_KEYS if k in over})
    scale = price["fast"]["input"] / price["input"] if fast and price.get("fast") else 1
    return scale * sum(tok[k] * price.get(k, price["input"] if k.startswith("cache_write") else 0)
                       for k in PRICE_KEYS) / 1e6


def messages(sc, path, rows=None):
    """-> {message id: {at, model, tok, fast, side}}; a message written on several lines is one, at its largest."""
    out = {}
    sub = Path(path).parent / Path(path).stem / "subagents"
    for f, side in [(path, False)] + [(p, True) for p in sorted(glob.glob(os.path.join(glob.escape(str(sub)), "*.jsonl")))]:
        for r in (sc.usage_rows(rows) if rows is not None and not side else sc.jsonl(f)):   # the main file was read once
            msg = r.get("message")
            if r.get("type") != "assistant" or not isinstance(msg, dict) or not isinstance(msg.get("usage"), dict):
                continue
            key = msg.get("id") or r.get("uuid")
            if not key or str(msg.get("model", "")).startswith("<"):
                continue
            tok = tokens(msg["usage"])
            old = out.get(key)
            if old:
                old["tok"] = {k: max(v, tok[k]) for k, v in old["tok"].items()}
                continue
            out[key] = {"at": str(r.get("timestamp") or ""), "model": msg.get("model"), "tok": tok,
                        "fast": msg["usage"].get("speed") == "fast", "side": side or bool(r.get("isSidechain"))}
    return out


def price_try(msgs, table, seen, turns):
    """-> (dollars, re-read dollars of the first turns, the first turn ingested context); None with no token record;
    the model's name when the price file has no price for it."""
    mine = sorted(((k, m) for k, m in msgs.items() if k not in seen), key=lambda x: x[1]["at"])
    if not mine:
        return None
    total, reread, ingested, first = 0.0, 0.0, False, 0
    for key, m in mine:
        price = price_of(table, m["model"], m["at"])
        if not m["model"]:
            return None
        if not price:
            return str(m["model"])
        cost = dollars(m["tok"], price, m["fast"])
        total += cost
        if not m["side"] and first < turns:
            fresh = {k: (v if k in ("input", "cache_write_5m", "cache_write_1h") else 0) for k, v in m["tok"].items()}
            reread += dollars(fresh, price, m["fast"])
            ingested = ingested or any(fresh.values())
            first += 1
    seen.update(k for k, _ in mine)
    return total, reread, ingested


# ---- runs: one agent session, whatever agent wrote it -----------------------------------------------------------------
def raw(record, path):
    for key in str(path or "").split("."):
        record = record.get(key) if isinstance(record, dict) else None
    return record


def claude_runs(sc, sessions, desktop):
    out = []
    for s in sessions or ():
        d = (desktop or {}).get(s["id"]) or {}
        out.append({"id": s["id"], "agent": "claude", "at": s.get("at"), "task": s.get("task"), "text": s.get("text") or "",
                    "title": s.get("title") or d.get("title") or "", "cwd": s.get("cwd") or "",
                    "branches": set(s.get("branches") or ()), "prs": set(s.get("prs") or ()) | set(d.get("prs") or ()),
                    "committed": bool(s.get("committed")), "turns": s.get("turns") or 0, "path": s.get("path"),
                    "msgs": None, "usage_rows": s.get("usage_rows") if s.get("usage_of") == s.get("path") else None,
                    "model": sc.most(s["models"], "") or d.get("model") or sc.UNKNOWN,
                    "effort": sc.most(s["efforts"], "") or d.get("effort") or ""})
    return out


def log_lines(sc, path, torn):
    """A log's lines one at a time, never the whole file as one text (2026-12-25: this step took the run from 77 MB to
    293 MB; line by line it adds 7 MB). A file that cannot be read to its end is named in `torn`."""
    try:
        yield from sc._lines_of(path)
    except Exception:
        torn.append(path)


def jsonl_run(sc, name, adapter, path):
    """One log file of an agent whose adapter names its token fields (`tokens:`) -> a run."""
    want = adapter["tokens"]
    run = {"id": Path(path).stem, "agent": name, "at": None, "task": None, "text": "", "title": "", "cwd": "",
           "branches": set(), "prs": set(), "committed": False, "turns": 0, "path": None, "msgs": {}}
    models, efforts = collections.Counter(), collections.Counter()
    torn = []
    for line in log_lines(sc, path, torn):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if not isinstance(r, dict):
            continue
        run["at"] = run["at"] or sc.when(raw(r, adapter.get("time")))
        run["cwd"] = run["cwd"] or str(raw(r, want.get("cwd")) or "")
        branch = raw(r, want.get("branch"))
        if branch and branch not in ("HEAD", "main", "master"):
            run["branches"].add(branch)
        effort = raw(r, adapter.get("effort"))
        if effort:
            efforts[str(effort)] += 1
        if raw(r, want.get("role")) == "user":
            body = raw(r, want.get("content"))
            if isinstance(body, list):
                body = " ".join(str(p.get("text") or "") for p in body if isinstance(p, dict))
            if body and not str(body).lstrip().startswith(("<", "#")):    # the agent's own preambles
                run["turns"] += 1
                run["text"] = run["text"] or str(body).strip()[:1000]
        if any("git commit" in str(raw(r, c) or "") for c in want.get("commands") or ()):
            run["committed"] = True
        if r.get("type") != want["record"]:
            continue
        model = raw(r, want["model"])
        tok = {"input": raw(r, want["input"]) or 0, "output": raw(r, want["output"]) or 0,
               "cache_read": raw(r, want.get("cache_read")) or 0, "cache_write_1h": 0,
               "cache_write_5m": raw(r, want.get("cache_write")) or 0}
        if want.get("input_includes_cache"):
            tok["input"] = max(0, tok["input"] - tok["cache_read"] - tok["cache_write_5m"])
        key = raw(r, want.get("id")) or f"{run['id']}:{len(run['msgs'])}"
        run["msgs"][key] = {"at": str(r.get("timestamp") or ""), "model": model, "tok": tok, "fast": False, "side": False}
        models[sc.model_name(model)] += 1
    if torn:                                            # a missing zstandard or a torn file: no tokens, not a guess
        run["msgs"] = {}
    return run | {"model": sc.most(models, sc.UNKNOWN), "effort": sc.most(efforts, "")}


def read_runs(sc, cfg, since, platform=None, home=None, env=None):
    """-> (runs of agents whose logs carry tokens, {agent: [session files, why no tokens]}), Claude apart."""
    runs, silent = [], {}
    for name, adapter in cfg["agents"].items():
        if adapter["format"] == "claude":
            continue
        files = sc.files_of(adapter, "paths", platform, home, env)
        if not files:
            continue
        if not adapter.get("tokens"):
            silent[name] = [len(files), adapter.get("no_tokens") or "no token fields known for its logs"]
            continue
        got = [jsonl_run(sc, name, adapter, f) for f in files]
        runs += [r for r in got if r["at"] and r["at"] >= since]
    return runs, silent


def messages_of(sc, run):
    """-> the run's messages. A Claude run's table is built from its packed records each time and not kept: one run's
    table in memory at a time, not every run's."""
    if run["msgs"] is not None:
        return run["msgs"]
    return messages(sc, run["path"], run.get("usage_rows")) if run.get("path") else {}


# ---- chains: every try of the same work -------------------------------------------------------------------------------
def step_of(x):
    return f"{x['family']}-{x['effort']}"


def work_edges(sc, tries, ledger):
    """-> pairs of try ids that are the same work."""
    edges = list(sc.work_links(ledger.values()))
    rows, seen = {}, {}
    for tid, t in ledger.items():                       # the row brief names the plan row too
        name = str(t.get("brief") or "").replace("\\", "/").rsplit("/", 1)[-1]
        if name.startswith("row-"):
            edges.append((rows.setdefault((t.get("project"), name), tid), tid))
    for x in tries:
        keys = [("pr", k) for k in x["prs"]] if len(x["prs"]) == 1 else []
        where = re.split(r"[\\/]\.claude[\\/]worktrees[\\/]", x["cwd"])[0]
        if len(x["branches"]) == 1:
            keys += [("branch", b) for b in x["branches"]]
        if not x["ledger"]:                             # a user with no ledger still repeats a brief or a title
            text = " ".join(x["text"].lower().split())
            if len(text) >= 40:
                keys.append(("text", hashlib.sha256(text.encode("utf-8")).hexdigest()))
            title = sc._norm_title(x["title"])
            if len(title.split()) >= 3:
                keys.append(("title", where, title))
        for key in keys:
            if key in seen:
                edges.append((seen[key], x["id"]))
            seen[key] = x["id"]
    return edges


def group(ids, edges):
    parent = {i: i for i in ids}

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for a, b in edges:
        if a in parent and b in parent:
            parent[root(b)] = root(a)
    out = collections.defaultdict(list)
    for i in ids:
        out[root(i)].append(i)
    return list(out.values())


def own_sessions(sc, task, found, cost):
    """-> the runs that did this ledger job: started after it was given out, and not a command post that names it."""
    given = sc.when(task.get("at"))
    early = given - dt.timedelta(minutes=cost["start_slack_minutes"]) if given else None
    return [s for s in found if (not early or not s.get("at") or s["at"] >= early)
            and not re.search(cost["not_a_job_session"], s.get("title") or "", re.I)]


def tries_of(sc, records, cfg, since):
    """-> (every try, the ledger's jobs in the window, GitHub's PRs): a ledger job, or a run no ledger job claims."""
    cost = cfg["cost"]
    prs = {(p["repo"], p["number"]): p for p in (records.get("github") or {}).get("prs") or ()}
    by_branch = collections.defaultdict(list)
    for key, p in prs.items():
        by_branch[p["branch"]].append(key)
    runs = claude_runs(sc, records.get("sessions"), records.get("desktop")) + list(records.get("runs") or ())
    of_task, of_branch = collections.defaultdict(list), collections.defaultdict(list)
    for r in runs:
        if r["task"]:
            of_task[r["task"]].append(r)
        else:
            for b in r["branches"]:
                of_branch[b].append(r)
    ledger = {i: t for i, t in (records.get("tasks") or {}).items() if (sc.when(t.get("at")) or since) >= since}
    branch_jobs = collections.Counter(t.get("branch") for t in ledger.values() if t.get("branch"))
    tries, claimed = [], set()
    for tid, t in ledger.items():
        branch = t.get("branch") or ""
        found = of_task.get(tid) or (of_branch.get(branch, []) if branch_jobs[branch] == 1 else [])
        found = own_sessions(sc, t, found, cost)
        claimed.update(r["id"] for r in found)
        keys = [(m.group(1), int(m.group(2))) for m in [sc.PR_URL.search(str(t.get("pr") or ""))] if m]
        tries.append({"id": tid, "ledger": t, "runs": found, "at": sc.when(t.get("at")),
                      "prs": set(keys or by_branch.get(branch, [])), "branches": {branch} - {""}, "cwd": "",
                      "title": t.get("title") or "", "text": "", "committed": False, "chat": False})
    for r in runs:
        if r["id"] in claimed or r["task"] in ledger or re.search(cost["not_a_job_session"], r["title"], re.I):
            continue
        keys = set(r["prs"]) or {k for b in r["branches"] for k in by_branch.get(b, [])}
        tries.append({"id": r["id"], "ledger": None, "runs": [r], "at": r["at"], "prs": keys, "branches": r["branches"],
                      "cwd": r["cwd"], "title": r["title"], "text": r["text"], "committed": r["committed"],
                      "chat": r["turns"] > cost["max_user_turns"]})
    return tries, ledger, prs


def verdict(members, prs):
    """-> finished | failed | open | unproven, from records only."""
    states = {prs[k]["state"] for x in members for k in x["prs"] if k in prs}
    if "MERGED" in states:
        return "finished"
    ledger = [x for x in members if x["ledger"]]
    if ledger:
        status = ledger[-1]["ledger"].get("status")
        return {"done": "finished", "blocked": "failed", "failed": "failed", "not-started": "failed"}.get(status, "open")
    if "OPEN" in states:
        return "open"
    if "CLOSED" in states:
        return "failed"
    return "finished" if any(x["committed"] for x in members) else "unproven"


def build(sc, records, cfg, table, since):
    """-> (chains, left out {why: chains}, {model with no price: chains}, conversations {count, spent})."""
    cost = cfg["cost"]
    tries, ledger, prs = tries_of(sc, records, cfg, since)
    by_id = {x["id"]: x for x in tries}

    def order(x):
        return (x["at"] or since, x["id"])

    groups = [sorted((by_id[i] for i in g), key=order) for g in group(list(by_id), work_edges(sc, tries, ledger))]
    seen, chains, left, unpriced = set(), [], collections.Counter(), collections.Counter()
    talk = {"chains": 0, "spent": 0.0}
    for members in sorted(groups, key=lambda g: order(g[0])):
        done, missing, model_without_price = [], False, ""
        for x in members:
            msgs = {}
            for r in x["runs"]:
                msgs.update(messages_of(sc, r))
            priced = price_try(msgs, table, seen, cost["reread_turns"]) if msgs else None
            if isinstance(priced, str):
                model_without_price = priced
                continue
            if not priced:
                if x["ledger"] and not sc.not_run(x["ledger"], cfg):
                    missing = True                      # it ran (or may have) and its tokens are not on record
                continue
            models = collections.Counter(r["model"] for r in x["runs"])
            efforts = collections.Counter(r["effort"] for r in x["runs"] if r["effort"])
            effort = sc.most(efforts, "") or (x["ledger"] or {}).get("thinking") or sc.NOEFFORT
            done.append({"id": x["id"], "family": family(sc.most(models, sc.UNKNOWN)), "effort": effort,
                         "cost": priced[0], "reread": priced[1], "ingested": priced[2]})
        if model_without_price:
            unpriced[model_without_price] += 1
            left["NO_PRICE: a model has no price in prices.json"] += 1
            continue
        if missing:
            left["NO_DATA: a try has no token record"] += 1
            continue
        if not done:
            continue
        if any(x["chat"] for x in members):             # a long back and forth is not a job: its money is shown apart
            talk["chains"] += 1
            talk["spent"] += sum(x["cost"] for x in done)
            continue
        status = verdict(members, prs)
        if status == "open":
            left["still open, no result yet"] += 1
            continue
        if status == "unproven":
            left["NO_DATA: no merged PR, no commit, no ledger result, so finished is unproven"] += 1
            continue
        head = members[0]
        brief = head["text"][:600]
        try:
            path = (head["ledger"] or {}).get("brief")
            brief = Path(path).read_text(encoding="utf-8", errors="replace")[:600] if path else brief
        except OSError:
            pass
        chains.append({"key": (head["ledger"] or {}).get("plan") or (head["ledger"] or {}).get("hash") or head["id"],
                       "kind": sc.kind_of(head["title"], brief, cfg), "finished": status == "finished", "tries": done,
                       "total": sum(x["cost"] for x in done)})
    return chains, left, unpriced, talk


def mean(values):
    return sum(values) / len(values) if values else None


def calc(expr, names):
    """One formula of scorecard.yaml; None when a number it needs is missing or it would divide by nothing."""
    code = compile(expr, "scorecard.yaml", "eval")
    if any(names.get(n) is None for n in code.co_names):
        return None
    try:
        return eval(code, {"__builtins__": {}}, dict(names))     # repo data, no builtins
    except ZeroDivisionError:
        return None


def ladder(chains, table_cfg):
    """-> (passes, fails, directs) for one table: `start` is the first step, `steps` what a chain may contain."""
    start, direct, steps = table_cfg["start"], table_cfg["direct"], set(table_cfg["steps"])
    passes, fails, directs = [], [], []
    for c in chains:
        seq = [step_of(x) for x in c["tries"]]
        if seq[0] == direct and set(seq) == {direct}:
            directs.append(c)
        if not set(seq) <= steps or seq[0] != start:
            continue
        if set(seq) == {start}:
            if c["finished"]:
                passes.append(c)
        elif not table_cfg.get("needs") or table_cfg["needs"] in seq:
            fails.append(c)
    return passes, fails, directs


def figures(passes, fails, directs, table_cfg, cost, p_in):
    """-> one row's numbers by the owner's formulas."""
    start = table_cfg["start"]
    sunk, esc, rereads, added = [], [], 0, False
    for c in fails:
        seq = [step_of(x) for x in c["tries"]]
        finishing = seq[-1] if seq[-1] != start else max(s for s in seq if s != start)
        sunk.append(sum(x["cost"] for x in c["tries"] if step_of(x) != finishing))
        run = [x for x in c["tries"] if step_of(x) == finishing]
        extra = 0
        if not run[0]["ingested"]:
            extra, added = cost["context_tokens"] * p_in / 1e6, True
        esc.append(sum(x["cost"] for x in run) + extra)
        rereads += sum(1 for a, b in zip(seq, seq[1:]) if a != b)
    n = {"N_pass": len(passes), "N_fail": len(fails), "N_o_dir": len(directs)}
    n["N"] = n["N_pass"] + n["N_fail"]
    n["C_sp"] = mean([c["total"] for c in passes])
    n["C_sf"] = mean(sunk)
    n["C_o_esc_tot"] = mean(esc)
    n["C_o_dir"] = mean([c["total"] for c in directs])
    n["C_ctx"] = cost["context_tokens"] * p_in / 1e6
    biased = n["N_o_dir"] < cost["min_direct"]
    n["C_o_base"] = n["C_o_esc_tot"] if biased else n["C_o_dir"]
    f = cost["formulas"]
    n["p_f"] = calc(f["p_f"], n)
    use = dict(n)                                       # a term weighted by zero needs no record
    if n["p_f"] == 0:
        use.update(C_sf=0, C_o_esc_tot=0)
    if n["p_f"] == 1:
        use.update(C_sp=0)
    n["E_A"] = calc(f["E_A"], use)
    n["E_B"] = calc(f["E_B"], n)
    clamp = n["C_o_base"] is not None and n["C_sp"] is not None and n["C_o_base"] <= n["C_sp"]
    n["p_f_star"] = 0.0 if clamp else calc(f["p_f_star"], n)
    n["Delta"] = calc(f["Delta"], n)
    n["Waste_Sonnet"] = 0.0 if not n["N_fail"] and n["N"] else calc(f["Waste_Sonnet"], n)
    n["Waste_Ctx"] = rereads * n["C_ctx"] if n["N"] else None
    n["Total_Savings"] = calc(f["Total_Savings"], n)
    if n["Delta"] is not None:                          # E_A > E_B decides; p_f > p_f* says the same thing
        n["Route"] = "DIRECT_OPUS" if n["Delta"] > 0 else "SONNET_FIRST"
    elif n["p_f"] is not None and n["p_f_star"] is not None:
        n["Route"] = "DIRECT_OPUS" if n["p_f"] > n["p_f_star"] else "SONNET_FIRST"
    else:
        n["Route"] = None
    flags = []
    if n["N"] < cost["min_jobs"]:
        flags.append("LOW_SAMPLE")
    if biased:
        flags.append("BIASED_CO")
    if fails:
        flags.append("CTX_ADDED" if added else "CTX_INCLUDED")
    if any(n[k] is None for k in ("p_f", "p_f_star", "C_sp", "C_sf", "C_o_base", "C_o_esc_tot", "E_A", "E_B",
                                  "Waste_Sonnet", "Waste_Ctx", "Total_Savings")):
        flags.append("NO_DATA")
    n["Flags"] = flags
    return n


def money(v):
    return NA if v is None else f"-${-v:,.2f}" if v < 0 else f"${v:,.2f}"


def percent(v):
    return NA if v is None else f"{v * 100:.1f}"


def markdown_table(head, lines):
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(x) + " |" for x in lines]


def formula_table(chains, table_cfg, cost, p_in):
    """-> (rows by category sorted by Total_Savings, the TOTAL row)."""
    by = collections.defaultdict(list)
    for c in chains:
        by[c["kind"]].append(c)
    rows = []
    for kind, mine in sorted(by.items()):
        n = figures(*ladder(mine, table_cfg), table_cfg, cost, p_in)
        if n["N"] or n["N_o_dir"]:
            rows.append(dict(n, Category=kind))
    rows.sort(key=lambda r: (r["Total_Savings"] is None, -(r["Total_Savings"] or 0), r["Category"]))
    fails, n_all = sum(r["N_fail"] for r in rows), sum(r["N"] for r in rows)

    def total(key):
        got = [r[key] for r in rows if r[key] is not None]
        return sum(got) if got else None

    foot = {"Category": "TOTAL", "N": n_all, "p_f": fails / n_all if n_all else None,
            "Waste_Sonnet": total("Waste_Sonnet"), "Waste_Ctx": total("Waste_Ctx"),
            "Total_Savings": total("Total_Savings"),
            "Flags": ["NO_DATA"] if not rows or any(r["Total_Savings"] is None for r in rows) else []}
    return rows, foot


def formula_line(r):
    foot = r["Category"] == "TOTAL"
    blank = "-" if foot else NA
    return [r["Category"], str(r["N"]), percent(r["p_f"]), "-" if foot else percent(r["p_f_star"])] + \
        [blank if foot else money(r[k]) for k in ("C_sp", "C_sf", "C_o_base", "C_o_esc_tot", "E_A", "E_B")] + \
        [money(r[k]) for k in ("Waste_Sonnet", "Waste_Ctx", "Total_Savings")] + \
        ["-" if foot else r["Route"] or NA, " ".join(r["Flags"])]


def real_rows(chains, routes, cost):
    """The money that really left, per category. `routes` gives C_o_base and BIASED_CO from the owner's table."""
    by = collections.defaultdict(list)
    for c in chains:
        by[c["kind"]].append(c)
    out = []
    for kind, mine in list(sorted(by.items())) + [("TOTAL", chains)]:
        done = [c for c in mine if c["finished"]]
        spent = sum(c["total"] for c in mine)
        wasted = spent - sum(c["tries"][-1]["cost"] for c in done)
        reread = sum(x["reread"] for c in mine for x in c["tries"][1:])
        if kind == "TOTAL":
            same = [r["same"] for r in out if r["same"] is not None]
            known = [r for r in out if r["same"] is not None]
            same, against = (sum(same), sum(r["spent"] for r in known)) if known else (None, None)
            biased = any(r["biased"] for r in out)
        else:
            row = routes.get(kind) or {}
            base = row.get("C_o_base")
            same, against = (None if base is None else len(done) * base), spent
            biased = row.get("N_o_dir", 0) < cost["min_direct"]
        lens = [len(c["tries"]) for c in mine]
        out.append({"Category": kind, "chains": len(mine), "finished": len(done), "never": len(mine) - len(done),
                    "tries_mean": mean(lens), "tries_max": max(lens, default=0), "spent": spent,
                    "per_finished": spent / len(done) if done else None, "wasted": wasted, "reread": reread,
                    "same": same, "difference": None if same is None else against - same, "biased": biased})
    return out


def real_line(r):
    share = lambda v: f"{money(v)}, {percent(v / r['spent'] if r['spent'] else None)}%"      # noqa: E731
    mark = " BIASED_CO" if r["biased"] else ""
    return [r["Category"], str(r["chains"]), str(r["finished"]), str(r["never"]),
            NA if r["tries_mean"] is None else f"{r['tries_mean']:.2f}, {r['tries_max']}", money(r["spent"]),
            money(r["per_finished"]), share(r["wasted"]), share(r["reread"]),
            money(r["same"]) + ("" if r["same"] is None else mark), money(r["difference"])]


def ladder_lines(chains, cost):
    by = collections.defaultdict(list)
    for c in chains:
        by[">".join(step_of(x) for x in c["tries"])].append(c)
    out = []
    for name, mine in sorted(by.items(), key=lambda x: (-len(x[1]), x[0])):
        done = sum(c["finished"] for c in mine)
        out.append(cost["ladder_line"].format(ladder=name, chains=len(mine), finished=done,
                                              per=money(sum(c["total"] for c in mine) / done if done else None)))
    return out


# ---- the deciding table: real dollars per finished job, by the way the job was started ---------------------------------
def by_start(chains, cost):
    """-> [rows] per kind (and `all`) x first model and effort."""
    by = collections.defaultdict(list)
    for c in chains:
        for kind in (c["kind"], "all"):
            by[(kind, step_of(c["tries"][0]))].append(c)
    out = []
    for (kind, start), mine in sorted(by.items(), key=lambda x: (x[0][0] != "all", x[0][0], -len(x[1]), x[0][1])):
        done = sum(c["finished"] for c in mine)
        spent = sum(c["total"] for c in mine)
        lens = [len(c["tries"]) for c in mine]
        flags = (["LOW_SAMPLE"] if len(mine) < cost["min_jobs"] else []) + ([] if done else ["NO_DATA"])
        out.append({"Category": kind, "start": start, "chains": len(mine), "finished": done,
                    "unfinished_share": (len(mine) - done) / len(mine), "tries_mean": mean(lens), "tries_max": max(lens),
                    "spent": spent, "per_finished": spent / done if done else None,
                    "wasted": spent - sum(c["tries"][-1]["cost"] for c in mine if c["finished"]),
                    "reread": sum(x["reread"] for c in mine for x in c["tries"][1:]), "flags": flags})
    return out


def recommend(rows):
    """-> {kind: the cheapest start, or None}: named only when two ways of starting have enough jobs to compare."""
    out = {}
    for kind in dict.fromkeys(r["Category"] for r in rows):
        ranked = sorted((r for r in rows if r["Category"] == kind and not r["flags"]),
                        key=lambda r: (r["per_finished"], r["start"]))
        out[kind] = None if len(ranked) < 2 else {
            "start": ranked[0]["start"], "per_finished": ranked[0]["per_finished"],
            "next_start": ranked[1]["start"], "next_per_finished": ranked[1]["per_finished"]}
    return out


def start_line(r):
    return [r["Category"], r["start"], str(r["chains"]), str(r["finished"]), percent(r["unfinished_share"]) + "%",
            f"{r['tries_mean']:.2f}, {r['tries_max']}", money(r["spent"]), money(r["per_finished"]), money(r["wasted"]),
            money(r["reread"]), " ".join(r["flags"])]


def money_lines(data, cost, lang):
    """The answer first, for a reader who stops after one line: the recommended start per kind, then the figures."""
    w = cost["words"][lang]
    best = data["recommend"].get("all")
    if not data["chains"]:
        head = w["nothing"]
    elif best:
        head = w["answer"].format(start=best["start"], per=money(best["per_finished"]), other=best["next_start"],
                                  other_per=money(best["next_per_finished"]))
    else:
        head = w["no_answer"]
    lines = [f"**{head}**", "", w["basis"].format(chains=data["chains"], prices=data["prices_date"],
                                                   kinds=sum(bool(v) for v in data["recommend"].values())), ""]
    pick = [[kind, v["start"], money(v["per_finished"]), v["next_start"], money(v["next_per_finished"])] if v
            else [kind, f"{NA} (NO_DATA)", NA, NA, NA] for kind, v in data["recommend"].items()]
    if pick:
        lines += [f"## {w['pick_title']}", ""] + markdown_table(w["pick_head"], pick) + [""]
        lines += [f"## {w['starts_title']}", ""] + markdown_table(w["starts_head"],
                                                                 [start_line(r) for r in data["by_start"]]) + [""]
    notes = [w["left_line"].format(why=why, n=n) for why, n in sorted(data["left_out"].items())]
    notes += [w["no_price"].format(model=m, n=n) for m, n in sorted(data["no_price"].items())]
    notes += [w["silent"].format(agent=a, n=n, why=why) for a, (n, why) in sorted(data["no_tokens"].items())]
    talk = data["conversations"]
    if talk["chains"]:
        notes.append(w["talk"].format(n=talk["chains"], spent=money(talk["spent"]), turns=cost["max_user_turns"]))
    return lines + [f"- {x}" for x in notes + list(w["limits"])] + [""]


def report(sc, records, cfg, today, since, out, price_path=None):
    """Write cost.routing.md and cost.routing.yaml into `out`; -> the data."""
    import yaml
    cost = cfg["cost"]
    table = prices(price_path)
    chains, left, unpriced, talk = build(sc, records, cfg, table, since)
    p_in = price_of(table, cost["context_model"], today.date().isoformat())[cost["context_price"]]
    tables = {name: formula_table(chains, t, cost, p_in) for name, t in cost["tables"].items()}
    main = {r["Category"]: r for r in tables["owner"][0]}
    real = real_rows(chains, main, cost)
    starts = by_start(chains, cost)
    picked = recommend(starts)
    route = {r["Category"]: (picked.get(r["Category"]) or {}).get("start", NA) for r in real if r["Category"] != "TOTAL"}
    says = {"DIRECT_OPUS": cost["tables"]["owner"]["direct"], "SONNET_FIRST": cost["tables"]["owner"]["start"]}
    differ = [cost["differ_line"].format(kind=k, formula=says[r["Route"]], money=route[k])
              for k, r in sorted(main.items()) if r["Route"] and route.get(k, NA) not in (NA, says[r["Route"]])]
    data = {"measured": today.date().isoformat(), "window_from": since.date().isoformat(), "chains": len(chains),
            "prices_date": prices_date(price_path), "left_out": dict(left), "no_price": dict(unpriced),
            "no_tokens": records.get("no_tokens") or {}, "context_reread_usd": cost["context_tokens"] * p_in / 1e6,
            "route": route, "recommend": picked, "by_start": starts,
            "formula_route": {k: r["Route"] or NA for k, r in sorted(main.items())},
            "flags": {k: r["Flags"] for k, r in sorted(main.items())},
            "tables": {name: rows + [foot] for name, (rows, foot) in tables.items()}, "real": real,
            "disagreements": differ, "conversations": talk}
    text = [f"## {cost['titles']['real']}", ""] + markdown_table(cost["real_head"], [real_line(r) for r in real])
    text += [""] + [f"- {x}" for x in ladder_lines(chains, cost)] + [""]
    text += money_lines(data, cost, "en")
    for name, (rows, foot) in tables.items():
        text += [f"## {cost['titles'][name]}", ""]
        text += markdown_table(cost["formula_head"], [formula_line(r) for r in rows + [foot]]) + [""]
    text += [f"- {x}" for x in differ or [cost["words"]["en"]["agree"]]]
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / cost["file_md"]).write_text("\n".join(text) + "\n", encoding="utf-8", newline="\n")
    (out / cost["file_yaml"]).write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=120),
                                         encoding="utf-8", newline="\n")
    return data
