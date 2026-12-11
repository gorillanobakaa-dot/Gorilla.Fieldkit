"""Text + JSON reports in reports/."""

import dataclasses
import json
import os
import time

from . import REPORT_DIR, __version__


def save(kind, results, extra=None, text_lines=None):
    ts = time.strftime("%Y%m%d_%H%M%S")
    base = os.path.join(REPORT_DIR, f"{ts}_{kind}")
    rows = []
    for r in results:
        d = dataclasses.asdict(r) if dataclasses.is_dataclass(r) else dict(r)
        d.pop("fix", None)
        rows.append(d)
    doc = {"kind": kind, "time": time.strftime("%Y-%m-%d %H:%M:%S"), "version": __version__,
           "results": rows, **(extra or {})}
    with open(base + ".json", "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, default=str)
    if text_lines:
        with open(base + ".txt", "w", encoding="utf-8") as f:
            f.write("\n".join(text_lines))
    return base + ".json"


def counts(results):
    c = {}
    for r in results:
        c[r.status] = c.get(r.status, 0) + 1
    return c
