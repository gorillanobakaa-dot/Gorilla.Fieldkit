"""A local model starts fast: analyse the host and the GGUF, pick the load settings, load through LM Studio (P22).

    fieldkit models tune MODEL [--context N] [--apply] [--json]   MODEL: a .gguf path, or part of a model's name in LM Studio's folder
    fieldkit models tune --host [--json]                          only the host probe
    fieldkit models tune --record MODEL --first-word S --tps T [--prompt-tokens N]    one line per run
    fieldkit models tune --report [--json]

WHY (owner 2026-11-09, idea I-24): through Gorilla.opencode a 35B MoE took 5m15s to the first word on a 16k prompt at 9.6 t/s
and llama-server held 47.6 of 64 GB for a 262k context while 18k were used. The settings were LM Studio's defaults: the
model's maximum context, all threads (efficiency cores included), nothing chosen for this machine.

The rules are data (tune.yaml); the host readers are per OS behind sys.platform; the rule functions are pure. `--apply`
runs `lms load` with only the flags the installed `lms load --help` prints (never guessed), then checks `lms ps`.
Nothing leaves the machine: no network, no telemetry. Who can act through it: LM Studio's own local server.
"""
import json
from fieldkit.core import heldfile
import os
import re
import shlex
import shutil
import subprocess
import tempfile
from fieldkit import proc as fkproc
import sys
import time
from pathlib import Path

import yaml
from fieldkit.core.settings import load_yaml

DATA = Path(__file__).with_name("tune.yaml")


def load_rules(path=None):
    try:
        return load_yaml(Path(path or DATA).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as e:
        raise ValueError(f"tune rules unreadable: {e}") from e


# ---- host readers: text in, facts out (pure, so a test can feed them real output) ---------------------------------------

def cpu_list(text):
    """'0-3,8,10-11' -> 7 (how many CPUs a Linux cpulist names)."""
    n = 0
    for part in (text or "").strip().split(","):
        if re.fullmatch(r"\d+", part):
            n += 1
        elif m := re.fullmatch(r"(\d+)-(\d+)", part):
            n += int(m[2]) - int(m[1]) + 1
    return n


def parse_lscpu(text):
    """-> {model, logical, physical}. From `lscpu` output."""
    d = {}
    for ln in (text or "").splitlines():
        k, _, v = ln.partition(":")
        d[k.strip()] = v.strip()
    sockets = int(d.get("Socket(s)") or 1)
    per = int(d.get("Core(s) per socket") or 0)
    return {"model": d.get("Model name", "unknown"), "logical": int(d.get("CPU(s)") or 0), "physical": per * sockets or None}


def parse_efficiency_classes(buf):
    """Windows GetLogicalProcessorInformationEx(RelationProcessorCore) buffer -> {efficiency_class: cores}. Each record:
    Relationship u32, Size u32, Flags u8, EfficiencyClass u8 ...; a higher class is a faster core."""
    out, off = {}, 0
    while off + 10 <= len(buf):
        size = int.from_bytes(buf[off + 4:off + 8], "little")
        if size < 10:
            break
        cls = buf[off + 9]
        out[cls] = out.get(cls, 0) + 1
        off += size
    return out


def parse_nvidia_smi(text):
    """`nvidia-smi --query-gpu=name,memory.total,memory.free --format=csv,noheader,nounits` -> [gpu]."""
    gpus = []
    for ln in (text or "").splitlines():
        p = [x.strip() for x in ln.split(",")]
        if len(p) >= 3 and p[1].replace(".", "", 1).isdigit():
            gpus.append({"name": p[0], "vendor": "nvidia", "vram_gb": round(float(p[1]) / 1024, 1),
                         "free_gb": round(float(p[2]) / 1024, 1), "shared": False})
    return gpus


def parse_drm(cards):
    """cards: [(vendor_id, name, vram_total_bytes or None)] from /sys/class/drm -> [gpu]. Intel = shared system memory."""
    names = {"0x10de": "nvidia", "0x1002": "amd", "0x8086": "intel"}
    out = []
    for vid, name, vram in cards:
        v = names.get((vid or "").lower(), "other")
        shared = v == "intel" or not vram
        out.append({"name": name or v, "vendor": v, "vram_gb": 0.0 if shared else round(vram / 2 ** 30, 1),
                    "free_gb": None, "shared": shared})
    return out


def parse_win_video(js):
    """JSON from the Windows probe: [{Name, VramBytes}] -> [gpu]. Dedicated VRAM comes from the driver's registry
    qwMemorySize (AdapterRAM is capped at 4 GB)."""
    try:
        rows = json.loads(js) if isinstance(js, str) else js
    except ValueError:
        return []
    if isinstance(rows, dict):
        rows = [rows]
    out = []
    for r in rows or []:
        name = str(r.get("Name") or "")
        low = name.lower()
        vendor = "nvidia" if "nvidia" in low else "amd" if ("amd" in low or "radeon" in low) else "intel" if "intel" in low else "other"
        vram = r.get("VramBytes") or 0
        shared = vendor == "intel" or vram <= 0
        out.append({"name": name, "vendor": vendor, "vram_gb": 0.0 if shared else round(vram / 2 ** 30, 1),
                    "free_gb": None, "shared": shared})
    return out


def _run(argv, timeout=20):
    try:
        r = fkproc.run(argv, capture_output=True, text=True, timeout=timeout, errors="replace")
        return r.stdout if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


_WIN_PS = r"""
$k='HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}'
$mem=@{}
Get-ChildItem $k -ErrorAction SilentlyContinue | ForEach-Object { $p=Get-ItemProperty $_.PSPath -ErrorAction SilentlyContinue
  if ($p.DriverDesc -and $p.'HardwareInformation.qwMemorySize') { $mem[$p.DriverDesc]=[int64]$p.'HardwareInformation.qwMemorySize' } }
Get-CimInstance Win32_VideoController | ForEach-Object { [pscustomobject]@{Name=$_.Name; VramBytes=$(if($mem.ContainsKey($_.Name)){$mem[$_.Name]}else{0})} } | ConvertTo-Json -Compress
"""


def _cpu_linux():
    info = parse_lscpu(_run(["lscpu"]))
    logical = info["logical"] or os.cpu_count() or 1
    phys = info["physical"] or logical
    perf = eff = None
    try:
        pc = Path("/sys/devices/cpu_core/cpus")
        ec = Path("/sys/devices/cpu_atom/cpus")
        if pc.is_file() and ec.is_file():
            pl, el = cpu_list(pc.read_text()), cpu_list(ec.read_text())
            # P cores run two threads each, E cores one
            perf, eff = (pl // 2 if pl > phys - el else pl), el
            if perf + eff != phys:
                perf, eff = max(phys - el, 1), el
    except OSError:
        pass
    return {"model": info["model"], "logical": logical, "physical": phys, "performance": perf or phys, "efficiency": eff or 0}


def _cpu_windows():
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    n = wintypes.DWORD(0)
    k32.GetLogicalProcessorInformationEx(0, None, ctypes.byref(n))
    buf = ctypes.create_string_buffer(n.value)
    if not k32.GetLogicalProcessorInformationEx(0, buf, ctypes.byref(n)):
        raise OSError("GetLogicalProcessorInformationEx failed")
    classes = parse_efficiency_classes(buf.raw[:n.value])
    total = sum(classes.values())
    perf = classes.get(max(classes), total) if classes else total
    model = os.environ.get("PROCESSOR_IDENTIFIER", "unknown")
    return {"model": model, "logical": os.cpu_count() or total, "physical": total, "performance": perf, "efficiency": total - perf}


def _cpu_mac():
    def sc(k):
        v = _run(["sysctl", "-n", k]).strip()
        return int(v) if v.isdigit() else None
    phys = sc("hw.physicalcpu") or os.cpu_count() or 1
    perf = sc("hw.perflevel0.physicalcpu") or phys
    return {"model": _run(["sysctl", "-n", "machdep.cpu.brand_string"]).strip() or "unknown",
            "logical": sc("hw.logicalcpu") or phys, "physical": phys, "performance": perf, "efficiency": phys - perf}


def _gpus_linux():
    g = parse_nvidia_smi(_run(["nvidia-smi", "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits"]))
    if g:
        return g
    cards = []
    for d in sorted(Path("/sys/class/drm").glob("card[0-9]")):
        dev = d / "device"
        try:
            vid = (dev / "vendor").read_text().strip()
        except OSError:
            continue
        vram = None
        try:
            vram = int((dev / "mem_info_vram_total").read_text().strip())
        except (OSError, ValueError):
            pass
        cards.append((vid, d.name, vram))
    return parse_drm(cards)


def _gpus_mac():
    try:
        rows = json.loads(_run(["system_profiler", "SPDisplaysDataType", "-json"]) or "{}").get("SPDisplaysDataType", [])
    except ValueError:
        rows = []
    return [{"name": r.get("sppci_model", "gpu"), "vendor": "apple" if "apple" in str(r.get("sppci_model", "")).lower() else "other",
             "vram_gb": 0.0, "free_gb": None, "shared": True} for r in rows]


def _ram():
    """-> (total_gb, free_gb)."""
    if sys.platform.startswith("linux"):
        m = {}
        for ln in Path("/proc/meminfo").read_text().splitlines():
            k, _, v = ln.partition(":")
            m[k] = int(v.split()[0]) * 1024 if v.split() else 0
        return m["MemTotal"] / 2 ** 30, m.get("MemAvailable", m.get("MemFree", 0)) / 2 ** 30
    if sys.platform == "win32":
        import ctypes

        class MS(ctypes.Structure):
            _fields_ = [("l", ctypes.c_ulong), ("load", ctypes.c_ulong), ("tp", ctypes.c_ulonglong), ("ap", ctypes.c_ulonglong),
                        ("tv", ctypes.c_ulonglong), ("av", ctypes.c_ulonglong), ("tx", ctypes.c_ulonglong), ("ax", ctypes.c_ulonglong),
                        ("ex", ctypes.c_ulonglong)]
        s = MS()
        s.l = ctypes.sizeof(MS)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
        return s.tp / 2 ** 30, s.ap / 2 ** 30
    total = int((_run(["sysctl", "-n", "hw.memsize"]).strip() or 0))
    vm = _run(["vm_stat"])
    page = int((re.search(r"page size of (\d+)", vm) or [0, 4096])[1])
    free = sum(int((re.search(rf"Pages {k}:\s+(\d+)", vm) or [0, 0])[1]) for k in ("free", "inactive")) * page
    return total / 2 ** 30, free / 2 ** 30


def probe_host(bandwidth_gbps=None):
    """-> {os, cpu, gpus, ram_gb, ram_free_gb, bandwidth_gbps}. A reader that fails leaves its part empty and says so in notes."""
    notes = []
    try:
        cpu = _cpu_windows() if sys.platform == "win32" else _cpu_mac() if sys.platform == "darwin" else _cpu_linux()
    except Exception as e:  # noqa: BLE001
        cpu = {"model": "unknown", "logical": os.cpu_count() or 1, "physical": os.cpu_count() or 1,
               "performance": os.cpu_count() or 1, "efficiency": 0}
        notes.append(f"cpu core types unreadable ({type(e).__name__}): all cores treated as performance cores")
    try:
        gpus = parse_win_video(_run(["powershell", "-NoProfile", "-Command", _WIN_PS], 60)) if sys.platform == "win32" else \
            _gpus_mac() if sys.platform == "darwin" else _gpus_linux()
    except Exception as e:  # noqa: BLE001
        gpus = []
        notes.append(f"gpu unreadable ({type(e).__name__})")
    try:
        total, free = _ram()
    except Exception as e:  # noqa: BLE001
        total = free = 0.0
        notes.append(f"ram unreadable ({type(e).__name__})")
    from ..mandate.boss import _power
    battery, mains = _power()
    if bandwidth_gbps is None:
        from . import gguf
        bandwidth_gbps = gguf.bandwidth()[0]
    return {"os": sys.platform, "cpu": cpu, "gpus": gpus, "ram_gb": round(total, 1), "ram_free_gb": round(free, 1),
            "bandwidth_gbps": round(bandwidth_gbps, 1), "on_battery": bool(battery) and mains is False, "notes": notes}


# ---- the rules (pure) ----------------------------------------------------------------------------------------------------

def kv_bytes_per_token(info, kv_type="f16"):
    """Bytes of KV cache per context token: 2 (K and V) x attention layers x kv heads x head size x bytes. A hybrid model
    that keeps full attention in every Nth layer only pays for those layers."""
    layers = info.get("layers") or 0
    interval = info.get("attention_interval") or 1
    attn_layers = max(layers // interval, 1) if layers else 0
    heads_kv = info.get("heads_kv") or info.get("heads") or 8
    emb, heads = info.get("embedding") or 0, info.get("heads") or 0
    head = info.get("key_length") or ((emb // heads) if emb and heads else 128)
    per = {"f16": 2.0, "q8_0": 34 / 32, "q4_0": 18 / 32}.get(kv_type, 2.0)
    return int(2 * (info.get("kv_heads_total") or attn_layers * heads_kv) * head * per)


def pick_context(info, free_ram_gb, rules, wanted=None):
    """The job's need (default 32k), never above the model's maximum; shrunk until its f16 KV cache fits the budget."""
    c = rules["context"]
    ctx = int(wanted or c["default"])
    if info.get("context"):
        ctx = min(ctx, info["context"])
    budget = free_ram_gb * c["kv_budget_share"]
    per = kv_bytes_per_token(info, "f16")
    why = f"the job needs {ctx}" if wanted else f"default job size {ctx}, never the model maximum ({info.get('context')})"
    if per and budget * 2 ** 30 < ctx * per:
        fit = int(budget * 2 ** 30 // per)
        ctx = max(fit // c["round_to"] * c["round_to"], c["minimum"])
        why = f"shrunk to {ctx} so the KV cache fits {budget:.1f} GB"
    return ctx, why


def pick_threads(host, rules):
    cpu = host["cpu"]
    n = cpu.get("performance") if rules["threads"]["use"] == "performance_cores" else None
    if n and cpu.get("efficiency") and n < rules["threads"]["min_performance"]:
        n = None
    return int(n or cpu.get(rules["threads"]["fallback"].removesuffix("_cores")) or cpu.get("logical") or 1)


def own_memory_gpu(host, rules):
    """The GPU with the most memory of its own, or None when every GPU shares the system RAM or has too little."""
    g = rules["gpu"]
    best = None
    for x in host["gpus"]:
        if x.get("shared") or x["vendor"] in g["shared_memory_vendors"]:
            continue
        if x["vram_gb"] >= g["min_vram_gb"] and (best is None or x["vram_gb"] > best["vram_gb"]):
            best = x
    return best


def pick_gpu(host, info, weights_gb, rules):
    """-> (fraction 0..1, why). Offload only to a discrete GPU with enough VRAM; an iGPU shares system RAM."""
    g, best = rules["gpu"], own_memory_gpu(host, rules)
    if not best:
        return 0.0, "no discrete GPU with enough VRAM (an integrated GPU shares system RAM: offload gives no bandwidth)"
    usable = max(best["vram_gb"] - g["vram_reserve_gb"], 0)
    frac = round(min(1.0, usable / weights_gb), 2) if weights_gb else 0.0
    return frac, f"{best['name']}: {usable:.1f} GB usable of {best['vram_gb']} GB for {weights_gb:.1f} GB of weights"


def pick_kv_type(host, weights_gb, kv_f16_gb, rules):
    k = rules["kv_cache"]
    total = host["ram_gb"] or 1
    if (weights_gb + kv_f16_gb) / total > k["tight_ram_share"]:
        return k["tight_type"], f"model + KV {weights_gb + kv_f16_gb:.1f} GB is over {k['tight_ram_share']:.0%} of {total:.0f} GB RAM"
    return k["roomy_type"], f"model + KV {weights_gb + kv_f16_gb:.1f} GB fits {total:.0f} GB RAM"


def rules_here():
    """The rules, with what `fieldkit models bench` measured on this computer."""
    from . import lmbench
    r = load_rules()
    r["measured"]["here"] = lmbench.measured_here()
    return r


def measured_row(host, name, rules):
    """The benchmark row for this model file, with the batch it ran at, or None: measured on this computer first, then on
    this kind of machine (cores and GPU). A run here that left settings out gives way to a faster row of this kind of machine."""
    stem = (name or "").replace("\\", "/").split("/")[-1].lower().removesuffix(".gguf")
    own = ((rules.get("measured") or {}).get("here") or {}).get(stem)
    own = own and dict(own, where="on this computer")
    if own and not own.get("partial"):
        return own
    for h in (rules.get("measured") or {}).get("hosts", []):
        if all(host["cpu"].get(k) == n for k, n in h["cores"].items()) and any(h["gpu"] in g["name"] for g in host["gpus"]):
            for m in h["models"]:
                if stem == m["name"] and not (own and own["tps"] >= m.get("tps", 0)):
                    return dict(m, batch=h["batch"], where="on this kind of machine")
    return own


def use_measured(row, s, why, host, rules):
    """Put the measured values over the rules' own, with the reason. The GPU share only where it was safe to use."""
    m = rules["measured"]
    speed = row.get("note") or f"{row['tps']} tokens/s" + (f", without the GPU {row['cpu_only']}" if row.get("cpu_only") else "")
    s["threads"], why["threads"] = row["threads"], f"measured {row['where']}"
    s["mtp"], why["mtp"] = False, "off: it was off in the benchmark"
    s["batch"] = row["batch"]
    if row.get("kv_cache"):
        s["kv_cache"], why["kv_cache"] = row["kv_cache"], f"measured {row['where']}"
    need = round(row["ram_gb"] + row.get("reserve_gb", m["reserve_gb"]), 1)
    if row["gpu"] and s["context"] > m["up_to_context"]:
        why["gpu"] = f"{row['gpu']} was measured ({speed}), not used above a context of {m['up_to_context']}"
    elif row["gpu"] and host["ram_free_gb"] < need:
        why["gpu"] = f"{row['gpu']} was measured ({speed}) but needs {need} GB free RAM, {host['ram_free_gb']} GB is free: close programs"
    else:
        s["gpu"], why["gpu"] = row["gpu"], f"measured {row['where']} at a context of {row.get('context', 4096)}: {speed}"


def decide(host, info, rules=None, wanted_ctx=None, name=""):
    """-> settings dict with a reason per setting and warnings. Pure: no probe, no load."""
    r = rules or load_rules()
    weights = info["tensor_bytes"] / 2 ** 30
    ctx, ctx_why = pick_context(info, host["ram_free_gb"], r, wanted_ctx)
    kv_gb = kv_bytes_per_token(info, "f16") * ctx / 2 ** 30
    kv_type, kv_why = pick_kv_type(host, weights, kv_gb, r)
    gpu, gpu_why = pick_gpu(host, info, weights, r)
    mtp = bool(r["speculative"]["mtp"] and info.get("mtp_tensors") and host["ram_free_gb"] - weights >= r["speculative"]["min_free_ram_gb"])
    kvq = kv_bytes_per_token(info, kv_type) * ctx / 2 ** 30
    warn = []
    if gpu == 0 and weights > host["ram_free_gb"]:
        warn.append(f"the weights ({weights:.1f} GB) are larger than the free RAM ({host['ram_free_gb']:.1f} GB): it will swap; close programs or pick a smaller quant")
    if host.get("on_battery"):
        warn.append("running on battery: the system may throttle the CPU and lower tokens per second; plug in the charger before measuring or running a long job")
    s = {"context": ctx, "threads": pick_threads(host, r), "gpu": gpu, "layers": info.get("layers") or 0, "kv_cache": kv_type,
         "flash_attention": bool(r["flash_attention"]), "mtp": mtp, "ttl": int(r["ttl_seconds"]),
         "experts_used": info.get("experts_used") or 0, "fits_ram": weights * (1 - gpu) + kvq <= host["ram_free_gb"],
         "kv_gb": round(kvq, 2), "weights_gb": round(weights, 2), "expected_ram_gb": round(weights * (1 - gpu) + kvq, 1)}
    why = {"context": ctx_why, "threads": f"{s['threads']} performance cores of {host['cpu']['logical']} logical (efficiency cores slow a memory-bound decode)"
           if host["cpu"].get("efficiency") and s["threads"] == host["cpu"].get("performance") else f"{s['threads']} physical cores",
           "gpu": gpu_why, "kv_cache": kv_why,
           "flash_attention": "on: needed for a quantized KV cache and cheaper at long context",
           "mtp": (f"{info['mtp_tensors']} MTP tensors in the file" if mtp else
                   "no MTP tensors in the file" if not info.get("mtp_tensors") else "too little free RAM for a draft")}
    row = measured_row(host, name, r)
    if row:
        use_measured(row, s, why, host, r)
        s["kv_gb"] = round(kv_bytes_per_token(info, s["kv_cache"]) * ctx / 2 ** 30, 2)
        # An integrated GPU's share is system RAM too, so nothing is taken off for it.
        s["expected_ram_gb"] = round(max(weights + s["kv_gb"], row["ram_gb"] if s["gpu"] else 0), 1)
        s["fits_ram"] = s["expected_ram_gb"] <= host["ram_free_gb"]
    return {"settings": s, "why": why, "warnings": warn}


# ---- lms ---------------------------------------------------------------------------------------------------------------

def find_lms():
    w = shutil.which("lms")
    if w:
        return w
    home = Path.home()
    for c in (home / ".lmstudio" / "bin" / ("lms.exe" if sys.platform == "win32" else "lms"),
              home / ".cache" / "lm-studio" / "bin" / "lms"):
        if c.is_file():
            return str(c)
    return None


def supported_flag(help_text, names):
    """The first of `names` that the installed `lms load --help` prints as a whole flag, else None."""
    for n in names:
        if re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", help_text or ""):
            return n
    return None


def build_load(model, s, help_text, rules=None, identifier=None):
    """-> (argv tail, skipped [setting]). Only flags the help prints are passed; the rest are reported, never guessed."""
    f = (rules or load_rules())["lms_flags"]
    argv, skipped = [model, "-y"], []

    def add(setting, value):
        flag = supported_flag(help_text, f.get(setting, []))
        if not flag:
            skipped.append(setting)
        elif value is True:
            argv.append(flag)
        elif value is not None:
            argv.extend([flag, str(value)])
    add("context", s["context"])
    add("gpu", "off" if s["gpu"] == 0 else "max" if s["gpu"] >= 1 else s["gpu"])
    add("ttl", s["ttl"])
    add("threads", s["threads"])
    if s["flash_attention"]:
        add("flash_attention", True)
    if s["kv_cache"] != "f16":
        add("kv_cache", s["kv_cache"])
    if s["mtp"]:
        add("mtp", True)
    if identifier:
        add("identifier", identifier)
    return argv, skipped


def models_dirs():
    h = Path.home()
    return [h / ".lmstudio" / "models", h / ".cache" / "lm-studio" / "models"]


MODEL_DEPTH = 3          # LM Studio keeps publisher/model/file.gguf: a folder's own time changes when a file is added or removed in it


def _dir_sig(d, depth=MODEL_DEPTH):
    """-> a text of every FOLDER (not file) down to `depth` with its time: reads folder entries, never a model file."""
    out, stack = [], [(Path(d), 0)]
    while stack:
        cur, n = stack.pop()
        try:
            out.append(f"{cur}:{cur.stat().st_mtime_ns}")
            if n < depth:
                with os.scandir(cur) as it:
                    stack += [(Path(e.path), n + 1) for e in it if e.is_dir(follow_symlinks=False)]
        except OSError:
            continue
    return "|".join(sorted(out))


def _gguf_walk(d):
    return sorted(f.relative_to(d).as_posix() for f in Path(d).rglob("*.gguf"))


def gguf_list(d, keep=None, walk=None):
    """-> the .gguf files under `d` (relative, sorted). With `keep` (a json file) the list is kept with the folder times
    and the folder is walked again only when one of them changed."""
    walk = walk or _gguf_walk
    if not keep:
        return walk(d)
    try:
        kept = json.loads(Path(keep).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        kept = {}
    sig = _dir_sig(d)
    e = kept.get(str(d)) if isinstance(kept, dict) else None
    if isinstance(e, dict) and e.get("sig") == sig and all((Path(d) / r).is_file() for r in e.get("files") or []):
        return list(e["files"])
    files = walk(d)
    kept = kept if isinstance(kept, dict) else {}
    kept[str(d)] = {"sig": sig, "files": files}
    try:
        Path(keep).parent.mkdir(parents=True, exist_ok=True)
        tmp = Path(str(keep) + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(kept), encoding="utf-8")
        heldfile.replace(tmp, keep, reopen=False)
    except OSError:
        pass
    return files


def resolve_model(arg, dirs=None, keep=None):
    """-> (gguf path, key for lms). A file path, or a name part found under LM Studio's models folder (one match only).
    The folder list is kept (`keep`, by default one file in ~/.fieldkit when the real folders are used)."""
    p = Path(arg)
    if p.is_file():
        return p, arg
    want = arg.lower()
    keep = keep if keep is not None else (Path.home() / ".fieldkit" / "lmstudio-gguf.json" if dirs is None else None)
    hits = []
    for d in dirs or models_dirs():
        if d.is_dir():
            for rel in gguf_list(d, keep):
                if want in rel.lower() and "mmproj" not in Path(rel).name.lower():
                    hits.append((Path(d) / rel, rel))
    if len(hits) != 1:
        raise ValueError(f"{len(hits)} model file(s) match {arg!r}; give the .gguf path" +
                         ("".join(f"\n  {h[1]}" for h in hits[:10])))
    f, rel = hits[0]
    return f, re.sub(r"\.gguf$", "", rel, flags=re.I)


def lmstudio_home():
    h = Path.home()
    return next((d for d in (h / ".lmstudio", h / ".cache" / "lm-studio") if (d / ".internal").is_dir()), None)


def _virtual_bases(home, name):
    """The download repos a virtual (hub) model is made of, from its model.yaml: `- key: publisher/repo`."""
    try:
        text = (Path(home) / "hub" / "models" / name / "model.yaml").read_text(encoding="utf-8")
    except (OSError, TypeError, UnicodeError):
        return set()
    return {m.lower() for m in re.findall(r"^\s*-\s*key:\s*([^\s#]+/[^\s#]+)", text, re.M)}


def lms_name(ls_json, key, home=None):
    """`lms load` takes the modelKey `lms ls --json` prints, not the file's path under the models folder (L15, 2026-11-30:
    "Model not found"). -> that modelKey for the file `key` names, else `key` unchanged."""
    try:
        rows = json.loads(ls_json or "[]")
    except ValueError:
        return key
    want = (key + ".gguf").lower()
    rows = [r for r in rows if isinstance(r, dict) and r.get("modelKey")]
    hit = next((r["modelKey"] for r in rows if str(r.get("path") or "").replace("\\", "/").lower() == want), None)
    if hit:
        return hit
    # A virtual model's path is a folder, not the file: its manifest names the download repo (L15, Inkling 2 Mini).
    repo = "/".join(key.lower().split("/")[:2])
    return next((r["modelKey"] for r in rows if home and repo in _virtual_bases(home, str(r.get("path") or ""))), key)


def default_fields(s, rules):
    """The settings `lms load` has no flag for, in the shape of LM Studio's per-model default file."""
    b = s.get("batch") or rules["batch"]
    load = [("llm.load.llama.cpuThreadPoolSize", s["threads"]), ("llm.load.llama.flashAttention", s["flash_attention"]),
            ("llm.load.llama.evalBatchSize", b["eval"]), ("llm.load.llama.physicalBatchSize", b["physical"])]
    v = rules["serving"]
    # mlock on a model that does not fit would starve the machine, so keep-in-memory follows the fit.
    load += [("llm.load.numParallelSessions", v["parallel"]), ("llm.load.useUnifiedKvCache", v["unified_kv"]),
             ("llm.load.llama.tryMmap", v["mmap"]), ("llm.load.llama.keepModelInMemory", v["keep_in_memory"] and s["fits_ram"])]
    if s["gpu"] == 0 or s.get("batch"):                  # the benchmark kept the KV cache where the model was
        load.append(("llm.load.offloadKVCacheToGpu", s["gpu"] != 0))
    if s["kv_cache"] != "f16":
        load += [(f"llm.load.llama.{k}CacheQuantizationType", {"checked": True, "value": s["kv_cache"]}) for k in "kv"]
    pack = lambda rows: {"fields": [{"key": k, "value": v} for k, v in rows]}
    return {"preset": "", "operation": pack([("llm.prediction.llama.cpuThreads", s["threads"])]), "load": pack(load)}


def default_differences(path, wanted, experts_used=0):
    """What the owner's default file holds where it differs from the tuner (no field = LM Studio's own value)."""
    try:
        have = json.loads(Path(path).read_text(encoding="utf-8"))
        values = {f["key"]: f.get("value") for part in ("operation", "load") for f in (have.get(part) or {}).get("fields", [])}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ["the file cannot be read"]
    plain = lambda v: v.get("value") if isinstance(v, dict) and v.get("checked") else None if isinstance(v, dict) else v
    out = []
    for f in wanted["operation"]["fields"] + wanted["load"]["fields"]:
        old, new = plain(values.get(f["key"])), plain(f["value"])
        if old != new:
            out.append(f"{f['key'].rsplit('.', 1)[-1]} {'unset' if old is None else old} (tuner: {new})")
    # f16 is wanted by leaving the KV fields out, so a quantized value in the file is a difference too.
    asked = {f["key"] for f in wanted["load"]["fields"]}
    for k in "kv":
        key = f"llm.load.llama.{k}CacheQuantizationType"
        if key not in asked and plain(values.get(key)) not in (None, "f16"):
            out.append(f"{k}CacheQuantizationType {plain(values[key])} (tuner: f16)")
    # Never written: the model's trained value is LM Studio's own. A changed slider runs more or fewer experts per token.
    n = plain(values.get("llm.load.numExperts"))
    if experts_used and n not in (None, experts_used):
        out.append(f"numExperts {n} (the model's native: {experts_used}; LM Studio's 'Number of Experts' slider)")
    return out

def save_default(model_key, s, rules, home):
    """LM Studio applies a model's saved default on `lms load`. Written only when there is none: a file the owner
    already has is never changed. -> one line, or None when there is no LM Studio folder or no models-folder name."""
    if not home or Path(model_key).is_absolute() or Path(model_key).is_file() or "/" not in model_key:
        return None
    p = Path(home) / ".internal" / "user-concrete-model-default-config" / (model_key + ".gguf.json")
    if p.exists():
        diff = default_differences(p, default_fields(s, rules), s["experts_used"])
        return (f"KEPT  this model already has its own LM Studio defaults, which apply on load: {p}"
                + (f"\nNOT APPLIED (change them in LM Studio if wanted): {'; '.join(diff)}" if diff else ""))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(default_fields(s, rules), indent=2), encoding="utf-8")
    return f"SAVED  threads, KV type and batch sizes as this model's LM Studio default (new file): {p}"


def sdk_fields(s, rules):
    """Every load setting the tuner chose, as LM Studio's load fields: what `lms load` has flags for and what it has not
    (this lms prints no flag for threads, flash attention, KV type or batch sizes, so only a field can carry them)."""
    fields = list(default_fields(s, rules)["load"]["fields"])
    fields += [{"key": "llm.load.contextLength", "value": s["context"]},
               {"key": "llm.load.llama.acceleration.offloadRatio",
                "value": "off" if s["gpu"] == 0 else "max" if s["gpu"] >= 1 else s["gpu"]}]
    if s.get("mtp"):
        fields.append({"key": "llm.load.speculativeDecoding.draftMtp", "value": True})
    return fields


def effective_gaps(fields, effective):
    """Settings LM Studio did not take as asked -> ['key asked X, loaded Y']. A key it does not report is a gap too."""
    return [f"{f['key'].rsplit('.', 1)[-1]} asked {f['value']}, loaded {effective.get(f['key'], 'not reported')}"
            for f in fields if effective.get(f["key"], object()) != f["value"]]


def sdk_load(identifier, model_key, fields, ttl_s=0, host=None):
    """Load with every field through LM Studio's local socket (load.mjs) and read the effective settings back.
    -> (effective dict, None), or (None, why not): no Node.js with WebSocket, no server, or a failed load."""
    from .lmbench import benchmark
    node = shutil.which("node")
    if not node:
        return None, "Node.js is not installed"
    host = host or benchmark.HOST.replace("http:", "ws:")
    with tempfile.TemporaryDirectory(prefix="fk-tune-") as d:
        spec = Path(d) / "load.json"
        spec.write_text(json.dumps({"load": {"fields": fields}}), encoding="utf-8")
        try:
            r = fkproc.run([node, str(benchmark.ROOT / "load.mjs"), str(spec), identifier, model_key, host, str(int(ttl_s) * 1000)],
                           capture_output=True, text=True, timeout=None, errors="replace", stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError) as e:
            return None, str(e)
    last = (r.stdout.strip().splitlines() or [""])[-1]
    try:
        return json.loads(last)["effectiveLoad"], None
    except (ValueError, KeyError, TypeError):
        return None, f"the load did not finish (exit {r.returncode})"


def find_llama_server():
    """llama.cpp's llama-server, when LM Studio's `lms` is not installed (P22 fallback)."""
    w = shutil.which("llama-server")
    return w or None

def build_llama_server(gguf, s, port=8080):
    """-> argv for llama-server from the tuner's settings (llama.cpp's own long flags; the same numbers as `lms load`)."""
    gpu = s["gpu"]
    layers = s.get("layers") or 0
    if 0 < gpu < 1 and layers <= 0:
        raise ValueError("the GGUF does not report a layer count for partial GPU offload")
    gpu_layers = 999 if gpu >= 1 else int(gpu * layers)
    argv = ["-m", str(gguf), "-c", str(s["context"]), "-t", str(s["threads"]),
            "-ngl", str(gpu_layers),
            "--port", str(port)]
    if s["flash_attention"]:
        argv += ["-fa", "on"]
    if s["kv_cache"] != "f16":
        argv += ["--cache-type-k", s["kv_cache"], "--cache-type-v", s["kv_cache"]]
    if s["mtp"]:
        argv += ["--spec-type", "draft-mtp"]
    return argv

def _start_detached(argv):
    """llama-server in the background, no window, no console of its own, output dropped. It outlives this command on
    purpose (the model stays loaded), so it is recorded: the process check then knows whose it is."""
    p = fkproc.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    from ..core import procs
    procs.record(p.pid, "model-server", "llama-server started by the model tuner, because this computer has no lms")
    return p


def apply(model_key, s, rules=None, run=_run, lms=None, home=None, sdk=None, gguf_path=None, start=None):
    """Load through `lms load`; verify with `lms ps`. -> (ok, lines)."""
    rules = rules or load_rules()
    lms = lms or find_lms()
    if not lms:
        server = find_llama_server()
        if server:
            try:
                gguf = gguf_path or resolve_model(model_key)[0]
                argv = build_llama_server(gguf, s)
            except (OSError, ValueError) as e:
                return False, [f"llama-server NOT STARTED: {e}"]
            if sys.platform == "win32":
                from ..laptop.winps import q
                command = f"& {q(server)} -m {q(gguf)} " + " ".join(argv[2:])
            else:
                command = shlex.join([server, *argv])
            try:                                              # a headless run waits for no person: start it, detached
                p = (start or _start_detached)([server, *argv])
                time.sleep(3)
                rc = p.poll()
            except OSError as e:
                return False, [f"lms not found; llama-server is, but NOT STARTED ({e}). Run this yourself:", command]
            if rc is not None:
                return False, [f"llama-server started and ended at once (exit {rc}). Run it in a terminal to see why:", command]
            return True, [f"lms not found; llama-server STARTED (pid {p.pid}) on port 8080 and is loading the model: "
                          "http://127.0.0.1:8080/health says ok when it is ready", command]
        return False, ["lms (LM Studio's command line) was not found: install it from LM Studio (Developer > lms) or put it on PATH"]
    name = lms_name(run([lms, "ls", "--json"]), model_key, home or lmstudio_home())
    names = {model_key.split("/")[-1].lower(), model_key.lower(), name.lower()}
    ps0 = run([lms, "ps"]) or ""
    if any(n in ps0.lower() for n in names):
        return True, ["ALREADY LOADED  lms ps lists it: never a second copy", ps0.strip()[:400]]
    sdk = sdk_load if sdk is None else sdk
    fields = sdk_fields(s, rules)
    effective, why = sdk(name, name, fields, s.get("ttl") or 0)
    if effective is not None:
        gaps = effective_gaps(fields, effective)
        ps = run([lms, "ps"]) or ""
        listed = any(n in ps.lower() for n in names)
        return (listed and not gaps), [
            f"SDK LOAD  {len(fields)} settings passed as load fields"] + (
            [f"NOT APPLIED  {'; '.join(gaps)}"] if gaps else ["VERIFIED  every setting read back from LM Studio as asked"]) + [
            ("VERIFIED  lms ps lists it" if listed else "NOT VERIFIED  lms ps does not list the model"), ps.strip()[:400]]
    sdk_note = f"SDK load not used ({why}): threads, batch sizes and KV type apply only through the model's saved default"
    help_text = run([lms, "load", "--help"])
    if not help_text:
        return False, [f"`{lms} load --help` printed nothing: flags are not guessed, nothing loaded"]
    argv, skipped = build_load(name, s, help_text, rules)
    lines = [sdk_note, f"RUN  lms load {' '.join(argv)}"] + ([f"NOT PASSED (this lms has no such flag): {', '.join(skipped)}"] if skipped else [])
    try:
        saved = save_default(model_key, s, rules, home or lmstudio_home())
    except OSError as e:
        saved = f"NOT SAVED  per-model default: {e}"
    lines += [saved] if saved else []
    try:
        r = fkproc.run([lms, "load"] + argv, capture_output=True, text=True, timeout=None, errors="replace")
    except (OSError, subprocess.SubprocessError) as e:
        return False, lines + [f"lms load failed: {e}"]
    if r.returncode != 0:
        return False, lines + [f"lms load exited {r.returncode}: {(r.stderr or r.stdout).strip()[:300]}"]
    ps = run([lms, "ps"])
    ok = any(n in ps.lower() for n in names)
    return ok, lines + [("VERIFIED  lms ps lists it" if ok else "NOT VERIFIED  lms ps does not list the model"), ps.strip()[:400]]


# ---- checks: is each chosen setting sane on THIS host and reachable through a runner (P22) ---------------------------------

def plan_checks(host, info, s, lms=None, llama_server=None):
    """-> [{'check', 'ok', 'detail'}]: gpu_layers, flash_attention, mtp_draft, runner. Pure; a failed check names the fix."""
    out = []

    def add(name, ok, detail):
        out.append({"check": name, "ok": bool(ok), "detail": detail})

    gpu, layers = s["gpu"], s.get("layers") or 0
    has_gpu = own_memory_gpu(host, load_rules()) is not None
    if gpu > 0 and not has_gpu:
        add("gpu_layers", False, "GPU offload is set but no discrete GPU with its own VRAM was found: set gpu to 0")
    elif 0 < gpu < 1 and layers <= 0:
        add("gpu_layers", False, "partial offload needs the GGUF's layer count and it reports none")
    elif gpu <= 0:
        add("gpu_layers", True, "0 layers on the GPU: all on the CPU")
    else:
        add("gpu_layers", True, f"{'all' if gpu >= 1 else int(gpu * layers)} layers on the GPU")
    kvq = s["kv_cache"] != "f16"
    if kvq and not s["flash_attention"]:
        add("flash_attention", False, f"a {s['kv_cache']} KV cache needs flash attention and it is off: turn it on")
    else:
        add("flash_attention", True, "on" if s["flash_attention"] else "off, KV cache is f16")
    if s["mtp"] and not info.get("mtp_tensors"):
        add("mtp_draft", False, "MTP draft decoding is on but the GGUF has no MTP tensors: turn it off")
    elif s["mtp"] and not s["fits_ram"]:
        add("mtp_draft", False, "MTP draft decoding is on but the model does not fit free RAM: turn it off")
    else:
        add("mtp_draft", True, "on, the file has MTP tensors" if s["mtp"] else "off")
    if lms:
        add("runner", True, f"lms at {lms}")
    elif llama_server:
        add("runner", True, f"lms not found: falls back to llama-server at {llama_server}")
    else:
        add("runner", False, "neither lms nor llama-server found: install LM Studio or llama.cpp")
    return out

# ---- runs: first-word time and tokens/s, one line per run ------------------------------------------------------------------

def runs_path(rules=None):
    from .friction import state_dir
    d = state_dir() / "models"
    d.mkdir(parents=True, exist_ok=True)
    return d / (rules or load_rules())["runs"]["file"]


def record_run(model, first_word_s, tps, prompt_tokens=None, path=None):
    if first_word_s < 0 or tps < 0:
        raise ValueError("first word seconds and tokens/s must not be negative")
    rec = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "model": model, "first_word_s": round(first_word_s, 1),
           "tokens_per_s": round(tps, 1), "prompt_tokens": prompt_tokens}
    with open(path or runs_path(), "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def read_runs(path=None):
    p = Path(path) if path else runs_path()
    out = []
    for ln in p.read_text(encoding="utf-8").splitlines() if p.is_file() else []:
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue
    return out


def report_runs(rows):
    """-> {model: {runs, first_word_s_best, first_word_s_last, tps_last}}; the best first word shows what the cache gave."""
    t = {}
    for r in rows:
        c = t.setdefault(r.get("model", "?"), {"runs": 0, "first_word_s_best": None})
        c["runs"] += 1
        fw = r.get("first_word_s")
        if fw is not None and (c["first_word_s_best"] is None or fw < c["first_word_s_best"]):
            c["first_word_s_best"] = fw
        c["first_word_s_last"], c["tps_last"] = fw, r.get("tokens_per_s")
    return dict(sorted(t.items()))


# ---- command -------------------------------------------------------------------------------------------------------------------

def _render_host(host):
    c = host["cpu"]
    gpus = "; ".join(f"{g['name']} ({'shared RAM' if g['shared'] else str(g['vram_gb']) + ' GB VRAM'})" for g in host["gpus"]) or "none found"
    return [f"host   {c['model']}: {c['performance']} performance + {c['efficiency']} efficiency cores ({c['logical']} threads); "
            f"GPU {gpus}; RAM {host['ram_free_gb']} free of {host['ram_gb']} GB; memory {host['bandwidth_gbps']} GB/s"] + \
           [f"  note   {n}" for n in host["notes"]]


def _render(model, host, plan):
    s, w = plan["settings"], plan["why"]
    out = _render_host(host) + [f"model  {model}", "settings (each with its reason):",
            f"  context        {s['context']}   {w['context']}",
            f"  threads        {s['threads']}   {w['threads']}",
            f"  gpu offload    {s['gpu']}   {w['gpu']}",
            f"  kv cache       {s['kv_cache']}   {w['kv_cache']}",
            f"  flash attn     {'on' if s['flash_attention'] else 'off'}   {w['flash_attention']}",
            f"  mtp/draft      {'on' if s['mtp'] else 'off'}   {w['mtp']}",
            f"expected RAM held: about {s['expected_ram_gb']} GB (weights {s['weights_gb']} + KV cache {s['kv_gb']})"]
    out += [f"WARNING  {x}" for x in plan["warnings"]]
    return out


def main(argv):
    if argv[:1] != ["tune"]:
        return None
    a, as_json = argv[1:], "--json" in argv
    if "--help" in a or "-h" in a:
        print("usage: fieldkit models tune MODEL [--context N] [--apply] [--check] [--json]\n"
              "       fieldkit models tune --host | --report | --record MODEL --first-word S --tps N [--prompt-tokens N]\n"
              "  MODEL  a .gguf path, or part of a model's name under LM Studio's models folder\n"
              "  --apply  load it through `lms load` with the chosen settings and check `lms ps`\n"
              "NEXT: fieldkit models tune MODEL, read the reasons, then --apply")
        return 0
    a = [x for x in a if x != "--json"]
    if "--report" in a:
        rep = report_runs(read_runs())
        if as_json:
            print(json.dumps(rep, indent=1))
        for m, c in rep.items():
            if not as_json:
                print(f"{m:<40} {c['runs']} run(s)  first word best {c['first_word_s_best']} s, last {c['first_word_s_last']} s, last {c['tps_last']} t/s")
        if not rep and not as_json:
            print("no run recorded")
        print("NEXT: the target is a first word under 30 s on the second session")
        return 0
    if "--record" in a:
        def opt(k, cast=float, default=None):
            return cast(a[a.index(k) + 1]) if k in a and a.index(k) + 1 < len(a) else default
        try:
            model = a[a.index("--record") + 1]
            rec = record_run(model, opt("--first-word"), opt("--tps"), opt("--prompt-tokens", int))
        except (IndexError, TypeError, ValueError) as e:
            print(f"ERROR  --record MODEL --first-word SECONDS --tps N [--prompt-tokens N]: {e}")
            return 2
        print(json.dumps(rec) if as_json else f"recorded: {rec['model']} first word {rec['first_word_s']} s, {rec['tokens_per_s']} t/s")
        print("NEXT: fieldkit models tune --report")
        return 0
    if "--host" in a:
        h = probe_host()
        print(json.dumps(h, indent=1) if as_json else "\n".join(_render_host(h)))
        print("NEXT: fieldkit models tune MODEL")
        return 0
    wanted, rest, i = None, [], 0
    while i < len(a):
        if a[i] == "--context" and i + 1 < len(a):
            try:
                wanted, i = int(a[i + 1]), i + 1
            except ValueError:
                print("ERROR  --context needs a number")
                return 2
        elif a[i] not in ("--apply", "--check") and a[i].startswith("--"):
            print(f"ERROR  unknown option {a[i]}")
            return 2
        elif a[i] not in ("--apply", "--check"):
            rest.append(a[i])
        i += 1
    if len(rest) != 1:
        print("usage: fieldkit models tune MODEL [--context N] [--apply] [--json] | --host | --record MODEL --first-word S --tps T | --report")
        return 2
    from . import gguf
    try:
        path, key = resolve_model(rest[0])
        s = gguf.LocalSource(path)
        try:
            hdr = gguf.parse(s)
        finally:
            s.close()
        info = gguf.analyze(hdr)
    except (ValueError, OSError) as e:
        print(f"ERROR  {e}")
        return 1
    host = probe_host()
    plan = decide(host, info, rules_here(), wanted, key)
    ok = True
    lines = []
    if "--apply" in a:
        ok, lines = apply(key, plan["settings"], gguf_path=path)
    if "--check" in a:
        checks = plan_checks(host, info, plan["settings"], find_lms(), find_llama_server())
        lines += [f"{'PASS' if c['ok'] else 'FAIL'}  {c['check']}: {c['detail']}" for c in checks]
        ok = ok and all(c["ok"] for c in checks)
    if as_json:
        print(json.dumps({"model": key, "host": host, **plan, "applied": "--apply" in a and ok, "apply_log": lines}, indent=1))
    else:
        print("\n".join(_render(key, host, plan) + lines))
    print("NEXT: " + ("record each run: fieldkit models tune --record MODEL --first-word S --tps N" if "--apply" in a and ok else
                      "fieldkit models tune MODEL --apply  (loads it with these settings)" if "--apply" not in a else
                      "fix the lms line above, then run it again"))
    return 0 if ok else 1


# ---- auto-tune at launch (G14.24): Gorilla.opencode starts on a local model -> the right load settings first -------------

def prepare_for_launch(model, wanted_ctx=None, probe=None, do_apply=None, dirs=None):
    """Before an agent starts on `model`: if it names ONE local GGUF under LM Studio's folder, analyse the host and load
    it with the chosen settings. Never raises: a failure lets the model load on its defaults. It does WAIT for the
    load (`lms load` is given up to 30 minutes, twice: a big model on a 5400 rpm disk needs it). -> {"tuned": bool, "why": str, "log": [..]}.
    A cloud model (no local file matches) returns tuned False at once."""
    if not model or os.environ.get("FIELDKIT_NO_AUTOTUNE"):
        return {"tuned": False, "why": "no local model named", "log": []}
    from . import gguf
    try:
        path, key = resolve_model(model, dirs)
    except ValueError:
        return {"tuned": False, "why": "not a single local model file", "log": []}
    try:
        s = gguf.LocalSource(path)
        try:
            info = gguf.analyze(gguf.parse(s))
        finally:
            s.close()
        plan = decide((probe or probe_host)(), info, rules_here(), wanted_ctx, key)
        ok, log = do_apply(key, plan["settings"]) if do_apply else apply(key, plan["settings"], gguf_path=path)
    except Exception as e:                       # a tune failure must never stop the job: the model loads on its defaults
        return {"tuned": False, "why": f"auto-tune skipped: {e}", "log": []}
    return {"tuned": bool(ok), "why": "loaded with host-tuned settings" if ok else "load not verified", "log": log}
