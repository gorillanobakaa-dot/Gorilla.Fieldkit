"""The run report: CSV, Markdown and JSON from the checkpoint (no model, no network)."""
import csv
import json
from pathlib import Path


def rows(out):
    try:
        cp = json.loads((Path(out) / "checkpoint.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cp = {}
    return [{"step": k, "status": v.get("status"), "rc": v.get("rc"), "evidence": v.get("evidence", "")} for k, v in cp.items()]


def write(out):
    out = Path(out)
    r = rows(out)
    (out / "report.json").write_text(json.dumps({"steps": r}, indent=1), encoding="utf-8")
    with open(out / "report.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["step", "status", "rc", "evidence"])
        w.writeheader()
        w.writerows(r)
    from ..core import uilang
    words, lang = Path(__file__).with_name("report_words.yaml"), uilang.pick()   # the page speaks the chosen language
    lines = ["# " + uilang.say(words, "title", lang), "", uilang.say(words, "head", lang), "|---|---|---|---|"]
    lines += [f"| {x['step']} | {x['status']} | {x['rc']} | {x['evidence']} |" for x in r]
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return [str(out / n) for n in ("report.csv", "report.md", "report.json")]
