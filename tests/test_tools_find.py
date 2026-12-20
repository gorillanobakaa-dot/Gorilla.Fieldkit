"""fieldkit tools find WORDS (rule USE THE HARNESS named it; until 2026-11-01 it did not exist)."""
from fieldkit import cli

ROWS = [{"id": "gorilla-size-recycle", "title": "To the Recycle Bin", "actions": ["recycle"]},
        {"id": "ship", "title": "The git side of shipping", "actions": ["prune", "push"]},
        {"id": "icons", "title": "Sharp desktop icons"}]


def test_find_ranks_id_and_title_hits_first_and_finds_words_in_any_field():
    assert [t["id"] for t in cli.tools_find(["recycle"], ROWS)] == ["gorilla-size-recycle"]
    assert [t["id"] for t in cli.tools_find(["prune"], ROWS)] == ["ship"]
    assert cli.tools_find(["nothing-like-this"], ROWS) == []


def test_the_parser_knows_find():
    a = cli.build_parser().parse_args(["tools", "find", "prune", "branch"])
    assert a.action == "find" and a.words == ["prune", "branch"]


def test_discovery_audit_has_ten_prompts_with_public_manual_pages(tmp_path):
    import re

    from fieldkit import aliases, man

    audit = (aliases.ROOT / "docs" / "DISCOVERY-AUDIT.md").read_text(encoding="utf-8")
    prompts = audit.split("## Prompts", 1)[1].split("\n## ", 1)[0]
    answer_key = audit.split("## Answer key", 1)[1].split("\n## ", 1)[0]
    prompt_numbers = re.findall(r"^(\d+)\. ", prompts, re.MULTILINE)
    answers = re.findall(r"^\| (\d+) \| `([a-z-]+)` \|", answer_key, re.MULTILINE)
    assert prompt_numbers == [str(i) for i in range(1, 11)]
    assert [number for number, _ in answers] == prompt_numbers

    public_aliases, _ = aliases.load_all(local=tmp_path / "absent.yaml")
    for _, name in answers:
        assert name in public_aliases
        page = man.page(name, aliases=public_aliases)
        # the readable page (G15.49): NAME, WHAT IT DOES, HOW with the command to type
        assert f"NAME\n  fk {name}\n" in page and "WHAT IT DOES" in page and "HOW" in page
