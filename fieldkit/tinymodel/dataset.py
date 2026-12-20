"""fieldkit tinymodel dataset (fk tiny.data): stage 2 of docs/TINY-LOCAL-MODEL.md.

Writes state/tinymodel/train.jsonl, one {"prompt", "answer", "source"} pair per line, from the job ledger
(state/.../tasks.jsonl): the brief a job was given is the prompt, its done report (note, branch, PR) is the answer.
Only jobs reported `done` count; a failed, partly done or still running job is dropped. Every pair is checked with
the privacy scanner (fieldkit/core/privacy.py) first: a pair with a secret or a personal path never reaches the file.
No network, no model: the same command for a person and for a small model. The file stays in state/ (untracked).
"""
import argparse
import json
import sys
from pathlib import Path

OUT_REL = Path("state") / "tinymodel" / "train.jsonl"
MAX_PROMPT = 20_000      # characters; a longer brief is cut, never dropped


def _brief_text(path):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except (OSError, TypeError, ValueError):
        return ""


def pair_of(task):
    """-> {"prompt", "answer", "source"} for one finished job of the ledger, or None (not done, no brief, no note)."""
    if (task.get("status") or "").lower() != "done":
        return None
    prompt = _brief_text(task.get("brief")).strip()[:MAX_PROMPT]
    note = (task.get("note") or "").strip()
    if not prompt or not note:
        return None
    bits = [note] + [f"{k}: {task[k]}" for k in ("branch", "pr") if task.get(k)]
    return {"prompt": prompt, "answer": "\n".join(bits), "source": f"job:{task.get('id', '')}"}


def clean(pair, scan=None):
    """True when the privacy scanner finds nothing in the prompt or the answer."""
    if scan is None:
        from fieldkit.core.privacy import scan_text as scan
    return not scan(pair["prompt"] + "\n" + pair["answer"])


def build(tasks, scan=None):
    """tasks: {id: task} as fieldkit.lifecycle.tasks.ledger() gives -> (pairs, counts)."""
    pairs, counts = [], {"jobs": 0, "not_done": 0, "private": 0, "kept": 0}
    for task in tasks.values():
        counts["jobs"] += 1
        p = pair_of(task)
        if p is None:
            counts["not_done"] += 1
        elif not clean(p, scan):
            counts["private"] += 1
        else:
            pairs.append(p)
    counts["kept"] = len(pairs)
    return pairs, counts


def write(pairs, out):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        for p in pairs:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fieldkit tinymodel dataset",
                                 description="training pairs for a tiny local model, from finished jobs, privacy-checked")
    ap.add_argument("--out", help=f"where to write (default {OUT_REL.as_posix()} under the Fieldkit folder)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    from fieldkit.lifecycle import tasks as T
    pairs, counts = build(T.ledger())
    out = write(pairs, a.out or Path(__file__).resolve().parents[2] / OUT_REL)
    if a.json:
        print(json.dumps(dict(counts, out=str(out))))
    else:
        print(f"tiny model data: {counts['kept']} pairs written to {out} ({counts['not_done']} jobs not done, "
              f"{counts['private']} held back for private data)")
        print("NEXT: stage 3, a scored test set (docs/TINY-LOCAL-MODEL.md)")
    return 0


def cli(argv):
    """fieldkit tinymodel VERB ..."""
    if argv[:1] == ["dataset"]:
        return main(argv[1:])
    print("usage: fieldkit tinymodel dataset [--out FILE] [--json]   (fk tiny.data)", file=sys.stderr)
    return 2
