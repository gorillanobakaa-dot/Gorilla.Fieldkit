"""`fieldkit hog budget`: the memory/time budget of every hook and loop, read from budget.yaml (G11.38).

    fieldkit hog budget [--json]        limits for THIS machine, the inventory, and what is over budget
    fieldkit hog budget measure ID      run one hook item under a probe, report peak MB and seconds
Used by `fieldkit procs check` (running processes against the same file) and tests/test_hog_budget.py.
"""
import argparse
import json
from fieldkit import proc as fkproc
import sys
import time
from pathlib import Path

import yaml

FILE = Path(__file__).with_name("budget.yaml")


def load(path=None):
    return yaml.safe_load(Path(path or FILE).read_text(encoding="utf-8"))


def total_gb():
    try:
        import psutil
        return psutil.virtual_memory().total / 1e9
    except Exception:  # noqa: BLE001
        return 4.0


def limit_mb(kind, data=None, ram_gb=None):
    """Per-process MB limit for a kind, scaled down below 4 GB of RAM."""
    d = data or load()
    ram = total_gb() if ram_gb is None else ram_gb
    return max(float(d["floor_mb"]), d["kinds"][kind]["base_mb"] * min(1.0, ram / 4.0))


def total_limit_mb(data=None, ram_gb=None):
    d = data or load()
    ram = total_gb() if ram_gb is None else ram_gb
    return max(float(d["floor_mb"]), d["total_background_mb"] * min(1.0, ram / 4.0))


def check_item(item, mb, secs=None, copies=1, data=None, ram_gb=None):
    """Plain-word problems for one measurement (empty list = within budget)."""
    d = data or load()
    k = d["kinds"][item["kind"]]
    out = []
    lim = limit_mb(item["kind"], d, ram_gb)
    if mb is not None and mb > lim:
        out.append(f"{item['id']}: over budget, uses {mb:.0f} MB, limit {lim:.0f} MB")
    if secs is not None and k["max_secs"] and secs > k["max_secs"]:
        out.append(f"{item['id']}: over budget, takes {secs:.1f} s, limit {k['max_secs']} s")
    if k["resident"] and copies > k["max_copies"]:
        out.append(f"{item['id']}: {copies} copies running, limit {k['max_copies']}")
    return out


def undeclared(ids, data=None):
    """Hook/loop ids that have no entry in budget.yaml (the gate refuses them)."""
    have = {i["id"] for i in (data or load())["items"]}
    return sorted(set(ids) - have)


def measure(cmd, stdin=b"{}", cap=30):
    """Run cmd as a hook probe; return (peak_rss_mb, seconds) of the process."""
    import psutil
    t = time.time()
    p = fkproc.Popen(cmd, stdin=fkproc.subprocess.PIPE, stdout=fkproc.subprocess.DEVNULL, stderr=fkproc.subprocess.DEVNULL)
    try:
        p.stdin.write(stdin)
        p.stdin.close()
    except OSError:
        pass
    ps, pk = psutil.Process(p.pid), 0
    while p.poll() is None and time.time() - t < cap:
        try:
            pk = max(pk, ps.memory_info().rss)
        except psutil.Error:
            break
        time.sleep(0.005)
    if p.poll() is None:
        p.kill()
    return pk / 1e6, time.time() - t


def running(data=None):
    """Live resident Fieldkit processes matched by `match` -> problems against the budget."""
    import psutil
    d = data or load()
    probs, total = [], 0.0
    for it in d["items"]:
        if not it.get("match"):
            continue
        procs = []
        for p in psutil.process_iter(["cmdline", "memory_info"]):
            cmd = p.info["cmdline"] or []
            cl = " ".join(cmd)
            if cmd and "python" in Path(cmd[0]).name.lower() and "fieldkit" in cl and it["match"] in cl and p.info["memory_info"]:
                procs.append(p.info["memory_info"].rss / 1e6)
        total += sum(procs)
        if procs:
            probs += check_item(it, max(procs), None, len(procs), d)
    if total > total_limit_mb(d):
        probs.append(f"all Fieldkit background processes: over budget, {total:.0f} MB, limit {total_limit_mb(d):.0f} MB")
    return probs


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fieldkit hog budget")
    ap.add_argument("action", nargs="?", default="show", choices=["show", "measure"])
    ap.add_argument("id", nargs="?")
    ap.add_argument("--json", action="store_true")
    ns = ap.parse_args(argv)
    d = load()
    if ns.action == "measure":
        it = next((i for i in d["items"] if i["id"] == ns.id and i.get("run")), None)
        if not it:
            print("no runnable item with that id; try: fieldkit hog budget")
            return 2
        mb, s = measure([sys.executable, *it["run"]])
        probs = check_item(it, mb, s, data=d)
        print(f"{it['id']}: {mb:.0f} MB, {s:.2f} s" + ("" if not probs else "  OVER BUDGET: " + "; ".join(probs)))
        return 3 if probs else 0
    probs = running(d)
    if ns.json:
        print(json.dumps({"ram_gb": total_gb(), "limits_mb": {k: limit_mb(k, d) for k in d["kinds"]},
                          "items": d["items"], "over": probs}, indent=1, default=str))
    else:
        print(f"budget for {total_gb():.1f} GB RAM: hook {limit_mb('hook', d):.0f} MB, listener {limit_mb('listener', d):.0f} MB, "
              f"all background {total_limit_mb(d):.0f} MB")
        for i in d["items"]:
            print(f"  {i['id']:<16} {i['kind']:<9} measured {i.get('measured_mb', '?')} MB"
                  + (f"  OVER ({i['over']})" if i.get("over") else ""))
        for p in probs:
            print("  NOW: " + p)
        print("NEXT: " + ("fieldkit procs reap" if probs else "carry on"))
    return 3 if probs else 0


if __name__ == "__main__":
    sys.exit(main())
