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
