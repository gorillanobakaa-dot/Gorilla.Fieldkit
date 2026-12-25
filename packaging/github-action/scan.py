"""The GitHub action of Fieldkit (action.yml): the privacy scan, told in GitHub's own way.

Reads SCAN_PATH, SCAN_ALLOW_EMAILS, SCAN_ALLOW_PATHS and SCAN_FAIL. Each finding becomes a mark on its line; the values
stay masked, as in `fieldkit privacy scan`. Exit 0 = clean, 3 = findings, 1 = nothing was read (never a pass).
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from fieldkit.core import privacy  # noqa: E402

SHOWN = 50                                   # marks and table rows; the count is always the full one


def esc(text, prop=False):
    """GitHub's escaping: a file name from the scanned repository must never start a command of its own."""
    text = str(text).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return text.replace(":", "%3A").replace(",", "%2C") if prop else text


def cell(text):
    return str(text).replace("|", "\\|").replace("`", "'").replace("<", "&lt;").replace("\n", " ").replace("\r", " ")


def put(var, text):
    if os.environ.get(var):
        with open(os.environ[var], "a", encoding="utf-8", newline="\n") as f:
            f.write(text)


def yes(name, default="false"):
    return os.environ.get(name, default).strip().lower() == "true"


def main():
    sys.stdout.reconfigure(encoding="utf-8")     # a masked value holds a character Windows' own code page lacks
    path, read = os.environ.get("SCAN_PATH") or ".", []
    if not Path(path).exists():
        print(f"::error::Nothing was scanned: {esc(path)} does not exist")
        return 1
    git = Path(path).is_dir() and (Path(path) / ".git").exists()
    report = privacy.scan_path(path, git_only=git, examined=read, allow_paths=yes("SCAN_ALLOW_PATHS"),
                               allow_emails=yes("SCAN_ALLOW_EMAILS"))
    rows = [(f, h) for f, hits in report.items() for h in hits]
    files = sum(read)
    put("GITHUB_OUTPUT", f"findings={len(rows)}\nfiles={files}\n")
    if not files and not rows:
        print("::error::Nothing was scanned: no file was read. Check the path, and check out the code first")
        return 1
    fail = yes("SCAN_FAIL", "true")
    root = os.environ.get("GITHUB_WORKSPACE") or os.getcwd()
    for f, h in rows[:SHOWN]:
        name = Path(path, f) if (Path(path) / f).exists() else Path(f)
        try:
            name = name.resolve().relative_to(Path(root).resolve())
        except ValueError:
            pass
        print(f"::{'error' if fail else 'warning'} file={esc(name.as_posix(), True)},line={max(1, h['line'])}::"
              f"{esc(h['kind'])}: {esc(h['excerpt'])}")
    line = f"{len(rows)} finding(s) in {len(report)} file(s), out of {files} file(s) read"
    print(line)
    table = "".join(f"| {cell(f)} | {h['line']} | {cell(h['kind'])} |\n" for f, h in rows[:SHOWN])
    put("GITHUB_STEP_SUMMARY", f"### Fieldkit privacy scan\n\n**{line}.**\n" + (
        f"\n| File | Line | What |\n|---|---|---|\n{table}"
        + (f"\nThe first {SHOWN} are shown.\n" if len(rows) > SHOWN else "") if rows else ""))
    return 3 if rows and fail else 0


if __name__ == "__main__":
    sys.exit(main())
