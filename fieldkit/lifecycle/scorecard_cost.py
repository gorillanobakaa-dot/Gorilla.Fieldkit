"""fieldkit models scorecard --cost: which kinds of task cost less when started directly on Opus.

A chain is every try of the same work (same plan row, row brief, brief hash or --again chain), priced from the token
counts in the transcripts times prices.json, each message id once. The formulas, the thresholds and the column names
are data (scorecard.yaml, `cost:`). A number with no record behind it is n/a with the flag NO_DATA, never a guess.
"""
import collections
import datetime as dt
import glob
import json
import os
import re
from pathlib import Path

NA = "n/a"
PRICE_KEYS = ("input", "output", "cache_read", "cache_write_5m", "cache_write_1h")


def prices(path=None):
    """-> {model id: [dated price entries]} for the first-party API; the standalone copy carries its own file."""
    here = Path(__file__).resolve().parent
    for p in [Path(path)] if path else [here / "prices.json", here.parent / "tokens" / "prices.json"]:
        if p.is_file():
            return json.loads(p.read_text(encoding="utf-8"))["providers"]["anthropic"]["models"]
    raise FileNotFoundError("prices.json not found next to scorecard_cost.py or in fieldkit/tokens")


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
    return scale * sum(tok[k] * price.get(k, 0) for k in PRICE_KEYS) / 1e6


def messages(sc, path):
    """-> {message id: {at, model, tok, fast, side}}; a message written on several lines is one, at its largest."""
    out = {}
    sub = Path(path).parent / Path(path).stem / "subagents"
    for f, side in [(path, False)] + [(p, True) for p in sorted(glob.glob(os.path.join(glob.escape(str(sub)), "*.jsonl")))]:
        for r in sc.jsonl(f):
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
    """-> (dollars, re-read dollars of the first turns, the first turn ingested context) or None when not priceable."""
    mine = sorted(((k, m) for k, m in msgs.items() if k not in seen), key=lambda x: x[1]["at"])
    if not mine:
        return None
    total, reread, ingested, first = 0.0, 0.0, False, 0
    for key, m in mine:
        price = price_of(table, m["model"], m["at"])
        if not price:
            return None
        cost = dollars(m["tok"], price, m["fast"])
        total += cost
        if not m["side"] and first < turns:
            fresh = {k: (v if k in ("input", "cache_write_5m", "cache_write_1h") else 0) for k, v in m["tok"].items()}
            reread += dollars(fresh, price, m["fast"])
            ingested = ingested or any(fresh.values())
            first += 1
    seen.update(k for k, _ in mine)
    return total, reread, ingested


def chains_of(sc, tasks):
    """-> [[task, ...oldest first]]: every try of the same work."""
    parent = {t: t for t in tasks}

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    rows = {}
    edges = list(sc.work_links(tasks.values()))
    for tid, t in tasks.items():                        # the row brief names the plan row too
        name = str(t.get("brief") or "").replace("\\", "/").rsplit("/", 1)[-1]
        if name.startswith("row-"):
            edges.append((rows.setdefault((t.get("project"), name), tid), tid))
    for a, b in edges:
        if a in parent and b in parent:
            parent[root(b)] = root(a)
    out = collections.defaultdict(list)
    for tid, t in tasks.items():
        out[root(tid)].append(t)
    return [sorted(v, key=lambda t: (str(t.get("at") or ""), t["id"])) for v in out.values()]


def own_sessions(sc, task, found, cost):
    """-> the sessions that did this job: started after it was given out, and not a command post that names it."""
    given = sc.when(task.get("at"))
    early = given - dt.timedelta(minutes=cost["start_slack_minutes"]) if given else None
    return [s for s in found if (not early or not s.get("at") or s["at"] >= early)
            and not re.search(cost["not_a_job_session"], s.get("title") or "", re.I)]


def build(sc, records, cfg, table, since):
    """records {tasks, sessions, desktop, github} -> (chains, left out counts)."""
    cost = cfg["cost"]
    gh = records.get("github") or {}
    prs = {(p["repo"], p["number"]): p for p in gh.get("prs") or ()}
    by_branch = collections.defaultdict(list)
    for key, p in prs.items():
        by_branch[p["branch"]].append(key)
    desk = records.get("desktop") or {}
    of_task, of_branch = collections.defaultdict(list), collections.defaultdict(list)
    for s in records.get("sessions") or ():
        if s["task"]:
            of_task[s["task"]].append(s)
        else:
            for b in s["branches"]:
                of_branch[b].append(s)
    tasks = {i: t for i, t in (records.get("tasks") or {}).items() if (sc.when(t.get("at")) or since) >= since}
    branch_jobs = collections.Counter(t.get("branch") for t in tasks.values() if t.get("branch"))
    seen, chains, left = set(), [], collections.Counter()
    for members in sorted(chains_of(sc, tasks), key=lambda m: str(m[0].get("at") or "")):
        tries, unpriced, merged = [], False, False
        for t in members:
            branch = t.get("branch") or ""
            found = of_task.get(t["id"]) or (of_branch.get(branch, []) if branch_jobs[branch] == 1 else [])
            found = own_sessions(sc, t, found, cost)
            keys = [(m.group(1), int(m.group(2))) for m in [sc.PR_URL.search(str(t.get("pr") or ""))] if m]
            merged = merged or any(prs.get(k, {}).get("state") == "MERGED" for k in keys or by_branch.get(branch, []))
            msgs = {}
            for s in found:
                if s.get("path"):
                    msgs.update(messages(sc, s["path"]))
            priced = price_try(msgs, table, seen, cost["reread_turns"]) if msgs else None
            if not priced:
                if not sc.not_run(t, cfg):              # it ran (or may have) and its tokens are not on record
                    unpriced = True
                continue
            models, efforts = collections.Counter(), collections.Counter()
            for s in found:
                models += s["models"]
                efforts += s["efforts"]
            d = next((desk[s["id"]] for s in found if s["id"] in desk), {})
            model = sc.most(models, "") or d.get("model") or sc.UNKNOWN
            effort = sc.most(efforts, "") or d.get("effort") or t.get("thinking") or sc.NOEFFORT
            tries.append({"id": t["id"], "family": model.split("-")[0], "effort": effort, "cost": priced[0],
                          "reread": priced[1], "ingested": priced[2]})
        if unpriced:
            left["a try has no token record"] += 1
            continue
        if not tries:
            continue
        status = members[-1].get("status")
        finished = merged or status == "done"
        if not finished and status not in ("blocked", "failed", "not-started"):
            left["still open, no result yet"] += 1
            continue
        brief = ""
        head = members[0]
        try:
            brief = Path(head.get("brief") or "").read_text(encoding="utf-8", errors="replace")[:600] if head.get("brief") else ""
        except OSError:
            pass
        chains.append({"key": head.get("plan") or head.get("hash") or head["id"],
                       "kind": sc.kind_of(head.get("title"), brief, cfg), "finished": finished, "tries": tries,
                       "total": sum(x["cost"] for x in tries)})
    return chains, left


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


def step_of(x):
    return f"{x['family']}-{x['effort']}"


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
    return NA if v is None else f"${v:,.2f}"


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


def start_of(chain):
    """-> the way a chain was started: the first try's model family and effort."""
    t = chain["tries"][0]
    return f"{t['family']}-{t['effort']}"


def start_rows(chains):
    """Real dollars per FINISHED job per way of starting (owner order G15.14); no Opus comparison here."""
    by = collections.defaultdict(list)
    for c in chains:
        by[start_of(c)].append(c)
    out = []
    for name, mine in sorted(by.items()):
        done = [c for c in mine if c["finished"]]
        spent = sum(c["total"] for c in mine)
        out.append({"Start": name, "chains": len(mine), "finished": len(done), "never": len(mine) - len(done),
                    "spent": spent, "per_finished": spent / len(done) if done else None})
    return out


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


def report(sc, records, cfg, today, since, out, price_file=None):
    """Write cost.routing.md and cost.routing.yaml into `out`; -> the data."""
    import yaml
    cost = cfg["cost"]
    table = prices(price_file)
    chains, left = build(sc, records, cfg, table, since)
    entry = price_of(table, cost["context_model"], today.date().isoformat())
    p_in = entry[cost["context_price"]]
    tables = {name: formula_table(chains, t, cost, p_in) for name, t in cost["tables"].items()}
    main = {r["Category"]: r for r in tables["owner"][0]}
    real = real_rows(chains, main, cost)
    text = [f"## {cost['titles']['real']}", ""] + markdown_table(cost["real_head"], [real_line(r) for r in real])
    starts = start_rows(chains)
    text += ["", "## Real money per way of starting (first try's model and effort)", ""]
    text += markdown_table(["Start", "Chains", "Finished", "Never finished", "Real $ spent", "Real $ per FINISHED job"],
                           [[r["Start"], str(r["chains"]), str(r["finished"]), str(r["never"]), money(r["spent"]),
                             money(r["per_finished"])] for r in starts])
    text += [""] + [f"- {x}" for x in ladder_lines(chains, cost)]
    text += [f"- {cost['left_line'].format(why=why, n=n)}" for why, n in sorted(left.items())]
    for name, (rows, foot) in tables.items():
        text += ["", f"## {cost['titles'][name]}", ""]
        text += markdown_table(cost["formula_head"], [formula_line(r) for r in rows + [foot]])
    data = {"measured": today.date().isoformat(), "window_from": since.date().isoformat(),
            "chains": len(chains), "left_out": dict(left), "context_reread_usd": cost["context_tokens"] * p_in / 1e6,
            "route": {k: r["Route"] or NA for k, r in sorted(main.items())},
            "flags": {k: r["Flags"] for k, r in sorted(main.items())},
            "tables": {name: rows + [foot] for name, (rows, foot) in tables.items()}, "real": real,
            "real_by_start": starts}
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / cost["file_md"]).write_text("\n".join(text) + "\n", encoding="utf-8", newline="\n")
    (out / cost["file_yaml"]).write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=120),
                                         encoding="utf-8", newline="\n")
    return data
