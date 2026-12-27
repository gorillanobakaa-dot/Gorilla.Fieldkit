"""fieldkit capture: zero-loss capture of everything an agent makes or runs (owner, 2026-11-01).

    fieldkit capture on --lesson WHY [--for MINUTES]          capture only while teaching one lesson (default 120 min, max one week)
    fieldkit capture off [--distill]                         hooks out, periodic scan disabled; --distill then makes candidate tools
                                                             (fieldkit emerge run does on/off/distill by itself, see capture/loop.py)
    fieldkit capture state [--json] [--check]                on / off / expired, the lesson, hooks and schedule found
    fieldkit capture clean (--all | --keep-last AGE) [--apply] preview scratch retention, or recycle eligible items
    fieldkit capture clean APP [preview|clean slate|targets|help] [AGE] [...]  per-app profile cleaner (10 apps, shared with clean slate)
    fieldkit capture start --project NAME --lesson WHY      scoped lessons accept --workspace DIR --agents LIST
                                                            and --session AGENT=ID --lookback AGE for transcript catch-up
    fieldkit capture hook --agent claude|gemini|opencode|agy one hook event on stdin -> the journal (only while on); exit 0
    fieldkit capture scan [--json] [--limit N]               catch up only from the active lesson's selected sources
    fieldkit capture scan --legacy                          explicitly backfill Claude Code projects while capture is off
    fieldkit capture find WORDS... [--json]                  records matching every word, with full context
    fieldkit capture ledger [--json] [--strict] [--closed]   every item and its state; --strict exits 3 on a loss, --closed also while any is open
    fieldkit capture verify [--json]                         hash chain, duplicates, blobs, orphan events
    fieldkit capture drain                                  file the events waiting in the spool (the hooks start it)
    fieldkit capture status [--json]                         last capture, store size, hook install state
    fieldkit capture coverage [--json]                       every agent's transcripts on this computer: read, or listed with a reason
    fieldkit capture stores [--agent A] [--json]             every agent's session stores on this disk: path, files, size (read-only)
    fieldkit capture corrections [--strict] [--json]         G15.4: owner corrections and the gate covering each
    fieldkit capture requests [--json]                       how much of the noisy `problem` the clean `request` recovers
    fieldkit capture episodes [--dry-run] [--json]           store episodes (session + request -> ordered steps) in the journal
    fieldkit capture distill pairs|refusals|intents [--apply]  P18 stages 2-4 (no model): signatures, refusal table, intent groups
    fieldkit capture distill recipes --intent release|all [--name] [--apply]  P18 stage 5: align one or every intent group into a recipe
    fieldkit capture classify [--apply] [--json]             P18 stage 8: every open item gets a final state with evidence
    fieldkit capture weaktest [--model ID] [--json]         P18 stage 6: recipes vs the sitrep rules and a small local model
    fieldkit capture workflow list|show ID|offer REQUEST|check    P18 stage 7: the recipes one step at a time; the one a request matches
    fieldkit capture adopted [ID]                            tools the build loop adopted by itself (autoadopt.py): list, or run one
    fieldkit capture self-test --first-use|--context|--failed|--before-processing|--crash

The store is state/capture/ (override: FIELDKIT_CAPTURE_DIR), append-only, hash-chained, fsync per record. Nothing is
discarded: "refused" means kept in the queue. Exit: 0 fine, 2 bad usage or not built yet, 3 findings.
"""
import argparse
import collections
import contextlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import lesson, store as st
from ..core.settings import load_yaml

LATER_FLAGS = ["kinds", "roots", "transform", "procedure", "failure-to-check", "languages", "workflows", "registration",
               "fresh-session"]
AGENT_FILES = {"claude": "~/.claude/settings.json", "gemini": "~/.gemini/settings.json",
               "opencode": "~/.config/gorilla-opencode/config.json"}


def _not_built(what):
    print(f"NOT BUILT YET: {what} belongs to a later job of goal harvest-automatic", file=sys.stderr)
    return 2


def _emit(a, data, lines):
    if a.json:
        print(json.dumps(data, indent=1, ensure_ascii=False))
    else:
        print("\n".join(lines))
        print(f"NEXT: {data.get('next', 'nothing to do')}")


def cmd_hook(a):
    try:
        observed = datetime.now(timezone.utc)
        if a.agent == "agy":
            raw = sys.stdin.buffer.read(lesson.MAX_TRANSCRIPT_ROW + 1)
            if len(raw) > lesson.MAX_TRANSCRIPT_ROW:
                print("capture hook: Antigravity payload exceeds 16 MiB", file=sys.stderr)
                return 0
        else:
            raw = sys.stdin.buffer.read()
        text = raw.decode("utf-8", "replace")
        from . import switch
        if not switch.is_on():                             # off or expired: record nothing (owner, 2026-11-08)
            return 0
        from . import admit, hook, hookguard
        state = switch.read()
        if a.agent != "agy" and not state.get("scope") and admit.must_defer():
            admit.defer(a.agent, text, observed)
            return 0

        def work():
            with lesson.lock():
                state = switch.read()
                if switch.is_on(state):
                    hook.handle(a.agent, text, scope=state.get("scope"), observed=observed)
                    switch.ensure_schedule()               # heal the timer while this switch still owns it
                    # chunk=1: the offset moves after every row, so a hook cut off by its time limit never starts over
                    admit.drain_all(scope=state.get("scope"), chunk=1, limit=hookguard.DRAIN_MAX,
                                    lock=contextlib.nullcontext)
        if not hookguard.run_limited(work, a.agent, text, observed):
            sys.stdout.flush()
            if a.agent == "agy":
                print("{}")
                sys.stdout.flush()
            os._exit(0)                                    # the worker still holds the lock: leave now, never retry
    except Exception as exc:                               # noqa: BLE001 - the agent never sees a failure
        print(f"capture hook: {exc}", file=sys.stderr)
    finally:
        if a.agent == "agy":
            print("{}")
    return 0


def cmd_drain(a):
    from . import admit
    r = admit.run_drain()
    _emit(a, dict(r, next="nothing to do"), ["another worker is filing already" if r["busy"] else
                                              f"filed {r['handled']} waiting event(s), {r['bad']} unreadable (kept in spool.bad)"])
    return 0


def _switch_now(timer):
    """The capture switch; the timer first lets go what a dead run left on, and itself when nothing is recorded."""
    from . import loop, switch
    left = timer and loop.release_left()
    state = switch.read()
    if timer and not left and not switch.is_on(state):
        switch.schedule_off()                              # nothing to scan for: the timer does not come back every half hour
    return state


def cmd_scan(a):
    from . import scan, switch
    with lesson.lock():
        state = _switch_now(a.scheduled)
        active = switch.is_on(state)
        scope = state.get("scope") if active else None
        if a.scheduled and (not scope or a.legacy):
            return 0
        if a.legacy and active:
            print("capture scan: stop the lesson before explicitly backfilling Claude history", file=sys.stderr)
            return 3
        if not scope and not a.legacy:
            print("capture scan: no active scoped lesson; use --legacy for explicit Claude history backfill", file=sys.stderr)
            return 3
        if scope:
            from . import admit
            admit.drain_all(scope=scope, lock=contextlib.nullcontext)   # events waiting in the spool
        try:
            r = scan.scan(st.Store(), limit=a.limit, scope=scope)
        except (OSError, ValueError) as exc:
            print(f"capture scan: {exc}", file=sys.stderr)
            return 3
    if a.scheduled:
        return 0
    r["next"] = "fieldkit capture coverage --strict, then fieldkit capture ledger --strict"
    _emit(a, r, [f"scanned {r['files']} transcript(s) not hooked ({r['skipped_hooked']} left to the hook): {r['calls']} call(s) -> "
                 f"{r['new_items']} new item(s), {r['repeats']} repeat(s) of known items; {r['already']} already journaled, skipped"])
    return 0


def cmd_find(a):
    s = st.Store()
    s.recover()
    recs = s.find(a.words)
    if a.json:
        print(json.dumps(recs, indent=1, ensure_ascii=False))
    else:
        for r in recs:
            print(f"{r['id']} {r['state']} {r.get('kind')} x{r['count']} exit={r.get('exit_code')} {r.get('timestamp')} "   # a file item has no exit code
                  f"{(r.get('command') or '')[:100]}")
        print(f"{len(recs)} record(s)\nNEXT: `fieldkit capture find WORDS --json` for the full context")
    return 0


def cmd_ledger(a):
    if a.peer:
        return _not_built("ledger --peer")
    s = st.Store()
    s.recover()
    led = s.ledger()
    bad = led["lost"] + led["unaccounted"] + led["stuck"]
    if a.closed:
        bad = bad + led["outstanding"]
    led["next"] = ("fix what is listed in lost / unaccounted / stuck" if bad else
                   f"{len(led['outstanding'])} item(s) wait for a worker" if led["outstanding"] else "nothing to do")
    lines = [f"{len(led['items'])} items, {led['hook_events_total']} hook events, {led['deduplicated']} repeats counted, "
             f"{len(led['outstanding'])} outstanding"]
    if bad and a.closed and led["outstanding"] and not (led["lost"] or led["unaccounted"] or led["stuck"]):
        led["next"] = "`fieldkit capture classify --apply` gives every open item a final state with evidence"
    for k in ("lost", "unaccounted", "stuck"):
        lines += [f"{k.upper()}: {i}" for i in led[k]]
    _emit(a, led, lines)
    return 3 if ((a.strict or a.closed) and bad) else 0


def cmd_absorb(a):
    from . import switch

    with lesson.lock():
        if switch.read().get("scope"):
            _emit(a, {"next": "finish and archive the scoped lesson before importing another store"},
                  ["capture absorb refused during a scoped lesson's store lifetime"])
            return 3
        return _absorb(a)


def _absorb(a):
    """absorb DIR...: each stray store (a worktree's state/capture, or the worktree itself) into the shared one."""
    s, rows = st.Store(), []
    for d in a.dirs:
        p = Path(d)
        p = p / "state" / "capture" if (p / "state" / "capture" / "journal.jsonl").is_file() else p
        rows.append(dict(s.absorb(p), dir=str(p)))
    problems, _info = s.verify()
    lines = [f"ABSORBED {r['dir']}: {r['events']} event(s), {r['items']} new item(s), {r['repeats']} repeat(s), "
             f"{r['links']} link(s), {r['blobs']} blob(s), {r['skipped']} already here" for r in rows]
    lines.append("verify: " + ("chain intact" if not problems else f"{len(problems)} problem(s): {problems[0]}"))
    _emit(a, {"absorbed": rows, "ok": not problems, "next": "fieldkit capture ledger"}, lines)
    return 3 if problems else 0


def cmd_verify(a):
    s = st.Store()
    problems, info = s.verify()
    data = dict(info, ok=not problems, problems=problems,
                next="nothing to do" if not problems else "do not edit the journal; restore state/capture/ from `fieldkit backup`")
    lines = [f"journal: {info['entries']} entries, {info['items']} items, {info['deduplicated']} repeats, "
             f"{info['torn_bytes_kept']} torn bytes kept"] + [f"PROBLEM {p}" for p in problems]
    lines.append("verify: " + ("chain intact, no duplicate item, every version kept" if not problems else f"{len(problems)} problem(s)"))
    _emit(a, data, lines)
    return 3 if problems else 0


def store_size(root):
    """P140: what the store weighs. Live = journal.jsonl + index.json, held against budget.yaml hot_bytes (it was never
    checked: a months-long run reached 1.3 GB unseen); sealed = segments/; torn = rows kept in spool.bad."""
    from .admit import bad_count
    root = Path(root)

    def _sz(p):
        try:
            return p.stat().st_size
        except OSError:
            return 0
    hot = sum(_sz(root / n) for n in ("journal.jsonl", "index.json"))
    seg = root / "segments"
    sealed = sum(_sz(p) for p in seg.glob("*.gz")) if seg.is_dir() else 0
    budget = int(st.budget().get("hot_bytes") or 0)
    return {"hot_bytes": hot, "hot_budget": budget, "over": bool(budget and hot > budget), "sealed_bytes": sealed,
            "torn_rows": bad_count(root)}


def cmd_status(a):
    if a.peer:
        return _not_built("status --peer")
    s = st.Store()
    rec = s.recover()
    state = s.state()
    hooks = {}
    for agent, f in AGENT_FILES.items():
        p = Path(f).expanduser()
        try:
            hooks[agent] = p.is_file() and "capture hook" in p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            hooks[agent] = False
    size = store_size(s.root)
    nxt = "nothing to do" if any(hooks.values()) else "no agent hook runs `fieldkit capture hook` yet"
    if size["over"]:
        nxt = (f"the live store is {size['hot_bytes'] // 2**20} MiB, past its budget of {size['hot_budget'] // 2**20} MiB "
               "(fieldkit/capture/budget.yaml hot_bytes): the journal index grows without end (P140)")
    data = {"store": str(s.root), "last_capture": state["last_ts"], "items": len(state["items"]),
            "hook_events": len(state["events"]), "hooks_installed": hooks, "recovered": rec, "size": size, "next": nxt}
    lines = [f"store {s.root}", f"last capture: {state['last_ts'] or 'never'}; {len(state['items'])} items, "
             f"{len(state['events'])} hook events"] + [f"hook {k}: {'installed' if v else 'NOT installed'}" for k, v in hooks.items()]
    lines.append(f"size: live {size['hot_bytes'] // 2**20} of {size['hot_budget'] // 2**20} MiB"
                 f"{' (OVER BUDGET)' if size['over'] else ''}, sealed segments {size['sealed_bytes'] // 2**20} MiB, "
                 f"{size['torn_rows']} torn spool row(s) kept in spool.bad")
    _emit(a, data, lines)
    return 0


def cmd_coverage(a):
    from . import episodes
    cov = episodes.coverage(st.Store().state())
    gaps = sum(1 for g in cov["agents"].values() for u in g["uncaptured"] if u["reason"].startswith("GAP"))
    cov["next"] = "run capture scan --legacy to backfill GAP sessions while capture is off" if gaps else "every transcript is read or listed with a reason"
    lines = [f"machine {cov['machine']} ({cov['platform']})"]
    for name, g in cov["agents"].items():
        why = collections.Counter(u["reason"] for u in g["uncaptured"])
        lines.append(f"{name}: {g['on_disk']} on disk, {g['captured']} captured, {len(g['uncaptured'])} listed" +
                     (f" ({g['reason']})" if g.get("reason") else ""))
        lines += [f"    {n} x {r}" for r, n in why.most_common()]
    lines.append(cov["other_machines"])
    _emit(a, cov, lines)
    return 3 if (a.strict and gaps) else 0


def cmd_requests(a):
    from . import episodes
    r = episodes.request_report(st.Store().state())
    r["next"] = "nothing to do"
    lines = [f"{r['items']} items: {r['items_with_clean_request']} with a clean request, {r['items_without_clean_request']} without; "
             f"{r['distinct_requests']} distinct requests"] + [f"    {k}: {v}" for k, v in sorted(r["by_source"].items(), key=lambda x: -x[1])]
    _emit(a, r, lines)
    return 0


def cmd_corrections(a):
    from . import corrections
    r = corrections.from_state(st.Store().state(), top=a.top)
    lines = [f"{r['corrections']} owner corrections: {r['gated']} gated, {r['ungated']} ungated"]
    lines += [f"    {k['kind']}: {k['count']} -> {k['gate']}" for k in r["by_kind"]]
    if r["ungated_top"]:
        lines += ["  ungated, most frequent:"] + [f"    {u}" for u in r["ungated_top"]]
    _emit(a, r, lines)
    return 3 if (a.strict and r["ungated"]) else 0


def cmd_episodes(a):
    from . import episodes
    s = st.Store()
    if a.dry_run:
        eps, un = episodes.build_episodes(s.state())
        res = {"episodes_found": len(eps), "with_real_request": sum(1 for e in eps.values() if e["real_request"]),
               "with_3plus_steps": sum(1 for e in eps.values() if e["n_steps"] >= 3),
               "items_without_session": un, "episodes_written": 0}
    else:
        s.recover()
        res = episodes.store_episodes(s)
    res["next"] = "stage 2: failure -> fix pairs" if not a.dry_run else "run without --dry-run to store them"
    _emit(a, res, [f"{k}: {v}" for k, v in res.items() if k != "next"])
    return 0


def _held_back(path, rec):
    """G14.15: -> why a distilled recipe is NOT written over the file, or "" to write it. A recipe a model or a person
    named and cleaned is never replaced by a deterministic draft, and a draft that fails the weak-model check
    (fieldkit/capture/workflows.py check: untypeable or forbidden steps) is never shipped."""
    import os
    from . import workflows as WF
    if os.path.exists(path) and rec.get("named_by") == "deterministic":
        old = load_yaml(open(path, encoding="utf-8")) or {}
        if old.get("named_by") not in (None, "", "deterministic"):
            return f"kept the recipe named by {old['named_by']}; rerun with --name to replace it"
    bad = WF.check(rec)
    if bad:
        return "the check refuses " + "; ".join(f"{f['step']}: {f['rule']}" for f in bad[:5])
    return ""


def _write_recipe(path, rec, intent):
    """-> why the recipe was held back, or "" once it is written."""
    import os
    from . import distill as D
    held = _held_back(path, rec)
    if held:
        return held
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path):
        old = load_yaml(open(path, encoding="utf-8")) or {}
        rec.update({k: old[k] for k in ("superseded_by",) if k in old})
    D.dump_yaml(path, rec, "# Workflow recipe distilled from captured episodes (P18 stage 5), regenerated by\n"
                f"# `fieldkit capture distill recipes --intent {intent} --name --apply`.\n")
    return ""


def _procedure(s, rec, intent, apply):
    """A group that did not replay is kept as a procedure -> it (written with --apply)."""
    from . import distill as D, recipes as R
    proc, marks = R.procedure(s, rec)
    if apply:
        D.apply_marks(s, marks)
        D.dump_yaml(f"fieldkit/method/workflows/{intent}.procedure.yaml", proc,
                    "# Intent group that did not replay, kept as a procedure (P18 stage 5), regenerated by\n"
                    f"# `fieldkit capture distill recipes --intent {intent} --apply`.\n")
    return proc


def _one_recipe(s, a, intent, sigs):
    """P18 stage 5 for one intent group -> the summary dict (writes files with --apply)."""
    from . import recipes as R
    rec = R.build(s, intent, R.run_sonnet if a.name else None, sigs)
    path = f"fieldkit/method/workflows/{intent}.yaml"
    write = bool(a.apply and rec["accepted"])
    held = _write_recipe(path, rec, intent) if write else ""
    proc = None if rec["accepted"] else _procedure(s, rec, intent, a.apply)
    data = {"recipe": rec["id"], "accepted": rec["accepted"], "named_by": rec["named_by"], "steps": len(rec["steps"]),
            "replayed_ok": f"{rec['episodes']['replayed_ok']} of {rec['episodes']['in_group']}",
            "written": path if write and not held else "no",
            "next": "stage 6: weak-model test" if rec["accepted"] else "not accepted: the recipe did not replay"}
    if rec["naming_note"]:
        data["naming_note"] = rec["naming_note"]
    if held:
        data["held_back"] = held
    if proc:
        data["procedure"] = f"{proc['reason']}; anchors {proc['anchors_seen']}; items marked {proc['items_marked']}"
    return data


def cmd_distill(a):
    from . import distill as D
    s = st.Store()
    s.recover()
    if a.stage == "pairs":
        sm, sigs, marks = D.stage2(s)
        if a.apply:
            D.dump_yaml(D.SIG_FILE, {"success": [], "signatures": sigs},
                        "# Failure -> fix signatures distilled from the zero-loss capture (P18 stage 2), regenerated by\n"
                        "# `fieldkit capture distill pairs --apply`. Do not edit by hand.\n")
            sm["states_written"] = D.apply_marks(s, marks)
        data = dict(sm, next="stage 3: `fieldkit capture distill refusals`" if a.apply else "rerun with --apply to write them")
    elif a.stage == "refusals":
        sm, marks = D.stage3(s)
        if a.apply:
            D.dump_yaml(D.TABLE_FILE, {"rules": sm["table"]}, "# Router and hook refusals -> what the agent did next (P18 stage 3), regenerated by\n"
                        "# `fieldkit capture distill refusals --apply`.\n")
            sm["states_written"] = D.apply_marks(s, marks)
        data = {k: v for k, v in sm.items() if k != "table"}
        data["top"] = [f"{r['count']} {r['rule']} -> {r['correction']}" for r in sm["table"][:10]]
        data["next"] = "stage 4: `fieldkit capture distill intents`"
    elif a.stage == "recipes":
        sigs = {x["id"]: x.get("fix", "") for x in (load_yaml(open(D.SIG_FILE, encoding="utf-8")) or {}).get("signatures", [])}
        if a.intent == "all":   # G14.15: every intent group of the capture in one deterministic run, no model unless --name
            from . import recipes as R
            res = {i: _one_recipe(s, a, i, sigs) for i in R.all_intents(s)}
            data = {"intents": len(res), "accepted": sum(1 for r in res.values() if r["accepted"]),
                    "results": [f"{i}: {'recipe' if r['accepted'] else 'procedure'}, {r['steps']} steps, replayed {r['replayed_ok']}"
                                for i, r in res.items()],
                    "next": "stage 6: `fieldkit capture weaktest`" if a.apply else "rerun with --apply to write every recipe and procedure"}
        else:
            data = _one_recipe(s, a, a.intent, sigs)
    else:
        sm, assigned = D.stage4(s)
        data = dict(sm, next="rerun with --apply to store the intent on each episode")
        if a.apply:
            data["episodes_written"] = D.apply_intents(s, assigned)
            data["next"] = "stage 5: workflow recipes"
    lines = []
    for k, v in data.items():
        if k == "next":
            continue
        if isinstance(v, dict):
            lines.append(f"{k}:")
            lines += [f"    {g}: {x['episodes']} episodes ({x['with_3plus_steps']} with 3+ steps)" if isinstance(x, dict) else f"    {g}: {x}"
                      for g, x in v.items()]
        elif isinstance(v, list):
            lines += [f"    {x}" for x in v]
        else:
            lines.append(f"{k}: {v}")
    _emit(a, data, lines)
    return 0


def cmd_classify(a):
    from . import classify as C
    s = st.Store()
    s.recover()
    marks, rules = C.classify(s)
    data = {"open_items": len(marks), "rules": rules, "written": C.apply(s, marks) if a.apply else 0,
            "next": "`fieldkit capture ledger --closed`" if a.apply else "rerun with --apply to write the states"}
    _emit(a, data, [f"open items: {len(marks)}", f"rules: {rules}", f"written: {data['written']}"])
    return 0


def cmd_weaktest(a):
    from . import weaktest as W
    res = W.run(W.load_recipes(), model=a.model)
    _emit(a, res, W.lines(res))
    return 3 if any(r["reader"]["failed"] or r.get("model", {}).get("wrong") for r in res["recipes"]) else 0


def cmd_workflow(a):
    from . import workflows as WF
    if a.what == "list":
        lines = WF.list_lines()
    elif a.what == "check":
        found = WF.check_all()
        _emit(a, {"findings": found, "ok": not found,
                  "next": "fix the step in fieldkit/method/workflows/ or add a rule to fieldkit/capture/workflow_rules.yaml"},
              WF.check_lines(found))
        return 3 if found else 0
    elif a.what == "offer":
        line = WF.offer_line(" ".join(a.words))
        lines = [line or "no recipe matches this request"]
        return _emit(a, {"offer": line}, lines) or 0
    else:
        d = WF.load().get(a.words[0] if a.words else "")
        if not d:
            print("no such workflow; `fieldkit capture workflow list`")
            return 2
        lines = WF.show_lines(d)
    _emit(a, {"lines": lines}, lines)
    return 0


def cmd_adopted(a):
    from . import autoadopt as A
    if a.id:
        return A.run(a.id)
    found = A.scripts()
    lines = [f"{i}  {p.relative_to(p.parents[3]).as_posix()}" for i, p in found.items()] or ["no adopted tool yet"]
    _emit(a, {"adopted": sorted(found), "next": "fieldkit capture adopted ID runs one"}, lines)
    return 0


def cmd_selftest(a):
    from . import selftest
    chosen = [k for k in selftest.TESTS if getattr(a, k)]
    later = [k for k in LATER_FLAGS if getattr(a, k.replace("-", "_"))]
    if later:
        return _not_built("self-test --" + later[0])
    rc = 0
    for k in chosen or selftest.TESTS:
        print(f"== self-test --{k.replace('_', '-')}")
        rc = max(rc, selftest.TESTS[k]())
    print("NEXT: " + ("nothing to do" if rc == 0 else "fix the FAIL lines above"))
    return rc


def main(argv=None):
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0] == "clean":
        rest = raw_argv[1:]
        if rest:
            from . import profiles
            if rest[0] in ("--list", "--list-apps", "apps"):
                return profiles.list_apps(as_json="--json" in rest[1:])
            if rest[0] == "--app" and len(rest) >= 2:
                return profiles.main(rest[1], rest[2:])
            if not rest[0].startswith("-") and profiles.resolve_profile(rest[0]):
                return profiles.main(rest[0], rest[1:])
    ap = argparse.ArgumentParser(prog="fieldkit capture", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="action", required=True)
    h = sub.add_parser("hook", help="journal one agent hook event from stdin")
    h.add_argument("--agent", required=True, choices=["claude", "gemini", "opencode", "agy"])
    dr = sub.add_parser("drain", help="file the events the hooks left waiting (the hooks start this by themselves)")
    dr.add_argument("--json", action="store_true")
    on = sub.add_parser("on", help="capture for one lesson, for a fixed time")
    on.add_argument("--lesson", default=None, help="what the harness is being taught (omit it, with capture on, to extend it)")
    on.add_argument("--for", dest="minutes", type=int, default=120, help="minutes until it stops by itself (max 10080, one week)")
    on.add_argument("--json", action="store_true")
    stt = sub.add_parser("start", help="P40: clean slate first (digest check, archive, wipe), then capture on for one project")
    stt.add_argument("--project", default=None, help="the project this capture is for (episodes of other projects never mix in)")
    stt.add_argument("--lesson", default=None)
    stt.add_argument("--for", dest="minutes", type=int, default=None)
    stt.add_argument("--dry-run", action="store_true", help="preview scratch eligibility and the store gate without changes")
    stt.add_argument("--force-undigested", action="store_true", help="OWNER ONLY: proceed past an open queue after verifying its archive. Scratch still requires disposition.")
    stt.add_argument("--dispose", metavar="PATH", help="record that a scattered script is not worth keeping (needs --because)")
    stt.add_argument("--because")
    stt.add_argument("--json", action="store_true")
    stt.add_argument("--workspace", help="existing project directory for the lesson boundary")
    stt.add_argument("--agents", help="comma-separated agents: claude,codex,agy,gemini,opencode")
    stt.add_argument("--lookback", metavar="AGE", help="read recent calls (for example 30m) from selected Claude or Codex transcripts")
    stt.add_argument("--session", metavar="AGENT=ID", action="append", default=[],
                     help="restrict capture to this session for the selected agent; repeat for other agents")
    audit = sub.add_parser("audit", help="read-only clean-slate audit of configured scratch roots")
    audit.add_argument("--json", action="store_true", help="machine-readable report")
    audit.add_argument("--device", help="audit this configured household peer instead of this computer")
    audit.add_argument("--via", choices=("auto", "cable", "ssh", "both"), help="transport choice for this remote audit")
    slate = sub.add_parser("slate", help="every folder where agents leave scripts: counts, absolute paths, and the wipe")
    slate.add_argument("number", nargs="?", type=int, help="show what is inside folder N")
    slate.add_argument("--wipe", action="store_true", help="preview moving the agents' scratch to the Recycle Bin")
    slate.add_argument("--apply", action="store_true", help="with --wipe: do it (a person types WIPE at a real terminal)")
    slate.add_argument("--json", action="store_true")
    clean = sub.add_parser(
        "clean",
        help="inventory temp and session stores, preview scratch retention, or clean an AI app profile",
        description=(
            "Clean Fieldkit scratch roots (--all | --keep-last AGE) or a specific AI app profile.\n\n"
            "Per-app profile mode:\n"
            "  fieldkit capture clean APP [preview|clean slate|targets|help] [AGE] [OPTIONS]\n"
            "  fieldkit capture clean --list    list all 10 supported apps and aliases\n"
            "  Apps: claude, kiro, gorilla-opencode, copilot, bob, qwen, gemini, opencode, antigravity, codex\n"
            "  Short commands: fk claude preview 30s, fk kiro clean slate 30m, fk codex preview, fk antigravity-clean"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    clean.add_argument("--app", metavar="APP", help="clean one AI app profile (claude, kiro, gorilla-opencode, copilot, bob, qwen, gemini, opencode, antigravity, codex)")
    clean.add_argument("--list", "--list-apps", action="store_true", help="list all supported AI app profiles and aliases")
    clean.add_argument("--apply", action="store_true", help="recycle eligible scratch while capture is off")
    clean.add_argument("--retire-sessions", action="store_true",
                       help="with --apply, also archive and recycle eligible closed native transcripts")
    clean.add_argument("--json", action="store_true")
    for parser in (stt, clean):
        selection = parser.add_mutually_exclusive_group(required=parser is clean)
        selection.add_argument("--all", action="store_true", help="select scratch and eligible session history of any age")
        selection.add_argument("--keep-last", "--older-than", metavar="AGE",
                               help="retain newer scratch and eligible session history, for example 30m, 2w, or '1 month'")
    off = sub.add_parser("off", help="stop capture: hooks out, scan disabled")
    off.add_argument("--json", action="store_true")
    off.add_argument("--distill", action="store_true", help="then turn what was captured into candidate tools or ledger lines")
    sw = sub.add_parser("state", help="is capture on, for which lesson, until when")
    sw.add_argument("--json", action="store_true")
    sw.add_argument("--check", action="store_true", help="exit 3 unless capture is off and no hook is left")
    sc = sub.add_parser("scan", help="catch up from the active lesson's selected sources")
    sc.add_argument("--json", action="store_true")
    sc.add_argument("--limit", type=int, default=None, help="stop after N calls (a trial)")
    sc.add_argument("--legacy", action="store_true", help="explicitly backfill all Claude Code projects while capture is off")
    sc.add_argument("--scheduled", action="store_true", help="the timer's run: does nothing while capture is off, prints nothing")
    ab = sub.add_parser("absorb", help="bring a stray store (a worktree's state/capture) into the shared one")
    ab.add_argument("dirs", nargs="+")
    ab.add_argument("--json", action="store_true")
    f = sub.add_parser("find", help="records matching every word")
    f.add_argument("words", nargs="+")
    f.add_argument("--json", action="store_true")
    for name in ("ledger", "verify", "status"):
        p = sub.add_parser(name,
            help={"ledger": "show what has been captured", "verify": "check that the captured records are intact", "status": "show whether capture is on"}[name])
        p.add_argument("--json", action="store_true")
        if name != "verify":
            p.add_argument("--peer", action="store_true", help="the same on the Linux computer (not built yet)")
        if name == "ledger":
            p.add_argument("--strict", action="store_true", help="exit 3 if any item is lost, unaccounted or stuck")
            p.add_argument("--closed", action="store_true", help="like --strict, and exit 3 while any item is still open (P18 stage 8)")
    c = sub.add_parser("coverage", help="which agent transcripts are read and which are not")
    c.add_argument("--json", action="store_true")
    c.add_argument("--strict", action="store_true", help="exit 3 if a transcript has tool calls but no captured item")
    sub.add_parser("requests",
        help="how much of the noisy problem text the clean request recovers").add_argument("--json", action="store_true")
    co = sub.add_parser("corrections", help="G15.4: owner corrections and the gate covering each; ungated ones listed")
    co.add_argument("--json", action="store_true")
    co.add_argument("--strict", action="store_true", help="exit 3 while any correction has no gate")
    co.add_argument("--top", type=int, default=10, help="how many ungated corrections to list")
    sh = sub.add_parser("scripts", help="G14.108: harvest the scripts agents wrote on the fly (transcripts, scratch "
                                        "folders) onto one shelf, then rank them with --find")
    sh.add_argument("--find", nargs="+", help="best matching scripts on the shelf")
    sh.add_argument("--limit", type=int, default=None, help="stop after N transcript scripts (a trial)")
    sh.add_argument("--json", action="store_true")
    so = sub.add_parser("stores", help="G14.105: every place on this disk where an AI agent keeps sessions (read-only map)")
    so.add_argument("--agent", action="append", default=[], help="only this agent (codex, antigravity, ...)")
    so.add_argument("--json", action="store_true")
    e = sub.add_parser("episodes", help="store episodes in the journal")
    e.add_argument("--json", action="store_true")
    e.add_argument("--dry-run", action="store_true")
    dd = sub.add_parser("distill", help="P18 stages 2-4: failure->fix signatures, refusal table, intent groups")
    dd.add_argument("stage", choices=["pairs", "refusals", "intents", "recipes"])
    dd.add_argument("--intent", default="release", help="recipes: the intent group to align, or all (every group, G14.15)")
    dd.add_argument("--name", action="store_true", help="recipes: one Sonnet call (spend guard, dollar cap) writes the sentences")
    dd.add_argument("--apply", action="store_true", help="write the states, the data file and the intents")
    dd.add_argument("--json", action="store_true")
    cl = sub.add_parser("classify", help="P18 stage 8: a final state with evidence for every open item")
    cl.add_argument("--apply", action="store_true")
    cl.add_argument("--json", action="store_true")
    w = sub.add_parser("weaktest", help="P18 stage 6: recipes against the sitrep rules and a small local model")
    w.add_argument("--model", help="LM Studio model id to load, ask and unload (heavy: run under fieldkit guard)")
    w.add_argument("--json", action="store_true")
    wf = sub.add_parser("workflow", help="P18 stage 7: serve the recipes, offer the one that matches a request")
    wf.add_argument("what", choices=["list", "show", "offer", "check"])
    wf.add_argument("words", nargs="*")
    wf.add_argument("--json", action="store_true")
    ad = sub.add_parser("adopted", help="tools the capture loop adopted by itself: list them, or run one by ID")
    ad.add_argument("id", nargs="?")
    ad.add_argument("--json", action="store_true")
    pj = sub.add_parser("project", help="P26: a project's harness section (firefox, kernel, opencode): its workflows in order")
    pj.add_argument("name")
    pj.add_argument("--json", action="store_true")
    t = sub.add_parser("self-test", help="prove capture in a sandbox store")
    from . import selftest
    for k in list(selftest.TESTS) + [x.replace("-", "_") for x in LATER_FLAGS]:
        t.add_argument("--" + k.replace("_", "-"), dest=k, action="store_true")
    a = ap.parse_args(argv)
    if a.action == "slate":
        from . import slate
        return slate.cmd(a)
    if a.action == "audit":
        from . import audit
        return audit.cmd(a)
    if a.action in ("start", "clean"):
        from . import cleanslate
        if a.action == "start" and not a.dispose and not (a.project and a.lesson):
            print("capture start: --project NAME and --lesson WHY are required", file=sys.stderr)
            return 2
        if a.action == "start" and not a.dispose and not a.dry_run:
            from fieldkit.aiclean import order
            if order.check("record"):
                return 3
        return cleanslate.cmd(a)
    if a.action == "project":
        from . import projects
        return projects.cmd(a)
    if a.action in ("on", "off", "state"):
        from . import switch
        if a.action == "state":
            return switch.cmd_state(a)
        with lesson.lock():
            return (switch.cmd_on if a.action == "on" else switch.cmd_off)(a)
    if a.action == "stores":
        from . import stores
        rows = stores.scan(a.agent or None)
        if a.json:
            import json
            print(json.dumps(rows, indent=1))
        else:
            print("\n".join(stores.lines(rows)))
            print("NEXT: fieldkit capture coverage (which of these capture reads)")
        return 0
    if a.action == "scripts":
        from . import scripthub
        return scripthub.cmd(a)
    return {"absorb": cmd_absorb, "hook": cmd_hook, "drain": cmd_drain, "scan": cmd_scan, "find": cmd_find, "ledger": cmd_ledger, "verify": cmd_verify, "status": cmd_status,
            "coverage": cmd_coverage, "requests": cmd_requests, "corrections": cmd_corrections, "episodes": cmd_episodes, "distill": cmd_distill, "weaktest": cmd_weaktest, "workflow": cmd_workflow, "adopted": cmd_adopted, "classify": cmd_classify, "self-test": cmd_selftest}[a.action](a)


if __name__ == "__main__":
    sys.exit(main())
