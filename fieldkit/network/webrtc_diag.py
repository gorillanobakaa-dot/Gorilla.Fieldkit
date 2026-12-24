"""WebRTC diagnostic for a Firefox-based browser: which of its processes burn CPU while a call runs, which UDP sockets
they hold, and (with tshark) how steady the packets are.

Two commands:
  monitor   sample the browser's processes every INTERVAL seconds for DURATION seconds with psutil: CPU per role
            (parent, tab content, RDD decoder, utility, socket, GPU) and the UDP sockets held. Windows and Linux.
  packets   capture UDP with tshark for DURATION seconds and report packets, bytes, mean spacing and jitter.
            tshark must be installed; without it the command says so and exits 1 (nothing is faked).

Origin: SECOND.BRAIN Scripts/analysis webrtc_diagnostic.py and webrtc_wireshark.py (a Linux-only pair that named
`pgrep`, `ss`, `intel_gpu_top` and one machine's report path). The reports go to stdout or --out, never to a fixed path.
Usage: python -m fieldkit.network.webrtc_diag monitor|packets [--name firefox] [--duration 60] [--interval 5] [--json]
"""
import argparse
import json
import re
import shutil
from fieldkit import proc
import sys
import time

ROLES = (("rdd", "RDD (decoder)"), ("utility", "Utility"), ("socket", "Socket"), ("gpu", "GPU"), ("tab", "Tab content"))


def role_of(cmdline):
    """The process role from its command line: Firefox child processes carry `-contentproc ... <type>`."""
    low = " ".join(cmdline or []).lower()
    if "-contentproc" not in low:
        return "Parent"
    tail = low.split("-contentproc", 1)[1].split()
    kind = tail[-1] if tail else ""
    for key, name in ROLES:
        if key in kind:
            return name
    return "Content (other)"


def browser_processes(name="firefox", psutil_mod=None):
    ps = psutil_mod
    if ps is None:
        import psutil as ps
    out = []
    for p in ps.process_iter(["pid", "name", "cmdline"]):
        try:
            if name.lower() in (p.info["name"] or "").lower():
                out.append(p)
        except (ps.NoSuchProcess, ps.AccessDenied):
            continue
    return out


def udp_ports(procs, psutil_mod=None):
    ps = psutil_mod
    if ps is None:
        import psutil as ps
    ports = set()
    for p in procs:
        try:
            for c in p.net_connections(kind="udp") if hasattr(p, "net_connections") else p.connections(kind="udp"):
                if c.laddr:
                    ports.add(c.laddr.port)
        except (ps.NoSuchProcess, ps.AccessDenied):
            continue
    return sorted(ports)


def summarise(samples):
    """samples: [{role: cpu%}] per tick -> {role: {"mean", "max"}} over the ticks the role was seen."""
    acc = {}
    for tick in samples:
        for role, cpu in tick.items():
            acc.setdefault(role, []).append(cpu)
    return {r: {"mean": round(sum(v) / len(v), 1), "max": round(max(v), 1)} for r, v in acc.items()}


def _prime(procs, ps):
    """The first CPU reading of a process is always 0: take it before the first tick that counts."""
    for p in procs:
        try:
            p.cpu_percent(None)
        except (ps.NoSuchProcess, ps.AccessDenied):
            pass


def monitor(name="firefox", duration=60, interval=5, sleep=time.sleep, psutil_mod=None):
    ps = psutil_mod
    if ps is None:
        import psutil as ps
    procs = browser_processes(name, ps)
    if not procs:
        return {"error": f"no process named like {name!r} is running", "samples": 0}
    _prime(procs, ps)
    ticks, ports, seen = [], set(), {p.pid: p for p in procs}
    for _ in range(max(1, int(duration // interval))):
        sleep(interval)
        tick = {}
        for p in list(seen.values()):
            try:
                role = role_of(p.info.get("cmdline"))
                tick[role] = tick.get(role, 0.0) + p.cpu_percent(None)
            except (ps.NoSuchProcess, ps.AccessDenied):
                continue
        ticks.append(tick)
        ports.update(udp_ports(seen.values(), ps))
        born = [p for p in browser_processes(name, ps) if p.pid not in seen]      # a new tab, the decoder, the GPU process
        _prime(born, ps)
        seen.update({p.pid: p for p in born})
    return {"samples": len(ticks), "processes": len(seen), "cpu_by_role": summarise(ticks), "udp_ports": sorted(ports)}


def analyse_packets(rows):
    """rows: [(epoch, length)] in capture order -> totals, mean spacing and jitter (mean change of spacing), ms."""
    n = len(rows)
    total = sum(r[1] for r in rows)
    gaps = [rows[i][0] - rows[i - 1][0] for i in range(1, n)]
    mean_gap = sum(gaps) / len(gaps) if gaps else 0.0
    jit = sum(abs(gaps[i] - gaps[i - 1]) for i in range(1, len(gaps))) / (len(gaps) - 1) if len(gaps) > 1 else 0.0
    span = (rows[-1][0] - rows[0][0]) if n > 1 else 0.0
    return {"packets": n, "bytes": total, "mean_packet_bytes": round(total / n, 1) if n else 0,
            "mean_spacing_ms": round(mean_gap * 1000, 3), "jitter_ms": round(jit * 1000, 3),
            "throughput_kbps": round(total * 8 / 1000 / span, 2) if span else 0.0}


def parse_tshark(text):
    rows = []
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2:
            try:
                rows.append((float(parts[0]), int(parts[1])))
            except ValueError:
                continue
    return rows


def packets(duration=30, interface=None, run=proc.run):
    exe = shutil.which("tshark")
    if not exe:
        return {"error": "tshark is not installed (Wireshark): install it, then run this again"}
    cmd = [exe, "-a", f"duration:{int(duration)}", "-f", "udp", "-T", "fields", "-e", "frame.time_epoch",
           "-e", "frame.len"]
    if interface:
        cmd[1:1] = ["-i", interface]
    r = run(cmd, capture_output=True, text=True, timeout=duration + 30)
    if r.returncode != 0 and not r.stdout:
        return {"error": (r.stderr or "tshark failed").strip()[:300]}
    return analyse_packets(parse_tshark(r.stdout))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="net-webrtc-diag", description=__doc__.split("\n\n")[0])
    ap.add_argument("command", choices=["monitor", "packets"])
    ap.add_argument("--name", default="firefox", help="monitor: part of the process name")
    ap.add_argument("--duration", type=int, default=60)
    ap.add_argument("--interval", type=int, default=5)
    ap.add_argument("--interface", help="packets: the capture interface (tshark's default when absent)")
    ap.add_argument("--out", help="also write the JSON report here")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    res = monitor(a.name, a.duration, a.interval) if a.command == "monitor" else packets(a.duration, a.interface)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1)
    if a.json or "error" in res:
        print(json.dumps(res, indent=1))
    else:
        for k, v in res.items():
            print(f"{k}: {v}")
    print("NEXT: " + ("start the call or the browser, then run again" if "error" in res else "compare with a quiet run"))
    return 1 if "error" in res else 0


if __name__ == "__main__":
    sys.exit(main())
