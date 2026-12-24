"""The read guard for every agent (G13.4 part 1): a read of more than `limit` characters gets the outline of the file and
its line numbers; a narrower read passes; walking one file in pieces is refused once.

One rule file (read_guard.yaml: limits plus, per agent, the names its read tool uses); the outline and paging logic is
fieldkit/antigravity/reads.py, which this generalizes. Claude Code calls `check` from its PreToolUse hook; another agent's
hook runs `fieldkit cost reads --check AGENT < payload.json`. A guard that fails never blocks a read.

`measure(transcripts)` counts what Claude Code sessions read and how much of it was a re-read of a file already read in the
same session, so the guard can be judged on real sessions (`fieldkit cost reads`).
"""
from __future__ import annotations

import functools
import json
import os
import time
from pathlib import Path

_DEFAULT = {"limits": {"limit": 8000, "paged": 16000, "few_lines": 20, "max_file": 5000000}, "agents": {}}


@functools.lru_cache(maxsize=None)
def rules():
    try:
        from fieldkit.core.settings import load_yaml
        data = load_yaml((Path(__file__).with_name("read_guard.yaml")).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) and data.get("limits") else _DEFAULT
    except Exception:  # noqa: BLE001 - no yaml or no file: the built-in limits
        return _DEFAULT


LIMITS = rules()["limits"]


ERRORS_MOST = 200_000        # bytes of the error log; past it the guard stops adding lines (it only has to show it broke)


def errors_file():
    if os.environ.get("FIELDKIT_READGUARD_DIR"):
        return Path(os.environ["FIELDKIT_READGUARD_DIR"]) / "read-guard-errors.log"
    from . import rotate
    return rotate.state_dir().parent / "tokens" / "read-guard-errors.log"


def _failed(where, err):
    """G18.32.24: the guard still passes the read, but says in one line that it broke (`fieldkit cost reads` shows it)."""
    try:
        f = errors_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        if f.is_file() and f.stat().st_size > ERRORS_MOST:
            return
        with open(f, "a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {where}: {type(err).__name__}: {str(err)[:200]}\n")
    except Exception:  # noqa: BLE001 - a guard that fails never blocks a read
        pass


def error_count():
    try:
        return len(errors_file().read_text(encoding="utf-8").splitlines())
    except OSError:
        return 0


def _pick(args, names):
    low = {str(k).lower(): v for k, v in (args or {}).items()}
    for n in names or []:
        if low.get(n) not in (None, ""):
            return low[n]
    return None


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def call_target(agent, args):
    """-> (path, first line 1-based or None, last line or None) for one agent's read call, by the adapter."""
    ad = (rules().get("agents") or {}).get(agent) or {}
    path = _pick(args, ad.get("path")) or ""
    first = _int(_pick(args, ad.get("start")))
    if first is not None and ad.get("start_zero_based"):
        first += 1
    last = _int(_pick(args, ad.get("end")))
    count = _int(_pick(args, ad.get("count")))
    if last is None and count is not None and count > 0:
        last = (first or 1) + count - 1
    return str(path), first, last


def is_read(agent, tool):
    ad = (rules().get("agents") or {}).get(agent) or {}
    return str(tool or "").lower() in [t.lower() for t in ad.get("tools") or []]


def check(agent, tool, args, conversation=None):
    """-> the refusal text for a read call (outline of the file, or the walking-in-pieces notice), or None (it passes)."""
    if not is_read(agent, tool):
        return None
    from ..antigravity import reads
    path, first, last = call_target(agent, args)
    if not path or Path(path).suffix.lower() in (".ipynb", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf"):
        return None
    payload = {"conversationId": conversation,
               "toolCall": {"name": "read_file", "args": {"path": path, "startline": first, "endline": last}}}
    try:
        return reads.refusal(payload)
    except Exception as e:  # noqa: BLE001
        _failed("reads.refusal", e)
        return None


# ---- measurement: re-reads in real Claude Code sessions ------------------------------------------------------------

def _result_chars(content):
    if isinstance(content, str):
        return len(content)
    if isinstance(content, list):
        return sum(len(b.get("text") or "") for b in content if isinstance(b, dict))
    return 0


def measure(transcript):
    """-> {reads, chars, reread_chars, files, refused} of one Claude Code .jsonl. A re-read is a read of a file the same
    session had already read; `refused` counts reads the guard answered with an outline or notice."""
    out = {"reads": 0, "chars": 0, "reread_chars": 0, "files": 0, "refused": 0}
    calls, seen = {}, set()
    try:
        with open(transcript, encoding="utf-8", errors="replace") as f:
            for line in f:
                if '"Read"' not in line and '"tool_result"' not in line:
                    continue
                try:
                    msg = (json.loads(line).get("message") or {})
                except (ValueError, AttributeError):
                    continue
                content = msg.get("content")
                if not isinstance(content, list):
                    continue
                for b in content:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use" and b.get("name") == "Read":
                        calls[b.get("id")] = str((b.get("input") or {}).get("file_path") or "")
                    elif b.get("type") == "tool_result" and b.get("tool_use_id") in calls:
                        path, size = calls.pop(b["tool_use_id"]), _result_chars(b.get("content"))
                        text = b.get("content") if isinstance(b.get("content"), str) else ""
                        if text.lstrip().startswith(("READ TOO LARGE", "READING THE WHOLE FILE")) or \
                                "READ TOO LARGE" in text[:300]:
                            out["refused"] += 1
                        out["reads"] += 1
                        out["chars"] += size
                        key = os.path.normcase(path)
                        if key in seen:
                            out["reread_chars"] += size
                        seen.add(key)
    except OSError:
        pass
    out["files"] = len(seen)
    return out


def main(argv=None):
    import argparse
    import glob
    import sys
    p = argparse.ArgumentParser(prog="fieldkit cost reads", description="What sessions read, and how much was a re-read.")
    p.add_argument("transcripts", nargs="*", help="Claude Code .jsonl files (default: the 20 newest on this machine)")
    p.add_argument("--check", metavar="AGENT", help="guard one read call: JSON {tool, args, session} on stdin; prints the "
                                                    "refusal text, exit 3 when refused")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(sys.argv[1:] if argv is None else argv)
    if a.check:
        try:
            req = json.load(sys.stdin)
            why = check(a.check, req.get("tool"), req.get("args") or {}, req.get("session"))
        except Exception as e:  # noqa: BLE001
            _failed("bad payload", e)
            why = None
        if why:
            print(why)
            return 3
        return 0
    files = a.transcripts or sorted(glob.glob(os.path.expanduser("~/.claude/projects/*/*.jsonl")),
                                    key=os.path.getmtime)[-20:]
    rows = [(f, measure(f)) for f in files]
    tot = {k: sum(r[k] for _, r in rows) for k in ("reads", "chars", "reread_chars", "refused")}
    tot["sessions"] = len(rows)
    tot["reread_share"] = round(tot["reread_chars"] / tot["chars"], 3) if tot["chars"] else 0.0
    if a.json:
        print(json.dumps({"total": tot, "sessions": {os.path.basename(f): r for f, r in rows}}))
    else:
        print(f"reads: {tot['sessions']} sessions, {tot['reads']} reads, {tot['chars']:,} characters, "
              f"{tot['reread_chars']:,} of them a re-read ({tot['reread_share']:.0%}); the guard refused {tot['refused']}")
        if error_count():
            print(f"the guard itself broke {error_count()} time(s): see {errors_file()}")
    return 0
