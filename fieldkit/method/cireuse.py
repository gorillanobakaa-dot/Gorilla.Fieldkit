"""CI reuse numbers (G12.4): what a pull request's tests run reused, the minutes saved, and the alarm when reuse stays 0.

Each shard of the tests workflow writes `reuse.json` next to its receipt (.github/ci_tests.py: heads read, files reused,
files run, the reason when nothing was reused, estimated seconds saved). This module only READS those files:

  fieldkit ship ci-wait PR        prints ran / reused / minutes saved for the PR's newest tests run
  keeper rule `ci_reuse`          reads the newest same-repo PR re-push runs; reuse 0 on 3 in a row for a reason other
                                  than "sources changed" = ONE alarm to Zero per reason, and signature ci-reuse-stays-zero

No clock decides anything here: the alarm needs 3 runs in a row, never a time limit (fieldkit.limit_gate).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from ..core import filecache

NORMAL = ("sources changed", "every passed file changed since that head")     # reuse 0 is right: the code under the tests changed
STREAK = 3                          # runs in a row
WINDOW = 10                         # newest runs read
SIGNATURE = "ci-reuse-stays-zero"
REASONS = 5        # not measured: the most common ones name the cause


def _gh(args, runner=None):
    from .. import proc as fkproc
    run = runner or (lambda a: fkproc.run(["gh", *a], capture_output=True, text=True, check=True).stdout)
    return run(args)


def slug_of(path="."):
    """OWNER/NAME of a checkout's origin remote ('' when it has none)."""
    import re
    try:
        from .. import proc as fkproc
        url = fkproc.run(["git", "-C", str(path), "remote", "get-url", "origin"], capture_output=True, text=True,
                             check=True).stdout.strip()
    except (subprocess.SubprocessError, OSError):
        return ""
    m = re.search(r"github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?$", url)
    return m.group(1) if m else ""


def _reasons(recs):
    """Each reason once with its files summed. The shards of one run said the same sentence with other numbers, 46 times
    over: one run kept 87,000 characters in the keeper's state (2026-12-30)."""
    n = {}
    for r in recs:
        for part in filter(None, str(r.get("reason") or "").split("; ")):
            text, _, count = part.rpartition(": ")
            text, count = (text, int(count)) if text and count.isdigit() else (part, 0)
            text = re.sub(r" \(\d+ of \d+ covered by the change map\)", "", text)
            n[text] = n.get(text, 0) + count
    first = sorted(n.items(), key=lambda x: (not x[0].startswith(NORMAL), -x[1], x[0]))    # a normal one is never cut away
    return "; ".join(f"{t}: {c}" if c else t for t, c in first[:REASONS])


def summarize(records):
    """-> one dict for a run from its shards' reuse.json records (a record that is not a dict is ignored)."""
    recs = [r for r in records if isinstance(r, dict)]
    return {"shards": len(recs), "ran": sum(int(r.get("ran") or 0) for r in recs),
            "reused": sum(int(r.get("reused") or 0) for r in recs),
            "files_reused": sum(int(r.get("files_reused") or 0) for r in recs),
            "files_run": sum(int(r.get("files_run") or 0) for r in recs),
            "saved_s": sum(int(r.get("saved_s") or 0) for r in recs), "reason": _reasons(recs)}


def line(s):
    """The sentence `ship ci-wait` prints."""
    if not s or not s.get("shards"):
        return "CI reuse: no reuse record on this run (NOT measured)"
    tail = f"; why nothing was reused: {s['reason']}" if s["reason"] and not s["files_reused"] else ""
    return (f"CI reuse: ran {s['ran']} tests ({s['files_run']} files), reused {s['reused']} tests "
            f"({s['files_reused']} files), about {s['saved_s'] // 60} min of machine time saved{tail}")


def read_run(repo, run_id, runner=None, dest=None):
    """-> the shards' reuse.json dicts of one tests run (downloaded artifacts test-pass-*)."""
    folder = dest or tempfile.mkdtemp(prefix="fieldkit-ci-reuse-")
    try:
        _gh(["run", "download", str(run_id), "-R", repo, "-p", "test-pass-*", "-D", folder], runner)
    except (subprocess.SubprocessError, OSError):
        return []
    out = []
    for path in Path(folder).rglob("reuse.json"):
        try:
            out.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    return out


def runs_of(repo, head=None, runner=None, per_page=30):
    """-> newest-first tests.yml runs of pull requests of this repository (same-repo heads only)."""
    q = f"repos/{repo}/actions/workflows/tests.yml/runs?event=pull_request&per_page={per_page}"
    if head:
        q += f"&head_sha={head}"
    try:
        data = json.loads(_gh(["api", q], runner))
    except (subprocess.SubprocessError, OSError, ValueError):
        return []
    return [r for r in data.get("workflow_runs", []) if (r.get("head_repository") or {}).get("full_name") == repo
            and r.get("status") == "completed"]


def repush_runs(runs):
    """Runs that are a re-push: an older run of the same PR (same branch) exists. The first run of a branch cannot reuse."""
    seen, out = {}, []
    for r in sorted(runs, key=lambda x: x.get("created_at", "")):
        key = r.get("head_branch")
        if key in seen:
            out.append(r)
        seen[key] = True
    return sorted(out, key=lambda x: x.get("created_at", ""), reverse=True)


def stays_zero(summaries):
    """Pure alarm rule. `summaries` newest first, one per re-push run. -> the reason when the newest STREAK runs all
    reused 0 files for a reason other than NORMAL, else ''. A run with no record ends the streak (not measured)."""
    last = summaries[:STREAK]
    if len(last) < STREAK:
        return ""
    reasons = []
    for s in last:
        if not s or not s.get("shards") or s.get("files_reused"):
            return ""
        if any(n in (s.get("reason") or "") for n in NORMAL):
            return ""
        reasons.append(s.get("reason") or "no reason recorded")
    return reasons[0]


def alarm_text(reason):
    return (f"CI REUSE ALARM ({SIGNATURE}): the last {STREAK} re-pushed PR runs reused 0 test files; reason: {reason}. "
            f"Fix that cause (fieldkit/method/cireuse.py, .github/ci_file_proof.py); `fieldkit ship ci-wait PR` shows the numbers.")


def record_saved(run_id, saved_s, now=None, home=None):
    """Append one run's saved seconds (once per run id) for `fk kpi`."""
    folder = Path(home or os.environ.get("FIELDKIT_KPI_DIR") or _kpi_home())
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "reuse-saved.jsonl"
    if path.is_file():
        for text in filecache.iter_lines(path):            # one line at a time: the file is never held whole
            try:
                if json.loads(text)["run"] == str(run_id):
                    return False
            except (ValueError, KeyError):
                pass
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps({"run": str(run_id), "at": time.time() if now is None else now, "saved_s": int(saved_s)}) + "\n")
    return True


def _kpi_home():
    from ..github import kpi
    return kpi.home()


def saved_minutes(day=None, home=None, now=None):
    """Machine-minutes saved by reuse on one UTC day (default today), from reuse-saved.jsonl. 0 when never measured."""
    path = Path(home or os.environ.get("FIELDKIT_KPI_DIR") or _kpi_home()) / "reuse-saved.jsonl"
    day = day or time.strftime("%Y-%m-%d", time.gmtime(time.time() if now is None else now))
    total = 0
    try:
        for text in filecache.iter_lines(path):
            try:
                row = json.loads(text)
            except ValueError:
                continue
            if time.strftime("%Y-%m-%d", time.gmtime(row.get("at", 0))) == day:
                total += int(row.get("saved_s", 0))
    except OSError:
        return 0
    return total // 60


def for_pr(repo, head, runner=None):
    """-> (summary, run id) of the newest completed tests run of this head, or ({}, '')."""
    runs = runs_of(repo, head, runner)
    if not runs:
        return {}, ""
    run = max(runs, key=lambda r: r.get("created_at", ""))
    s = summarize(read_run(repo, run["id"], runner))
    if s["shards"]:
        record_saved(run["id"], s["saved_s"])
    return s, str(run["id"])


def rule_ci_reuse(p, cfg, st, ctx, send=None, runner=None):
    """Keeper rule: the deterministic alarm. Reads at most every `every_min`; each run is read once (cached by id)."""
    if ctx.get("dry") or not cfg.get("enabled", True):
        return []
    from ..lifecycle import keeper
    mine = st.setdefault("ci_reuse", {})
    if ctx["now"] - mine.get("read_at", 0) < float(cfg.get("every_min", 30)) * 60:
        return []
    repo = cfg.get("repo") or getattr(p, "slug", "") or slug_of(getattr(p, "repo", None) or ".")
    if not repo:
        return []
    mine["read_at"] = ctx["now"]
    cache = mine.setdefault("runs", {})
    pushes = repush_runs(runs_of(repo, runner=runner, per_page=60))[:WINDOW]
    sums = []
    for r in pushes:
        key = str(r["id"])
        if key not in cache:
            cache[key] = summarize(read_run(repo, r["id"], runner))
            if cache[key]["shards"]:
                record_saved(key, cache[key]["saved_s"], now=ctx["now"])
        sums.append(cache[key])
    for key in list(cache)[:-40]:
        cache.pop(key, None)
    reason = stays_zero(sums)
    if not reason:
        mine["said"] = [] if sums and sums[0].get("files_reused") else mine.get("said", [])
        return []
    said = mine.setdefault("said", [])
    if reason in said:                                   # dedup by reason: said once until reuse works again
        return []
    send = send or _send_zero
    try:
        send(alarm_text(reason))
    except Exception as e:  # noqa: BLE001 - no net: the next pass tries again
        return [keeper._act("ci_reuse", f"alarm:{reason[:40]}", f"{SIGNATURE} not sent: {e}", False)]
    said.append(reason)
    return [keeper._act("ci_reuse", f"alarm:{reason[:40]}", f"{SIGNATURE}: reuse stays 0 ({reason}); Zero told once")]


def _send_zero(text):
    from ..github import kpi
    kpi.send_zero(text)
