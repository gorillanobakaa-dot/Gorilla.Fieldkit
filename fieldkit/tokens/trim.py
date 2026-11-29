"""fieldkit trim -- CMD...: run a command and print only what a model needs to read (row 41, from tokenguard).

The output (stdout and stderr together) loses ANSI codes, progress-bar frames and repeated lines; a long one keeps
its head, its tail and the error lines of the middle. The exit code is the command's own. Nothing is hooked and no
setting changes: a command is trimmed only when it is started through this one.

The full output of a trimmed run is kept on this computer ($FIELDKIT_TRIM_DIR, else ~/.fieldkit/trim), one of
KEEP files reused oldest first, so the folder never grows past that and nothing is deleted. It may hold whatever the
command printed, secrets included: it is never sent anywhere.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
from pathlib import Path

from .. import proc

ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07")
IMPORTANT = re.compile(r"(?i)\b(error|failed|failure|fatal|exception|traceback|panic)\b")
KEEP = 200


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
        slots = [folder / f"{n:03d}.log" for n in range(keep)]
        slot = min(slots, key=lambda p: p.stat().st_mtime_ns if p.exists() else -1)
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
    notable = [line for line in middle if IMPORTANT.search(line)][:30]
    parts = lines[:head_n] + [f"[trim: {len(middle)} lines elided; full output: {save_full(raw)}]"]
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


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    command: list[str] = []
    if "--" in argv:
        cut = argv.index("--")
        argv, command = argv[:cut], argv[cut + 1:]
    ap = argparse.ArgumentParser(prog="fieldkit trim", description="Run a command and print its output trimmed.",
                                 epilog="example: fieldkit trim -- git log --stat")
    ap.add_argument("--file", help="trim this saved log instead of running a command")
    ap.add_argument("--max-lines", type=int, default=120)
    ap.add_argument("--max-bytes", type=int, default=8000)
    args = ap.parse_args(argv)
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
