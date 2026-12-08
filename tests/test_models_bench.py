"""fieldkit models bench / preset: the winner of a run, what `models tune` does with it, and presets. No LM Studio, no model."""
import json
import sys
from types import SimpleNamespace

import pytest

from fieldkit.lifecycle import lmbench as b
from fieldkit.lifecycle import models, tune
from fieldkit.lifecycle.lmbench import benchmark as bm
from tests.test_models_tune import host, info


def run_dir(tmp_path, rows, finished=True):
    """rows: [(trial, gpu, direct tokens/s, lowest free RAM)] as benchmark.py writes them."""
    d = tmp_path / "run" / "standard"
    d.mkdir(parents=True)
    (d / "plan.json").write_text(json.dumps({"environment": {"model": {"key": "new-model"}}, "trip_gib": 17}), encoding="utf-8")
    for n, gpu, tps, low in rows:
        load = {"llm.load.llama.acceleration.offloadRatio": gpu, "llm.load.llama.cpuThreadPoolSize": 10, "llm.load.contextLength": 4096,
                "llm.load.llama.evalBatchSize": 512, "llm.load.llama.physicalBatchSize": 128}
        (d / f"trial{n}-direct.json").write_text(json.dumps({"effective_load": load, "baseline_gib": 50, "min_gib": low}), encoding="utf-8")
    if finished:
        (d / "summary.json").write_text(json.dumps([{"trial": n, "direct_median_tps": t, "direct_min_gib": m}
                                                    for n, _, t, m in rows]), encoding="utf-8")
    return d


def test_the_fastest_wins_and_among_equals_the_one_that_leaves_more_ram(tmp_path):
    key, row = b.winner(run_dir(tmp_path, [(1, "off", 5.0, 40), (3, 0.78, 11.0, 25), (4, "max", 11.2, 20)]))
    assert key == "new-model" and (row["gpu"], row["tps"], row["ram_gb"], row["cpu_only"]) == (0.78, 11.0, 25, 5.0)


def test_a_clear_difference_in_speed_beats_free_ram(tmp_path):
    assert b.winner(run_dir(tmp_path, [(1, "off", 5.0, 40), (4, "max", 5.4, 20)]))[1]["gpu"] == 1


def test_a_measured_model_is_what_tune_uses_afterwards(tmp_path):
    store = tmp_path / "measured.json"
    run_dir(tmp_path, [(1, "off", 5.0, 40), (3, 0.5, 9.0, 30)])
    assert b.record(tmp_path / "run", store, lambda key: "new-q4")[0].startswith("KEPT  new-q4")
    rules = tune.load_rules()
    assert tune.decide(host(), info(), rules, name="pub/repo/New-Q4")["settings"]["gpu"] == 0
    rules["measured"]["here"] = b.measured_here(store)
    p = tune.decide(host(), info(), rules, name="pub/repo/New-Q4")
    assert p["settings"]["gpu"] == 0.5 and p["settings"]["threads"] == 10 and "on this computer" in p["why"]["gpu"]
    assert tune.decide(host(ram_free_gb=36.9), info(), rules, name="pub/repo/New-Q4")["settings"]["gpu"] == 0     # 20 + 17 needed


def left_out(tmp_path):
    p = tmp_path / "run" / "standard" / "plan.json"
    p.write_text(json.dumps(dict(json.loads(p.read_text(encoding="utf-8")), excluded_trials=[{"trial": 3}])), encoding="utf-8")


def test_a_run_that_left_settings_out_does_not_replace_a_faster_one(tmp_path):
    store = tmp_path / "measured.json"
    run_dir(tmp_path, [(1, "off", 5.0, 40)])
    left_out(tmp_path)
    store.write_text(json.dumps({"new-q4": {"tps": 9.0, "at": "2026-12-05"}}), encoding="utf-8")
    assert b.record(tmp_path / "run", store, lambda key: "new-q4")[0].startswith("NOT KEPT")
    assert b.measured_here(store)["new-q4"]["tps"] == 9.0
    store.write_text(json.dumps({"new-q4": {"tps": 4.0, "at": "2026-12-05"}}), encoding="utf-8")
    assert "left out" in b.record(tmp_path / "run", store, lambda key: "new-q4")[0]


def test_tune_prefers_the_faster_shipped_row_only_over_a_partial_run():
    rules = tune.load_rules()
    kind = rules["measured"]["hosts"][0]
    pc = {"cpu": kind["cores"], "gpus": [{"name": kind["gpu"]}]}
    m = kind["models"][0]
    own = {"gpu": 0, "threads": 8, "tps": m["tps"] - 1, "partial": 3}
    rules["measured"]["here"] = {m["name"]: own}
    assert tune.measured_row(pc, m["name"], rules)["gpu"] == m["gpu"]
    own["tps"] = m["tps"] + 1
    assert tune.measured_row(pc, m["name"], rules)["where"] == "on this computer"
    own.update(tps=m["tps"] - 1, partial=0)
    assert tune.measured_row(pc, m["name"], rules)["where"] == "on this computer"


def test_an_unfinished_run_is_not_kept(tmp_path):
    run_dir(tmp_path, [(1, "off", 5.0, 40)], finished=False)
    store = tmp_path / "measured.json"
    assert b.record(tmp_path / "run", store, lambda key: "x")[0].startswith("NOT KEPT") and not store.exists()


def test_the_model_file_is_found_from_the_lm_studio_key(tmp_path):
    (tmp_path / "pub" / "repo").mkdir(parents=True)
    (tmp_path / "pub" / "repo" / "New-Q4.gguf").write_bytes(b"x")
    ls = json.dumps([{"modelKey": "new-model", "path": "pub/repo/New-Q4.gguf"}])
    assert b.file_of("new-model", ls, None, [tmp_path]) == "new-q4" and b.file_of("other", ls, None, [tmp_path]) is None


# ---- the planner (the owner's checks.py) -------------------------------------------------------------------------------------

L15 = {"cores": 10, "performance_cores": 2, "vram_gib": 0, "gpu": True}


def ram(monkeypatch, gib, l15=False):
    monkeypatch.setattr(bm, "machine", lambda: L15)
    import psutil
    monkeypatch.setattr(psutil, "virtual_memory", lambda: SimpleNamespace(total=gib * bm.GIB))
    monkeypatch.setattr(bm, "is_l15", lambda: l15)


def test_a_small_computer_can_plan_a_small_model_and_not_a_big_one(monkeypatch):
    ram(monkeypatch, 8)
    hw = bm.resources(profile="adaptive")
    trials = bm.portable_trials(hw, bm.GIB)
    fits, _ = bm.trial_plan(bm.GIB, trials, list(trials), hw, 5)
    assert hw["reserve_gib"] == 2 and 1 in {r["trial"] for r in fits} and all(r["start_gib"] <= 5 for r in fits)
    assert not bm.trial_plan(20 * bm.GIB, trials, [1], hw, 5)[0]
    fits, out = bm.trial_plan(bm.GIB, trials, [1, 2], hw, 7, cpu_only=True)
    assert [r["trial"] for r in fits] == [1] and [r["trial"] for r in out] == [2]


def test_the_l15_keeps_its_reserve(monkeypatch):
    ram(monkeypatch, 64, l15=True)
    assert bm.resources(reserve=1)["reserve_gib"] == 15 and bm.resources()["margin_gib"] == 2


def test_what_a_benchmark_says_is_shown_and_its_exit_code_kept(capsys):
    from fieldkit.lifecycle.lmbench import campaign
    code = campaign.streamed([sys.executable, "-c", "import sys; print('measured'); print('why', file=sys.stderr); sys.exit(3)"])
    said = capsys.readouterr().out
    assert code == 3 and "measured" in said and "why" in said


def test_the_l15_gets_the_settings_measured_on_it():
    t = bm.portable_trials(L15, 16 * bm.GIB)
    assert {n: v[:3] for n, v in t.items()} == {1: ("off", 8, 128), 2: (.5, 8, 128), 3: (.78, 10, 128), 4: (.9, 10, 64),
                                                5: ("max", 8, 128), 6: ("off", 10, 128), 7: ("off", 2, 128)}


def test_other_computers_get_their_own_threads_and_gpu_share():
    desktop = {"cores": 24, "performance_cores": 8, "vram_gib": 8, "gpu": True}
    t = bm.portable_trials(desktop, 16 * bm.GIB)                        # 6.5 of 16 GiB fit in the GPU's memory
    assert [t[n][0] for n in (2, 3, 4, 5)] == [.2, .31, .36, .4] and {v[1] for v in t.values()} == {19, 24, 8}
    assert bm.portable_trials(desktop, 4 * bm.GIB)[5][0] == "max"
    old = {"cores": 2, "performance_cores": 2, "vram_gib": 0, "gpu": False}
    assert bm.portable_trials(old, bm.GIB) == {1: ("off", 2, 128, 4096)}


def test_a_gpu_with_its_own_memory_does_not_count_twice_in_the_ram():
    assert bm.estimate_gib(16 * bm.GIB, "max", 4096, 24) == bm.estimate_gib(16 * bm.GIB, "off", 4096)
    assert bm.estimate_gib(16 * bm.GIB, "max", 4096) > bm.estimate_gib(16 * bm.GIB, "off", 4096)


# ---- presets -----------------------------------------------------------------------------------------------------------------

def test_the_blank_preset_has_every_setting_and_is_itself_empty():
    p = b.blank()
    assert len(p["operation"]["fields"]) + len(p["load"]["fields"]) == len(b.keys()) == 128
    ready, problems = b.check(p)
    assert not problems and ready["load"]["fields"] == ready["operation"]["fields"] == []


@pytest.mark.parametrize("name", sorted(b.shipped()))
def test_every_shipped_profile_passes_the_check(name):
    assert b.check(b._read(b.shipped()[name]))[1] == []


def test_eight_profiles_ship():
    assert len(b.shipped()) == 8


@pytest.mark.parametrize("section,key,value,says", [
    ("load", "llm.load.contextLenght", 4096, "no such setting"),
    ("operation", "llm.load.contextLength", 4096, "belongs in load"),
    ("load", "llm.load.contextLength", "4096", "whole number"),
    ("load", "llm.load.numParallelSessions", 0, "under 1"),
    ("load", "llm.load.llama.flashAttention", "yes", "true or false"),
    ("load", "llm.load.llama.acceleration.offloadRatio", 78, "0 to 1"),
    ("operation", "llm.prediction.topPSampling", 0.9, "checked"),
])
def test_a_wrong_value_is_named(section, key, value, says):
    p = dict(b.blank(), operation={"fields": []}, load={"fields": []})
    p[section] = {"fields": [{"key": key, "value": value}]}
    problems = b.check(p)[1]
    assert len(problems) == 1 and key in problems[0] and says in problems[0]


def test_what_tune_picks_makes_a_preset_that_passes():
    rules = tune.load_rules()
    for name in ("pub/repo/any-model", "x/gemma-4-26B-A4B-it-Q4_K_M"):
        s = tune.decide(host(), info(mtp_tensors=2), rules, name=name)["settings"]
        ready, problems = b.check(b.from_plan(name, s, rules))
        load = {f["key"]: f["value"] for f in ready["load"]["fields"]}
        assert problems == [] and load["llm.load.contextLength"] == s["context"]
        assert load["llm.load.llama.acceleration.offloadRatio"] == (s["gpu"] or "off")


def test_the_commands(tmp_path, capsys):
    f, out = tmp_path / "p.json", tmp_path / "ready.json"
    assert models.main(["preset", "blank", str(f)]) == 0
    assert models.main(["preset", "blank", str(f)]) == 1                  # never over an existing file
    d = json.loads(f.read_text(encoding="utf-8"))
    next(x for x in d["load"]["fields"] if x["key"] == "llm.load.contextLength")["value"] = 8192
    f.write_text(json.dumps(d), encoding="utf-8")
    assert models.main(["preset", "check", str(f), str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["load"]["fields"] == [{"key": "llm.load.contextLength", "value": 8192}]
    capsys.readouterr()
    assert models.main(["preset", "keys", "context", "length"]) == 0 and "llm.load.contextLength" in capsys.readouterr().out
    assert models.main(["preset", "list"]) == 0 and "gemma-4-26b-fast" in capsys.readouterr().out
    assert models.main(["preset"]) == 2 and models.main(["bench"]) == 2
