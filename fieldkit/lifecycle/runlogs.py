"""G19.555: the kept logs of a GitHub run, fetched by the keeper for a job that has no GitHub sign-in.

A headless job cannot read GitHub (owner, 2026-10-28). When it needs the log of a test run it says "blocked: need
run N log" and, until 2026-12-29, a note went to Zero. Row G19.218 waited two days on such a note: Zero acknowledged
it and fetched nothing. The keeper has the sign-in and the run number is in the job's own words, so no reader is
needed: the keeper downloads the kept logs (rule ci.every-test-job-keeps-its-output), the row's next order names
the folder, and the row gets its job in the same round."""
import json
import re
from pathlib import Path

from fieldkit import proc as fkproc

RUN_NAMED = re.compile(r"\brun (\d{9,})\b")
KEPT = "shard-log-*"                 # the artifact every test job leaves (.github/kept_logs.yaml)
LINE = """

## The test log this row asked for

The kept logs of GitHub run {run} are on this computer in `{folder}` (fetched by the keeper; you have no GitHub
sign-in and need none). Read them with your file tools. Do not answer "blocked: need the log" again.
"""


def named(why):
    """-> the number of the GitHub run a blocked reason names, or ''."""
    m = RUN_NAMED.search(str(why or ""))
    return m.group(1) if m else ""


def root():
    from . import keeper
    return keeper.state_dir() / "runlogs"


def fetch(run, slug, run_cmd=None):
    """-> the folder that holds the kept logs of `run`, or '' when GitHub gave none (expired, refused, down)."""
    folder = root() / str(run)
    if not any(folder.rglob("*.log")):
        folder.mkdir(parents=True, exist_ok=True)
        try:
            (run_cmd or fkproc.run)(["gh", "run", "download", str(run), "-R", slug, "-p", KEPT, "-D", str(folder)],
                                    capture_output=True, text=True, timeout=600)   # waiter: asked again at the next look
        except Exception:  # noqa: BLE001 - gh missing or down: no folder, the row waits as before
            return ""
    return str(folder).replace("\\", "/") if any(folder.rglob("*.log")) else ""


def _index():
    try:
        d = json.loads((root() / "rows.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def give(row, run, folder):
    """Remember that `row` has the logs of `run` in `folder`: its next order says so."""
    d = _index()
    d[str(row)] = {"run": str(run), "folder": str(folder)}
    root().mkdir(parents=True, exist_ok=True)
    (root() / "rows.json").write_text(json.dumps(d), encoding="utf-8", newline="\n")


def line(row):
    """-> the part of a job's order that names the fetched logs of `row`; '' when it has none on disk."""
    got = _index().get(str(row)) or {}
    return LINE.format(**got) if got.get("folder") and Path(got["folder"]).is_dir() else ""
