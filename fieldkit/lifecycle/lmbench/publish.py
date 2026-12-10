"""Write the winners of finished benchmark runs as LM Studio preset files with the measured speed in their names.

    fieldkit models bench publish RUN [RUN ...] --to DIR [--computer NAME]

A chat model's run gives `NAME QUANT - COMPUTER - LMx-GOy tps.preset.json` (or `- LMx tps` when Gorilla OpenCode was not
measured); an embedding run gives `NAME QUANT - COMPUTER - N texts per second - CLI.json`. Each folder also gets
`measurements.json`: the plan, every trial and the rule that chose the winner. `lm-studio-winning-presets.json` and `.md`
list them all. A run with an unconfirmed unload or a memory trip is refused. A file that is already there is never
written over.

The owner's Desktop tool (2026-12-05) also mirrored its outputs to the Desktop and built a zip of itself; that part
stays out: it only served the owner's own backup.
"""
import json
import re
import statistics
from pathlib import Path

CLOSE_TPS = 0.25        # same rule as `models bench record`: this close in speed counts as equal; more free RAM wins
LABELS = {
    "lfm2.5-24b-a2b": "LFM2.5 24B A2B",
    "gemma-4-26b-a4b-it": "Gemma 4 26B A4B IT",
    "qwen4-35b-a3b": "Qwen4 35B A3B",
    "qwen3.6-35b-a3b-uncensored-heretic-native-mtp-preserved": "Qwen3.6 35B A3B Heretic",
    "text-embedding-nomic-embed-text-v1.5": "Nomic Embed Text v1.5",
}


class Refused(Exception):
    """The run cannot be published; the message says why."""


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _events(run):
    path = run / "events.jsonl"
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def label(model, quantization):
    """A readable model name that is safe in a file name on every system."""
    name = LABELS.get(model, model)
    return re.sub(r"[^A-Za-z0-9_. -]", "-", f"{name} {quantization}")[:78].strip(" .-")


def preset_filename(entry):
    folder = entry["folder"]
    if entry["preset_kind"] == "lms-embedding-load":
        return f"{folder} - CLI.json"
    stem = re.sub(r" - (\d+\.\d+) tps LM Studio - (\d+\.\d+) tps Gorilla$", r" - LM\1-GO\2 tps", folder)
    stem = re.sub(r" - (\d+\.\d+) tps LM Studio$", r" - LM\1 tps", stem)
    return f"{stem}.preset.json"


def _trial_preset(run, number):
    for name in (f"trial{number}.preset.json", f"qwen4.trial{number}.json"):
        if (run / name).is_file():
            return (run / name).read_bytes()
    raise Refused(f"{run.name}: the preset of the winning setting (trial {number}) is missing")


def generation(run, computer):
    """A chat model's run -> (key, name, folder, preset bytes, evidence)."""
    plan = _read(run / "plan.json")
    model = plan["environment"]["model"]
    raw = [_read(p) for p in sorted(run.glob("trial*-direct.json")) + sorted(run.glob("trial*-gorilla.json"))]
    if any(not row.get("unloaded") or row.get("ram_trip") for row in raw):
        raise Refused(f"{run.name}: a trial did not confirm its unload, or free RAM fell under the reserve")
    direct = [row for row in raw if row["mode"] == "direct"]
    if {row["trial"] for row in direct if row["status"] == "ok"} != set(plan["trials"]):
        raise Refused(f"{run.name}: not every planned setting has a measured result")
    rate = "visible_tokens_per_second" if plan.get("allow_reasoning") else "tokens_per_second"
    summary = sorted(({"trial": row["trial"], "direct_min_gib": row["min_gib"],
                       "direct_median_tps": statistics.median(s["stats"][rate] for s in row["runs"])} for row in direct),
                     key=lambda row: (-row["direct_median_tps"], row["trial"]))
    gorilla = {row["trial"]: row for row in raw if row["mode"] == "gorilla"}
    if not gorilla and not (run / "summary.json").is_file():
        raise Refused(f"{run.name}: the run did not finish (no summary.json)")
    for row in summary:
        route = gorilla.get(row["trial"])
        if route and route["status"] == "ok":
            row.update(gorilla_tps=route["runs"][0]["stats"][rate], gorilla_min_gib=route["min_gib"])
    measured = [row for row in summary if "gorilla_tps" in row]
    speed, ram = ("gorilla_tps", "gorilla_min_gib") if measured else ("direct_median_tps", "direct_min_gib")
    pool = measured or summary
    best = max(row[speed] for row in pool)
    win = max((row for row in pool if best - row[speed] <= CLOSE_TPS), key=lambda row: (row[ram], row[speed]))
    name = label(model["key"], model["quantization"]["name"])
    folder = f"{name} - {computer} - {win['direct_median_tps']:.2f} tps LM Studio"
    if measured:
        folder += f" - {win['gorilla_tps']:.2f} tps Gorilla"
    evidence = {"plan": plan, "results": summary, "trials": raw, "events": _events(run), "selection": win,
                "rule": f"most free RAM within {CLOSE_TPS} tokens/s of the best {speed}"}
    return model["key"], name, folder, _trial_preset(run, win["trial"]), evidence


def embedding(run, computer):
    """An embedding model's run -> (key, name, folder, preset bytes, evidence)."""
    plan = _read(run / "plan.json")
    model = plan["model"]
    rows = _read(run / "summary.json")
    if not rows or any(row["status"] != "ok" or not row.get("unloaded") or row.get("ram_trip") for row in rows):
        raise Refused(f"{run.name}: a setting failed, did not confirm its unload, or free RAM fell under the reserve")
    win = rows[0]
    name = label(model["key"], model["quantization"]["name"])
    rate = win.get("median_input_tokens_per_second")
    speed = f"{rate:.2f} input tps" if rate is not None else f"{win['median_inputs_per_second']:.2f} texts per second"
    folder = f"{name} - {computer} - {speed}"
    preset = (json.dumps({"name": name, "kind": "lms-embedding-load", "load_arguments": win["load_arguments"]},
                         indent=2) + "\n").encode("utf-8")
    return model["key"], name, folder, preset, {"plan": plan, "results": rows, "events": _events(run), "selection": win}


def _safe_name(text):
    return Path(text).name == text and text not in (".", "..") and not re.search(r'[<>:"/\\|?*]', text)


def _new(path, data):
    """Write a file that is not there yet. -> True, or False when it is already there."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(path, "xb") as f:
            f.write(data)
    except FileExistsError:
        return False
    return True


def overview(index):
    lines = ["# Winning LM Studio presets", "", "| Model | Preset | Speed |", "|---|---|---|"]
    for entry in index.values():
        m = entry["metrics"]
        speed = (f"{m['direct_median_tps']:.2f} tokens/s" + (f", {m['gorilla_tps']:.2f} through Gorilla OpenCode"
                 if "gorilla_tps" in m else "")) if "direct_median_tps" in m else entry["folder"].rsplit(" - ", 1)[-1]
        lines.append(f"| {entry['name']} | `{entry['preset']}` | {speed} |")
    return "\n".join(lines) + "\n"


def publish(runs, to, computer="this computer"):
    """Publish every run under `runs` into `to`. -> [line]. Raises Refused for a bad computer name."""
    if not _safe_name(computer):
        raise Refused(f"the computer name {computer!r} cannot be part of a file name")
    to = Path(to)
    index_path = to / "lm-studio-winning-presets.json"
    index = _read(index_path) if index_path.is_file() else {}
    out = []
    for run in map(Path, runs):
        try:
            plan = _read(run / "plan.json")
            if "environment" in plan:
                (key, name, folder, preset, evidence), kind = generation(run, computer), "lm-studio-llm"
            else:
                (key, name, folder, preset, evidence), kind = embedding(run, computer), "lms-embedding-load"
        except (Refused, OSError, ValueError, KeyError) as e:
            out.append(f"NOT PUBLISHED  {run.name}: {e}")
            continue
        entry = {"name": name, "folder": folder, "preset_kind": kind,
                 "evidence": f"{folder}/measurements.json", "metrics": evidence["selection"]}
        entry["preset"] = f"{folder}/{preset_filename(entry)}"
        if not _new(to / entry["preset"], preset):
            out.append(f"NOT PUBLISHED  {name}: {to / entry['preset']} is already there; it is never written over")
            continue
        _new(to / entry["evidence"], (json.dumps(evidence, indent=1) + "\n").encode("utf-8"))
        index[key] = entry
        out.append(f"PUBLISHED  {to / entry['preset']}")
    if any(line.startswith("PUBLISHED") for line in out):
        tmp = index_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(index, indent=1) + "\n", encoding="utf-8")
        tmp.replace(index_path)
        (to / "lm-studio-winning-presets.md").write_text(overview(index), encoding="utf-8")
    return out
