"""Replay a local LM Studio throughput comparison."""

import argparse
import functools
import hashlib
import json
import math
import os
import platform
import queue
import re
import shutil
import socket
import statistics
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from fieldkit import proc as fkproc
from fieldkit.core import filecache

ROOT = Path(__file__).resolve().parent
HOST = "http://127.0.0.1:1234"
PROMPT = (
    "Write a plain-text, numbered list describing twenty steps for organizing a bookshelf. "
    "Use one complete sentence of 12 to 18 words for each number. Start with item 1 immediately."
)
WORKLOADS = {
    "bookshelf": PROMPT,
    "repeat": (
        "Write the sentence 'The lake is blue and the sky is clear.' exactly ten times, "
        "with one sentence per line. Begin with the first sentence and end after the tenth line."
    ),
}
GIB = 2**30
MAX_TOKENS = 160
VARIANTS = {
    14: (0.78, 10, 128, 4096),
    17: (0.80, 10, 128, 4096),
    18: (0.80, 8, 64, 4096),
    19: (0.82, 10, 64, 3072),
}
PORTABLE_NUMBERS = (1, 2, 3, 4, 5, 6, 7)

@functools.lru_cache(1)
def machine():
    """This computer's cores and GPU, from the reader `models tune` uses."""
    from .. import tune
    host = tune.probe_host(bandwidth_gbps=0)
    own = tune.own_memory_gpu(host, tune.load_rules())
    cpu = host["cpu"]
    cores = int(cpu.get("physical") or cpu.get("logical") or 1)
    return {"cores": cores, "performance_cores": int(cpu.get("performance") or cores),
            "vram_gib": own["vram_gb"] if own else 0,
            "gpu": bool(host["gpus"]) or any(note.startswith("gpu unreadable") for note in host["notes"])}

def portable_trials(hardware, size_bytes):
    """{number: (GPU share, threads, physical batch, context)} for this computer and this model. On the ThinkPad L15 that the
    recipe comes from (10 cores, a GPU that uses the RAM) 1 to 5 are the settings measured there. A GPU with its own memory
    gets the same steps of what fits in it; 1 GiB and the context stay free. 6 and 7: the other thread counts without a GPU."""
    cores, performance = hardware["cores"], hardware["performance_cores"]
    most = max(1, round(cores * .8))
    trials = {1: ("off", most, 128, 4096)}
    fit = 1
    if hardware["vram_gib"]:
        fit = min(1, max(0, hardware["vram_gib"] - 1 - 4096 / 8192) / (size_bytes / GIB))
    if hardware["gpu"] and fit >= .05:
        for number, share, threads, batch in ((2, .50, most, 128), (3, .78, cores, 128), (4, .90, cores, 64), (5, 1, most, 128)):
            part = share if fit == 1 else math.floor(share * fit * 100) / 100
            trials[number] = ("max" if part == 1 else part, threads, batch, 4096)
    if cores != most:
        trials[6] = ("off", cores, 128, 4096)
    if performance not in (cores, most):
        trials[7] = ("off", performance, 128, 4096)
    return trials


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())


class Failure(Exception):
    pass


def json_bytes(value):
    return (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()


def atomic(path, value):
    temporary = path.with_suffix(path.suffix + ".partial")
    with temporary.open("wb") as handle:
        handle.write(json_bytes(value))
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)


def event(output, action, **details):
    record = {"utc": datetime.now(timezone.utc).isoformat(), "action": action, **details}
    with (output / "events.jsonl").open("ab") as handle:
        handle.write((json.dumps(record, ensure_ascii=False) + "\n").encode())
        handle.flush()
        os.fsync(handle.fileno())
    label = f" trial={details['trial']}" if "trial" in details else ""
    print(f"{record['utc']} {action}{label}", flush=True)


def request(path, body=None, timeout=4):
    encoded = None if body is None else json_bytes(body)
    req = urllib.request.Request(HOST + path, data=encoded, headers={"Content-Type": "application/json"})
    with HTTP.open(req, timeout=timeout) as response:
        return json.loads(response.read(4 * 1024**2))


def models():
    return request("/api/v1/models")["models"]


def active(items):
    return [instance for model in items for instance in model["loaded_instances"]]


def available():
    import psutil

    return psutil.virtual_memory().available / GIB


def is_l15():
    if platform.system() == "Windows":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\BIOS") as key:
                values = []
                for name in ("SystemFamily", "SystemProductName", "SystemVersion"):
                    try:
                        values.append(str(winreg.QueryValueEx(key, name)[0]))
                    except OSError:
                        continue
                return any("thinkpad l15 gen 3" in value.lower() for value in values)
        except OSError:
            return False
    if platform.system() == "Linux":
        for name in ("product_family", "product_version"):
            try:
                if "thinkpad l15 gen 3" in Path("/sys/class/dmi/id", name).read_text().lower():
                    return True
            except OSError:
                continue
    return False


def resources(reserve=None, margin=None, profile="auto"):
    import psutil

    total = psutil.virtual_memory().total / GIB
    l15 = profile == "l15" or (profile == "auto" and is_l15())
    selected_reserve = min(15, total / 4) if reserve is None else reserve
    return {
        "profile": "l15" if l15 else "adaptive",
        "total_gib": round(total, 3),
        "reserve_gib": round(max(15, selected_reserve) if l15 else selected_reserve, 3),
        "margin_gib": round((2 if l15 else min(2, total / 32)) if margin is None else margin, 3),
        "cpu_threads": psutil.cpu_count(logical=True) or 1,
        **machine(),
    }


def memory_flags(parser):
    parser.add_argument("--reserve-gib", type=positive_gib, help="minimum available RAM to preserve")
    parser.add_argument("--margin-gib", type=positive_gib, help="additional RAM for preventive cancellation")
    parser.add_argument("--profile", choices=("auto", "l15", "adaptive"), default="auto",
                        help="auto-detect L15, require its reserve, or use the adaptive profile")
    parser.add_argument("--port", type=int, default=1234, help="local LM Studio HTTP port")


def configure_port(port):
    global HOST
    if not 1 <= port <= 65535:
        raise Failure("LM Studio port must be between 1 and 65535")
    HOST = f"http://127.0.0.1:{port}"


def positive_gib(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("enter a positive finite GiB value")
    return number


def reserve_trip(hardware):
    return hardware["reserve_gib"] + hardware["margin_gib"]


def estimate_gib(size_bytes, gpu, context, vram_gib=0):
    # A GPU with its own memory does not take its share from the RAM a second time.
    fraction = 0 if vram_gib else {"off": 0, "max": 1}.get(gpu, gpu)
    return round(size_bytes / GIB * (1.10 + .74 * fraction) + .35 + context / 8192, 3)


def trial_plan(size_bytes, variants, requested, hardware, ram, cpu_only=False):
    included, excluded = [], []
    for number in requested:
        gpu, _, _, context = variants[number]
        required = round(reserve_trip(hardware) + estimate_gib(size_bytes, gpu, context, hardware["vram_gib"]), 3)
        row = {"trial": number, "offload": gpu, "context": context, "start_gib": required}
        (excluded if required > ram or (cpu_only and gpu != "off") else included).append(row)
    return included, excluded


def preflight(args, require_idle=False):
    system = platform.system()
    if system not in {"Windows", "Linux", "Darwin"}:
        raise Failure("No supported memory or process adapter for this OS")
    command = shutil.which("node")
    if not command:
        raise Failure("Node.js with native WebSocket is required")
    capability = fkproc.run(
        [command, "-p", "JSON.stringify({version:process.version, websocket:typeof WebSocket})"],
        capture_output=True, timeout=8, check=True, text=True,
    )
    node = json.loads(capability.stdout)
    if node["websocket"] != "function":
        raise Failure("Node.js native WebSocket is unavailable")
    ram = available()
    if not math.isfinite(ram):
        raise Failure("Available RAM could not be measured")
    items = models()
    matches = [item for item in items if item["key"] == args.model]
    if len(matches) != 1 or matches[0].get("type") != "llm":
        raise Failure("The local model key did not identify exactly one LLM")
    if require_idle and active(items):
        raise Failure("A model is already loaded; leave the server idle before benchmarking")
    gorilla = None
    if not args.direct_only:
        gorilla = args.gorilla or shutil.which("gorilla-opencode")
        local = os.environ.get("LOCALAPPDATA")
        if not gorilla and system == "Windows" and local:
            gorilla = Path(local) / "Programs/Gorilla OpenCode/gorilla-opencode.exe"
        if args.gorilla and not Path(gorilla).is_file():
            raise Failure("The specified Gorilla OpenCode executable does not exist")
        if gorilla and not Path(gorilla).is_file():
            gorilla = None
    if gorilla:
        gorilla = str(Path(gorilla).resolve())
        capability = fkproc.run(
            [gorilla, "--help"], shell=False, capture_output=True, timeout=8, check=True, text=True,
            errors="replace",
        )
        if not all(flag in capability.stdout for flag in ("--cwd", "--quiet", "--output-format", "--prompt")):
            raise Failure("This Gorilla executable does not advertise the required headless flags")
    fingerprint = {key: matches[0].get(key) for key in ("key", "architecture", "quantization", "size_bytes")}
    if not args.generic and (fingerprint["architecture"] != "qwen4exp" or (
        fingerprint["quantization"] or {}
    ).get("name") != "Q4_K_M"):
        raise Failure("The installed model does not match the Qwen4 Q4_K_M recipe")
    if args.generic and (matches[0].get("format") != "gguf" or not fingerprint["size_bytes"]):
        raise Failure("The generic recipe requires a local GGUF with a reported size")
    capabilities = matches[0].get("capabilities") or {}
    reasoning = capabilities.get("reasoning")
    if args.generic and reasoning and "off" not in reasoning.get("allowed_options", []):
        raise Failure("The model cannot match the fixed reasoning mode")
    if not fingerprint["size_bytes"]:
        raise Failure("The model must report a file size for memory planning")
    hardware = resources(args.reserve_gib, args.margin_gib, args.profile)
    variants = portable_trials(hardware, fingerprint["size_bytes"]) if args.generic else VARIANTS
    context_limit = min(matches[0].get("max_context_length") or 4096,
                        2048 if hardware["total_gib"] <= 12 else 4096)
    if args.generic:
        variants = {n: (gpu, threads, batch, min(context, context_limit))
                    for n, (gpu, threads, batch, context) in variants.items()}
    planned, excluded = trial_plan(fingerprint["size_bytes"], variants, [n for n in args.trials if n in variants],
                                   hardware, ram, args.cpu_only)
    if (not args.generic and system == "Windows" and fingerprint["size_bytes"] == 36_981_013_824
            and not args.cpu_only):
        # This exact legacy artifact reports a larger inventory size than its measured working set.
        # Keep its replay estimate separate from planning for unknown artifacts.
        legacy_start = round(reserve_trip(hardware) + 35.5, 3)
        for row in planned + excluded:
            row["start_gib"] = legacy_start
        planned, excluded = (planned + excluded, []) if ram >= legacy_start else ([], planned + excluded)
    return command, gorilla, {
        "os": system, "python": platform.python_version(), "node": node["version"],
        "model": fingerprint, "available_gib": round(ram, 3), "active_count": len(active(items)),
        "gorilla_available": bool(gorilla), "reasoning_off_option": bool(reasoning),
        "vision": bool(capabilities.get("vision")), "hardware": hardware,
        "context_limit": context_limit,
        "planned_trials": planned, "excluded_trials": excluded,
    }


@contextmanager
def exclusive():
    # A local process lock shared across output directories. Closing the socket releases it.
    with socket.socket() as lock:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            lock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            lock.bind(("127.0.0.1", 49371))
        except OSError:
            raise Failure("Another replay is running or its local lock port is occupied") from None
        yield


def preset(base, number):
    gpu, threads, batch, context = VARIANTS[number]
    result = json.loads(json_bytes(base))
    result["name"] = f"Local Qwen4 benchmark trial {number}"
    result["identifier"] = f"@local:qwen4-benchmark-trial{number}"
    result["importedTimeStamp"] = 0
    updates = {
        "llm.load.llama.acceleration.offloadRatio": gpu,
        "llm.load.llama.cpuThreadPoolSize": threads,
        "llm.load.llama.physicalBatchSize": batch,
        "llm.load.contextLength": context,
        "llm.prediction.llama.cpuThreads": threads,
    }
    for section in ("load", "operation"):
        for field in result[section]["fields"]:
            if field["key"] in updates:
                field["value"] = updates.pop(field["key"])
    if updates:
        raise Failure("Baseline preset lacks required fields")
    return result


def generic_preset(model, number, environment):
    gpu, threads, batch, context = portable_trials(environment["hardware"], environment["model"]["size_bytes"])[number]
    threads = min(threads, environment["hardware"]["cpu_threads"])
    context = min(context, environment["context_limit"])
    load = {
        "contextLength": context,
        "llama.autoFit": False,
        "llama.acceleration.offloadRatio": gpu,
        "offloadKVCacheToGpu": gpu != "off",
        "llama.cpuThreadPoolSize": threads,
        "llama.evalBatchSize": 512,
        "llama.physicalBatchSize": batch,
        "numParallelSessions": 1,
        "llama.tryMmap": True,
        "llama.keepModelInMemory": False,
        "speculativeDecoding.draftMtp": False,
        "speculativeDecoding.draftSimple": False,
    }
    if environment["vision"]:
        load["llama.argumentsOverride"] = {
            "enabled": True, "disabledParameters": ["--mmproj"],
            "overrideParameters": [], "excludeAllConfig": False,
        }
    operation = {"temperature": 0, "llama.cpuThreads": threads}
    if environment["reasoning_off_option"]:
        operation["reasoning.enableThinking"] = False
    return {
        "identifier": f"@local:{model}-benchmark-{number}",
        "name": f"{model} | Benchmark trial {number}",
        "importedTimeStamp": 0,
        "load": {"fields": [{"key": "llm.load." + k, "value": v} for k, v in load.items()]},
        "operation": {"fields": [{"key": "llm.prediction." + k, "value": v} for k, v in operation.items()]},
    }


class Memory:
    def __init__(self, baseline, trip_gib):
        self.minimum = baseline
        self.trip_gib = trip_gib
        self.phase = "load"
        self.phases = {}
        self.stop = threading.Event()
        self.trip = threading.Event()
        self.thread = threading.Thread(target=self.sample, daemon=True)

    def sample(self):
        try:
            while not self.stop.is_set():
                ram = available()
                phase = self.phase
                self.minimum = min(self.minimum, ram)
                self.phases[phase] = min(ram, self.phases.get(phase, ram))
                if not math.isfinite(ram) or ram < self.trip_gib:
                    self.trip.set()
                self.stop.wait(.10)
        finally:
            if not self.stop.is_set():
                self.trip.set()

    def check(self):
        if self.trip.is_set():
            raise Failure("Memory monitor tripped or failed; stop the campaign")


def stats(values, reasoning_off, args):
    fields = ("input_tokens", "total_output_tokens", "tokens_per_second", "time_to_first_token_seconds")
    if not isinstance(values, dict) or any(key not in values for key in fields):
        raise Failure("LM Studio did not supply all required generation metrics")
    checked = {key: values[key] for key in fields}
    checked["reasoning_output_tokens"] = values.get("reasoning_output_tokens", 0 if not reasoning_off else None)
    if any(type(value) not in (int, float) or not math.isfinite(value) or value < 0
           for value in checked.values()):
        raise Failure("LM Studio returned invalid generation statistics")
    minimum = 32 if args.generic else args.max_tokens
    visible = checked["total_output_tokens"] - checked["reasoning_output_tokens"]
    if (not minimum <= visible <= checked["total_output_tokens"] <= args.max_tokens
            or (not args.allow_reasoning and checked["reasoning_output_tokens"] != 0)):
        raise Failure(f"Unexpected output counts: {checked['total_output_tokens']} generated, "
                      f"{checked['reasoning_output_tokens']} reasoning")
    if args.allow_reasoning:
        checked["visible_output_tokens"] = visible
        checked["visible_tokens_per_second"] = checked["tokens_per_second"] * visible / checked["total_output_tokens"]
    return checked


def direct(identifier, memory, reasoning_off, args):
    replies = queue.Queue()

    def execute():
        started = time.monotonic()
        try:
            payload = {
                "model": identifier, "input": WORKLOADS[args.workload],
                "temperature": 0, "max_output_tokens": args.max_tokens, "store": False,
            }
            if reasoning_off:
                payload["reasoning"] = "off"
            response = request("/api/v1/chat", payload, timeout=235)
            replies.put({"seconds": round(time.monotonic() - started, 3),
                         "stats": stats(response.get("stats"), reasoning_off, args)})
        except Exception as error:
            replies.put(error if isinstance(error, Failure) else Failure(
                f"Local chat failed: {type(error).__name__}"))

    threading.Thread(target=execute, daemon=True).start()
    deadline = time.monotonic() + 240
    while time.monotonic() < deadline:
        memory.check()
        try:
            reply = replies.get(timeout=.10)
        except queue.Empty:
            continue
        if isinstance(reply, Failure):
            raise reply
        return reply
    raise Failure("Local chat exceeded the 240-second deadline")


def cancel_loader(proc):
    if proc and proc.poll() is None:
        try:
            proc.stdin.write(b"cancel\n")
            proc.stdin.flush()
            proc.wait(timeout=2)
        except (OSError, subprocess.TimeoutExpired):
            proc.kill()
            proc.wait(timeout=3)


def load(node, model, identifier, profile, memory, path, ttl_ms=600000):
    started = time.monotonic()
    with path.open("w+b") as log:
        proc = fkproc.Popen(
            [node, str(ROOT / "load.mjs"), str(profile), identifier, model, HOST.replace("http:", "ws:"), str(ttl_ms)],
            stdin=subprocess.PIPE, stdout=log, stderr=subprocess.DEVNULL,
        )
        try:
            while proc.poll() is None:
                memory.check()
                if time.monotonic() - started > 210:
                    raise Failure("SDK load exceeded the 210-second deadline")
                memory.trip.wait(.10)
            memory.check()
        finally:
            cancel_loader(proc)
        log.seek(0)
        last = log.read(65536).splitlines()[-1:]
        if proc.returncode or not last:
            raise Failure("SDK loading or effective-config query failed")
        effective = json.loads(last[0])["effectiveLoad"]
    requested = {f["key"]: f["value"] for f in json.loads(profile.read_bytes())["load"]["fields"]}
    if effective != requested:
        changed = sorted(key for key in requested.keys() | effective.keys() if requested.get(key) != effective.get(key))
        context_key = "llm.load.contextLength"
        context = f" (context requested {requested.get(context_key)}, effective {effective.get(context_key)})" if context_key in changed else ""
        raise Failure(f"Effective load configuration differs at {', '.join(changed)}{context}")
    instances = active(models())
    if len(instances) != 1 or instances[0]["id"] != identifier:
        raise Failure("Local server did not report the exclusive benchmark instance")
    instance = instances[0]
    if instance["engine"] != "llama.cpp" or instance["config"]["context_length"] != requested["llm.load.contextLength"]:
        raise Failure("Unexpected serving engine or context")
    return round(time.monotonic() - started, 3), effective, {
        "id": identifier, "engine": instance["engine"], "config": instance["config"],
    }


def cleanup(identifier):
    try:
        request("/api/v1/models/unload", {"instance_id": identifier}, timeout=12)
    except (OSError, ValueError):
        pass
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        try:
            instances = active(models())
        except (OSError, ValueError):
            continue
        if not instances:
            return True
        if any(instance["id"] != identifier for instance in instances):
            return False
        time.sleep(.25)
    return False


def measure(output, node, args, number, reasoning_off, via=None):
    mode = "gorilla" if via else "direct"
    stem = f"trial{number}-{mode}"
    target = output / f"{stem}.json"
    if target.exists():
        result = json.loads(target.read_bytes())
        if result["status"] != "ok" or not result["unloaded"] or result["ram_trip"]:
            raise Failure(f"Previous {stem} stopped; inspect the result and use a fresh output directory")
        event(output, "resume_completed", trial=number, mode=mode)
        return result
    baseline = available()
    if baseline < args.trial_start[number] or active(models()):
        raise Failure(f"Trial {number} needs {args.trial_start[number]:.2f} GiB available and an idle server")
    identifier = f"local-bench-{uuid.uuid4().hex}"
    result = {"trial": number, "mode": mode, "status": "interrupted", "runs": [],
              "baseline_gib": round(baseline, 3)}
    event(output, "load_requested", trial=number, mode=mode, instance_id=identifier)
    memory = Memory(baseline, args.trip_gib)
    memory.thread.start()
    try:
        elapsed, effective, instance = load(
            node, args.model, identifier, output / profile_name(number, args.generic), memory,
            output / f"{stem}-load.log",
        )
        result.update(load_seconds=elapsed, effective_load=effective, instance=instance)
        event(output, "effective_config_verified", trial=number, mode=mode)
        for sample in range(1 if via else 2):
            memory.phase = f"generation-{sample + 1}"
            event(output, "generation_requested", trial=number, mode=mode, sample=sample + 1)
            if via:
                from . import gorilla

                response = gorilla.run(WORKLOADS[args.workload], identifier, memory.trip, instance["config"]["context_length"],
                                       via, output / f"{stem}-{identifier}", HTTP, reasoning_off, args.max_tokens, HOST)
                if response["exit"] or len(response["stats"]) != 1 or len(response["requests"]) != 1:
                    raise Failure("Isolated Gorilla did not complete one verifiable local request")
                response["stats"] = stats(response["stats"][0], reasoning_off, args)
            else:
                response = direct(identifier, memory, reasoning_off, args)
            memory.check()
            result["runs"].append(response)
            event(output, "generation_measured", trial=number, mode=mode, sample=sample + 1,
                  stats=response["stats"])
        result["status"] = "ok"
    except Exception as error:
        result["status"] = "failed"
        result["error"] = str(error) if isinstance(error, Failure) else type(error).__name__
    finally:
        memory.phase = "unload"
        try:
            event(output, "before_unload", trial=number, mode=mode)
        except OSError:
            pass
        try:
            result["unloaded"] = cleanup(identifier)
        except Exception:
            result["unloaded"] = False
        memory.stop.set()
        memory.thread.join(timeout=2)
        result.update(min_gib=round(memory.minimum, 3), ram_trip=memory.trip.is_set(),
                      phase_min_gib={key: round(value, 3) for key, value in memory.phases.items()})
        if result["ram_trip"] or not result["unloaded"]:
            result["status"] = "failed"
        atomic(target, result)
        event(output, "trial_finished", trial=number, mode=mode, status=result["status"],
              unloaded=result["unloaded"], min_gib=result["min_gib"], ram_trip=result["ram_trip"])
    if result["status"] != "ok":
        raise Failure(f"{stem} stopped. See {target.name}; verify the server is idle before any replay")
    return result


def digest(path):
    return filecache.sha256_file(path)


def profile_name(number, generic):
    return f"trial{number}.preset.json" if generic else f"qwen4.trial{number}.json"


def replay(args):
    output = args.output.resolve()
    with exclusive():
        node, gorilla, environment = preflight(args, require_idle=True)
        plan_path = output / "plan.json"
        selected = environment["planned_trials"]
        excluded = environment["excluded_trials"]
        if plan_path.exists():
            previous = json.loads(plan_path.read_bytes())
            if previous.get("requested_trials") != args.trials:
                raise Failure("Requested trial list differs from the saved plan")
            selected, excluded = previous["memory_plan"], previous["excluded_trials"]
        if not selected:
            raise Failure("No requested profile fits current memory. Use a smaller model or review the resource plan")
        args.trial_start = {row["trial"]: row["start_gib"] for row in selected}
        args.trip_gib = reserve_trip(environment["hardware"])
        base = json.loads((ROOT / "baseline.json").read_bytes())
        output.mkdir(parents=True, exist_ok=True)
        plan_path = output / "plan.json"
        plan = {
            "schema": 1, "environment": {key: value for key, value in environment.items()
                                         if key not in {"available_gib", "active_count", "planned_trials", "excluded_trials"}},
            "files": {name: digest(ROOT / name) for name in
                      ("benchmark.py", "load.mjs", "gorilla.py", "baseline.json")},
            "gorilla_sha256": digest(Path(gorilla)) if gorilla else None,
            "recipe": "generic-gguf" if args.generic else "qwen4-35b-a3b",
            "trials": list(args.trial_start), "requested_trials": args.trials, "loopback_port": args.port,
            "memory_plan": selected, "excluded_trials": excluded, "cpu_only": args.cpu_only,
            "prompt": WORKLOADS[args.workload], "workload": args.workload,
            "reserve_gib": environment["hardware"]["reserve_gib"], "trip_gib": args.trip_gib,
            "max_tokens": args.max_tokens, "direct_repeats": 2,
            "allow_reasoning": args.allow_reasoning, "force_reasoning_off": args.force_reasoning_off,
        }
        if plan_path.exists():
            if json.loads(plan_path.read_bytes()) != plan:
                raise Failure("Output belongs to a different plan; select an empty directory")
        elif any(output.iterdir()):
            raise Failure("Choose an empty output directory")
        else:
            atomic(plan_path, plan)
        event(output, "preflight_passed", available_gib=environment["available_gib"])
        rows = []
        reasoning_off = args.force_reasoning_off or (
            not args.allow_reasoning and (environment["reasoning_off_option"] or not args.generic)
        )
        rate = "visible_tokens_per_second" if args.allow_reasoning else "tokens_per_second"
        for number in args.trial_start:
            profile = (generic_preset(args.model, number, environment)
                       if args.generic else preset(base, number))
            atomic(output / profile_name(number, args.generic), profile)
            result = measure(output, node, args, number, reasoning_off)
            median = statistics.median(sample["stats"][rate] for sample in result["runs"])
            rows.append({"trial": number, "direct_median_tps": median, "direct_min_gib": result["min_gib"]})
        rows.sort(key=lambda row: (-row["direct_median_tps"], row["trial"]))
        if gorilla:
            for row in rows[:2]:
                result = measure(output, node, args, row["trial"], reasoning_off, via=gorilla)
                row.update(gorilla_tps=result["runs"][0]["stats"][rate],
                           gorilla_min_gib=result["min_gib"])
        atomic(output / "summary.json", rows)
        event(output, "campaign_completed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("inventory", "check", "run"),
                        help="list local models, plan a campaign, or run it")
    parser.add_argument("--model", default="qwen4-35b-a3b", help="expected local LM Studio model key")
    route = parser.add_mutually_exclusive_group()
    route.add_argument("--gorilla", type=Path, help="explicit Gorilla OpenCode executable")
    route.add_argument("--direct-only", action="store_true", help="skip Gorilla discovery and replay")
    parser.add_argument("--generic", action="store_true", help="use the generic GGUF recipe for another local LLM")
    parser.add_argument("--cpu-only", action="store_true", help="exclude GPU profiles from the trial plan")
    memory_flags(parser)
    parser.add_argument("--max-tokens", type=int, default=MAX_TOKENS, help="output token budget for a generic recipe")
    parser.add_argument("--workload", choices=tuple(WORKLOADS), default="bookshelf",
                        help="fixed prompt for a generic recipe")
    reasoning = parser.add_mutually_exclusive_group()
    reasoning.add_argument("--allow-reasoning", action="store_true",
                           help="rank by visible output tokens per second while recording reasoning")
    reasoning.add_argument("--force-reasoning-off", action="store_true",
                           help="send reasoning=off even when not advertised in the model's capabilities")
    parser.add_argument("--trials", nargs="+", type=int, help="ordered trial numbers from the chosen recipe")
    parser.add_argument("--output", type=Path, help="new directory or an existing matching replay")
    args = parser.parse_args()
    variants = PORTABLE_NUMBERS if args.generic else VARIANTS
    if args.trials is None:
        args.trials = list(variants)
    if not all(number in variants for number in args.trials):
        parser.error("invalid trial number for the chosen recipe")
    if not 32 <= args.max_tokens <= 1024 or (
            not args.generic and (args.allow_reasoning or args.force_reasoning_off or args.max_tokens != MAX_TOKENS
                                  or args.workload != "bookshelf")):
        parser.error("custom workloads, reasoning and output budgets (32 to 1024) require --generic")
    if args.action == "run" and args.output is None:
        parser.error("run requires --output")
    if len(set(args.trials)) != len(args.trials):
        parser.error("trial numbers must be unique")
    if not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,160}", args.model):
        parser.error("invalid local model key")
    try:
        configure_port(args.port)
        if args.action == "inventory":
            inventory = [{key: item.get(key) for key in ("key", "type", "format", "size_bytes")}
                         for item in models()]
            print(json.dumps({"resources": resources(args.reserve_gib, args.margin_gib, args.profile),
                              "available_gib": available(), "models": inventory}, indent=2))
        elif args.action == "check":
            _, _, environment = preflight(args, require_idle=True)
            print(json.dumps(environment, indent=2))
        else:
            replay(args)
    except KeyboardInterrupt:
        print("Interrupted; verify the local server is idle before restarting", file=sys.stderr)
        return 130
    except Exception as error:
        print(str(error) if isinstance(error, Failure) else f"Preflight or replay failed: {type(error).__name__}",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
