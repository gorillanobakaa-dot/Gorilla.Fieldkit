"""fieldkit models bench publish: the winners of finished runs as named LM Studio preset files. No LM Studio, no model."""
import json

from fieldkit.lifecycle import models
from fieldkit.lifecycle.lmbench import publish as pb


def _trial(d, n, mode, tps, low, unloaded=True, ram_trip=False, status="ok"):
    (d / f"trial{n}-{mode}.json").write_text(json.dumps({
        "trial": n, "mode": mode, "status": status, "unloaded": unloaded, "ram_trip": ram_trip, "min_gib": low,
        "runs": [{"stats": {"tokens_per_second": tps}}] * 2}), encoding="utf-8")


def chat_run(tmp_path, rows, gorilla=(), name="chat", **trial):
    """rows: [(trial, direct tokens/s, lowest free RAM)]; gorilla: [(trial, tokens/s, lowest free RAM)]."""
    d = tmp_path / name
    d.mkdir()
    (d / "plan.json").write_text(json.dumps({
        "environment": {"model": {"key": "gemma-4-26b-a4b-it", "quantization": {"name": "Q4_K_M"}}},
        "trials": [n for n, _, _ in rows], "allow_reasoning": False}), encoding="utf-8")
    for n, tps, low in rows:
        _trial(d, n, "direct", tps, low, **trial)
        (d / f"trial{n}.preset.json").write_text(json.dumps({"trial": n}), encoding="utf-8")
    for n, tps, low in gorilla:
        _trial(d, n, "gorilla", tps, low)
    (d / "summary.json").write_text("[]", encoding="utf-8")
    (d / "events.jsonl").write_text('{"event": "trial_finished"}\n', encoding="utf-8")
    return d


def embed_run(tmp_path):
    d = tmp_path / "embed"
    d.mkdir()
    (d / "plan.json").write_text(json.dumps({"model": {"key": "text-embedding-nomic-embed-text-v1.5",
                                                       "quantization": {"name": "Q4_K_M"}}}), encoding="utf-8")
    (d / "summary.json").write_text(json.dumps([{"profile": "cpu", "status": "ok", "unloaded": True, "ram_trip": False,
                                                 "load_arguments": ["--gpu", "off"], "median_inputs_per_second": 26.95,
                                                 "median_input_tokens_per_second": None}]), encoding="utf-8")
    return d


def test_the_file_name_carries_both_speeds_or_one():
    assert pb.preset_filename({"folder": "M Q - L15 - 11.06 tps LM Studio - 9.94 tps Gorilla", "preset_kind": "lm-studio-llm"}) \
        == "M Q - L15 - LM11.06-GO9.94 tps.preset.json"
    assert pb.preset_filename({"folder": "M Q - L15 - 3.02 tps LM Studio", "preset_kind": "lm-studio-llm"}) \
        == "M Q - L15 - LM3.02 tps.preset.json"
    assert pb.preset_filename({"folder": "E Q - L15 - 26.95 texts per second", "preset_kind": "lms-embedding-load"}) \
        == "E Q - L15 - 26.95 texts per second - CLI.json"


def test_among_equal_speeds_the_setting_that_leaves_more_ram_wins(tmp_path):
    out = tmp_path / "out"
    lines = pb.publish([chat_run(tmp_path, [(1, 10.0, 20), (2, 10.2, 30), (3, 12.0, 10)])], out, "L15")
    assert lines == [f"PUBLISHED  {out / 'Gemma 4 26B A4B IT Q4_K_M - L15 - 12.00 tps LM Studio' / 'Gemma 4 26B A4B IT Q4_K_M - L15 - LM12.00 tps.preset.json'}"]
    lines = pb.publish([chat_run(tmp_path, [(1, 11.9, 20), (3, 12.0, 10)], name="close")], tmp_path / "out2", "L15")
    assert "11.90 tps LM Studio" in lines[0]                       # 0.1 tok/s slower but 10 GiB more free RAM


def test_the_gorilla_speed_decides_when_it_was_measured(tmp_path):
    run = chat_run(tmp_path, [(1, 12.0, 20), (2, 11.0, 20)], gorilla=[(1, 8.0, 20), (2, 9.5, 20)])
    pb.publish([run], tmp_path / "o", "L15")
    index = json.loads((tmp_path / "o" / "lm-studio-winning-presets.json").read_text(encoding="utf-8"))
    entry = next(iter(index.values()))
    assert entry["preset"].endswith("LM11.00-GO9.50 tps.preset.json")
    evidence = json.loads((tmp_path / "o" / entry["evidence"]).read_text(encoding="utf-8"))
    assert evidence["selection"]["trial"] == 2 and evidence["events"] == [{"event": "trial_finished"}]


def test_a_run_with_an_unconfirmed_unload_is_not_published(tmp_path):
    out = tmp_path / "out"
    lines = pb.publish([chat_run(tmp_path, [(1, 10.0, 20)], unloaded=False)], out, "L15")
    assert lines[0].startswith("NOT PUBLISHED  chat:") and "unload" in lines[0] and not out.exists()


def test_a_run_with_a_missing_setting_is_not_published(tmp_path):
    run = chat_run(tmp_path, [(1, 10.0, 20)])
    plan = json.loads((run / "plan.json").read_text(encoding="utf-8"))
    (run / "plan.json").write_text(json.dumps(dict(plan, trials=[1, 2])), encoding="utf-8")
    assert pb.publish([run], tmp_path / "out", "L15")[0].startswith("NOT PUBLISHED")


def test_an_existing_preset_is_never_written_over(tmp_path):
    out, run = tmp_path / "out", chat_run(tmp_path, [(1, 10.0, 20)])
    assert pb.publish([run], out, "L15")[0].startswith("PUBLISHED")
    preset = next(out.rglob("*.preset.json"))
    preset.write_text("mine", encoding="utf-8")
    assert "never written over" in pb.publish([run], out, "L15")[0]
    assert preset.read_text(encoding="utf-8") == "mine"


def test_an_embedding_run_gets_a_cli_file(tmp_path):
    out = tmp_path / "out"
    assert pb.publish([embed_run(tmp_path)], out, "L15")[0].endswith(
        "Nomic Embed Text v1.5 Q4_K_M - L15 - 26.95 texts per second - CLI.json")
    assert "Nomic Embed Text v1.5" in (out / "lm-studio-winning-presets.md").read_text(encoding="utf-8")


def test_a_computer_name_that_is_a_path_is_refused(tmp_path):
    try:
        pb.publish([], tmp_path, "..\\x")
    except pb.Refused:
        return
    raise AssertionError("a path as the computer name must be refused")


def test_the_command(tmp_path, capsys):
    run = chat_run(tmp_path, [(1, 10.0, 20)])
    assert models.main(["bench", "publish", str(run)]) == 2              # --to is needed
    assert models.main(["bench", "publish", str(run), "--to", str(tmp_path / "o"), "--computer", "L15"]) == 0
    assert "PUBLISHED" in capsys.readouterr().out
    assert models.main(["bench", "publish", str(run), "--to", str(tmp_path / "o"), "--computer", "L15"]) == 1
