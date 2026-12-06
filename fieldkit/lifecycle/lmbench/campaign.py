"""Plan a local model catalog and run its selected benchmarks serially."""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from fieldkit import proc as fkproc

from .benchmark import (
    Failure, active, atomic, available, configure_port,
    event, memory_flags, models, portable_trials, resources, trial_plan,
)


def streamed(command):
    """Run it and print its lines as they come. A child started without a window has no usable output of its own: its first
    print would end it."""
    child = fkproc.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, encoding="utf-8", errors="replace")
    with child.stdout:
        for line in child.stdout:
            print(line, end="", flush=True)
    return child.wait()

def terminal_failures(output):
    paths = sorted(output.glob("trial*-direct.json")) + sorted(output.glob("trial*-gorilla.json"))
    paths += [path for path in (output / "cpu.json", output / "gpu.json") if path.is_file()]
    return [row for path in paths if (row := json.loads(path.read_bytes())).get("status") == "failed"]


def run_model(output, item, common, args):
    key = item["key"]
    slug = hashlib.sha256(key.encode()).hexdigest()[:16]
    base = output / slug
    llm = item["type"] == "llm"
    script = "benchmark" if llm else "embedding"
    flags = ["run", "--generic"] if llm else []
    if llm and args.direct_only:
        flags.append("--direct-only")
    if args.cpu_only:
        flags.append("--cpu-only")
    command = [sys.executable, "-B", "-m", "fieldkit.lifecycle.lmbench." + script, *flags, *common, "--model", key]
    if args.guard:
        command = [sys.executable, "-m", "fieldkit", "guard", "--", *command]

    def attempt(name, extra):
        path = base / name
        event(output, "before_model", model=key, attempt=name)
        code = streamed([*command, "--output", str(path), *extra])
        event(output, "after_model", model=key, attempt=name, exit_code=code)
        if active(models()):
            raise Failure("An instance remains loaded. Campaign stopped")
        if code == 130:
            raise KeyboardInterrupt
        failures = terminal_failures(path)
        if any(row["ram_trip"] or not row["unloaded"] for row in failures):
            raise Failure("Memory protection or unload verification stopped the campaign")
        return path, failures

    path, failures = attempt("standard", [])
    if llm and any(
        row.get("error", "").startswith("Unexpected output counts: 160 generated, 160 reasoning")
        for row in failures
    ):
        path, failures = attempt("visible-reasoning", ["--allow-reasoning", "--workload", "repeat", "--max-tokens", "1024"])
    if failures and not args.cpu_only and all(row["mode"] == "direct" for row in failures if "mode" in row):
        extra = ["--cpu-only"]
        if path.name == "visible-reasoning":
            extra += ["--allow-reasoning", "--workload", "repeat", "--max-tokens", "1024"]
        path, failures = attempt(path.name + "-cpu", extra)
    return {"model": key, "kind": item["type"], "path": str(path.relative_to(output)),
            "completed": (path / "summary.json").is_file(), "failed_trials": len(failures)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "run"))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--model", action="append", help="exact model key, repeatable; default is the installed catalog")
    parser.add_argument("--direct-only", action="store_true", help="omit Gorilla")
    parser.add_argument("--cpu-only", action="store_true", help="omit GPU candidates")
    parser.add_argument("--guard", action="store_true", help="launch each benchmark through Fieldkit guard")
    memory_flags(parser)
    args = parser.parse_args(argv)
    if args.action == "run" and args.output is None:
        parser.error("run requires --output")
    common = ["--port", str(args.port), "--profile", args.profile]
    for option, value in (("--reserve-gib", args.reserve_gib), ("--margin-gib", args.margin_gib)):
        if value is not None:
            common += [option, str(value)]
    try:
        configure_port(args.port)
        items = sorted((item for item in models() if item["type"] in {"llm", "embedding"}
                        and (item["type"] == "embedding" or item.get("format") == "gguf")
                        and (not args.model or item["key"] in args.model)), key=lambda item: item["key"])
        if not items or (args.model and set(args.model) != {item["key"] for item in items}):
            raise Failure("No compatible local model for one or more requested keys")
        if args.action == "plan":
            hardware = resources(args.reserve_gib, args.margin_gib, args.profile)
            ram = available()
            rows = []
            for item in items:
                row = {key: item.get(key) for key in ("key", "type", "size_bytes")}
                if row["size_bytes"]:
                    context = min(item.get("max_context_length") or 4096,
                                  2048 if item["type"] == "embedding" or hardware["total_gib"] <= 12 else 4096)
                    variants = (
                        {name: (gpu, 1, 1, context) for name, gpu in (("cpu", "off"), ("gpu", "max"))}
                        if item["type"] == "embedding" else
                        {n: (gpu, threads, batch, min(length, context))
                         for n, (gpu, threads, batch, length) in portable_trials(hardware, row["size_bytes"]).items()}
                    )
                    row["eligible"], row["excluded"] = trial_plan(
                        row["size_bytes"], variants, list(variants), hardware, ram, args.cpu_only
                    )
                else:
                    row["unavailable"] = "LM Studio did not report a model size"
                rows.append(row)
            print(json.dumps({
                "models": rows, "available_gib": ram, "resources": hardware,
                "cpu_only": args.cpu_only, "direct_only": args.direct_only,
            }, indent=2))
            return 0
        output = args.output.resolve()
        output.mkdir(parents=True, exist_ok=True)
        rows = []
        for item in items:
            rows.append(run_model(output, item, common, args))
            atomic(output / "campaign-summary.json", rows)
        return 0 if all(row["completed"] for row in rows) else 1
    except (Failure, OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
