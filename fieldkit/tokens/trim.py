"""fieldkit trim -- CMD...: run a command and print only what a model needs to read (row 41, from tokenguard).

The output (stdout and stderr together) loses ANSI codes, progress-bar frames and repeated lines; a long one keeps
its head, its tail and the error lines of the middle. The exit code is the command's own.

--hook is a Claude Code PostToolUse hook for Bash: it replaces only what the model sees (updatedToolOutput), after the
command has run, so no command is rewritten and nothing is lost on a timeout. A command that starts with "# trim:raw"
is left alone. It changes no setting by itself: the owner's settings.json names it or it does not run.

The full output of a trimmed run is kept on this computer ($FIELDKIT_TRIM_DIR, else ~/.fieldkit/trim), one of
KEEP files reused oldest first, so the folder never grows past that and nothing is deleted. It may hold whatever the
command printed, secrets included: it is never sent anywhere.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path

from .. import proc

ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07")
IMPORTANT = re.compile(r"(?i)\b(error|failed|failure|fatal|exception|traceback|panic)\b")
KEEP = 200
NEXT_LINE = re.compile(r"(?im)^\W*NEXT\b.*$")
ID_TOKEN = re.compile(r"\b(?:M-[0-9a-f]{3,}|R-[0-9a-f]{6}|T-\d{8}-\d{6}-\d+|F\d+|[A-Z]{1,3}-\d+)\b|#\d{2,}|\[\d{2,}\]")


def asked_ids(text: str) -> set[str]:
    """The ids a NEXT line asks the reader to use (P54): a trim never hides the line that carries one."""
    return {m for line in NEXT_LINE.findall(text) for m in ID_TOKEN.findall(line)}


def clean(text: str, max_line_chars: int = 400) -> str:
    """Last progress frame per line, long lines cut, 3+ equal lines folded, one blank line at a time."""
    runs: list[list] = []  # [line, count]
    for line in ANSI.sub("", text.replace("\r\n", "\n")).split("\n"):
        frames = [s for s in line.split("\r") if s]
        line = (frames[-1] if frames else "").rstrip()
        if len(line) > max_line_chars:
            line = line[:max_line_chars] + f" ...[+{len(line) - max_line_chars} chars]"
        if runs and runs[-1][0] == line:
            runs[-1][1] += 1
        else:
            runs.append([line, 1])
    out: list[str] = []
    for line, count in runs:
        if not line:
            out.append("")
        elif count <= 2:
            out.extend([line] * count)
        else:
            out.append(f"{line}  [x{count}]")
    return "\n".join(out)


def log_dir() -> Path:
    return Path(os.environ.get("FIELDKIT_TRIM_DIR") or Path.home() / ".fieldkit" / "trim")


def save_full(raw: str, keep: int = KEEP) -> str:
    """Write the whole output into a free slot, else over the oldest one."""
    folder = log_dir()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        counter = folder / "next"
        try:
            n = int(counter.read_text().strip()) % keep
        except (OSError, ValueError):
            n = 0
        slot = folder / f"{n:03d}.log"
        counter.write_text(str((n + 1) % keep))
        slot.write_text(raw, encoding="utf-8", errors="replace")
        return str(slot)
    except OSError as e:
        return f"(not saved: {e.strerror})"


def trim(raw: str, max_lines: int = 120, max_bytes: int = 8000) -> str:
    text = clean(raw)
    lines = text.split("\n")
    size = len(text.encode("utf-8", "replace"))
    if len(lines) <= max_lines and size <= max_bytes:
        return text
    head_n, tail_n = max_lines // 3, max_lines // 2
    if size > max_bytes:  # few but long lines: keep a share that fits the byte limit
        scale = max_bytes / size
        head_n = min(head_n, max(5, int(len(lines) * scale * 0.4)))
        tail_n = min(tail_n, max(5, int(len(lines) * scale * 0.6)))
    if len(lines) <= head_n + tail_n:
        return text
    middle = lines[head_n:len(lines) - tail_n]
    errors = [line for line in middle if IMPORTANT.search(line)]
    ids = asked_ids(text)
    needed = [line for line in middle if line not in errors and (NEXT_LINE.match(line) or any(i in line for i in ids))]
    notable = (errors + needed)[:30 + 30]
    blank = sum(1 for line in middle if not line.strip())
    slot = save_full(raw)
    see = f"fieldkit trim show {Path(slot).stem}" if slot.endswith(".log") else slot
    parts = lines[:head_n] + [f"[trim: elided {len(middle)} of {len(lines)} lines from the middle "
                              f"({len(middle) - blank - len(errors)} output, {blank} blank, {len(errors)} error); "
                              f"all of it: {see}]"]
    if notable:
        parts += [f"[trim: {len(notable)} notable line(s) from the elided part:]", *notable, "[trim: end of notable]"]
    return "\n".join(parts + lines[len(lines) - tail_n:])


def run(command: list[str]) -> tuple[int, str]:
    exe = shutil.which(command[0]) or command[0]
    try:
        done = proc.run([exe, *command[1:]], stdout=proc.subprocess.PIPE, stderr=proc.subprocess.STDOUT)
    except OSError as e:
        return 127, f"trim: cannot start {command[0]}: {e.strerror}"
    return done.returncode, done.stdout.decode("utf-8", "replace")


# G18.18 (finding L44): a reader of an exact slice (sed -n 'a,bp', head -n N, tail -n N) asked for those lines to copy
# or edit them, and a gate (privacy scan, integration check, preflight, sitrep check) prints what the next step
# must read whole. A trim in the middle of either broke the edit or hid a finding: they are left as they are.
EXACT = re.compile(r"(?:^|[|;&]\s*)(?:sed\s+-n\b|head\s+-(?:n\s*)?\d|tail\s+-(?:n\s*)?\+?\d)"
                   r"|\b(?:fieldkit|fk)\s+(?:privacy\s+scan|integration\s+check|(?:ship\s+)?preflight|sitrep\s+check"
                   r"|rules\s+check)\b")   # G18.50: the short name `fk` and the full path `ship preflight` are the same gates


def must_stay_whole(command: str) -> bool:
    return bool(EXACT.search(command))


def hook(event: dict) -> dict | None:
    """PostToolUse event -> the reply that replaces a long Bash result, or None to leave it as it is."""
    response = event.get("tool_response")
    command = str((event.get("tool_input") or {}).get("command") or "")
    if event.get("tool_name") != "Bash" or not isinstance(response, dict) or response.get("isImage"):
        return None
    if command.lstrip().startswith("# trim:raw") or must_stay_whole(command):
        return None
    new = dict(response)
    for key in ("stdout", "stderr"):
        text = response.get(key)
        if isinstance(text, str) and (len(text.encode("utf-8", "replace")) > 8000 or text.count("\n") > 120):
            short = trim(text)
            if len(short) < len(text):
                new[key] = short
    if new == response:
        return None
    return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "updatedToolOutput": new}}


def hook_main() -> int:
    """Fails open: on anything unexpected the model sees the original output."""
    try:
        reply = hook(json.loads(sys.stdin.buffer.read().decode("utf-8", "replace")))
        if reply:
            print(json.dumps(reply))
    except Exception:  # noqa: BLE001 - a hook must never break the tool call it follows
        pass
    return 0


def show(argv: list[str]) -> int:
    """`fieldkit trim show SLOT --page N`: one page of a saved output (fieldkit/pager.py saves them)."""
    from .. import pager
    ap = argparse.ArgumentParser(prog="fieldkit trim show", description="Print one page of a saved output.")
    ap.add_argument("slot", help="the number the cut output named")
    ap.add_argument("--page", type=int, default=1)
    args = ap.parse_args(argv)
    try:
        raw = (log_dir() / f"{os.path.basename(args.slot)}.log").read_bytes().decode("utf-8", "replace").replace("\r\n", "\n")
    except OSError:
        print(f"trim: no saved output {args.slot}; run the command again", file=sys.stderr)
        return 1
    pages = pager.split(raw)
    if not 1 <= args.page <= len(pages):
        print(f"trim: saved output {args.slot} has pages 1 to {len(pages)}", file=sys.stderr)
        return 1
    text = "\n".join(pages[args.page - 1]) + "\n"
    if args.page < len(pages):
        text += f"... page {args.page} of {len(pages)}. Next page:\n  fieldkit trim show {args.slot} --page {args.page + 1}\n"
    enc = sys.stdout.encoding or "utf-8"
    sys.stdout.write(text.encode(enc, "replace").decode(enc))
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["show"]:
        return show(argv[1:])
    command: list[str] = []
    if "--" in argv:
        cut = argv.index("--")
        argv, command = argv[:cut], argv[cut + 1:]
    ap = argparse.ArgumentParser(prog="fieldkit trim", description="Run a command and print its output trimmed.",
                                 epilog="example: fieldkit trim -- git log --stat")
    ap.add_argument("--file", help="trim this saved log instead of running a command")
    ap.add_argument("--hook", action="store_true", help="Claude Code PostToolUse hook: event on stdin")
    ap.add_argument("--max-lines", type=int, default=120)
    ap.add_argument("--max-bytes", type=int, default=8000)
    args = ap.parse_args(argv)
    if args.hook:
        return hook_main()
    if bool(args.file) == bool(command):
        ap.error("give either --file PATH or -- COMMAND ...")
    code = 0
    if args.file:
        try:
            raw = Path(args.file).read_bytes().decode("utf-8", "replace")
        except OSError as e:
            print(f"trim: cannot read {args.file}: {e.strerror}", file=sys.stderr)
            return 1
    else:
        code, raw = run(command)
    out = trim(raw, args.max_lines, args.max_bytes).rstrip("\n")
    if out:
        enc = sys.stdout.encoding or "utf-8"
        print(out.encode(enc, "replace").decode(enc))
    return code


if __name__ == "__main__":
    sys.exit(main())
