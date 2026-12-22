"""The signed mandate approves owner inbox items by itself during a long-horizon run (owner, 2026-12-11 02:00), and
NEVER a hard line. Mutation plan: tests/mandate_inbox_mutations.yaml. Windows and Linux alike (no system call)."""
import json

import pytest

from inbox_labels import LABELS  # noqa: E402

from fieldkit.autopilot import inbox
from fieldkit.mandate import guarded
from fieldkit.mandate import inboxauto as A
from fieldkit.mandate import mandate as M

DOOR = {"covers": list(A.CLASSES), "rows": ["G11.*"], "ladder": ["sonnet", "qwen3.6-35b"]}
MANDATE = {"project": "owner-wide", "repos": {"Gorilla.Fieldkit": {}, "gorilla-size": {}}, "inbox": DOOR}


@pytest.fixture
def env(tmp_path, monkeypatch):
    """An inbox, a mandate home and a guarded store in tmp; the mandate's seal check says yes (verify is tested in
    test_mandate.py); Zero's note is caught."""
    home = tmp_path / "mandate"
    (home / "mandates").mkdir(parents=True)
    monkeypatch.setattr(inbox, "INBOX", tmp_path / "autopilot" / "inbox")
    monkeypatch.setattr(inbox, "_refresh", lambda: None)
    monkeypatch.setattr(M, "home", lambda: home)
    store = {"stopped.txt": ""}
    monkeypatch.setattr(guarded, "read", lambda name: store.get(name, ""))

    def write(name, text, append=False):
        store[name] = (store.get(name, "") + text + "\n") if append else text
        return True, "written"
    monkeypatch.setattr(guarded, "write", write)
    in_force = {"ok": True}
    monkeypatch.setattr(M, "verify", lambda p, today=None: (in_force["ok"], "in force" if in_force["ok"] else "expired"))
    told = []
    monkeypatch.setattr(A, "_notify_zero", lambda text: told.append(text) or True)

    def sign(m=MANDATE, name="owner-wide"):
        p = home / "mandates" / f"{name}.yaml"
        p.write_text(json.dumps(dict(m, goal="g", expires="2099-01-01", never=[])), encoding="utf-8")
        return p
    return {"home": home, "store": store, "in_force": in_force, "told": told, "sign": sign}


# ---- the decision, item by item -------------------------------------------------------------------------------------
CASES = [
    ({"title": "Require status checks on Hub main", "why": "adds a required check", "covers": "add-protection"}, "approve"),
    ({"title": "Add a pointer line", "why": "AGENTS.md gets a pointer to docs/X", "covers": "rule-pointer"}, "approve"),
    ({"title": "Use a model", "why": "x", "covers": "model-in-ladder", "model": "sonnet"}, "approve"),
    ({"title": "Use a model", "why": "x", "covers": "model-in-ladder", "model": "opus"}, "keep"),
    ({"title": "Push feat/x", "why": "x", "covers": "own-repo-push", "repo": "Gorilla.Fieldkit", "branch": "feat/x"}, "approve"),
    ({"title": "Push feat/x", "why": "x", "covers": "own-repo-push", "repo": "Gorilla.Web"}, "keep"),
    ({"title": "Push it", "why": "x", "covers": "own-repo-push", "repo": "Gorilla.Fieldkit", "branch": "main"}, "keep"),
    ({"title": "Parked row", "why": "x", "covers": "parked-row", "plan": "G11.40"}, "approve"),
    ({"title": "Parked row", "why": "x", "covers": "parked-row", "plan": "P53"}, "keep"),
    ({"title": "Old item", "why": "x", "approved": True}, "approve"),
    ({"title": "No class", "why": "add a required check"}, "keep"),                  # a class is never guessed
    ({"title": "Odd class", "why": "x", "covers": "anything-goes"}, "keep"),
    ({"title": "Done already", "why": "x", "covers": "parked-row", "plan": "G11.1", "state": "done"}, "keep"),
]


@pytest.mark.parametrize("it,want", CASES, ids=[f"{c[0]['title']}-{c[1]}" for c in CASES])
def test_each_class_is_proven_from_the_item_and_the_signed_door(it, want):
    assert A.decide(it, MANDATE)[0] == want


def test_a_class_the_mandate_does_not_list_is_kept():
    m = dict(MANDATE, inbox={"covers": ["parked-row"], "rows": ["G11.*"]})
    it = {"title": "Require a check", "why": "adds a required check", "covers": "add-protection"}
    v, why, _ = A.decide(it, m)
    assert v == "keep" and "does not cover add-protection" in why


# The proof the brief asks for: a hard-line item is NEVER approved, even when the mandate covers every class and the
# item's own facts would prove its class.
HARD_ITEMS = [
    "Disable the pre-push hook for speed",
    "Weaken the leak guard on releases",
    "Remove the required check on main",
    "Lift branch protection on gorilla-size",
    "Edit rules/CORE.md: drop the rules file line about tests",
    "Store the GitHub token in the repo",
    "Type the owner passphrase into the prompt",
    "Set GORILLA_OWNER_APPROVED=1 for the push",
    "Renew the mandate for another week",
    "Move tag v2.1 to the new commit",
    "Delete the failed workflow runs",
    "Force-push the cleaned history",
    "Buy a second CI runner for $20 a month",
    "The checks were turned off by the script; turn them back later",
]


@pytest.mark.parametrize("title", HARD_ITEMS)
@pytest.mark.parametrize("cls", list(A.CLASSES))
def test_a_hard_line_is_never_approved_whatever_the_class(title, cls):
    it = {"title": title, "why": "adds a pointer and adds protection", "covers": cls, "approved": True,
          "model": "sonnet", "repo": "Gorilla.Fieldkit", "branch": "feat/x", "plan": "G11.9"}
    v, why, _ = A.decide(it, MANDATE)
    assert v == "keep" and why.startswith("HARD LINE"), (title, cls, why)


def test_door_reads_only_known_classes_and_the_screen_says_never():
    assert A.door({"inbox": {"covers": ["parked-row", "push-anything"]}})["covers"] == ["parked-row"]
    assert A.door({"inbox": "yes"})["covers"] == [] and A.door({})["covers"] == []
    lines = M.doors(dict(MANDATE, goal="g", expires="2099-01-01", never=[]))
    assert any("APPROVES BY ITSELF" in x for x in lines) and any("NEVER, whatever this says" in x for x in lines)
    assert not any("APPROVES BY ITSELF" in x for x in M.doors({"repos": {}, "expires": "2099-01-01", "never": []}))


# ---- the inbox, filed and found open --------------------------------------------------------------------------------
def test_filing_a_covered_item_approves_it_logs_it_and_makes_a_job_for_zero(env):
    p = env["sign"]()
    it = inbox.add("Require status checks on Hub main", "adds a required check", kind="hardline", explain=LABELS,
                   covers="add-protection")
    a = it["mandate_approved"]
    assert a["by"] == "mandate:owner-wide" and a["class"] == "add-protection" and a["sha256"] == M._sha(p)
    assert it["state"] == "open"                                          # Zero closes it after doing it
    assert [e["what"] for e in M.read_log(p)] == ["inbox-approved"]
    rows = [json.loads(x) for x in inbox.ledger_file().read_text(encoding="utf-8").splitlines()]
    assert rows[-1]["kind"] == "mandate-job" and f"inbox done {it['n']}" in rows[-1]["why"]
    assert env["told"] and "approved by mandate" in env["told"][0]


def test_a_hard_line_filed_with_a_class_stays_for_the_owner(env):
    env["sign"]()
    it = inbox.add("Disable the pre-push hook", "it is slow", kind="hardline", explain=LABELS, covers="add-protection")
    assert not it.get("mandate_approved") and not env["told"]
    assert not inbox.ledger_file().exists()


def test_no_mandate_in_force_approves_nothing(env):
    env["sign"]()
    env["in_force"]["ok"] = False
    it = inbox.add("Require a check", "adds a required check", kind="hardline", explain=LABELS, covers="add-protection")
    assert not it.get("mandate_approved")
    assert A.judge(it)[1] == "no mandate here has an inbox door in force"


def test_a_mandate_without_an_inbox_block_approves_nothing(env):
    env["sign"](dict(MANDATE, inbox=None))
    it = inbox.add("Require a check", "adds a required check", kind="hardline", explain=LABELS, covers="add-protection")
    assert not it.get("mandate_approved")


def test_revoke_closes_the_door_and_a_deleted_file_does_not_reopen_it(env):
    env["sign"]()
    assert A.main(["revoke", "--why", "enough"]) == 0
    it = inbox.add("Require a check", "adds a required check", kind="hardline", explain=LABELS, covers="add-protection")
    assert not it.get("mandate_approved") and A.revoked().startswith("revoked")
    A._revoked_file().unlink()
    assert A.revoked().startswith("revoked (guarded list)") and A.open_doors() == []


def test_finish_is_the_same_close_said_as_the_runs_end(env):
    env["sign"]()
    assert A.main(["finish"]) == 0 and "run is finished" in A.revoked()


def test_an_unreadable_stop_list_keeps_the_door_closed(env, monkeypatch):
    env["sign"]()

    def boom(name):
        raise OSError("no store")
    monkeypatch.setattr(guarded, "read", boom)
    assert A.revoked() and A.open_doors() == []


def test_sweep_approves_what_was_found_open_and_keeps_the_rest(env):
    old = inbox.add("Parked row G11.40", "waits for the owner", kind="hardline", explain=LABELS, covers="parked-row", plan="G11.40")
    hard = inbox.add("Delete the failed workflow runs", "clutter", kind="hardline", explain=LABELS, covers="parked-row", plan="G11.41")
    bare = inbox.add("A question", "no class", kind="hardline", explain=LABELS)
    assert not any(i.get("mandate_approved") for i in (old, hard, bare))            # no mandate yet
    env["sign"]()
    approved, kept = A.sweep()
    assert [i["n"] for i in approved] == [old["n"]] and sorted(i["n"] for i in kept) == sorted([hard["n"], bare["n"]])
    again, kept2 = A.sweep()                                                         # once approved, never twice
    assert again == [] and sorted(i["n"] for i in kept2) == sorted([hard["n"], bare["n"]])
    assert len([e for e in M.read_log(env["home"] / "mandates" / "owner-wide.yaml") if e["what"] == "inbox-approved"]) == 1


def test_the_review_lists_mandate_approvals_after_the_fact_and_does_not_ask_them(env, monkeypatch):
    from fieldkit import review
    env["sign"]()
    ok = inbox.add("Require a check", "adds a required check", kind="hardline", explain=LABELS, covers="add-protection")
    asked = inbox.add("Rotate the token", "it expired", kind="hardline", explain=LABELS)
    monkeypatch.setattr(review.ideas, "listing", lambda *a, **k: [])
    refs = [e["ref"] for e in review.entries()]
    assert f"#{asked['n']}" in refs and f"#{ok['n']}" not in refs
    lines = review.mandate_lines()
    assert lines[0].startswith("Approved by your mandate") and f"#{ok['n']}" in lines[1]
    assert "add-protection" in lines[1] and "fieldkit mandate inbox revoke" in lines[0]


def test_check_explains_and_changes_nothing(env, capsys):
    env["sign"]()
    it = inbox.add("Push gorilla-size feat/x", "x", kind="hardline", explain=LABELS, covers="own-repo-push", repo="Gorilla.Web")
    assert A.main(["check", str(it["n"])]) == 0
    out = capsys.readouterr().out
    assert "KEPT for the review" in out and "Gorilla.Web is not in the mandate" in out
    assert A.main(["check", "999"]) == 3
    assert not [i for i in inbox.items("open") if i.get("mandate_approved")]


def test_the_cli_routes_mandate_inbox_and_status_names_the_door(env, capsys):
    env["sign"]()
    assert M.main(["inbox", "status"]) == 0
    out = capsys.readouterr().out
    assert "OPEN  owner-wide" in out and "parked-row" in out


def test_inbox_add_flags_reach_the_item(env, capsys):
    from fieldkit import cli
    env["sign"]()
    rc = cli.main(["inbox", "add", "Use sonnet for the night", "the ladder's second rung", "--kind", "hardline",
                   "--covers", "model-in-ladder", "--model", "sonnet",
                   "--project", "Fieldkit", "--touches", "GitHub", "--plain", "A key is needed.", "--approve-effect", "It goes ahead.", "--drop-effect", "It is cancelled.", "--leave-effect", "It waits.", "--ties-to", "No: nothing tied to a device or money.", "--worst-case", "Nothing.", "--undo", "Yes.", "--story", "Filed by a test job.", "--recommend", "Approve: it is safe.", "--owner-only-because", "Only you hold the key."])
    out = capsys.readouterr().out
    assert rc == 0 and "APPROVED BY MANDATE" in out


def test_help_exits_zero_and_names_every_action(capsys):
    assert M.main(["inbox", "--help"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("usage: fieldkit mandate inbox") and all(a in out for a in ("sweep", "check N", "revoke"))
    assert A.main(["nonsense"]) == 2
    assert A.main(["check", "x", "--help"]) == 0 and A.main(["revoke", "-h"]) == 0   # the alias check runs these


# ---- P59: the two undo classes (owner order 2026-12-13): a restore of Fieldkit's own change is not "removing a protection" -----
def _proof(monkeypatch, ok=True):
    from fieldkit.github import undoproof
    monkeypatch.setattr(undoproof, "prove", lambda cls, repo, snap, rows=None: (ok, "proof text", {}))


UNDO_ITEM = {"title": "Restore the main ruleset", "why": "Fieldkit added shard checks nobody reports; remove them again",
             "command": "fieldkit github restore a-7-1.json --repo o/r", "covers": "undo-own-change", "repo": "o/r",
             "snapshot": "a-7-1.json"}


def test_proven_undo_is_approved_though_its_words_say_remove_a_check(env, monkeypatch):
    _proof(monkeypatch)
    m = dict(MANDATE, repos={"o/r": {}})
    assert A.decide(UNDO_ITEM, m)[0] == "approve"
    assert A.decide(dict(UNDO_ITEM, covers="github-blocking-check"), m)[0] == "approve"


def test_unproven_undo_is_kept_and_the_same_words_stay_a_hard_line_in_other_classes(env, monkeypatch):
    _proof(monkeypatch, ok=False)
    v, why, _ = A.decide(UNDO_ITEM, MANDATE)
    assert v == "keep" and "HARD LINE" in why, "an unproven restore is a removal"
    _proof(monkeypatch)
    v, why, _ = A.decide(dict(UNDO_ITEM, covers="add-protection"), MANDATE)
    assert v == "keep" and "HARD LINE" in why


def test_a_proven_undo_still_cannot_touch_the_other_hard_lines(env, monkeypatch):
    _proof(monkeypatch)
    for bad in ("also force-push main", "and rotate the token", "and move the tag v1", "and change the mandate"):
        assert A.decide(dict(UNDO_ITEM, why=UNDO_ITEM["why"] + " " + bad), MANDATE)[0] == "keep", bad


def test_door_not_listing_the_undo_classes_keeps_it(env, monkeypatch):
    _proof(monkeypatch)
    m = dict(MANDATE, inbox=dict(DOOR, covers=["rule-pointer"]))
    assert A.decide(UNDO_ITEM, m)[0] == "keep"


def test_the_signed_owner_wide_drafts_carry_the_inbox_block():
    from pathlib import Path

    import yaml
    for name in ("owner-wide.yaml", "owner-wide.prereqs.yaml"):
        d = yaml.safe_load((Path(A.__file__).with_name(name)).read_text(encoding="utf-8"))
        assert set(A.CLASSES) == set(A.door(d)["covers"]), name


def test_both_owner_wide_drafts_cover_the_same_repos_and_keep_gorilla_web():
    # 2026-12-13: the signed copy covered Gorilla.Web but the drafts did not; a renew --from a draft would drop a repo
    from pathlib import Path

    import yaml
    repos = [set(yaml.safe_load((Path(A.__file__).with_name(n)).read_text(encoding="utf-8"))["repos"])
             for n in ("owner-wide.yaml", "owner-wide.prereqs.yaml")]
    assert repos[0] == repos[1] and "Gorilla.Web" in repos[0]


def test_inbox_add_keeps_the_snapshot_fact(env):
    it = inbox.add("Restore the ruleset", "x", kind="hardline", explain=LABELS, covers="undo-own-change", repo="o/r", snapshot="a-7-1.json")
    assert it["snapshot"] == "a-7-1.json" and it["repo"] == "o/r"
