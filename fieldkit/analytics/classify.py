"""The local stage of Gorilla.Analytics: run the engine (Rust on every core, else the same rules in Python), then
name each cluster's known signature (fieldkit triage) and mark the NEW ones, which alone go to a model.

state/analytics/
  jobs.all.jsonl         every raw/<repo>.jsonl joined (the engine's input)
  clusters.json          the engine's clusters, plus "signature" (triage id or ""), "status" (known|new|handed-off)
  handed.json            {cluster key: {"at", "brief", "agent"}}: a cluster is handed off once, never twice
  report.md              the plain summary a person reads first
"""
import json
import os
import time
from pathlib import Path

from fieldkit import proc as fkproc
from fieldkit.core import uilang

from . import engine_py
from .collect import _read

ROOT = Path(__file__).resolve().parents[2]
CRATE = ROOT / "rust" / "gorilla-analytics"


def engine_path():
    exe = "gorilla-analytics" + (".exe" if os.name == "nt" else "")
    p = CRATE / "target" / "release" / exe
    from ..desk import readybin
    return p if p.is_file() else readybin.program("gorilla-analytics")


def join_raw(root):
    root = Path(root)
    out = root / "jobs.all.jsonl"
    n = 0
    with out.open("w", encoding="utf-8", newline="\n") as f:
        for p in sorted((root / "raw").glob("*.jsonl")):
            with p.open(encoding="utf-8") as src:
                for line in src:
                    if line.strip():
                        f.write(line if line.endswith("\n") else line + "\n")
                        n += 1
    return out, n


def run_engine(src, out_dir, engine=None, threads=None):
    """-> the engine's summary dict. engine=None finds the Rust program; "python" forces the Python rules."""
    exe = engine_path() if engine is None else (None if engine == "python" else Path(engine))
    if exe:
        cmd = [str(exe), "classify", "--in", str(src), "--out", str(out_dir)]
        if threads:
            cmd += ["--threads", str(threads)]
        r = fkproc.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode == 0:
            try:
                return json.loads(r.stdout.strip().splitlines()[-1])
            except (ValueError, IndexError):
                pass
        summary = engine_py.classify_file(src, out_dir)
        summary["rust_failed"] = (r.stderr or "").strip()[:300]
        return summary
    summary = engine_py.classify_file(src, out_dir)
    summary["why_python"] = "gorilla-analytics is not built here: fieldkit emerge run gorilla-analytics"
    return summary


def sample_text(c):
    parts = [c.get("norm", "")]
    for s in c.get("samples") or []:
        parts += [s.get("line", ""), *s.get("annotations", []), s.get("excerpt_tail", "")]
    return "\n".join(p for p in parts if p)


def match_signatures(clusters, triage_text=None):
    """Each cluster -> its first matching triage signature id ("" when none). One match per cluster, not per job."""
    if triage_text is None:
        from fieldkit.build import triage
        triage_text = triage.triage_text
    for c in clusters:
        try:
            res = triage_text(sample_text(c), "auto")
        except Exception as e:                 # a broken signature file must not stop the mining
            res = {"matches": [], "error": str(e)}
        m = (res.get("matches") or [])
        c["signature"] = m[0]["id"] if m else ""
        c["signature_set"] = m[0].get("set", "") if m else ""
        c["stub"] = res.get("stub", "") if not m else ""
    return clusters


def mark(clusters, handed):
    for c in clusters:
        c["status"] = "known" if c.get("signature") else ("handed-off" if c["key"] in handed else "new")
    return clusters


def report_md(clusters, summary, marks, top=25):
    """report.md: the summary for a person, in the language they chose; nothing reads it back (clusters.json is the record)."""
    lang = uilang.pick()

    def w(key, **blanks):
        return uilang.say(Path(__file__).with_name("classify_words.yaml"), key, lang, **blanks)
    lines = [w("title"), "",
             w("counts", jobs=sum(c["jobs"] for c in clusters), groups=len(clusters), repos=len(marks),
               known=sum(c["status"] == "known" for c in clusters), new=sum(c["status"] == "new" for c in clusters)),
             w("engine", engine=summary.get("engine"), threads=summary.get("threads", 1)), "", w("biggest"), "",
             w("head"), "|---:|---:|---|---|---|---|"]
    for c in clusters[:top]:
        repos = ", ".join(f"{k.split('/')[-1]} {v}" for k, v in list(c["repos"].items())[:3])
        err = c["norm"].replace("|", "/")[:110]
        status = w(c["status"]) + (f" ({c['signature']})" if c.get("signature") else "")
        lines.append(f"| {c['jobs']} | {c['runs']} | {status} | {c['kind']} | {repos} | `{err}` |")
    lines += ["", w("marks"), ""]
    for repo, m in sorted(marks.items()):
        lines.append(w("mark", repo=repo, run=m.get("run_id"), at=m.get("at", "")))
    lines.append("")
    return "\n".join(lines)


def classify(root, engine=None, threads=None, triage_text=None):
    root = Path(root)
    src, n = join_raw(root)
    summary = run_engine(src, root / "engine", engine=engine, threads=threads)
    try:
        clusters = json.loads((root / "engine" / "clusters.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        clusters = []
    handed = _read(root / "handed.json", {})
    mark(match_signatures(clusters, triage_text), handed)
    (root / "clusters.json").write_text(json.dumps(clusters, indent=1, ensure_ascii=False), encoding="utf-8")
    marks = _read(root / "watermarks.json", {})
    (root / "report.md").write_text(report_md(clusters, summary, marks), encoding="utf-8")
    last = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "jobs": n, "engine": summary,
            "clusters": len(clusters), "known": sum(c["status"] == "known" for c in clusters),
            "new": sum(c["status"] == "new" for c in clusters),
            "handed_off": sum(c["status"] == "handed-off" for c in clusters)}
    (root / "last-classify.json").write_text(json.dumps(last, indent=1), encoding="utf-8")
    return last, clusters
