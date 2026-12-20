#!/usr/bin/env python3
"""
Harvest-ServiceGuidance.py - extract Microsoft's own per-service dispositions
from the offline corpus into one machine-readable table.

WHY
  A services module that disables things on the strength of a forum post is
  the thing this project exists not to be. Microsoft publishes two documents
  that give per-service, per-name guidance, and this pulls both into a single
  table so every profile decision can point at a line number.

SOURCES
  1. windowsserverdocs/.../security-guidelines-for-disabling-system-services-in-windows-server.md
     187 service sections, each with Service name / Description / Installation /
     Startup type / Recommendation / Comments. The Recommendation vocabulary is
     Microsoft's own: "Should be disabled", "OK to disable", "Do not disable",
     "Already disabled", "No guidance".
  2. windowsserverdocs/.../remote-desktop-services-vdi-optimize-configuration.md
     A table of services Microsoft's VDI optimisation guidance discusses, with
     the consequence of stopping each.

  Both are Windows SERVER documents. That caveat travels with every row
  (field `edition_caveat`) and is never dropped: they describe the same
  service names shipped in the Desktop Experience component set that client
  Windows also runs, and Microsoft publishes no per-service disable guidance
  for client Windows in this corpus.

OUTPUT
  decision-records/service-guidance.json   - one entry per service name
  decision-records/service-guidance.md     - the same, readable, with line refs

READ-ONLY.  USAGE:  python Harvest-ServiceGuidance.py [--corpus PATH]
"""

import argparse
import io
import json
import os
import re
import sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "decision-records")
DEFAULT_CORPUS = r"C:\Users\Username\Documents\Microsoft.Knowledge\docs"

SEC_GUIDE = ("windowsserverdocs/WindowsServerDocs/security/windows-services/"
             "security-guidelines-for-disabling-system-services-in-windows-server.md")
VDI_GUIDE = ("windowsserverdocs/WindowsServerDocs/remote/remote-desktop-services/"
             "remote-desktop-services-vdi-optimize-configuration.md")

# Microsoft's own recommendation vocabulary, mapped to a disposition this
# project can act on. The mapping is deliberately conservative: anything that
# is not an explicit permission to disable becomes "keep".
DISPOSITION = {
    "should be disabled":  "should-disable",
    "ok to disable":       "may-disable",
    "already disabled":    "already-disabled",
    "do not disable":      "must-keep",
    "no guidance":         "no-guidance",
}


def read(path):
    with io.open(path, encoding="utf-8-sig", errors="replace") as fh:
        return fh.read()


def classify(rec_text):
    t = rec_text.strip().lower().rstrip(".")
    if t in DISPOSITION:
        return DISPOSITION[t], ""
    # conditional forms: "OK to disable if not a print server or a DC"
    if t.startswith("ok to disable if"):
        return "may-disable-conditional", rec_text.strip()
    if t.startswith("should disable"):
        return "should-disable", rec_text.strip()
    if t.startswith("do not disable"):
        return "must-keep", rec_text.strip()
    return "no-guidance", rec_text.strip()


def parse_security_guide(text):
    """Each service is a '### Display Name' heading followed by a two-column
    table of ** labelled ** rows. Parsed by walking headings so a row order
    change in one section cannot silently shift another section's data."""
    lines = text.splitlines()
    heads = [(i, l[4:].strip()) for i, l in enumerate(lines) if l.startswith("### ")]
    out = {}
    for n, (idx, display) in enumerate(heads):
        end = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
        block = lines[idx:end]
        fields = {}
        field_line = {}
        for j, l in enumerate(block):
            m = re.match(r"^\|\s*\*\*(.+?)\*\*\s*\|\s*(.*?)\s*\|\s*$", l)
            if m:
                key = m.group(1).strip().lower()
                fields[key] = m.group(2).strip()
                field_line[key] = idx + j + 1      # 1-based
        name = fields.get("service name", "")
        if not name or name.lower() in ("none", "n/a"):
            continue
        # A section can list several service names in one row.
        for svc in [s.strip() for s in re.split(r"[,/]| and ", name) if s.strip()]:
            svc = svc.strip("`* ")
            if not re.match(r"^[A-Za-z][A-Za-z0-9_\-\.]*$", svc):
                continue
            disp, note = classify(fields.get("recommendation", "No guidance"))
            out[svc.lower()] = {
                "service": svc,
                "display_name": display,
                "description": fields.get("description", ""),
                "installation": fields.get("installation", ""),
                "default_start": fields.get("startup type", ""),
                "recommendation": fields.get("recommendation", ""),
                "disposition": disp,
                "condition": note,
                "comments": fields.get("comments", ""),
                "source": SEC_GUIDE,
                "line_recommendation": field_line.get("recommendation"),
                "line_description": field_line.get("description"),
                "edition_caveat": "Windows Server documentation; describes the same "
                                 "service names shipped with the Desktop Experience "
                                 "component set that client Windows also runs.",
            }
    return out


def parse_vdi_guide(text):
    """Rows look like:  |Display Name|ServiceName|Description|Comment|"""
    out = {}
    for i, l in enumerate(text.splitlines(), 1):
        if not l.startswith("|") or l.count("|") < 4:
            continue
        cells = [c.strip() for c in l.strip().strip("|").split("|")]
        if len(cells) < 3:
            continue
        svc = cells[1]
        if not re.match(r"^[A-Za-z][A-Za-z0-9_\-\.]*$", svc):
            continue
        if svc.lower() in ("service name", "servicename"):
            continue
        out[svc.lower()] = {
            "service": svc,
            "display_name": cells[0],
            "description": cells[2],
            "comments": cells[3] if len(cells) > 3 else "",
            "source": VDI_GUIDE,
            "line": i,
            "listed_for_optimisation": True,
        }
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default=DEFAULT_CORPUS)
    a = ap.parse_args()

    sec_path = os.path.join(a.corpus, SEC_GUIDE.replace("/", os.sep))
    vdi_path = os.path.join(a.corpus, VDI_GUIDE.replace("/", os.sep))
    for p in (sec_path, vdi_path):
        if not os.path.exists(p):
            print("\n  missing source: %s\n" % p)
            return 2

    print("")
    print("  Microsoft per-service guidance - harvest")
    print("  " + "-" * 72)

    sec = parse_security_guide(read(sec_path))
    vdi = parse_vdi_guide(read(vdi_path))

    merged = {}
    for key, rec in sec.items():
        rec["vdi_listed"] = key in vdi
        if key in vdi:
            rec["vdi_comment"] = vdi[key].get("comments", "")
            rec["vdi_line"] = vdi[key].get("line")
        merged[key] = rec
    for key, rec in vdi.items():
        if key in merged:
            continue
        merged[key] = {
            "service": rec["service"], "display_name": rec["display_name"],
            "description": rec["description"], "installation": "",
            "default_start": "", "recommendation": "",
            "disposition": "vdi-listed-only", "condition": "",
            "comments": rec.get("comments", ""),
            "source": VDI_GUIDE, "line_recommendation": rec["line"],
            "line_description": rec["line"],
            "edition_caveat": "Windows Server / VDI optimisation documentation.",
            "vdi_listed": True, "vdi_comment": rec.get("comments", ""),
            "vdi_line": rec["line"],
        }

    counts = {}
    for r in merged.values():
        counts[r["disposition"]] = counts.get(r["disposition"], 0) + 1

    print("    services with Microsoft guidance : %d" % len(merged))
    for k in sorted(counts, key=lambda k: -counts[k]):
        print("      %-26s %d" % (k, counts[k]))

    if not os.path.isdir(OUT):
        os.makedirs(OUT)
    jp = os.path.join(OUT, "service-guidance.json")
    with io.open(jp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"generated": date.today().isoformat(),
                   "sources": [SEC_GUIDE, VDI_GUIDE],
                   "services": merged}, fh, indent=2, ensure_ascii=False)
    print("    wrote %s" % os.path.relpath(jp, ROOT))

    md = ["# Microsoft's own per-service guidance\n",
          "*Harvested from the offline corpus by "
          "`READ-ONLY-verification/Harvest-ServiceGuidance.py`. Every row carries the "
          "file and line so the recommendation can be checked in seconds.*\n",
          "\n**Caveat that travels with every row:** both sources are Windows *Server* "
          "documents. They describe the same service names shipped in the Desktop "
          "Experience component set that client Windows also runs. Microsoft publishes "
          "no per-service disable guidance for client Windows in this corpus, so these "
          "are the vendor's own words about these exact services - and no more.\n",
          "\n| Service | Display name | Microsoft's recommendation | Disposition | Line |",
          "|---|---|---|---|---|"]
    for key in sorted(merged, key=lambda k: merged[k]["service"].lower()):
        r = merged[key]
        md.append("| `%s` | %s | %s | %s | %s |"
                  % (r["service"], r["display_name"],
                     r["recommendation"] or "(VDI list only)",
                     r["disposition"], r["line_recommendation"]))
    mp = os.path.join(OUT, "service-guidance.md")
    with io.open(mp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(md) + "\n")
    print("    wrote %s" % os.path.relpath(mp, ROOT))
    print("")
    return 0


if __name__ == "__main__":
    sys.exit(main())
