"""Measure a local model in LM Studio, keep the winner for `models tune`, and work with LM Studio presets.

    fieldkit models bench plan [--model KEY]          which settings would be tried, and which do not fit the RAM
    fieldkit models bench run [--model KEY] [--cpu-only] [--direct-only] [--output DIR]
    fieldkit models bench record DIR                  keep the winners of a finished run
    fieldkit models bench publish RUN ... --to DIR    the winners as LM Studio preset files named with their speed
    fieldkit models preset list | show NAME           the profiles that ship with Fieldkit
    fieldkit models preset keys [WORDS]               every LM Studio setting: key, section, type, limits
    fieldkit models preset blank FILE                 a preset with every setting, all empty
    fieldkit models preset check FILE [OUT]           is a filled preset right; OUT is written without the empty settings
    fieldkit models preset make MODEL FILE [--context N]     a filled preset for this machine, from `models tune`
    fieldkit models preset load KEY [FILE|NAME] [--replace-idle]   load a model with a preset (none named: the
                                                      fastest we measured) and check what LM Studio applied

The benchmark (benchmark.py, campaign.py, embedding.py, gorilla.py, apply_preset.py, load.mjs) is the owner's, measured on a
ThinkPad L15 Gen 3 on 2026-12-05. It talks only to LM Studio on 127.0.0.1: nothing leaves the machine. It needs LM Studio's
server running and idle, and Node.js (load.mjs sets what `lms load` has no flag for). Each setting is loaded, checked, asked
for two fixed answers and unloaded; the run stops when free RAM falls under the reserve. The settings tried come from the computer it runs on: its cores, its RAM, and
whether its GPU has memory of its own (benchmark.portable_trials).
"""
import json
import shutil
import sys
import time
from pathlib import Path

from fieldkit import proc as fkproc

HERE = Path(__file__).parent
CLOSE_TPS = 0.25        # settings this close in speed count as equal: the one that leaves more RAM free wins


# ---- the winner of a run, kept for `models tune` -----------------------------------------------------------------------------

def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def winner(run):
    """One model's finished run -> (model key, row for `models tune`). Raises ValueError when the run is not finished."""
    run = Path(run)
    if not (run / "summary.json").is_file():
        raise ValueError(f"{run.name}: the run did not finish")
    plan, rows = _read(run / "plan.json"), _read(run / "summary.json")
    pool = [r for r in rows if "gorilla_tps" in r] or rows
    speed, ram = ("gorilla_tps", "gorilla_min_gib") if "gorilla_tps" in pool[0] else ("direct_median_tps", "direct_min_gib")
    best = max(r[speed] for r in pool)
    win = max((r for r in pool if best - r[speed] <= CLOSE_TPS), key=lambda r: (r[ram], r[speed]))
    trial = _read(run / f"trial{win['trial']}-direct.json")
    load = trial["effective_load"]
    gpu = load["llm.load.llama.acceleration.offloadRatio"]
    cpu = max((r["direct_median_tps"] for r in rows
               if _read(run / f"trial{r['trial']}-direct.json")["effective_load"]["llm.load.llama.acceleration.offloadRatio"] == "off"),
              default=None)
    row = {"gpu": {"off": 0, "max": 1}.get(gpu, gpu), "threads": load["llm.load.llama.cpuThreadPoolSize"],
           "batch": {"eval": load["llm.load.llama.evalBatchSize"], "physical": load["llm.load.llama.physicalBatchSize"]},
           "ram_gb": round(trial["baseline_gib"] - trial["min_gib"], 1), "reserve_gb": plan["trip_gib"],
           "context": load["llm.load.contextLength"], "tps": round(win["direct_median_tps"], 1)}
    if cpu is not None and gpu != "off":
        row["cpu_only"] = round(cpu, 1)
    if plan.get("excluded_trials"):
        row["partial"] = len(plan["excluded_trials"])    # settings left out (free RAM, --cpu-only): one of them may be faster
    return plan["environment"]["model"]["key"], row


def store_path():
    from ..friction import state_dir
    return state_dir() / "models" / "measured.json"


def measured_here(path=None):
    """{gguf file name without .gguf, lower case: row}: what this computer measured. Nothing there = {}."""
    try:
        d = _read(path or store_path())
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def gguf_files(dirs):
    """-> [(folder, file)] of every model file under the folders: one walk, kept by the caller for all its keys."""
    return [(d, f) for d in dirs if d.is_dir() for f in sorted(d.rglob("*.gguf"))]


def file_of(key, ls_json, home=None, dirs=None, files=None):
    """The .gguf file name (without .gguf, lower case) LM Studio's model key stands for, or None. `files` = gguf_files()
    already walked: record() walks the model folders once for every finished run, not once per run."""
    from .. import tune
    for d, f in files if files is not None else gguf_files(dirs or tune.models_dirs()):
        rel = f.relative_to(d).as_posix()[:-5]
        if "mmproj" not in f.name.lower() and tune.lms_name(ls_json, rel, home) == key:
            return f.stem.lower()
    return None


def record(folder, path=None, name_of=None):
    """Keep the winner of every finished model run under `folder`. -> [line]."""
    from .. import tune
    if name_of is None:
        lms = tune.find_lms()
        ls = tune._run([lms, "ls", "--json"]) if lms else ""
        walked = []                                      # the folders are walked on the first key only, then kept

        def name_of(key):
            if not walked:
                walked.append(gguf_files(tune.models_dirs()))
            return file_of(key, ls, tune.lmstudio_home(), files=walked[0])
    p = Path(path or store_path())
    kept, out = measured_here(p), []
    for plan in sorted(Path(folder).rglob("plan.json")):
        if "environment" not in _read(plan):             # an embedding run: `models tune` does not load those
            continue
        try:
            key, row = winner(plan.parent)
        except (ValueError, OSError, KeyError) as e:
            out.append(f"NOT KEPT  {plan.parent.name}: {e}")
            continue
        name = name_of(key)
        if not name:
            out.append(f"NOT KEPT  {key}: no .gguf file found for this model")
            continue
        old = kept.get(name)
        if old and row.get("partial") and old["tps"] > row["tps"]:
            out.append(f"NOT KEPT  {name}: {row['tps']} tokens/s with {row['partial']} setting(s) left out; "
                       f"{old['tps']} from {old['at']} stays")
            continue
        kept[name] = dict(row, at=time.strftime("%Y-%m-%d"))
        out.append(f"KEPT  {name}: GPU {row['gpu']}, {row['threads']} threads, {row['tps']} tokens/s"
                   + (f" (without the GPU {row['cpu_only']})" if "cpu_only" in row else "")
                   + (f"; {row['partial']} setting(s) were left out, close programs and run again to try them" if "partial" in row else ""))
    if any(x.startswith("KEPT") for x in out):
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(kept, indent=1), encoding="utf-8")
        tmp.replace(p)
    return out


def _publish(argv):
    """`models bench publish RUN ... --to DIR [--computer NAME]`: the winners as named LM Studio preset files."""
    from .publish import Refused, publish
    argv, opts = list(argv), {}
    for flag in ("--to", "--computer"):
        if flag in argv:
            i = argv.index(flag)
            if i + 1 >= len(argv):
                print(f"{flag} needs a value")
                return 2
            opts[flag] = argv[i + 1]
            del argv[i:i + 2]
    if not argv or "--to" not in opts:
        print("usage: fieldkit models bench publish RUN [RUN ...] --to DIR [--computer NAME]")
        return 2
    try:
        lines = publish(argv, opts["--to"], opts.get("--computer", "this computer"))
    except Refused as e:
        print(f"NOT PUBLISHED  {e}")
        return 2
    print("\n".join(lines))
    print("NEXT: fieldkit models preset check FILE (each published preset), then copy the ones you want to LM Studio's "
          "config-presets folder")
    return 0 if any(x.startswith("PUBLISHED") for x in lines) else 1


def bench(argv):
    if argv[:1] == ["record"] and len(argv) == 2:
        lines = record(argv[1])
        print("\n".join(lines) or f"no benchmark run under {argv[1]}")
        print("NEXT: fieldkit models tune MODEL")
        return 0 if any(x.startswith("KEPT") for x in lines) else 1
    if argv[:1] == ["publish"]:
        return _publish(argv[1:])
    if argv[:1] not in (["plan"], ["run"]):
        print("usage: fieldkit models bench plan|run [--model KEY] [--cpu-only] [--direct-only] [--output DIR] | record DIR"
              " | publish RUN [RUN ...] --to DIR [--computer NAME]")
        return 0 if argv[:1] in (["--help"], ["-h"]) else 2
    if "--help" not in argv and "-h" not in argv:
        from .cpu import refusal
        if reason := refusal():
            print(reason)
            print("NEXT: fieldkit models bench plan on a computer whose CPU has AVX2 (CI covers Linux: "
                  "e2e-models-bench-linux)")
            return 1
    from . import campaign
    argv = list(argv)
    if argv[0] == "run":
        if "--output" not in argv:
            argv += ["--output", str(store_path().parent / "bench" / time.strftime("%Y%m%d-%H%M%S"))]
        if sys.platform == "win32" and "--guard" not in argv:
            argv.append("--guard")                       # the Windows laptop's heavy-work rule
    rc = campaign.main(argv)
    if argv[0] == "run" and "--help" not in argv:
        folder = argv[argv.index("--output") + 1]
        if Path(folder).is_dir():
            print("\n".join(record(folder)))
            print(f"results: {folder}")
    if rc:
        print("NEXT: LM Studio's server must be running with no model loaded: lms server start, lms unload --all")
    else:
        print("NEXT: " + ("fieldkit models bench run --model KEY" if argv[0] == "plan" else "fieldkit models preset make MODEL FILE (a profile for this computer), or fieldkit models tune MODEL --apply"))
    return rc


# ---- presets -----------------------------------------------------------------------------------------------------------------

def keys():
    """{setting: {section, type, shape, label, constraints ...}}: LM Studio 0.4.30's 128 settings."""
    return _read(HERE / "preset_keys.json")["keys"]


def _number(v, whole=False):
    return type(v) is int or (type(v) is float and (not whole or v.is_integer()))


def _limits(v, c):
    if "min" in c and v < c["min"]:
        return f"is under {c['min']}"
    if "max" in c and v > c["max"]:
        return f"is over {c['max']}"
    return None


def wrong(value, spec):
    """Why a value does not fit its setting, or None. Types with a structure of their own are checked as object or list only."""
    t, shape, c = spec["type"], spec.get("shape"), spec.get("constraints") or {}
    if t == "llamaAccelerationOffloadRatio":
        return None if value in ("off", "max") or (_number(value) and 0 <= value <= 1) else "must be off, max or 0 to 1"
    if t == "checkboxNumeric":
        if not isinstance(value, dict) or type(value.get("checked")) is not bool or not _number(value.get("value")):
            return 'must be {"checked": true or false, "value": number}'
        return _limits(value["value"], c) if value["checked"] else None
    if shape in ("integer", "number"):
        whole = shape == "integer" or c.get("int")
        return ("must be a whole number" if whole else "must be a number") if not _number(value, whole) else _limits(value, c)
    want = {"boolean": bool, "string": str, "object": dict, "array": list, "string[]": list}.get(shape)
    if want and not isinstance(value, want):
        return f"must be {'true or false' if want is bool else shape}"
    if shape == "string[]" and not all(isinstance(x, str) for x in value):
        return "must be a list of texts"
    return None


def check(preset):
    """-> (preset without the empty settings, [problem])."""
    known, problems, seen = keys(), [], set()
    out = {k: v for k, v in preset.items() if k not in ("operation", "load")}
    for section in ("operation", "load"):
        fields = []
        for f in (preset.get(section) or {}).get("fields", []):
            k, v = f.get("key"), f.get("value")
            if v is None:
                continue
            spec = known.get(k)
            if k in seen:
                problems.append(f"{k}: given twice")
            elif not spec:
                problems.append(f"{k}: LM Studio has no such setting")
            elif spec["section"] != section:
                problems.append(f"{k}: belongs in {spec['section']}, not {section}")
            elif why := wrong(v, spec):
                problems.append(f"{k}: {json.dumps(v)} {why}")
            seen.add(k)
            fields.append({"key": k, "value": v})
        out[section] = {"fields": fields}
    if not (isinstance(out.get("name"), str) and isinstance(out.get("identifier"), str)):
        problems.append("the preset needs a name and an identifier (@local:something)")
    return out, problems


def blank():
    """A preset with every setting and no value."""
    k = keys()
    return {"identifier": "@local:my-preset", "name": "My preset",
            **{s: {"fields": [{"key": n, "value": None} for n in k if k[n]["section"] == s]} for s in ("operation", "load")}}


def from_plan(model, settings, rules):
    """The settings `models tune` picked, as a preset."""
    from .. import tune
    d = tune.default_fields(settings, rules)
    gpu = settings["gpu"]
    load = {f["key"]: f["value"] for f in d["load"]["fields"]}
    load.update({"llm.load.contextLength": settings["context"], "llm.load.llama.autoFit": False,
                 "llm.load.llama.acceleration.offloadRatio": "off" if gpu == 0 else "max" if gpu >= 1 else gpu,
                 "llm.load.speculativeDecoding.draftMtp": settings["mtp"]})
    name = model.replace("\\", "/").split("/")[-1].removesuffix(".gguf")
    return {"identifier": f"@local:{name.lower()}-fieldkit", "name": f"{name} - Fieldkit {settings['context']}",
            "operation": d["operation"], "load": {"fields": [{"key": k, "value": v} for k, v in load.items()]}}


def shipped():
    return {p.stem: p for p in sorted((HERE / "presets").glob("*.json"))}


def fastest_for(model):
    """The shipped preset with the fastest measured settings for this LM Studio model key, or None."""
    key = model.replace("\\", "/").split("/")[-1].lower()
    for name, path in shipped().items():
        family = name.removesuffix("-fast")
        if family != name and (key == family or key.startswith(family + "-")):
            return path
    return None


def _save(path, preset):
    p = Path(path)
    if p.exists():
        raise ValueError(f"{p} exists already: give another name")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(preset, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"WROTE  {p}")


def _make(argv):
    from .. import gguf, tune
    ctx = None
    if "--context" in argv:
        i = argv.index("--context")
        ctx, argv = int(argv[i + 1]), argv[:i] + argv[i + 2:]
    model, out = argv
    path, key = tune.resolve_model(model)
    src = gguf.LocalSource(path)
    try:
        info = gguf.analyze(gguf.parse(src))
    finally:
        src.close()
    rules = tune.rules_here()
    host = tune.probe_host()
    plan = tune.decide(host, info, rules, ctx, key)
    ready, problems = check(from_plan(key, plan["settings"], rules))
    if problems:
        raise ValueError("; ".join(problems))
    print("\n".join(tune._render(key, host, plan)))
    _save(out, ready)
    print("NEXT: in LM Studio import the file as a preset, or fieldkit models preset load KEY FILE")
    return 0


def _load(model, rest):
    """Load a model with the preset named, or with the fastest one we measured for it. LM Studio's server must run:
    starting a server that runs already changes nothing."""
    from . import apply_preset
    if rest and not rest[0].startswith("-"):
        path, rest = shipped().get(rest[0], rest[0]), rest[1:]
    else:
        path = fastest_for(model)
    if not path:
        raise ValueError(f"no measured preset for {model}; make one: fieldkit models preset make MODEL FILE")
    lms = shutil.which("lms")
    if lms:
        fkproc.run([lms, "server", "start"], capture_output=True, text=True)
    print(f"PRESET  {_read(path)['name']}", flush=True)
    return apply_preset.main(["--model", model, "--preset", str(path), *rest])


def _print_keys(words):
    for n, s in keys().items():
        line = f"{s['section']:<9} {n}  {s['type']} {s.get('shape') or ''} {s.get('label') or ''} {json.dumps(s['constraints']) if s.get('constraints') else ''}"
        if all(w.lower() in line.lower() for w in words):
            print(line.rstrip())


def preset(argv):
    cmd, rest = argv[0] if argv else "", argv[1:]
    try:
        if cmd == "list" and not rest:
            for n, p in shipped().items():
                print(f"{n:<28} {_read(p)['name']}")
            print("NEXT: fieldkit models preset show NAME; measured on a ThinkPad L15 Gen 3 with 64 GB, not on yours")
        elif cmd == "show" and len(rest) == 1 and rest[0] in shipped():
            print(shipped()[rest[0]].read_text(encoding="utf-8"))
        elif cmd == "keys":
            _print_keys(rest)
        elif cmd == "blank" and len(rest) == 1:
            _save(rest[0], blank())
            print("NEXT: fill in values, then fieldkit models preset check FILE OUT (what is still empty is left out)")
        elif cmd == "check" and len(rest) in (1, 2):
            ready, problems = check(_read(rest[0]))
            n = len(ready["operation"]["fields"]) + len(ready["load"]["fields"])
            print("\n".join(f"WRONG  {p}" for p in problems) or f"OK  {n} setting(s) filled in, every one fits")
            if problems:
                return 3
            if len(rest) == 2:
                _save(rest[1], ready)
        elif cmd == "make" and len(rest) >= 2:
            return _make(rest)
        elif cmd == "load" and rest and not rest[0].startswith("-"):
            return _load(rest[0], rest[1:])
        else:
            print("usage: fieldkit models preset list | show NAME | keys [WORDS] | blank FILE | check FILE [OUT] | "
                  "make MODEL FILE [--context N] | load KEY [FILE|NAME] [--replace-idle]")
            return 0 if cmd in ("--help", "-h") else 2
    except (OSError, ValueError, IndexError) as e:
        print(f"ERROR  {e}")
        return 1
    return 0


def main(argv):
    return bench(argv[1:]) if argv[0] == "bench" else preset(argv[1:])
