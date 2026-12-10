"""Hand only NEW clusters to a model: one brief per cluster, started headless through `fieldkit task start`.

The default agent is Gorilla OpenCode (a cheap or local model); any agent `fieldkit task start --agent` knows works.
A cluster is handed off once (handed.json). The brief asks for the verifiable reward (RLVR): a triage signature that
names a `gate:` and the gate itself (a preflight check or a test) that fails on this error, proven green in CI. When
that signature merges, the next `fieldkit analytics run` marks the cluster known; a repeat after that is a gate that
did not hold (the lesson loop, docs/VISION.md "The learning loop").
"""
import json
import sys
import time
from pathlib import Path

from fieldkit import proc as fkproc

DEFAULT_AGENT = "opencode"


def brief(c):
    s = (c.get("samples") or [{}])[0]
    repos = ", ".join(f"{k} ({v})" for k, v in c.get("repos", {}).items())
    tests = ", ".join(c.get("tests", {})) or "none named"
    lines = [
        f"# Fix a CI failure class seen {c['jobs']} times: {c['norm'][:90]}",
        "",
        "Found by Gorilla.Analytics (`fieldkit analytics`, alias `fk gh-lessons`). No triage signature knows it yet.",
        "",
        f"- Kind: {c['kind']}; jobs {c['jobs']}, runs {c['runs']}; first {c['first_seen']}, last {c['last_seen']}",
        f"- Repositories: {repos}",
        f"- Failed steps: {', '.join(c.get('steps', {})) or 'unknown'}",
        f"- Tests: {tests}",
        f"- Example: {s.get('url', '')} (branch {s.get('branch', '')}, PR {s.get('pr') or '-'})",
        "",
        "## The error",
        "",
        "```",
        (s.get("line") or c["norm"])[:400],
        "```",
        "",
        "## Log tail of the first example",
        "",
        "```",
        (s.get("excerpt_tail") or "(no log: annotations only, or older than GitHub's retention)")[-3000:],
        "```",
        "",
        "## Done means",
        "",
        "1. Find the cause in the repository named above (read the run at the example URL with `gh run view`).",
        "2. Add a signature to `fieldkit/build/signatures/<set>.yaml` (Fieldkit) that matches this error, with",
        "   `cause:`, `fix:`, `source:` (this cluster key) and `gate:` naming the check in step 3.",
        f"   A starting stub: `{(c.get('stub') or '').splitlines()[1].strip() if c.get('stub') else 'pattern: ...'}`",
        "3. Add the gate that stops it before a push: a `fieldkit ship preflight` gate, a test, or a script, with a",
        "   mutation proof that it fails when the fix is removed.",
        "4. Ship through `fieldkit ship push --auto`; the gate must be green in CI. That is the reward.",
        "",
        f"Cluster key: {c['key']}",
        "",
    ]
    return "\n".join(lines)


def handoff(root, clusters, start=0, agent=DEFAULT_AGENT, run=None, now=time.time):
    """Write a brief for every NEW cluster; start the first `start` of them (most jobs first) with `agent`.
    -> {"briefs": [paths], "started": [keys], "failed": [{key, error}]}"""
    root = Path(root)
    run = run or fkproc.run
    hand_file = root / "handed.json"
    try:
        handed = json.loads(hand_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        handed = {}
    out = {"briefs": [], "started": [], "failed": []}
    folder = root / "handoff"
    folder.mkdir(parents=True, exist_ok=True)
    new = [c for c in clusters if c.get("status") == "new" and c["key"] not in handed]
    for i, c in enumerate(new):
        p = folder / f"{c['key']}.md"
        p.write_text(brief(c), encoding="utf-8")
        out["briefs"].append(str(p))
        if i < start:
            r = run([sys.executable, "-m", "fieldkit", "task", "start", str(p), "--agent", agent,
                     "--title", f"gh-lessons {c['key']}"], capture_output=True, text=True, encoding="utf-8",
                    errors="replace")
            if r.returncode == 0:
                handed[c["key"]] = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now())), "brief": str(p),
                                    "agent": agent}
                c["status"] = "handed-off"
                out["started"].append(c["key"])
            else:
                out["failed"].append({"key": c["key"], "error": ((r.stderr or r.stdout or "").strip())[-300:]})
    hand_file.write_text(json.dumps(handed, indent=1), encoding="utf-8")
    return out
