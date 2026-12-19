"""P22 fieldkit models tune: each rule on a made-up host and model, and the case that flips it. No lms, no network, no model."""
import json
import struct

import pytest

from fieldkit.lifecycle import tune as t

R = t.load_rules()


def host(**kw):
    h = {"os": "linux", "cpu": {"model": "x", "logical": 12, "physical": 10, "performance": 2, "efficiency": 8},
         "gpus": [{"name": "Iris Xe", "vendor": "intel", "vram_gb": 0.0, "free_gb": None, "shared": True}],
         "ram_gb": 64.0, "ram_free_gb": 50.0, "bandwidth_gbps": 21.9, "notes": []}
    h.update(kw)
    return h


def info(**kw):
    i = {"tensor_bytes": 20 * 2 ** 30, "layers": 40, "heads_kv": 4, "heads": 16, "embedding": 2048, "key_length": 128,
         "attention_interval": None, "context": 262144, "mtp_tensors": 0}
    i.update(kw)
    return i


def test_context_is_the_job_not_the_model_maximum():
    p = t.decide(host(), info())
    assert p["settings"]["context"] == 32768          # the model allows 262144


def test_context_never_above_a_small_model_maximum():
    assert t.decide(host(), info(context=8192))["settings"]["context"] == 8192


def test_context_shrinks_until_the_kv_cache_fits():
    p = t.decide(host(ram_free_gb=4.0), info(tensor_bytes=2 ** 30), wanted_ctx=262144)
    c = p["settings"]["context"]
    assert 4096 <= c < 262144 and c % 1024 == 0
    assert t.kv_bytes_per_token(info()) * c <= 4.0 * R["context"]["kv_budget_share"] * 2 ** 30


def test_wanted_context_is_honoured_when_it_fits():
    assert t.decide(host(), info(), wanted_ctx=16384)["settings"]["context"] == 16384


def test_hybrid_attention_pays_for_fewer_layers():
    assert t.kv_bytes_per_token(info(attention_interval=4)) == t.kv_bytes_per_token(info()) // 4


def test_threads_are_the_performance_cores():
    assert t.pick_threads(host(cpu={"logical": 32, "physical": 24, "performance": 8, "efficiency": 16}), R) == 8


def test_too_few_performance_cores_means_all_physical_cores():
    assert t.pick_threads(host(), R) == 10
    assert "physical" in t.decide(host(), info())["why"]["threads"]


def test_threads_without_core_types_are_all_cores():
    h = host(cpu={"model": "x", "logical": 8, "physical": 4, "performance": 4, "efficiency": 0})
    assert t.pick_threads(h, R) == 4


def test_integrated_gpu_is_not_offloaded_to():
    assert t.pick_gpu(host(), info(), 20.0, R)[0] == 0.0


def test_discrete_gpu_that_fits_takes_everything():
    g = {"name": "RTX", "vendor": "nvidia", "vram_gb": 24.0, "free_gb": 24.0, "shared": False}
    assert t.pick_gpu(host(gpus=[g]), info(), 10.0, R)[0] == 1.0


def test_discrete_gpu_that_does_not_fit_takes_a_share():
    g = {"name": "RTX", "vendor": "nvidia", "vram_gb": 9.0, "free_gb": 9.0, "shared": False}
    assert t.pick_gpu(host(gpus=[g]), info(), 16.0, R)[0] == 0.5


def test_tiny_vram_is_not_worth_it():
    g = {"name": "old", "vendor": "nvidia", "vram_gb": 1.0, "free_gb": 1.0, "shared": False}
    assert t.pick_gpu(host(gpus=[g]), info(), 4.0, R)[0] == 0.0


def test_kv_cache_is_quantized_only_when_ram_is_tight():
    assert t.pick_kv_type(host(ram_gb=64.0), 20.0, 4.0, R)[0] == "f16"
    assert t.pick_kv_type(host(ram_gb=32.0), 20.0, 4.0, R)[0] == "q8_0"


def test_mtp_only_when_the_file_has_it_and_ram_is_left():
    assert t.decide(host(), info(mtp_tensors=3))["settings"]["mtp"] is True
    assert t.decide(host(), info(mtp_tensors=0))["settings"]["mtp"] is False
    assert t.decide(host(ram_free_gb=21.0), info(mtp_tensors=3))["settings"]["mtp"] is False


def test_warning_when_the_weights_exceed_free_ram():
    assert t.decide(host(ram_free_gb=8.0), info())["warnings"]
    assert not t.decide(host(), info())["warnings"]


def test_flash_attention_follows_the_rule_data():
    assert t.decide(host(), info())["settings"]["flash_attention"] is True
    assert t.decide(host(), info(), rules=dict(R, flash_attention=False))["settings"]["flash_attention"] is False


# ---- host readers ---------------------------------------------------------------------------------------------------

def test_cpu_list():
    assert t.cpu_list("0-3,8,10-11") == 7 and t.cpu_list("") == 0


def test_parse_lscpu():
    d = t.parse_lscpu("CPU(s):  12\nModel name:  i7\nCore(s) per socket:  10\nSocket(s):  1\n")
    assert d == {"model": "i7", "logical": 12, "physical": 10}


def test_windows_efficiency_classes():
    rec = lambda c: struct.pack("<IIBB", 0, 12, 0, c) + b"\0\0"      # noqa: E731 - 12-byte records
    cls = t.parse_efficiency_classes(rec(1) * 2 + rec(0) * 8)
    assert cls == {1: 2, 0: 8}


def test_nvidia_smi_and_drm_and_windows_video():
    g = t.parse_nvidia_smi("NVIDIA RTX 4090, 24564, 23000\n")
    assert g[0]["vram_gb"] == 24.0 and not g[0]["shared"]
    d = t.parse_drm([("0x8086", "card0", None), ("0x10de", "card1", 8 * 2 ** 30)])
    assert d[0]["shared"] and not d[1]["shared"] and d[1]["vram_gb"] == 8.0
    w = t.parse_win_video('[{"Name":"Intel(R) Iris(R) Xe","VramBytes":0},{"Name":"NVIDIA GeForce","VramBytes":6442450944}]')
    assert w[0]["shared"] and w[1]["vram_gb"] == 6.0


# ---- lms: flags are read from --help, never guessed ----------------------------------------------------------------------

HELP = "Options:\n  --gpu <v>\n  --context-length <n>\n  --ttl <s>\n  -y, --yes\n"


def test_only_flags_the_help_prints_are_passed():
    s = t.decide(host(), info(mtp_tensors=2))["settings"]
    argv, skipped = t.build_load("m/k", s, HELP, R)
    assert argv[:2] == ["m/k", "-y"] and "--context-length" in argv and "--gpu" in argv and "--ttl" in argv
    assert "--cpu-threads" not in argv and "threads" in skipped and "mtp" in skipped


def test_mtp_uses_the_flag_current_lms_prints():
    s = t.decide(host(), info(mtp_tensors=2))["settings"]
    help_text = HELP + "  --speculative-draft-mtp\n  --no-speculative-draft-mtp\n  --speculative-draft-model <m>\n"
    argv, skipped = t.build_load("m/k", s, help_text, R)
    assert argv[argv.index("--speculative-draft-mtp"):] == ["--speculative-draft-mtp"] and "mtp" not in skipped


def test_a_flag_name_inside_another_flag_is_not_a_match():
    assert t.supported_flag("--gpu-offload x", ["--gpu"]) is None
    assert t.supported_flag("  --gpu <v>", ["--gpu"]) == "--gpu"


def fake_lms(tmp_path, loaded=True, preloaded=False):
    """ps lists the model once a load ran (state file), or from the start when preloaded."""
    p = tmp_path / "lms"
    st = tmp_path / "state"
    if preloaded:
        st.write_text("x")
    p.write_text(f"""#!/bin/sh
case "$1" in
 load) if [ "$2" = "--help" ]; then printf '{HELP.replace(chr(10), "\\n")}'; else echo loaded >> "{tmp_path}/loads"; {'touch "' + str(st) + '"' if loaded else ':'}; fi;;
 ps) if [ -e "{st}" ]; then echo "IDENTIFIER m/k"; else echo none; fi;;
esac
""")
    p.chmod(0o755)
    return str(p)


@pytest.mark.skipif(not hasattr(__import__("os"), "fork"), reason="shell stub")
def test_apply_verifies_with_lms_ps(tmp_path):
    s = t.decide(host(), info())["settings"]
    ok, lines = t.apply("m/k", s, R, lms=fake_lms(tmp_path), sdk=lambda *a: (None, 'off in test'))
    assert ok and any("VERIFIED" in x for x in lines) and any("NOT PASSED" in x for x in lines)
    (tmp_path / "b").mkdir()
    ok, lines = t.apply("m/k", s, R, lms=fake_lms(tmp_path / "b", loaded=False), sdk=lambda *a: (None, 'off in test'))
    assert not ok and any("NOT VERIFIED" in x for x in lines)


@pytest.mark.skipif(not hasattr(__import__("os"), "fork"), reason="shell stub")
def test_a_model_already_loaded_is_never_loaded_twice(tmp_path):
    s = t.decide(host(), info())["settings"]
    ok, lines = t.apply("m/k", s, R, lms=fake_lms(tmp_path, preloaded=True), sdk=lambda *a: (None, 'off in test'))
    assert ok and any("ALREADY LOADED" in x for x in lines) and not (tmp_path / "loads").exists()


def test_apply_without_lms_says_so(monkeypatch):
    monkeypatch.setattr(t, "find_lms", lambda: None)
    monkeypatch.setattr(t, "find_llama_server", lambda: None)
    ok, lines = t.apply("m/k", {}, R)
    assert not ok and "lms" in lines[0]


def test_settings_without_a_flag_become_the_model_default_and_never_overwrite_one(tmp_path):
    s = dict(t.decide(host(), info())["settings"], kv_cache="q8_0")
    assert t.save_default("pub/repo/m-Q4", s, R, None) is None
    assert t.save_default("pub/repo/m-Q4", s, R, tmp_path).startswith("SAVED")
    p = tmp_path / ".internal" / "user-concrete-model-default-config" / "pub" / "repo" / "m-Q4.gguf.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    load = {f["key"]: f["value"] for f in d["load"]["fields"]}
    assert load["llm.load.llama.cpuThreadPoolSize"] == s["threads"] == d["operation"]["fields"][0]["value"]
    assert load["llm.load.llama.kCacheQuantizationType"]["value"] == "q8_0"
    assert load["llm.load.llama.evalBatchSize"] == R["batch"]["eval"]
    p.write_text("owner", encoding="utf-8")
    assert t.save_default("pub/repo/m-Q4", s, R, tmp_path).startswith("KEPT") and p.read_text(encoding="utf-8") == "owner"


def test_a_kept_default_says_which_values_differ(tmp_path):
    s = dict(t.decide(host(), info())["settings"], kv_cache="f16")
    assert t.save_default("pub/repo/m", s, R, tmp_path).startswith("SAVED")
    assert "NOT APPLIED" not in t.save_default("pub/repo/m", s, R, tmp_path)
    other = dict(s, threads=s["threads"] + 8)
    line = t.save_default("pub/repo/m", other, R, tmp_path)
    assert f"cpuThreads {s['threads']} (tuner: {other['threads']})" in line
    p = tmp_path / ".internal" / "user-concrete-model-default-config" / "pub" / "repo" / "m.gguf.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    d["load"]["fields"].append({"key": "llm.load.llama.kCacheQuantizationType", "value": {"checked": True, "value": "q8_0"}})
    p.write_text(json.dumps(d), encoding="utf-8")
    assert "kCacheQuantizationType q8_0 (tuner: f16)" in t.save_default("pub/repo/m", s, R, tmp_path)
    d["load"]["fields"].append({"key": "llm.load.numExperts", "value": 21})
    p.write_text(json.dumps(d), encoding="utf-8")
    assert "numExperts 21 (the model's native: 8" in t.save_default("pub/repo/m", dict(s, experts_used=8), R, tmp_path)
    assert "numExperts" not in t.save_default("pub/repo/m", dict(s, experts_used=21), R, tmp_path)


def test_the_default_serves_one_request_and_locks_memory_only_when_the_model_fits():
    for free, fits in ((50.0, True), (10.0, False)):
        s = t.decide(host(ram_free_gb=free), info())["settings"]
        load = {f["key"]: f["value"] for f in t.default_fields(s, R)["load"]["fields"]}
        assert load["llm.load.numParallelSessions"] == 1 and load["llm.load.llama.tryMmap"] is True
        assert load["llm.load.llama.keepModelInMemory"] is fits and load["llm.load.offloadKVCacheToGpu"] is False


def test_lms_is_given_its_own_model_key_not_the_file_path():
    ls = json.dumps([{"modelKey": "qwen-x", "path": "pub/Repo/Qwen-Q4.gguf"}, {"modelKey": "other", "path": "pub/o/o.gguf"}])
    assert t.lms_name(ls, "pub/repo/Qwen-Q4") == "qwen-x"
    assert t.lms_name(ls, "pub/repo/Missing") == "pub/repo/Missing"
    assert t.lms_name("", "m/k") == "m/k" and t.lms_name("not json", "m/k") == "m/k"


def test_a_virtual_model_is_found_through_its_manifest(tmp_path):
    d = tmp_path / "hub" / "models" / "maker" / "mini"
    d.mkdir(parents=True)
    (d / "model.yaml").write_text("model: maker/mini\nbase:\n  - key: pub/mini-gguf\n    sources: []\n", encoding="utf-8")
    ls = json.dumps([{"modelKey": "maker/mini", "path": "maker/mini"}])
    assert t.lms_name(ls, "pub/Mini-GGUF/Mini-Q4", tmp_path) == "maker/mini"
    assert t.lms_name(ls, "pub/Other-GGUF/x", tmp_path) == "pub/Other-GGUF/x"


# ---- runs --------------------------------------------------------------------------------------------------------------------

def test_runs_are_recorded_and_reported(tmp_path):
    p = tmp_path / "r.jsonl"
    t.record_run("m", 315.0, 9.6, 16000, p)
    t.record_run("m", 9.2, 7.7, None, p)
    rep = t.report_runs(t.read_runs(p))
    assert rep["m"]["runs"] == 2 and rep["m"]["first_word_s_best"] == 9.2 and rep["m"]["first_word_s_last"] == 9.2
    with pytest.raises(ValueError):
        t.record_run("m", -1, 1, None, p)


def test_resolve_model_needs_exactly_one_match(tmp_path):
    d = tmp_path / "pub" / "repo"
    d.mkdir(parents=True)
    (d / "Qwen-Q4.gguf").write_bytes(b"x")
    (d / "mmproj-Qwen.gguf").write_bytes(b"x")
    f, key = t.resolve_model("qwen", [tmp_path])
    assert f.name == "Qwen-Q4.gguf" and key == "pub/repo/Qwen-Q4"
    with pytest.raises(ValueError):
        t.resolve_model("nothing", [tmp_path])


def test_command_end_to_end_on_a_synthetic_gguf(tmp_path, capsys, monkeypatch):
    from tests.test_models_gguf import moe_file
    f = tmp_path / "m.gguf"
    f.write_bytes(moe_file())
    monkeypatch.setattr(t, "probe_host", lambda: host())
    assert t.main(["tune", str(f), "--json"]) == 0
    out = json.loads(capsys.readouterr().out.split("NEXT:")[0])
    assert out["settings"]["context"] == 32768 and out["settings"]["threads"] == 10 and out["applied"] is False


def test_a_gpu_that_shares_system_ram_is_not_offloaded_to_whatever_it_reports():
    g = {"name": "APU", "vendor": "amd", "vram_gb": 8.0, "free_gb": None, "shared": True}
    assert t.pick_gpu(host(gpus=[g]), info(), 4.0, R)[0] == 0.0


def test_battery_is_warned_about_and_mains_is_not():
    assert any("battery" in w for w in t.decide(dict(host(), on_battery=True), info())["warnings"])
    assert not any("battery" in w for w in t.decide(dict(host(), on_battery=False), info())["warnings"])


# ---- what a benchmark found goes before the rules ------------------------------------------------------------------------

GEMMA = "lmstudio-community/gemma-4-26B-A4B-it-GGUF/gemma-4-26B-A4B-it-Q4_K_M"


def test_a_measured_model_gets_the_measured_settings():
    p = t.decide(host(), info(mtp_tensors=3), name=GEMMA)
    s = p["settings"]
    assert (s["gpu"], s["threads"], s["mtp"]) == (0.78, 10, False) and "11.1 tokens/s" in p["why"]["gpu"]
    load = {f["key"]: f["value"] for f in t.default_fields(s, R)["load"]["fields"]}
    assert load["llm.load.llama.physicalBatchSize"] == 128 and load["llm.load.offloadKVCacheToGpu"] is True
    assert s["expected_ram_gb"] >= 28                    # an integrated GPU's share is system RAM


def test_another_model_or_another_machine_keeps_the_rules():
    assert t.decide(host(), info(), name="pub/repo/other")["settings"]["gpu"] == 0
    other = host(gpus=[{"name": "UHD", "vendor": "intel", "vram_gb": 0.0, "free_gb": None, "shared": True}])
    assert t.decide(other, info(), name=GEMMA)["settings"]["gpu"] == 0
    cores = host(cpu={"model": "x", "logical": 12, "physical": 8, "performance": 4, "efficiency": 4})
    assert t.decide(cores, info(), name=GEMMA)["settings"]["gpu"] == 0


def test_the_measured_gpu_share_needs_free_ram_and_a_context_near_the_measured_one():
    p = t.decide(host(ram_free_gb=42.9), info(), name=GEMMA)
    assert p["settings"]["gpu"] == 0 and p["settings"]["threads"] == 10 and "43 GB free" in p["why"]["gpu"]
    assert t.decide(host(ram_free_gb=43.0), info(), name=GEMMA)["settings"]["gpu"] == 0.78
    p = t.decide(host(), info(tensor_bytes=2 ** 30), wanted_ctx=65536, name=GEMMA)
    assert p["settings"]["context"] == 65536 and p["settings"]["gpu"] == 0 and "not used above" in p["why"]["gpu"]


def test_a_model_that_was_faster_without_the_gpu_stays_without_it():
    p = t.decide(host(), info(), name="x/LFM2.5-24B-A2B-QAD-Q2_K_L")
    assert p["settings"]["gpu"] == 0 and p["settings"]["threads"] == 8 and "slower" in p["why"]["gpu"]


def test_heads_listed_per_layer_count_only_the_layers_whose_cache_grows():
    """Gemma 4 and LFM2.5 list them: counted as every head of every layer, a 32k context was cut to 7k and 21k."""
    from fieldkit.lifecycle import gguf
    a = "x.attention."
    assert gguf.kv_heads_total({a + "head_count_kv": [8, 8, 2], a + "sliding_window_pattern": [True, True, False]}, "x") == 2
    assert gguf.kv_heads_total({a + "head_count_kv": [0, 0, 8, 0]}, "x") == 8
    assert gguf.kv_heads_total({a + "head_count_kv": 4}, "x") is None
    assert t.kv_bytes_per_token(info(kv_heads_total=10, key_length=512)) == 2 * 10 * 512 * 2


def test_every_chosen_setting_travels_as_a_load_field():
    s = dict(t.decide(host(), info())["settings"], kv_cache="q8_0", batch={"eval": 512, "physical": 128})
    got = {f["key"]: f["value"] for f in t.sdk_fields(s, R)}
    assert got["llm.load.llama.cpuThreadPoolSize"] == s["threads"]
    assert got["llm.load.llama.evalBatchSize"] == 512 and got["llm.load.llama.physicalBatchSize"] == 128
    assert got["llm.load.llama.kCacheQuantizationType"] == {"checked": True, "value": "q8_0"}
    assert got["llm.load.contextLength"] == s["context"]


def test_a_setting_lm_studio_did_not_take_is_named():
    fields = [{"key": "llm.load.llama.cpuThreadPoolSize", "value": 10}, {"key": "llm.load.contextLength", "value": 4096}]
    assert t.effective_gaps(fields, {"llm.load.llama.cpuThreadPoolSize": 10, "llm.load.contextLength": 4096}) == []
    gaps = t.effective_gaps(fields, {"llm.load.llama.cpuThreadPoolSize": 4})
    assert gaps == ["cpuThreadPoolSize asked 10, loaded 4", "contextLength asked 4096, loaded not reported"]


@pytest.mark.parametrize("matches_request", [True, False])
def test_sdk_reports_gpu_flash_attention_and_mtp_readback(matches_request):
    settings = dict(t.decide(host(), info(mtp_tensors=2))["settings"], gpu=0.5, flash_attention=True)
    gpu = "llm.load.llama.acceleration.offloadRatio"
    flash = "llm.load.llama.flashAttention"
    mtp = "llm.load.speculativeDecoding.draftMtp"
    loaded = False

    def sdk(_identifier, _key, fields, _ttl):
        nonlocal loaded
        loaded = True
        requested = {f["key"]: f["value"] for f in fields}
        assert (requested[gpu], requested[flash], requested[mtp]) == (0.5, True, True)
        if not matches_request:
            requested.update({gpu: "off", flash: False})
            requested.pop(mtp)
        return requested, None

    def run(argv):
        return "m/k" if loaded and argv[1] == "ps" else ""

    ok, lines = t.apply("m/k", settings, R, lms="fake-lms", run=run, sdk=sdk)
    assert ok is matches_request
    if not matches_request:
        assert any("offloadRatio asked 0.5, loaded off" in line and
                   "flashAttention asked True, loaded False" in line and
                   "draftMtp asked True, loaded not reported" in line for line in lines)


@pytest.mark.skipif(not hasattr(__import__("os"), "fork"), reason="shell stub")
def test_sdk_load_is_verified_against_what_was_asked_and_lms_ps(tmp_path):
    s = t.decide(host(), info())["settings"]
    asked = {f["key"]: f["value"] for f in t.sdk_fields(s, R)}
    ok, lines = t.apply("m/k", s, R, lms=fake_lms(tmp_path, preloaded=False), sdk=lambda *a: (asked, None))
    assert not ok and any("NOT VERIFIED  lms ps" in x for x in lines)          # nothing loaded in the stub
    assert not (tmp_path / "loads").exists()                                      # lms load was not the path
    (tmp_path / "b").mkdir()
    lms = fake_lms(tmp_path / "b")
    def loads(path, got):                                                         # the SDK load puts the model in `lms ps`
        def sdk(*a):
            (path / "state").write_text("x")
            return got, None
        return sdk
    ok, lines = t.apply("m/k", s, R, lms=lms, sdk=loads(tmp_path / "b", asked))
    assert ok and any("SDK LOAD" in x for x in lines)
    # preloaded would short-circuit, so a wrong thread count is checked on a fresh stub
    (tmp_path / "c").mkdir()
    lms = fake_lms(tmp_path / "c")
    wrong = dict(asked, **{"llm.load.llama.cpuThreadPoolSize": asked["llm.load.llama.cpuThreadPoolSize"] + 1})
    ok, lines = t.apply("m/k", s, R, lms=lms, sdk=loads(tmp_path / "c", wrong))
    assert not ok and any(x.startswith("NOT APPLIED") and "cpuThreadPoolSize" in x for x in lines)


def test_launch_tunes_a_local_model_and_skips_cloud(tmp_path, monkeypatch):
    monkeypatch.delenv("FIELDKIT_NO_AUTOTUNE", raising=False)
    f = tmp_path / "m" / "q.gguf"
    f.parent.mkdir()
    f.write_bytes(b"x")
    calls = []
    from fieldkit.lifecycle import gguf
    monkeypatch.setattr(gguf, "LocalSource", lambda p: type("S", (), {"close": lambda self: None})())
    monkeypatch.setattr(gguf, "parse", lambda s: {})
    monkeypatch.setattr(gguf, "analyze", lambda h: info())
    r = t.prepare_for_launch("q", dirs=[tmp_path], probe=lambda: host(),
                             do_apply=lambda k, s: (calls.append(k) or (True, ["ok"])))
    assert r["tuned"] and calls == ["m/q"]
    assert not t.prepare_for_launch("claude-sonnet-5-5", dirs=[tmp_path])["tuned"]
    assert not t.prepare_for_launch("")["tuned"]


def test_agent_run_gorilla_opencode_tunes_before_start(tmp_path, monkeypatch):
    from fieldkit.autopilot import run as ap_run
    from fieldkit.lifecycle import models
    from fieldkit.core import contain
    seen = []
    monkeypatch.setattr(models, "validate_agent_choice", lambda **kw: {
        "ok": True, "agent": "gorilla-opencode", "model": "qwen-local", "thinking": "low"})
    monkeypatch.setattr(ap_run, "agent_exe", lambda a: "gorilla-opencode")
    monkeypatch.setattr(t, "prepare_for_launch", lambda m, *a, **k: seen.append(("tune", m)))
    out = type("O", (), {"rc": 0, "timed_out": False, "out": "", "err": ""})()
    monkeypatch.setattr(contain, "run", lambda *a, **k: (seen.append(("run",)) or out))
    r = ap_run.agent_run("gorilla-opencode", "x", cwd=str(tmp_path), model="qwen-local", thinking="low")
    assert r["ok"] and seen == [("tune", "qwen-local"), ("run",)]


def test_llama_server_fallback_argv():
    s = {"context": 8192, "threads": 6, "gpu": 0, "flash_attention": True, "kv_cache": "q8_0", "mtp": False}
    a = t.build_llama_server("m.gguf", s)
    assert a[:2] == ["-m", "m.gguf"] and "-fa" in a and a[a.index("-ngl") + 1] == "0"
    assert a[a.index("--cache-type-k") + 1] == "q8_0"
    s.update(gpu=1.0, kv_cache="f16", flash_attention=False)
    b = t.build_llama_server("m.gguf", s)
    assert b[b.index("-ngl") + 1] == "999" and "--cache-type-k" not in b and "-fa" not in b


def test_fallback_uses_the_resolved_model_and_its_layer_count(tmp_path, monkeypatch):
    model = tmp_path / "model with spaces.gguf"
    server = str(tmp_path / "llama server")
    monkeypatch.setattr(t, "find_lms", lambda: None)
    monkeypatch.setattr(t, "find_llama_server", lambda: server)
    settings = dict(t.decide(host(), info(layers=40, mtp_tensors=2))["settings"], gpu=0.35)
    ok, lines = t.apply("m/k", settings, R, gguf_path=model)
    assert not ok and "NOT STARTED" in lines[0]
    assert server in lines[1] and str(model) in lines[1]
    assert "-ngl 14" in lines[1] and "-fa on" in lines[1] and "--spec-type draft-mtp" in lines[1]
    with pytest.raises(ValueError, match="layer count"):
        t.build_llama_server(model, dict(settings, layers=0))


# ---- plan_checks: one check each for GPU layers, flash attention, MTP/draft, the lms -> llama-server fallback ----

def _s(**kw):
    s = {"context": 8192, "threads": 6, "gpu": 0.0, "layers": 40, "kv_cache": "f16", "flash_attention": True, "mtp": False,
         "fits_ram": True}
    s.update(kw)
    return s

def _res(checks):
    return {c["check"]: c for c in checks}

DGPU = [{"name": "RTX", "vendor": "nvidia", "vram_gb": 8.0, "free_gb": 8.0, "shared": False}]

def test_check_gpu_layers_refuses_offload_without_a_discrete_gpu():
    assert not _res(t.plan_checks(host(), info(), _s(gpu=1.0), "lms"))["gpu_layers"]["ok"]
    assert _res(t.plan_checks(host(gpus=DGPU), info(), _s(gpu=1.0), "lms"))["gpu_layers"]["ok"]
    assert _res(t.plan_checks(host(), info(), _s(gpu=0.0), "lms"))["gpu_layers"]["ok"]

def test_check_gpu_layers_partial_offload_needs_a_layer_count():
    bad = t.plan_checks(host(gpus=DGPU), info(), _s(gpu=0.5, layers=0), "lms")
    assert not _res(bad)["gpu_layers"]["ok"] and "layer count" in _res(bad)["gpu_layers"]["detail"]
    assert "20 layers" in _res(t.plan_checks(host(gpus=DGPU), info(), _s(gpu=0.5), "lms"))["gpu_layers"]["detail"]

def test_check_flash_attention_is_needed_for_a_quantized_kv_cache():
    assert not _res(t.plan_checks(host(), info(), _s(kv_cache="q8_0", flash_attention=False), "lms"))["flash_attention"]["ok"]
    assert _res(t.plan_checks(host(), info(), _s(kv_cache="q8_0"), "lms"))["flash_attention"]["ok"]
    assert _res(t.plan_checks(host(), info(), _s(flash_attention=False), "lms"))["flash_attention"]["ok"]

def test_check_mtp_needs_tensors_in_the_file_and_ram():
    assert not _res(t.plan_checks(host(), info(mtp_tensors=0), _s(mtp=True), "lms"))["mtp_draft"]["ok"]
    assert not _res(t.plan_checks(host(), info(mtp_tensors=2), _s(mtp=True, fits_ram=False), "lms"))["mtp_draft"]["ok"]
    assert _res(t.plan_checks(host(), info(mtp_tensors=2), _s(mtp=True), "lms"))["mtp_draft"]["ok"]
    assert _res(t.plan_checks(host(), info(), _s(mtp=False), "lms"))["mtp_draft"]["ok"]

def test_check_runner_falls_back_from_lms_to_llama_server():
    assert "lms at" in _res(t.plan_checks(host(), info(), _s(), "lms", "llama-server"))["runner"]["detail"]
    fb = _res(t.plan_checks(host(), info(), _s(), None, "/x/llama-server"))["runner"]
    assert fb["ok"] and "falls back to llama-server" in fb["detail"]
    assert not _res(t.plan_checks(host(), info(), _s(), None, None))["runner"]["ok"]
