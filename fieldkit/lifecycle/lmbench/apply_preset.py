"""Apply and verify a local LM Studio preset, leaving the model loaded."""

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path

from fieldkit import proc as fkproc
from tempfile import TemporaryDirectory

from .benchmark import (
    Failure, Memory, active, available, cleanup, configure_port, estimate_gib,
    exclusive, load, memory_flags, models, reserve_trip, resources,
)


def preset_path(args):
    if args.preset:
        return args.preset.resolve(strict=True)
    index = args.index.resolve(strict=True)
    entries = json.loads(index.read_bytes())
    entry = entries.get(args.model)
    if not entry or entry.get("preset_kind") != "lm-studio-llm":
        raise Failure("The index has no chat preset for this exact model key")
    path = (index.parent / entry["preset"]).resolve(strict=True)
    if not path.is_relative_to(index.parent):
        raise Failure("The indexed preset must be inside the index directory")
    return path


def estimated_total(cli, model, context, offload):
    proc = fkproc.run(
        [cli, "load", model, "--estimate-only", "--gpu", str(offload), "--context-length", str(context), "-y"],
        capture_output=True, text=True, timeout=20, check=True,
    )
    output = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", proc.stdout + "\n" + proc.stderr)
    match = re.search(r"Estimated Total Memory:\s+([\d.]+)\s+(GiB|MiB)", output)
    if not match:
        raise Failure("LM Studio did not report a usable memory estimate")
    amount = float(match[1])
    return amount if match[2] == "GiB" else amount / 1024


def calibrated_estimate(path, args, requested, context, offload):
    observation = json.loads(path.read_bytes())
    effective = dict(observation["effective_load"])
    old_context = effective.pop("llm.load.contextLength")
    settings = {key: value for key, value in requested.items() if key != "llm.load.contextLength"}
    if observation["id"] != args.model or effective != settings or not 0 < old_context < context:
        raise Failure("Calibration requires a verified smaller load with the exact same model and load settings")
    baseline = float(observation["baseline_available_gib"])
    minimum = float(observation["minimum_available_gib"])
    if not math.isfinite(baseline) or not math.isfinite(minimum) or not 0 < minimum < baseline:
        raise Failure("Calibration evidence lacks a valid measured working set")
    cli = shutil.which("lms")
    if not cli:
        raise Failure("Calibrated context expansion requires lms on PATH")
    added = estimated_total(cli, args.model, context, offload) - estimated_total(cli, args.model, old_context, offload)
    return baseline - minimum + max(0, added)


def confirm_idle(cli, identifier):
    status = fkproc.run([cli, "ps", "--json"], capture_output=True, text=True, timeout=8, check=True)
    instances = json.loads(status.stdout)
    return (len(instances) == 1 and instances[0]["identifier"] == identifier
            and instances[0]["status"] == "idle" and not instances[0].get("queued"))


def run(args):
    profile = preset_path(args)
    if args.resolve_only:
        print(json.dumps({"model": args.model, "preset": str(profile)}, indent=2))
        return
    node = shutil.which("node")
    if not node:
        raise Failure("Node.js with native WebSocket is required")
    probe = fkproc.run([node, "-p", "typeof WebSocket"], capture_output=True, text=True, timeout=8)
    if probe.returncode or probe.stdout.strip() != "function":
        raise Failure("Node.js native WebSocket is unavailable")
    values = {item["key"]: item["value"] for item in json.loads(profile.read_bytes())["load"]["fields"]}
    context = values["llm.load.contextLength"]
    offload = values["llm.load.llama.acceleration.offloadRatio"]
    limits = resources(args.reserve_gib, args.margin_gib, args.profile)
    trip = reserve_trip(limits)
    with exclusive(), TemporaryDirectory(prefix="lm-studio-preset-") as work:
        catalog = models()
        installed = [item for item in catalog if item["key"] == args.model and item["type"] == "llm"]
        if len(installed) != 1 or not installed[0].get("size_bytes"):
            raise Failure("The selected local model must have a reported file size")
        maximum = installed[0].get("max_context_length")
        if maximum is not None and context > maximum:
            raise Failure(f"The preset asks for {context:,} tokens, but the installed model reports a maximum of {maximum:,}")
        size = installed[0]["size_bytes"]
        estimate = estimate_gib(size, offload, context, limits["vram_gib"])
        if (limits["profile"] == "l15" and args.model == "qwen4-35b-a3b"
                and size == 36_981_013_824
                and values.get("llm.load.llama.argumentsOverride", {}).get("disabledParameters") == ["--mmproj"]):
            if context in (4096, 16384, 32768) and offload == .78:
                estimate = 35.5
            elif context in (65536, 131072) and offload == .78 and all(
                values.get(f"llm.load.llama.{kind}CacheQuantizationType") == {"checked": True, "value": "q8_0"}
                for kind in ("k", "v")
            ):
                estimate = 35.5 if context == 65536 else 35.8
            elif context <= 65536 and offload == "off":
                estimate = 35.5
        if args.memory_evidence:
            estimate = calibrated_estimate(args.memory_evidence, args, values, context, offload)
        current = active(catalog)
        if current:
            if len(current) != 1 or not (
                args.replace_idle or (args.replace_loaded and current[0]["id"] == args.model)
            ):
                raise Failure("Leave the server idle or explicitly authorize replacing its single idle instance")
            old_identifier = current[0]["id"]
            cli = shutil.which("lms")
            if not cli:
                raise Failure("lms is required to confirm that the current instance is idle")
            if not confirm_idle(cli, old_identifier):
                raise Failure("The existing model is busy or could not be confirmed idle")
            if not cleanup(old_identifier):
                if active(models()):
                    if not confirm_idle(cli, old_identifier):
                        raise Failure("Could not verify that the old instance was unloaded")
                    fkproc.run([cli, "unload", old_identifier], capture_output=True, text=True, timeout=45, check=True)
                if active(models()):
                    raise Failure("Could not verify that the old instance was unloaded")
        ram = available()
        if not math.isfinite(ram) or ram < trip + estimate:
            raise Failure(f"Need {trip + estimate:.2f} GiB available to load this preset, observed {ram:.2f} GiB")
        memory = Memory(ram, trip)
        memory.thread.start()
        applied = False
        try:
            _, effective, instance = load(node, args.model, args.model, profile, memory,
                                          Path(work) / "load.log", ttl_ms=0)
            memory.check()
            applied = True
        finally:
            try:
                if not applied and not cleanup(args.model):
                    raise Failure("Could not verify unload after failed application")
            finally:
                memory.stop.set()
                memory.thread.join(timeout=2)
        report = {"id": instance["id"], "effective_load": effective, "baseline_available_gib": round(ram, 3),
                  "minimum_available_gib": round(memory.minimum, 3), "reserve_gib": limits["reserve_gib"],
                  "estimated_working_set_gib": round(estimate, 3)}
        if args.evidence_output:
            from .benchmark import atomic

            atomic(args.evidence_output.resolve(), report)
        print(json.dumps(report, indent=2))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, help="exact local model key")
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--preset", type=Path, help="trusted LM Studio chat preset JSON")
    selection.add_argument("--index", type=Path, help="winning-presets index generated by publish.py")
    parser.add_argument("--resolve-only", action="store_true", help="print the selected preset without loading it")
    parser.add_argument("--memory-evidence", type=Path, help="verified smaller-context load with identical settings")
    parser.add_argument("--evidence-output", type=Path, help="write the verified load and measured RAM as JSON")
    replacement = parser.add_mutually_exclusive_group()
    replacement.add_argument("--replace-loaded", action="store_true", help="replace a matching idle local instance")
    replacement.add_argument("--replace-idle", action="store_true", help="replace the sole idle local instance")
    memory_flags(parser)
    args = parser.parse_args(argv)
    try:
        configure_port(args.port)
        run(args)
    except (Failure, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print(str(error), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
