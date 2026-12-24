"""G18.46: the example `inbox add` prints on a refusal passes the check it is printed by."""
import shlex

from fieldkit.autopilot import inbox


def test_printed_example_files_an_item(tmp_path, monkeypatch):
    monkeypatch.setattr(inbox, "INBOX", tmp_path / "inbox")
    monkeypatch.setattr(inbox, "_refresh", lambda: None)
    inbox.INBOX.mkdir()
    words = shlex.split(inbox.example_add().splitlines()[0])
    args, flags, i = [], {}, 2
    while i < len(words) and not words[i].startswith("--"):
        args.append(words[i]); i += 1
    while i < len(words):
        flags[words[i][2:].replace("-", "_")] = words[i + 1]; i += 2
    kind = flags.pop("kind")
    r = inbox.add(args[0], args[1], kind=kind, explain=flags)
    assert r.get("routed") != "refused", r.get("why")


# The command line refuses a hardline item by explain_missing BEFORE add(): the example must pass that too.
def _flags(example):
    toks = shlex.split(example.splitlines()[0])
    return {t[2:].replace("-", "_"): toks[i + 1] for i, t in enumerate(toks) if t.startswith("--") and i + 1 < len(toks)}


def test_the_printed_example_carries_every_required_field():
    fields = _flags(inbox.example_add())
    assert inbox.explain_missing(fields) == []


def test_the_check_fails_an_example_without_drop_effect():
    fields = _flags(inbox.example_add())
    fields.pop("drop_effect")
    assert inbox.explain_missing(fields) == ["--drop-effect is missing"]
