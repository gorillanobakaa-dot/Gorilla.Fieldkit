"""Row G13.5: Take Ownership with a person, with a pre-approved helper, and with nobody (queue). Mutation plan:
tests/ownership_helper_mutations.yaml."""
import json

import pytest

from fieldkit.desk import ownership, ownership_helper as h

ENTRIES = [{"path": "D:\\work", "drive": False}, {"path": "E:\\", "drive": True}]


def test_sudoers_rule_allows_only_the_pinned_runner():
    d = "a" * 64
    line = h.sudoers_rule("alice", d, python="/usr/bin/python3")
    assert line == f"alice ALL=(root) NOPASSWD: /usr/bin/python3 -I -m fieldkit ownership run-queue --pin {d}\n"
    for bad in (("a b", d), ("alice", "xyz"), ("alice\nroot", d)):
        with pytest.raises(ValueError):
            h.sudoers_rule(*bad, python="/usr/bin/python3")
    with pytest.raises(ValueError):
        h.sudoers_rule("alice", d, python="/tmp/py, /bin/sh")


def test_allow_list_is_narrow():
    assert h.allowed("D:\\work\\a\\b.txt", ENTRIES)
    assert not h.allowed("D:\\other\\b.txt", ENTRIES)
    assert not h.allowed("D:\\workshop", ENTRIES)
    assert h.allowed("E:\\", ENTRIES, drive=True)
    assert not h.allowed("D:\\", ENTRIES, drive=True)
    assert not h.allowed("E:\\x", ENTRIES)


def test_changed_allow_list_is_refused(tmp_path):
    f = tmp_path / "allow.json"
    digest = h.write_allow(["D:\\work"], allow=f)
    assert h.load_allow(f, digest) == [{"path": "D:\\work", "drive": False}]
    f.write_text(json.dumps({"entries": [{"path": "C:\\", "drive": False}]}), encoding="utf-8")
    with pytest.raises(ValueError):
        h.load_allow(f, digest)


def test_no_helper_no_person_queues_once_and_never_prompts(tmp_path):
    route, text = h.request("D:\\work\\a", folder=tmp_path, can_prompt=False, installed=False)
    assert route == "queued" and "queued" in text
    route2, text2 = h.request("D:\\work\\b", folder=tmp_path, can_prompt=False, installed=False)
    assert route2 == "queued" and text2 == "Queued: D:\\work\\b."
    assert [i["path"] for i in h.pending(tmp_path)] == ["D:\\work\\a", "D:\\work\\b"]


def test_person_present_without_helper_gets_the_prompt(tmp_path):
    assert h.request("D:\\x", folder=tmp_path, can_prompt=True, installed=False)[0] == "prompt"
    assert h.pending(tmp_path) == []


def test_helper_takes_listed_path_without_prompt(tmp_path):
    fired = []
    route, _ = h.request("D:\\work\\a", folder=tmp_path, can_prompt=False, installed=True,
                         entries=ENTRIES, fire=lambda: fired.append(1))
    assert route == "helper" and fired and len(h.pending(tmp_path)) == 1


def test_helper_installed_but_path_not_listed_falls_back(tmp_path):
    route, _ = h.request("D:\\other", folder=tmp_path, can_prompt=False, installed=True, entries=ENTRIES)
    assert route == "queued"


def test_drain_runs_only_allowed_and_keeps_failures(tmp_path):
    allow = tmp_path / "allow.json"
    digest = h.write_allow(["D:\\work"], allow=allow)
    for p in ("D:\\work\\ok", "C:\\Windows\\evil", "D:\\work\\bad"):
        h.queue_request(p, folder=tmp_path)

    def take(path, **kw):
        if path.endswith("bad"):
            raise OSError("nope")
        return "ok"

    done, refused = h.drain(take, allow=allow, pinned=digest, folder=tmp_path)
    assert [i["path"] for i, _ in done] == ["D:\\work\\ok"]
    assert len(refused) == 2
    assert [i["path"] for i in h.pending(tmp_path)] == ["D:\\work\\bad"]


def test_task_runs_highest_with_pinned_hash(monkeypatch):
    monkeypatch.setattr(h.sys, "platform", "win32")
    seen = []

    class R:
        returncode = 0

    h.create_task("abc123", "PC\\me", run=lambda cmd, **kw: seen.append(cmd) or R())
    cmd = seen[0]
    assert "highest" in cmd and "--pin abc123" in cmd[-1] and "run-queue" in cmd[-1]


def test_cli_queues_instead_of_prompting_when_nobody_is_there(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(ownership.sys, "platform", "win32")
    monkeypatch.setattr(h, "interactive", lambda: False)
    monkeypatch.setattr(h, "helper_installed", lambda run=None: False)
    monkeypatch.setattr(h, "queue_dir", lambda: tmp_path)
    monkeypatch.setattr(ownership, "take", lambda *a, **k: pytest.fail("must not prompt"))
    assert ownership.main(["take", "D:/work/a"]) == 0
    assert "queued" in capsys.readouterr().out


def test_no_scheduled_task_off_windows(monkeypatch):
    monkeypatch.setattr(h.sys, "platform", "linux")
    ran = []
    assert h.create_task("abc", "me", run=lambda *a, **k: ran.append(a)) == 1
    assert h.trigger(run=lambda *a, **k: ran.append(a)) is False
    assert ran == []


def test_linux_sudoers_rule_is_narrow_and_checked(monkeypatch):
    import pytest
    from fieldkit.desk import ownership_helper as h
    d = "a" * 64
    line = h.sudoers_rule(d, user="ana")
    assert line.startswith("ana ALL=(root) NOPASSWD: ")
    assert f"run-queue --pin {d}" in line and '"' not in line
    with pytest.raises(ValueError):
        h.sudoers_rule(d, user="ana ALL")
    with pytest.raises(ValueError):
        h.sudoers_rule("zz", user="ana")
    monkeypatch.setattr(h.sys, "platform", "linux")
    seen = []

    class R:
        returncode = 0
    assert h.helper_installed(run=lambda c, **k: seen.append(c) or R(), digest=d)
    assert seen[0][:3] == ["sudo", "-n", "-l"]
    assert not h.helper_installed(run=lambda c, **k: R())
