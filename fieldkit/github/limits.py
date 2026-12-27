"""How many jobs GitHub lets this account run at once: the one reader of fieldkit/github/limits.yaml (P59).

Owner 2026-12-13: sessions believed 10, 16 or 20; nobody had measured. Now the number lives in ONE file, with where it
came from. Every other reader (fk gh, .github/ci.yaml slots, the dispatcher) calls `absolute()` or `working()`; a test
fails when another file types a runner count.

    fk gh limits              documented / observed / measured / working (85 %), and how old the measurement is
    fk gh limits --measure    the saturation probe: how to run it, or --collect RUN_URL to read a finished run
    fk gh limits --json       the same as data

absolute()  = the most jobs that really ran at once: the probe's number, else the highest seen on the live account.
working()   = floor(absolute x use_pct / 100): what plans and budgets may use (owner: 80-90 %).
LONG HORIZON: reads one file; nothing here waits, retries or touches GitHub unless --measure/--collect is typed.
"""
from __future__ import annotations

import json
import math
import re
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from fieldkit.core.settings import load_yaml

HERE = Path(__file__).parent
FILE = HERE / "limits.yaml"
OSES = ("linux", "windows", "macos")


def load(path=None):
    return load_yaml(Path(path or FILE).read_text(encoding="utf-8")) or {}


def _pick(measured, observed):
    return int(measured) if measured else int(observed or 0)


def absolute(cfg=None):
    """-> {'linux': n, 'windows': n, 'macos': n, 'total': n}: measured, else the highest seen live."""
    c = cfg or load()
    m, o = c.get("measured") or {}, c.get("observed") or {}
    out = {k: _pick((m.get("per_os") or {}).get(k), (o.get("per_os") or {}).get(k)) for k in OSES}
    out["total"] = _pick(m.get("total"), o.get("total"))
    return out


def use_pct(cfg=None):
    return int((cfg or load()).get("use_pct", 85))


def working(cfg=None):
    """-> the same keys, floor(absolute x use_pct / 100): the numbers any plan or budget may spend."""
    c = cfg or load()
    pct = use_pct(c)
    return {k: math.floor(v * pct / 100) for k, v in absolute(c).items()}


def is_measured(cfg=None):
    return bool(((cfg or load()).get("measured") or {}).get("date"))


def age_days(cfg=None, today=None):
    d = ((cfg or load()).get("measured") or {}).get("date")
    if not d:
        return None
    d = d if isinstance(d, date) else date.fromisoformat(str(d))
    return ((today or date.today()) - d).days


def warnings(cfg=None, peak_seen=None, today=None):
    """-> WARN lines for `fk gh` (never a block): not measured, too old, or a peak above the working limit."""
    c = cfg or load()
    out = []
    age = age_days(c, today)
    if age is None:
        out.append("GitHub runner limit never measured, only seen: fk gh limits --measure")
    elif age > int(c.get("recheck_days", 30)):
        out.append(f"GitHub runner limit measured {age} days ago (older than {c.get('recheck_days', 30)}): fk gh limits --measure")
    w = working(c)
    if peak_seen and int(peak_seen) > w["total"]:
        out.append(f"{peak_seen} jobs seen at once, above the working limit {w['total']}: fk gh limits")
    return out


CAP = re.compile(r"^\s*max-parallel:\s*(.+?)\s*(?:#.*)?$", re.M)


def typed_caps(root):
    """-> [(workflow file, the value as written)] for every `max-parallel` of .github/workflows that holds a typed number.
    A value handed down by a step (`needs.X.outputs.Y`) with no digit of its own is no typed number."""
    found = []
    for path in sorted(Path(root, ".github", "workflows").glob("*.yml")):
        for value in CAP.findall(path.read_text(encoding="utf-8")):
            if re.search(r"\d", re.sub(r"needs\.[\w.-]+", "", value)):
                found.append((path.relative_to(root).as_posix(), value))
    return found


def without_paper(root, cfg=None):
    """-> the typed caps that have no paper: no row under `brakes:` in limits.yaml with the same file and value that says who
    set it, when, and what was measured. 'Don't be a cunt' (docs/DONT-BE-A-CUNT.md): a number that makes the owner's work
    wait is never written from caution; the cap of ten of 2026-12-24 had no paper and cost three days."""
    papers = {(b.get("file"), str(b.get("value"))) for b in (cfg or load()).get("brakes") or []
              if all(str(b.get(k) or "").strip() for k in ("set_by", "set_on", "measured"))}
    return [cap for cap in typed_caps(root) if cap not in papers]


def render(cfg=None, today=None):
    c = cfg or load()
    a, w, d = absolute(c), working(c), c.get("documented") or {}
    m, o = c.get("measured") or {}, c.get("observed") or {}
    age = age_days(c, today)
    rows = [("", "Linux", "Windows", "macOS", "All"),
            ("documented (Free/Pro/Team)", "-", "-", d.get("macos_max", "-"),
             "/".join(str(v) for v in (d.get("plans_total") or {}).values() if v)[:11]),
            ("seen live", *(str((o.get("per_os") or {}).get(k, "-")) for k in OSES), o.get("total", "-")),
            ("measured (probe)", *(str((m.get("per_os") or {}).get(k) or "-") for k in OSES), m.get("total") or "-"),
            ("LIMIT used", *(a[k] for k in OSES), a["total"]),
            (f"WORKING ({use_pct(c)} %)", *(w[k] for k in OSES), w["total"])]
    wid = max(len(str(r[0])) for r in rows)
    lines = [f"{str(r[0]):<{wid}}  " + "  ".join(f"{str(x):>8}" for x in r[1:]) for r in rows]
    lines.append("")
    lines.append(("Measured " + str(m.get("date")) + f" ({age} days ago): {m.get('method')}") if age is not None else
                 "NOT measured yet: the limit used is the most seen live. Run the probe: fk gh limits --measure")
    lines.append(f"Documented: {d.get('url')} (read {d.get('read')}). The account is above the Free row.")
    lines += [f"WARN {x}" for x in warnings(c, today=today)]
    return "\n".join(lines)


# ---- the saturation probe ------------------------------------------------------------------------------------------
def _ts(s):
    return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()


def peak_concurrency(jobs, others=()):
    """jobs: [{'os','start','end'}] (epoch seconds) of the probe; others: the same for jobs of other repositories.
    -> {'linux': n, 'windows': n, 'macos': n, 'total': n, 'others_at_peak': n}: the most probe jobs running in the same
    second per OS and in all, and what other repositories ran at that moment (so the account's number = probe + others)."""
    def sweep(items):
        ev = sorted([(j["start"], 1) for j in items] + [(j["end"], -1) for j in items], key=lambda e: (e[0], e[1]))
        cur = best = 0
        at = None
        for t, d in ev:
            cur += d
            if cur > best:
                best, at = cur, t
        return best, at

    out = {}
    for o in OSES:
        out[o] = sweep([j for j in jobs if j["os"] == o])[0]
    best, at = sweep(list(jobs))
    out["total"] = best
    out["others_at_peak"] = sum(1 for j in others if at is not None and j["start"] <= at < j["end"])
    out["account_total"] = best + out["others_at_peak"]
    return out


def jobs_from_api(rows):
    """GitHub's jobs list of a run -> [{'os','start','end'}]; a job that never started is left out."""
    out = []
    for r in rows:
        if not r.get("started_at") or not r.get("completed_at"):
            continue
        name = (r.get("name") or "").lower() + " " + " ".join(r.get("labels") or [])
        os_ = "windows" if "windows" in name else "macos" if "macos" in name else "linux"
        if r.get("name", "").startswith("plan"):
            continue
        out.append({"os": os_, "start": _ts(r["started_at"]), "end": _ts(r["completed_at"])})
    return out


def parse_probe_lines(text):
    """The PROBE lines the jobs print -> [{'os','n','start','end','cpus','mem_kb'}] (a cross-check of the API times)."""
    rows = {}
    for m in re.finditer(r"PROBE os=(\w+) n=(\d+) (.*)", text):
        r = rows.setdefault((m.group(1), m.group(2)), {"os": m.group(1), "n": int(m.group(2))})
        for k, v in re.findall(r"(\w+)=(\d+)", m.group(3)):
            r[k] = int(v)
    return [r for r in rows.values() if "start" in r and "end" in r]


MEASURE_HELP = """THE SATURATION PROBE (measure the absolute limit; owner order 2026-12-13)
1. A small PUBLIC repository of the owner's account (name: gorilla-runner-probe) holds ONE workflow:
   fieldkit/github/probe/probe.yml (copy it to .github/workflows/probe.yml). It queues 60 Linux, 60 Windows, 10 macOS
   jobs; each holds its runner 8 minutes and prints PROBE lines. No checkout, no cache; Fieldkit CI is not touched.
2. Run it three times: Linux alone (windows=0 macos=0), Windows alone, all three. When the account is otherwise quiet.
   The other repositories wait while it runs: the owner accepted that.
3. Read each finished run: fk gh limits --collect OWNER/gorilla-runner-probe RUN_ID   (writes the peak per OS and in
   total into limits.yaml `measured`, with the run URL; jobs of other repositories at that moment are subtracted).
Needs a logged-in `gh` (a headless autopilot job has none: run it in a normal session or at the owner's terminal)."""


def _gh(*a):
    from fieldkit import proc as fkproc
    r = fkproc.run(["gh", *a], capture_output=True, text=True, encoding="utf-8", errors="replace",
                   moving=True, timeout=120)  # waiter: the time without progress, not the time of the whole call
    if r.returncode:                                     # an empty answer would be written down as a measured peak of 0
        raise RuntimeError(f"GitHub gave no answer, nothing was measured: {(r.stderr or '').strip()[:200]}")
    return r.stdout


def collect(repo, run_id, gh=None, write=True):
    """Read one finished probe run through gh -> its peak; with write=True keep the best peak per OS in limits.yaml."""
    gh = gh or _gh
    rows, page = [], 1
    while True:
        got = json.loads(gh("api", f"repos/{repo}/actions/runs/{run_id}/jobs?per_page=100&page={page}") or "{}")
        rows += got.get("jobs") or []
        if len(got.get("jobs") or []) < 100:
            break
        page += 1
    res = peak_concurrency(jobs_from_api(rows))
    res["run"] = f"https://github.com/{repo}/actions/runs/{run_id}"
    if write:
        record(res)
    return res


def record(res, path=None, today=None):
    """Keep the highest peak per OS and in total (a later, quieter run can only raise it), the run URL, the date."""
    import yaml
    p = Path(path or FILE)
    c = load(p)
    m = c.setdefault("measured", {})
    per = m.setdefault("per_os", {})
    for k in OSES:
        per[k] = max(int(per.get(k) or 0), int(res.get(k) or 0)) or None
    m["total"] = max(int(m.get("total") or 0), int(res.get("account_total") or res.get("total") or 0)) or None
    m["date"] = (today or date.today()).isoformat()
    m["method"] = "saturation probe: jobs queued far above every documented number, peak = most running in the same second"
    if res.get("run") and res["run"] not in (m.get("runs") or []):
        m["runs"] = list(m.get("runs") or []) + [res["run"]]
    p.write_text("# Written by fk gh limits --collect; hand edits to `use_pct` and `documented` only.\n"
                 + yaml.safe_dump(c, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return c


def main(argv=None):
    a = list(argv if argv is not None else sys.argv[1:])
    if "--json" in a:
        c = load()
        print(json.dumps({"absolute": absolute(c), "working": working(c), "use_pct": use_pct(c), "measured": is_measured(c),
                          "age_days": age_days(c), "warnings": warnings(c)}, indent=1))
        return 0
    if "--collect" in a:
        i = a.index("--collect")
        if len(a) < i + 3:
            print("fk gh limits --collect OWNER/NAME RUN_ID")
            return 2
        try:
            res = collect(a[i + 1], a[i + 2])
        except RuntimeError as e:
            print(f"{e}\nNEXT: gh auth status")
            return 1
        print(f"PEAK  linux {res['linux']}  windows {res['windows']}  macos {res['macos']}  probe total {res['total']}  "
              f"+ other repositories {res['others_at_peak']} = account {res['account_total']}  ({res['run']})")
        print("NEXT: fk gh limits")
        return 0
    if "--measure" in a:
        print(MEASURE_HELP)
        print("NEXT: fk gh limits --collect OWNER/gorilla-runner-probe RUN_ID")
        return 0
    if a and a[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    print(render())
    print("NEXT: " + ("fk gh" if is_measured() else "fk gh limits --measure"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
