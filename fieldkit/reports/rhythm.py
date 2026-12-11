"""The battle rhythm: every live station's sitrep reaches Zero at a fixed interval, through the existing roll call.

    fieldkit sitrep rhythm [--interval-min N] [--json]    exit 3 when a station is LATE, MISSING or INCOMPLETE

A battle rhythm is a fixed, repeating schedule of reports and meetings, so nobody has to remember to ask. Zero's roll
call (`fieldkit zero rollcall`) asks; each station answers with `fieldkit zero checkin` and its one-line sitrep (the
`net` fields of schema.yaml). This command only reads what the net stored (net-stations.json) and judges it against
the interval: it never sends, so it wakes nobody and costs no model call. Zero's hook and the keeper can run it.
"""
import time

from . import net_fields, schema


def judge(stations, now=None, interval_min=None, grace_min=None):
    """stations = net-stations.json "stations" -> [{station, status, age_min, missing}]. Pure.
    Only stations with a live lease that are not signed off count. Status: OK, LATE, MISSING, INCOMPLETE."""
    r = schema().get("rhythm", {})
    now = time.time() if now is None else now
    limit = 60 * (float(interval_min if interval_min is not None else r.get("interval_min", 30)) +
                  float(grace_min if grace_min is not None else r.get("grace_min", 10)))
    _, four = net_fields()
    out = []
    for sid, rec in sorted((stations or {}).items()):
        if rec.get("off") or float(rec.get("lease_until") or 0) < now:
            continue
        at, sr = rec.get("sitrep_at"), rec.get("sitrep") or {}
        missing = [label for k, label in four if not " ".join(str(sr.get(k) or "").split())]
        if not at or not sr:
            status, age = "MISSING", None
        else:
            age = (now - float(at)) / 60
            status = "LATE" if now - float(at) > limit else ("INCOMPLETE" if missing else "OK")
        out.append({"station": sid, "status": status, "age_min": None if age is None else int(age),
                    "missing": missing if sr else [label for _, label in four]})
    return out


def run(interval_min=None, grace_min=None, now=None):
    from ..zero import net
    rows = judge(net.load_stations().get("stations"), now, interval_min, grace_min)
    findings = [x for x in rows if x["status"] != "OK"]
    return {"ok": not findings, "stations": rows, "findings": len(findings)}


def lines(d):
    out = []
    for x in d["stations"]:
        age = "never" if x["age_min"] is None else f"{x['age_min']} min ago"
        extra = f" (no {', no '.join(x['missing'])})" if x["status"] == "INCOMPLETE" else ""
        out.append(f"  {x['status']:<10} {x['station']}  last sitrep: {age}{extra}")
    if not d["stations"]:
        out.append("  no live station on the net")
    out.append("  OK: every live station reported on time" if d["ok"] else
               f"  FINDINGS: {d['findings']}. NEXT: python -m fieldkit zero rollcall --wait 10")
    return out
