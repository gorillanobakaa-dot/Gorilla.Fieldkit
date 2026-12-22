"""`fieldkit audit docs RUN --out DIR`: the audit's evidence, rendered by the existing documentation generator
(toolbox/dual-track-doc-generator). The mapping is fixed (MAPPING) and no model fills anything: counts and finding
lines come from the run's own files. The run is checked first; its canonical files are never changed."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from fieldkit import proc as fkproc

MAPPING = "audit-docs/1"
SHOWN = 100                       # findings named in a document; the rest stay in findings.ndjson


def generator() -> Path:
    return Path(__file__).resolve().parents[2] / "toolbox" / "dual-track-doc-generator" / "dual_track.py"


def evidence(run: Path) -> tuple[dict, list[dict]]:
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    lines = (run / "findings.ndjson").read_text(encoding="utf-8").splitlines()
    return manifest, [json.loads(line) for line in lines if line.strip()]


def documents(manifest: dict, findings: list[dict], run: Path) -> dict[str, dict]:
    """The two records the generator renders, from the evidence only."""
    scope, stages = manifest["scope"], manifest["stages"]
    count = {p: sum(1 for f in findings if f["priority"] == p) for p in range(4)}
    counts = ", ".join(f"P{p}: {n}" for p, n in count.items())
    missed = [{"item": s["name"], "practical_impact": f"{s['status']}: {s['reason']}"}
              for s in stages if s["status"] not in ("done",)]
    first = sorted(findings, key=lambda f: (f["priority"], f["id"]))[:SHOWN]
    rest = f" {len(findings) - len(first)} more are in findings.ndjson." if len(findings) > len(first) else ""
    title = f"Audit of {Path(scope['path']).name}"
    state = (f"{len(findings)} findings ({counts}).{rest} {len(missed)} of {len(stages)} stages were not complete. "
             "No test was run and no model was used.")
    sources = [{"claim": state, "basis": "stated_in_input", "evidence": f"{run / 'findings.ndjson'}; {run / 'manifest.json'}"}]
    developer = {
        "title": title,
        "concept": {"problem_being_solved": f"What is unfinished in {scope['path']} since {scope['first_day']}.",
                    "approach_taken": f"gorilla-audit, {len(stages)} fixed stages, mapping {MAPPING}.",
                    "after_state": state},
        "reference": {
            "files_changed": [], "decisions_made": [], "tried_and_abandoned": [],
            "claimed_but_not_verified": [f"{f['project']}: {f['what']} ({f['evidence']})" for f in first
                                         if f["rule"] == "claimed-but-absent"],
            "open_items": [{"item": f"{f['id']} {f['project']}: {f['what']} ({f['evidence']})",
                            "priority": f"P{f['priority']}", "blocks": ""} for f in first]},
        "verification_task": {},
        "claim_sources": sources,
    }
    plain = {
        "title": title,
        "concept": {"big_picture": f"A program looked at the folder and its Git history. {state}",
                    "honest_state": "Nothing was changed. The program does not know whether the code works."},
        "what_you_can_do_now": [f"Read the first things to do: {f['project']}: {f['what']}" for f in first[:5]],
        "what_is_still_missing": missed,
        "how_to_verify": {},
        "should_you_be_concerned": f"Things marked as the most urgent (P0): {count[0]}.",
        "glossary": [],
        "claim_sources": sources,
    }
    return {"developer": developer, "layman": plain}


def main(argv: list[str], exe: Path) -> int:
    if len(argv) != 3 or argv[1] != "--out":
        print("usage: fieldkit audit docs RUN --out DIR", file=sys.stderr)
        return 2
    run, out = Path(argv[0]), Path(argv[2])
    tool = generator()
    if not tool.is_file():
        from fieldkit.readable import err as _err
        _err("The documentation generator is not gathered here. The run's own reports stay as they are.\n"
              "NEXT: fieldkit gather --only dual-track-doc-generator")
        return 3
    # The program refuses a run that somebody changed, and prints where the run is.
    checked = fkproc.run([str(exe), "report", str(run)], capture_output=True, text=True, encoding="utf-8")
    if checked.returncode not in (0, 3):
        print(checked.stderr.strip() or "this run has no report", file=sys.stderr)
        return 1
    if not (run / "manifest.json").is_file():
        print("give the run's folder (fieldkit audit status shows it)", file=sys.stderr)
        return 2
    manifest, findings = evidence(run)
    out.mkdir(parents=True, exist_ok=True)
    for track, record in documents(manifest, findings, run).items():
        (out / f"audit_session_{track}.filled.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
    # --no-validate: its scoring is made for documents that a model wrote.
    done = fkproc.run([sys.executable, str(tool), "session", "render", "audit", "--output-dir", str(out), "--no-validate"],
                      capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
                      stdin=subprocess.DEVNULL)
    made = [out / f"audit_session_{t}.md" for t in ("layman", "developer")]
    if done.returncode != 0 or not all(m.is_file() for m in made):
        print(f"The generator failed (exit {done.returncode}); the run's own reports stay as they are.\n"
              f"{done.stderr[-600:]}", file=sys.stderr)
        return 3
    print("\n".join(str(m) for m in made))
    return 0
