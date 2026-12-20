"""G15.25 stage 2: a seeded secret and a failed job never reach the training file."""
import json

from fieldkit.tinymodel import dataset


def _brief(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return str(p)


def test_only_done_and_clean_jobs_are_kept(tmp_path):
    secret = "ghp_" + "A" * 36
    tasks = {
        "T1": {"id": "T1", "status": "done", "brief": _brief(tmp_path, "a.md", "Find the tool for disk size"),
               "note": "fk size find", "pr": "https://example.com/pr/1"},
        "T2": {"id": "T2", "status": "failed", "brief": _brief(tmp_path, "b.md", "Do a thing"), "note": "broke"},
        "T3": {"id": "T3", "status": "done", "brief": _brief(tmp_path, "c.md", "token " + secret), "note": "ok"},
        "T4": {"id": "T4", "status": "started", "brief": _brief(tmp_path, "d.md", "running"), "note": ""},
    }
    pairs, counts = dataset.build(tasks)
    assert [p["source"] for p in pairs] == ["job:T1"]
    assert counts == {"jobs": 4, "not_done": 2, "private": 1, "kept": 1}
    out = dataset.write(pairs, tmp_path / "train.jsonl")
    body = out.read_text(encoding="utf-8")
    assert secret not in body and "broke" not in body
    assert json.loads(body.splitlines()[0])["answer"].startswith("fk size find")


def test_bad_verb_is_usage():
    assert dataset.cli(["nope"]) == 2
