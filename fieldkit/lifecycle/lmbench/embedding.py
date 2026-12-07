"""Compare local embedding configurations by input throughput."""

import argparse
import json
import math
import shutil
import statistics
import subprocess
import sys
import time
import uuid
from pathlib import Path

from fieldkit import proc as fkproc

from .benchmark import (
    Failure, Memory, active, atomic, available, cleanup, configure_port, event, exclusive,
    memory_flags, models, request, reserve_trip, resources, trial_plan,
)

MODEL = "text-embedding-nomic-embed-text-v1.5"
BATCH = [
    f"search_document: Library shelf {index} holds reference books about public libraries, "
    "book classification, community reading programs, and archival catalogues."
    for index in range(1, 65)
]
PROFILES = {"cpu": "off", "gpu": "max"}


def measure(path, cli, model, label, gpu, context, trip_gib, start_gib):
    baseline = available()
    if baseline < start_gib or active(models()):
        raise Failure("Insufficient starting RAM or LM Studio already has an active instance")
    target = path / f"{label}.json"
    if target.exists():
        result = json.loads(target.read_bytes())
        if result["status"] != "ok":
            raise Failure("Previous embedding trial stopped. Use a fresh directory after inspection")
        event(path, "resume_completed", trial=label)
        return result
    identifier = f"local-bench-{uuid.uuid4().hex}"
    args = [model, "--gpu", gpu, "--context-length", str(context), "--ttl", "600"]
    result = {"profile": label, "load_arguments": args, "runs": [], "status": "interrupted"}
    event(path, "load_requested", trial=label, instance_id=identifier)
    memory = Memory(baseline, trip_gib)
    memory.thread.start()
    proc = None
    try:
        proc = fkproc.Popen(
            [cli, "load", *args, "--identifier", identifier, "--yes"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        deadline = time.monotonic() + 90
        while proc.poll() is None:
            memory.check()
            if time.monotonic() >= deadline:
                raise Failure("Embedding model exceeded the load deadline")
            memory.trip.wait(.10)
        if proc.returncode:
            raise Failure(f"lms load exited with status {proc.returncode}")
        instance = active(models())
        if len(instance) != 1 or instance[0]["id"] != identifier:
            raise Failure("Expected exactly one embedding instance")
        if instance[0].get("config", {}).get("context_length") != context:
            raise Failure("Effective embedding context differs from the requested context")
        result["instance"] = instance[0]
        event(path, "effective_context_verified", trial=label)
        for run in range(3):
            memory.phase = f"batch-{run + 1}"
            memory.check()
            started = time.monotonic()
            response = request("/v1/embeddings", {"model": identifier, "input": BATCH}, timeout=8)
            elapsed = time.monotonic() - started
            memory.check()
            vectors = response["data"]
            indices = sorted(item["index"] for item in vectors)
            dimensions = {len(item["embedding"]) for item in vectors}
            reported_tokens = (response.get("usage") or {}).get("prompt_tokens")
            tokens = reported_tokens if type(reported_tokens) is int and reported_tokens > 0 else None
            if (indices != list(range(len(BATCH))) or len(dimensions) != 1 or 0 in dimensions
                    or not math.isfinite(elapsed) or elapsed <= 0):
                raise Failure("Embedding API returned incomplete batch metrics")
            metrics = {
                "seconds": elapsed, "dimensions": dimensions.pop(), "input_tokens": tokens,
                "inputs": len(BATCH), "inputs_per_second": len(BATCH) / elapsed,
                "input_tokens_per_second": tokens / elapsed if tokens is not None else None,
            }
            result["runs"].append(metrics)
            event(path, "embedding_measured", trial=label, sample=run + 1, **metrics)
        result["status"] = "ok"
    except Exception as error:
        result.update(status="failed", error=str(error) if isinstance(error, Failure) else type(error).__name__)
    finally:
        if proc and proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
        memory.phase = "unload"
        try:
            event(path, "before_unload", trial=label)
        except OSError:
            pass
        try:
            result["unloaded"] = cleanup(identifier)
        except Exception:
            result["unloaded"] = False
        memory.stop.set()
        memory.thread.join(timeout=2)
        result.update(ram_trip=memory.trip.is_set(), min_gib=round(memory.minimum, 3))
        if result["ram_trip"] or not result["unloaded"]:
            result["status"] = "failed"
        atomic(target, result)
        event(path, "trial_finished", trial=label, status=result["status"], min_gib=result["min_gib"])
    if result["status"] != "ok":
        raise Failure(f"Embedding trial stopped. See {target.name}")
    return result


def run(output, model, reserve, margin, cpu_only, port, profile):
    cli = shutil.which("lms")
    if not cli:
        raise Failure("lms CLI executable is required for embedding loads")
    output = output.resolve()
    with exclusive():
        installed = [item for item in models() if item["key"] == model and item["type"] == "embedding"]
        if len(installed) != 1 or not installed[0].get("size_bytes"):
            raise Failure("The embedding recipe requires one installed model with a reported file size")
        model_data = {key: installed[0][key] for key in ("key", "size_bytes", "quantization")}
        context = min(2048, installed[0].get("max_context_length") or 2048)
        hardware = resources(reserve, margin, profile)
        trip_gib = reserve_trip(hardware)
        variants = {name: (gpu, 1, 1, context) for name, gpu in PROFILES.items()}
        allowed, excluded = trial_plan(model_data["size_bytes"], variants, list(variants), hardware,
                                       available(), cpu_only)
        output.mkdir(parents=True, exist_ok=True)
        plan_path = output / "plan.json"
        previous = json.loads(plan_path.read_bytes()) if plan_path.exists() else None
        if previous is not None:
            allowed, excluded = previous["memory_plan"], previous["excluded_trials"]
        if not allowed:
            raise Failure("No embedding profile fits currently available RAM")
        plan = {"schema": 2, "model": model_data, "batch": BATCH, "profiles": PROFILES, "loopback_port": port,
                "hardware": hardware, "trip_gib": trip_gib, "context": context, "cpu_only": cpu_only,
                "memory_plan": allowed, "excluded_trials": excluded}
        if plan_path.exists():
            if previous != plan:
                raise Failure("Embedding plan differs. Use a fresh output directory")
        elif any(output.iterdir()):
            raise Failure("Choose an empty embedding output directory")
        else:
            atomic(plan_path, plan)
        rows = [measure(output, cli, model, row["trial"], row["offload"], context, trip_gib, row["start_gib"])
                for row in allowed]
        for row in rows:
            row["median_inputs_per_second"] = statistics.median(sample["inputs_per_second"] for sample in row["runs"])
            rates = [sample["input_tokens_per_second"] for sample in row["runs"]]
            row["median_input_tokens_per_second"] = statistics.median(rates) if all(
                rate is not None for rate in rates
            ) else None
        rows.sort(key=lambda row: (-row["median_inputs_per_second"], row["profile"]))
        atomic(output / "summary.json", rows)
        event(output, "campaign_completed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=MODEL, help="exact installed embedding model key")
    parser.add_argument("--output", required=True, type=Path, help="new or matching replay directory")
    parser.add_argument("--cpu-only", action="store_true", help="measure CPU only")
    memory_flags(parser)
    args = parser.parse_args()
    try:
        configure_port(args.port)
        run(args.output, args.model, args.reserve_gib, args.margin_gib, args.cpu_only, args.port, args.profile)
    except (Failure, OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
