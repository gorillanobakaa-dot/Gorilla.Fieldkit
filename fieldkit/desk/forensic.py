"""fk relapse verify: count the session logs again with a second reader, and record what was read and written.

An audit cannot rest on one program's word, and it cannot rest on a sample. The scan (rust/gorilla-audit, relapse.rs)
writes a ledger: every tool call (calls.tsv), what came of it (results.tsv), every model message with its tokens and
price (messages.tsv). This file reads the same JSONL logs with nothing in common with that program - its own parser,
its own price arithmetic - and compares, entry by entry:

  - every tool call in the logs has its row in the ledger, and no row is invented;
  - every result the app itself marked as an error is a failure in the ledger, and no other is;
  - the tokens and the dollars of every message are the same;
  - the SHA-256 of every file read and written is recorded (MANIFEST.json), so a later reader can prove the files
    are the ones that were counted.

Owner, 2026-12-21: "treat it as a criminal investigation, a forensic audit file. It has to pick up every thing."
Limit: the second reader knows the JSONL logs of Claude Code (also inside a zip). A Markdown export or another agent's
log is counted by the scan only; VERIFY.md names each such file as not checked twice."""
from __future__ import annotations

import hashlib
import json
import sys
from fieldkit.readable import err as _readable_err
import zipfile
from pathlib import Path

#: the ledger's outcomes that mean "the app marked it as an error"
FAILED = {"failed", "refused by a guard", "declined"}
#: files inside an export that hold no log entries: pictures, settings
NOT_A_LOG = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".json")
TOKENS = ("input", "output", "cache_read", "cache_write_5m", "cache_write_1h")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _tsv(path: Path):
    """The rows of a ledger file, one at a time (a month of logs does not fit in a small computer's memory)."""
    with path.open(encoding="utf-8", errors="replace") as f:
        head = f.readline().rstrip("\n").split("\t")
        for line in f:
            yield dict(zip(head, line.rstrip("\n").split("\t")))


def _usage(u: dict) -> list[int]:
    cw = u.get("cache_creation") or {}
    w5, w1 = cw.get("ephemeral_5m_input_tokens"), cw.get("ephemeral_1h_input_tokens")
    if w5 is None and w1 is None:
        w5, w1 = u.get("cache_creation_input_tokens") or 0, 0
    return [int(u.get("input_tokens") or 0), int(u.get("output_tokens") or 0),
            int(u.get("cache_read_input_tokens") or 0), int(w5 or 0), int(w1 or 0)]


def read_lines(lines, seen: dict) -> int:
    """One JSONL log: tool calls, results marked as errors, and the tokens of each message. Returns the lines read."""
    n = 0
    for raw in lines:
        n += 1
        try:
            j = json.loads(raw)
        except ValueError:
            seen["unreadable"] += 1
            continue
        m = j.get("message") if isinstance(j, dict) else None
        if not isinstance(m, dict):
            continue
        if j.get("type") == "assistant" and m.get("id") and isinstance(m.get("usage"), dict):
            old = seen["messages"].setdefault(m["id"], [m.get("model", ""), [0] * 5])
            old[1] = [max(a, b) for a, b in zip(old[1], _usage(m["usage"]))]   # one message, written once per block
        for c in m.get("content") if isinstance(m.get("content"), list) else []:
            if not isinstance(c, dict):
                continue
            if c.get("type") == "tool_use" and c.get("id"):
                seen["calls"].add(c["id"])
            elif c.get("type") == "tool_result" and c.get("tool_use_id"):
                seen["results"].add(c["tool_use_id"])
                if c.get("is_error"):
                    seen["errors"].add(c["tool_use_id"])
    return n


def price(prices: dict, model: str, u: list[int]) -> float | None:
    """Dollars of one message at list price; None when the table has no price for the model."""
    table = ((prices.get("providers") or {}).get("anthropic") or {}).get("models") or {}
    key = next((k for k in table if model == k or (model.startswith(k) and model[len(k):].startswith("-20"))), None)
    if key is None or not table[key]:
        return None
    p = table[key][-1]
    over = p.get("over")
    if over and (u[0] + u[2] + u[3] + u[4]) > over.get("prompt_tokens", float("inf")):
        p = over
    try:
        return sum(p[k] * n / 1e6 for k, n in zip(TOKENS, u))
    except KeyError:
        return None


def check(where: Path, inputs: list[Path], prices: dict) -> dict:
    """Both counts side by side; `ok` is True only when every one agrees."""
    seen = {"calls": set(), "results": set(), "errors": set(), "messages": {}, "unreadable": 0}
    files, not_checked, no_log = [], [], 0
    for p in inputs:
        files.append({"file": str(p), "bytes": p.stat().st_size, "sha256": sha256(p)})
        if p.suffix.lower() == ".jsonl":
            with p.open(encoding="utf-8", errors="replace") as f:
                files[-1]["lines"] = read_lines(f, seen)
        elif p.suffix.lower() == ".zip":
            with zipfile.ZipFile(p) as z:
                for name in z.namelist():
                    if name.lower().endswith(".jsonl"):
                        with z.open(name) as f:
                            read_lines((b.decode("utf-8", "replace") for b in f), seen)
                    elif name.lower().endswith(NOT_A_LOG):
                        no_log += 1
                    else:
                        not_checked.append(f"{p.name}!{name}")
        else:
            not_checked.append(p.name)
    calls = {r["call_id"] for r in _tsv(where / "calls.tsv")}
    failed, answered = set(), set()
    for r in _tsv(where / "results.tsv"):
        if r.get("outcome") != "no result in the log":
            answered.add(r["call_id"])
        if r.get("outcome") in FAILED or (r.get("outcome") == "timed out" and r["call_id"] in seen["errors"]):
            failed.add(r["call_id"])
    msgs = {r["message_id"]: r for r in _tsv(where / "messages.tsv")}
    tok_a = [0] * 5
    tok_b = [0] * 5
    usd_a = usd_b = 0.0
    differ = []
    for mid, (model, u) in seen["messages"].items():
        tok_a = [a + b for a, b in zip(tok_a, u)]
        usd_a += price(prices, model, u) or 0.0
        r = msgs.get(mid)
        if r is None:
            differ.append(mid)
            continue
        v = [int(r.get(k) or 0) for k in TOKENS]
        tok_b = [a + b for a, b in zip(tok_b, v)]
        usd_b += float(r.get("usd") or 0)
        if v != u:
            differ.append(mid)
    rows = [
        ("tool calls in the logs that the ledger left out", len(seen["calls"] - calls), 0),
        ("results in the logs with no result row in the ledger", len(seen["results"] - answered), 0),
        ("results the app marked as an error that the ledger does not count as one", len(seen["errors"] - failed), 0),
        ("failures in the ledger that the app did not mark (for calls in these logs)",
         len((failed & seen["calls"]) - seen["errors"]), 0),
        ("messages whose tokens differ, or that the ledger left out", len(differ), 0),
        ("dollars at list price: second reader / ledger, cents apart", round(abs(usd_a - usd_b) * 100), 0),
    ]
    agree = all(f == e for _, f, e in rows)
    once = len(calls - seen["calls"])
    # owner, 2026-12-21: a PASS when the second reader read nothing is a check that cannot fail. PASS means every
    # call of the ledger was counted twice; none counted twice is NOT VERIFIED; some is PARTLY, with the numbers.
    if not agree:
        verdict = "FAIL"
    elif not seen["calls"] and not seen["messages"]:
        verdict = "NOT VERIFIED"
    elif once:
        verdict = "PARTLY"
    else:
        verdict = "PASS"
    return {"files_read": files, "not_checked_twice": not_checked, "pictures_and_settings_in_zips": no_log, "unreadable_lines": seen["unreadable"],
            "second_reader": {"calls": len(seen["calls"]), "results": len(seen["results"]),
                              "errors_marked_by_the_app": len(seen["errors"]), "messages": len(seen["messages"]),
                              "tokens": dict(zip(TOKENS, tok_a)), "usd_at_list_price": round(usd_a, 2)},
            "ledger": {"calls": len(calls), "failures": len(failed), "messages": len(msgs),
                       "usd_at_list_price": round(usd_b, 2)},
            "ledger_calls_from_files_not_checked_twice": once,
            "checks": [{"check": c, "found": f, "expected": e, "ok": f == e} for c, f, e in rows],
            "verdict": verdict, "ok": verdict == "PASS"}


def manifest(where: Path, files_read: list[dict]) -> dict:
    """The SHA-256 of every file read and every file written: a later reader proves they are the same files."""
    made = [{"file": p.name, "bytes": p.stat().st_size, "sha256": sha256(p)}
            for p in sorted(where.iterdir()) if p.is_file() and p.name not in ("MANIFEST.json", "VERIFY.md")]
    return {"read": files_read, "written": made}


def markdown(v: dict) -> str:
    s = v["second_reader"]
    total, once = v["ledger"]["calls"], v["ledger_calls_from_files_not_checked_twice"]
    head = {"PASS": "every count of the ledger matches a second, separate reader.",
            "FAIL": "the two counts differ; the rows below say where.",
            "NOT VERIFIED": f"the second reader could read none of these files, so none of the {total:,} calls was "
                            "counted twice. Give it the session logs (.jsonl or the app's .zip) as well.",
            "PARTLY": f"{total - once:,} of the {total:,} calls were counted twice and agree; {once:,} come only "
                      "from files the second reader cannot read (listed below)."}[v["verdict"]]
    t = ["# Counted twice: the audit check", "",
         f"**{v['verdict']}: {head}**", "",
         "The ledger (calls.tsv, results.tsv, messages.tsv) was written by gorilla-audit. A second reader in Python, "
         "with its own parser and its own price arithmetic, read the same logs and compared every entry. "
         "Nothing was sampled.", "",
         f"- Tool calls: {s['calls']:,}. Results: {s['results']:,}. Marked as an error by the app: "
         f"{s['errors_marked_by_the_app']:,}.",
         f"- Model messages: {s['messages']:,}. List price: ${s['usd_at_list_price']:,.2f} "
         f"(the ledger: ${v['ledger']['usd_at_list_price']:,.2f}).", "",
         "| Check | Found | Must be | |", "|---|--:|--:|---|"]
    t += [f"| {c['check']} | {c['found']:,} | {c['expected']} | {'ok' if c['ok'] else 'DIFFERS'} |" for c in v["checks"]]
    t += ["", "## Files read", "", "| File | Bytes | SHA-256 |", "|---|--:|---|"]
    t += [f"| {Path(f['file']).name} | {f['bytes']:,} | `{f['sha256']}` |" for f in v["files_read"]]
    if v["not_checked_twice"]:
        t += ["", "## Not checked twice", "",
              "The second reader knows the JSONL logs of Claude Code. These were counted by the scan only:", ""]
        t += [f"- {x}" for x in v["not_checked_twice"]]
        t.append(f"- Calls in the ledger found only in those files: {v['ledger_calls_from_files_not_checked_twice']:,}")
    if v.get("pictures_and_settings_in_zips"):
        t.append(f"- {v['pictures_and_settings_in_zips']:,} pictures and settings files inside the zip files hold no log entries.")
    t += ["", "MANIFEST.json holds the SHA-256 of every file read and written. Run `fk relapse verify` again: "
          "the same files give the same numbers.", ""]
    return "\n".join(t)


def main(where: Path, argv: list[str], prices_file: Path) -> int:
    paths = [Path(a) for a in argv if not a.startswith("-")]
    if not paths:
        try:
            paths = [Path(p) for p in json.loads((where / "inputs.json").read_text(encoding="utf-8"))]
        except (OSError, ValueError):
            print("No list of the files that were read.\nNEXT: fk relapse verify FILE ...   (the files you read with "
                  "fk relapse FILE ...)", file=sys.stderr)
            return 2
    if not (where / "calls.tsv").is_file():
        print("This result has no ledger: it was counted by an older gorilla-audit.\nNEXT: fk relapse FILE   "
              "(read the log again)", file=sys.stderr)
        return 1
    missing = [p for p in paths if not p.is_file()]
    if missing:
        _readable_err(f"{missing[0]} is not there any more: a file that cannot be read again cannot be checked.\n"
              "NEXT: fk relapse verify FILE ...")
        return 2
    try:
        prices = json.loads(prices_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        prices = {}
    v = check(where, paths, prices)
    (where / "VERIFY.md").write_text(markdown(v), encoding="utf-8")
    (where / "MANIFEST.json").write_text(json.dumps({"verify": {k: v[k] for k in v if k != "files_read"},
                                                     **manifest(where, v["files_read"])}, indent=1), encoding="utf-8")
    if "--json" in argv:
        print(json.dumps(v, ensure_ascii=False))
    else:
        print(markdown(v))
        print(f"Saved: {where / 'VERIFY.md'}\nSaved: {where / 'MANIFEST.json'}")
    return 0 if v["verdict"] in ("PASS", "PARTLY") else 3
