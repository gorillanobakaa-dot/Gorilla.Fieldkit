"""The state of the job: one file in the root of a job folder that says what is done, what is not, and where to check.

    fieldkit sitrep state write DIR [--session ID]   verify every item, write DIR/README.state.of.the.job.md, register DIR
    fieldkit sitrep state refresh DIR                the same, for a folder already registered (the timer and DONE use it)
    fieldkit sitrep state check DIR                  exit 3 when the file is missing, stale or fails the state schema
    fieldkit sitrep state import DIR                 a hand-written README's item table -> state.of.the.job.yaml (once)
    fieldkit sitrep state list                       every registered job folder and whether its file is fresh

The items live in DIR/state.of.the.job.yaml (the writer's claims and the evidence for each). The tool never trusts a
claim: an item is DONE only when every piece of its evidence checks out (a merged PR, a commit on the default branch,
a file that exists); NOT DONE when a piece fails; NOT VERIFIED when there is no evidence or it cannot be checked here.
The claim is printed beside the result so the owner sees any difference.

Stale (schema.yaml jobstate): older than max_age_hours, or the items file or any file in the folder changed after the
last write. The DONE protocol (`fieldkit sitrep check`), archive_session and stop_session refuse while a job folder
bound to the session is stale or missing (fieldkit/lifecycle/sitrepgate.py, fieldkit/autopilot/toolrouter.py).
"""
import hashlib
import json
import os
import re
import subprocess
import time

from .. import proc
from pathlib import Path

import yaml
from ..core import heldfile

from . import ABS_PATH, schema
from fieldkit.core.settings import load_yaml

README = "README.state.of.the.job.md"
MARK = re.compile(r"<!--\s*fieldkit-jobstate:\s*refreshed=(\d+(?:\.\d+)?)\s+items_sha=([0-9a-f]*)\s*-->")
STATUSES = ("done", "not done", "not verified")
PR_REF = re.compile(r"(?:github\.com/)?([\w.-]+/[\w.-]+)(?:#|/pull/)(\d+)")


def is_abs(p):
    """An absolute path on either system (a drive, a UNC share or /), spaces allowed. Pure."""
    return bool(re.match(r"^(?:[A-Za-z]:[\\/]|\\\\|/)\S", str(p).strip()))


def cfg():
    return schema().get("jobstate", {})


def items_path(d):
    return Path(d) / cfg().get("items_file", "state.of.the.job.yaml")


def _sha(p):
    try:
        return hashlib.sha256(Path(p).read_bytes()).hexdigest()[:16]
    except OSError:
        return ""


# ---------------------------------------------------------------- evidence

TIMED_OUT = "timed out"


def _run(cmd, timeout=30):
    try:
        r = proc.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout
    except subprocess.TimeoutExpired:
        return None, TIMED_OUT                  # its own answer: asked again at the next write, never a failed check
    except (OSError, subprocess.SubprocessError):
        return None, ""


def check_evidence(ev, run=_run):
    """One piece of evidence -> (True | False | None, plain words). None: it could not be checked here."""
    if "pr" in ev:
        m = PR_REF.search(str(ev["pr"]))
        if not m:
            return None, f"PR reference '{ev['pr']}' is not OWNER/REPO#N"
        rc, out = run(["gh", "pr", "view", m.group(2), "--repo", m.group(1), "--json", "state,mergedAt,title"])
        if rc is None and out == TIMED_OUT:
            return None, f"PR {m.group(1)}#{m.group(2)}: gh timed out; checked again at the next write"
        if rc != 0:
            return None, f"PR {m.group(1)}#{m.group(2)}: gh could not read it"
        try:
            st = json.loads(out)
        except ValueError:
            return None, f"PR {m.group(1)}#{m.group(2)}: unreadable answer"
        title = f" ({' '.join(str(st.get('title') or '').split())[:60]})" if st.get("title") else ""
        if st.get("mergedAt") or st.get("state") == "MERGED":
            return True, f"PR {m.group(1)}#{m.group(2)} merged{title}"
        return False, f"PR {m.group(1)}#{m.group(2)} is {str(st.get('state', '?')).lower()}, not merged"
    if "commit" in ev:
        repo, ref = ev.get("repo"), ev.get("ref", "origin/main")
        if not repo or not Path(repo).is_dir():
            return None, f"commit {str(ev['commit'])[:10]}: repository folder not found"
        rc, _ = run(["git", "-C", str(repo), "merge-base", "--is-ancestor", str(ev["commit"]), ref])
        if rc == 0:
            return True, f"commit {str(ev['commit'])[:10]} is on {ref}"
        if rc == 1:
            return False, f"commit {str(ev['commit'])[:10]} is not on {ref}"
        return None, f"commit {str(ev['commit'])[:10]}: git could not tell"
    if "file" in ev:
        ok = Path(str(ev["file"])).exists()
        return ok, f"{ev['file']} {'exists' if ok else 'is missing'}"
    if "absent" in ev:
        ok = not Path(str(ev["absent"])).exists()
        return ok, f"{ev['absent']} {'is gone' if ok else 'still exists'}"
    return None, f"unknown evidence {sorted(ev)}"


def verify(item, run=_run, memo=None):
    """-> (status, [plain evidence lines]). Never trusts the claim. `memo` shares answers between items."""
    evs = item.get("evidence") or []
    if not evs:
        return "not verified", []
    memo = {} if memo is None else memo
    res = []
    for e in evs:
        key = json.dumps(e, sort_keys=True, default=str)
        if key not in memo:
            memo[key] = check_evidence(e, run)
        res.append(memo[key])
    words = [w for _, w in res]
    if any(ok is False for ok, _ in res):
        return "not done", words
    if any(ok is None for ok, _ in res):
        return "not verified", words
    return "done", words


# ---------------------------------------------------------------- render and parse

def short_kpi(line, limit=22):
    """The KPI line cut so the writer's own check accepts it: a sitrep sentence is at most 25 words. The blocker's
    long cause stays in `fk kpi`; here only its first clause. Pure."""
    line = re.sub(r"\s*\(read \d+ min ago\)", "", " ".join(str(line).split()))
    line = re.sub(r"(top blocker: [^:;(]*).*$", r"\1", line).rstrip(" .")
    words = line.split()
    return " ".join(words[:limit]).rstrip(" .,;:") + "." if line else ""


def _cell(s):
    return " ".join(str(s).replace("|", "/").split())


def render(d, data, results, now=None, kpi_line=""):
    """The README text. `results` = [(status, evidence words)] in item order. Pure."""
    now = time.time() if now is None else now
    items = data.get("items") or []
    n = {s: sum(1 for st, _ in results if st == s) for s in STATUSES}
    out = ["<!-- report: state -->",
           f"<!-- fieldkit-jobstate: refreshed={int(now)} items_sha={_sha(items_path(d))} -->",
           f"# State of the job: {_cell(data.get('job') or Path(d).name)}", "",
           f"Written by `fieldkit sitrep state write` at {time.strftime('%Y-%m-%d %H:%M', time.localtime(now))}. "
           f"Do not edit this file: edit {items_path(d).name} and run the command again.", "",
           "## SITREP", ""]
    for b in (data.get("sitrep") or [])[:4]:
        out.append(f"- {_cell(b)}")
    if kpi_line:                                    # G12.2: one KPI line in every sitrep
        out.append(f"- {_cell(short_kpi(kpi_line))}")
    out += [f"- {n['done']} done, {n['not done']} not done, {n['not verified']} not verified, of {len(items)} items.",
            "", "## Items", "", "| # | Item | Status | Claimed | Paths | Evidence |", "|---|---|---|---|---|---|"]
    for i, (it, (st, words)) in enumerate(zip(items, results), 1):
        # an item with no path of its own points at the items file: always absolute, always openable
        paths = "<br>".join(_cell(p) for p in it.get("paths") or []) or _cell(str(items_path(d).resolve()))
        ev = "; ".join(_cell(w) for w in words) or "-"
        out.append(f"| {i} | {_cell(it.get('title', ''))} | {st} | {_cell(it.get('claim', '-'))} | {paths} | {ev} |")
    nxt = _cell(data.get("next") or "Nothing.")
    out += ["", "## Next step", "", nxt if re.search(r"[.!?]$", nxt) else nxt + ".", ""]
    return "\n".join(out)


def rows(items):
    """The Items section's table rows -> [{status, status_raw, paths, evidence}]; header rows skipped. Pure."""
    out, col = [], None
    for line in items:
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        low = [re.sub(r"[*_`]", "", c).strip().lower() for c in cells]
        if "status" in low:                                  # the header names the status column
            col = low.index("status")
            continue
        if col is not None and col < len(low):
            st = low[col] if low[col] in STATUSES else None
        else:
            st = next((c for c in low if c in STATUSES), None)
        raw = (low[col] if col is not None and col < len(low) else
               next((c for c in low if re.search(r"\b(done|verified|open|todo|partial)\b", c)), ""))
        paths = [p.strip(" `") for c in cells for p in re.split(r"<br>|;", c) if is_abs(p.strip(" `"))]
        paths = paths or [p for c in cells for p in ABS_PATH.findall(c) if len(p) > 3]
        ev_cell = cells[-1] if cells else ""
        ev = bool(ev_cell) and re.sub(r"[*_`\s-]", "", ev_cell) != ""
        out.append({"status": st, "status_raw": raw or (cells[2] if len(cells) > 2 else ""), "paths": paths,
                    "evidence": ev, "cells": cells})
    return out


# ---------------------------------------------------------------- registry

def _reg_file():
    from ..core.settings import state_root
    return state_root(Path(__file__).resolve().parents[2]) / "state" / "reports" / "jobs.json"


def registry():
    try:
        return json.loads(_reg_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def register(d, session=None, now=None):
    reg = registry()
    key = str(Path(d).resolve())
    row = reg.get(key, {})
    row.update({"registered": row.get("registered") or (time.time() if now is None else now)})
    if session:
        row["session"] = session
    reg[key] = row
    f = _reg_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(reg, indent=1), encoding="utf-8")
    return key


# ---------------------------------------------------------------- write, check

def load(d):
    p = items_path(d)
    if not p.is_file():
        raise FileNotFoundError(f"{p} is missing: write the items there first (fieldkit sitrep state import DIR "
                                f"turns a hand-written README into it)")
    data = load_yaml(p.read_text(encoding="utf-8")) or {}
    for i, it in enumerate(data.get("items") or [], 1):
        for pth in it.get("paths") or []:
            if not is_abs(pth):
                raise ValueError(f"item {i}: path '{pth}' is not absolute")
    return data


def _adopt_template_readme(d):
    """A README.md that `sitrep template --type state` produced (its first line is the state report mark) is renamed
    to the README name the writer reads. Any other README.md is left alone."""
    src = d / "README.md"
    try:
        head = src.read_text(encoding="utf-8").lstrip().splitlines()[:1]
    except (OSError, UnicodeDecodeError):
        return False
    if head and re.match(r"<!--\s*report:\s*state\s*-->", head[0]):
        src.rename(d / README)
        return True
    return False


def write(d, session=None, run=_run, now=None):
    """Verify every item, write the README, register the folder. -> {"ok", "file", "counts", "problems"}"""
    d = Path(d)
    if not items_path(d).is_file() and not (d / README).is_file():
        _adopt_template_readme(d)    # G14.93: the template saved as README.md is taken under the expected name
    if not items_path(d).is_file() and (d / README).is_file():
        import_readme(d)    # G14.93: a README filled from `sitrep template --type state` is accepted as it is
    data = load(d)
    memo = {}
    results = [verify(it, run, memo) for it in data.get("items") or []]
    from ..github import kpi
    text = render(d, data, results, now, kpi.saved_line(now))
    f = d / README
    heldfile.write_text(f, text)
    register(d, session or data.get("session"), now)
    from . import check as rcheck
    c = rcheck(text, "state")
    counts = {s: sum(1 for st, _ in results if st == s) for s in STATUSES}
    return {"ok": c["ok"], "file": str(f), "counts": counts, "problems": c["problems"], "warnings": c["warnings"]}


TOO_LARGE = "folder too large to check"
CAPPED = object()        # _newest: the walk stopped at the cap, so "no newer file" is not known


def _newest(d, skip_files, since):
    """-> the first file under d modified after `since` (bounded walk), else None; CAPPED when the cap ended the walk."""
    c = cfg()
    skip = set(c.get("skip_dirs") or [])
    cap, seen, stack = int(c.get("walk_max_entries", 50000)), 0, [str(d)]
    while stack:
        top = stack.pop()
        try:
            with os.scandir(top) as it:
                for e in it:
                    seen += 1
                    if seen > cap:
                        return CAPPED
                    try:
                        if e.is_dir(follow_symlinks=False):
                            if e.name not in skip:
                                stack.append(e.path)
                        elif e.name not in skip_files and e.stat(follow_symlinks=False).st_mtime > since:
                            return e.path
                    except OSError:
                        continue
        except OSError:
            continue
    return None


def staleness(d, now=None):
    """-> None when DIR's state file is fresh, else why not. Pure apart from reading the folder."""
    d = Path(d)
    f = d / README
    now = time.time() if now is None else now
    try:
        text = f.read_text(encoding="utf-8")
    except OSError:
        return f"{f} is missing"
    m = MARK.search(text)
    if not m:
        return f"{f} was not written by `fieldkit sitrep state write` (no refresh mark)"
    at = float(m.group(1))
    if now - at > float(cfg().get("max_age_hours", 24)) * 3600:
        return f"{f} is older than {cfg().get('max_age_hours', 24)} hours"
    if items_path(d).is_file() and _sha(items_path(d)) != m.group(2):
        return f"{items_path(d).name} changed after the state file was written"
    newer = _newest(d, {README, items_path(d).name}, at + 2)
    if newer is CAPPED:
        return f"{TOO_LARGE} (more than {int(cfg().get('walk_max_entries', 50000))} entries): its newest file was not checked"
    if newer:
        return f"{newer} changed after the state file was written"
    return None


def check(d, now=None):
    """-> {"ok", "file", "problems"}: missing, stale or failing the state schema is a FAIL."""
    from . import check as rcheck
    f = Path(d) / README
    why = staleness(d, now)
    problems = [f"FAIL {why}"] if why else []
    if f.is_file():
        c = rcheck(f.read_text(encoding="utf-8"), "state")
        problems += c["problems"]
    return {"ok": not problems, "file": str(f), "problems": problems,
            "next": f"python -m fieldkit sitrep state write \"{d}\"" if problems else ""}


def refusal(session_id, now=None):
    """The gate: -> why this session may not finish (archive, stop, DONE), or None. Only folders bound to it count."""
    bad = []
    for d, row in registry().items():
        if session_id and row.get("session") == session_id:
            why = staleness(d, now)
            if why and not why.startswith(TOO_LARGE):
                try:                                  # G18.32.23: the gate writes the state itself; it refuses only when that fails
                    write(d, session_id, now=now)
                except Exception:  # noqa: BLE001 - the reason below stays
                    pass
                why = staleness(d, now)
            if why and not why.startswith(TOO_LARGE):   # too large to check: shown by `check`, never a stop on its own
                bad.append(why)
    if not bad:
        return None
    return ("JOB STATE STALE: " + "; ".join(bad[:3]) + ". Run `python -m fieldkit sitrep state write DIR` for each "
            "job folder, check the items, then try again.")


def import_readme(d):
    """A hand-written README's item table -> state.of.the.job.yaml. PR links become evidence; every other claim
    stays a claim (not verified) until someone adds evidence. Refuses to overwrite an existing items file."""
    d = Path(d)
    p = items_path(d)
    if p.exists():
        raise FileExistsError(f"{p} exists; edit it instead")
    text = (d / README).read_text(encoding="utf-8")
    from . import parse
    sec = parse(text, "state")["sections"]
    items = []
    for r in rows(sec.get("items") or []):
        cells = r["cells"]
        title = next((c for c in cells[1:] if c and not c.isdigit() and c.lower() not in STATUSES), cells[0])
        evs = [{"pr": f"{m.group(1)}#{m.group(2)}"} for c in cells for m in PR_REF.finditer(c)]
        items.append({"title": re.sub(r"[*`]", "", title)[:200], "claim": r["status"] or r["status_raw"] or "-",
                      "paths": r["paths"], "evidence": evs})
    data = {"job": d.name, "sitrep": [x for x in (sec.get("sitrep") or [])][:3],
            "next": (sec.get("next") or ["Nothing."])[0], "items": items}
    heldfile.write_text(p, yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=120))
    return {"ok": True, "file": str(p), "items": len(items)}
