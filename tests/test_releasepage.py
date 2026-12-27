"""The release page: both tracks on the page, plain language first, no link away.

Each case below is a page that a writer really produced or would produce by
copying the last one. The first is the page that was published on 2026-10-04.
"""
import json
from pathlib import Path

import pytest

from fieldkit import cli
from fieldkit.core import settings
from fieldkit.gdocs import releasepage as RP

PARSER = cli.build_parser()

LAYMAN = """# Product v1.2.3 - A plain title

**Date:** 2026-01-01
**Previous version:** v1.2.2

---

## Why This Release Exists

Think of it as a receipt from a till: the shopkeeper does not write it by hand.

## How to Install

**Step 1:** Close the program.

```
# this line starts with a hash and is NOT a heading
product install
```

*Auto-generated plain-language release notes.*
"""

DEVELOPER = """# v1.2.3: technical title

## Summary

Root cause, fix, scope.

*Auto-generated DITA-structured technical release notes.*
"""

OPENING = """# Product 1.2.3

**One line.**

## What is this program?

A program you talk to by typing.

## Should you download this version?

Yes if you use scripts. No need otherwise.

## Why this matters to you

A till prints a receipt.
"""


def test_the_page_that_was_published_is_refused():
    published = ("# Product 1.2.3\n\n## Why this release exists\n\nA summary.\n\n## Privacy\n\nNone.\n\n"
                 "## Full notes\n\n- [`v1.2.3-release-notes.layman.md`](Changelogs/v1.2.3-release-notes.layman.md) "
                 "— plain English\n")
    findings = RP.check(published, LAYMAN, DEVELOPER)
    text = "\n".join(findings)
    for want in ("plain-language track is not on the page", "developer track is not on the page",
                 "Full notes", "sends the reader to the notes file", "whether to download it",
                 "why it matters", "what it is"):
        assert want in text, want


def test_a_composed_page_passes_and_keeps_the_order():
    page = RP.compose(OPENING, LAYMAN, DEVELOPER, extra="# What the program printed\n\n```\nreal output\n```")
    assert RP.check(page, LAYMAN, DEVELOPER) == []
    order = [page.index(s) for s in ("## What is this program?", "## Should you download", "## Why this matters",
                                     "# In plain language", "### Why This Release Exists",
                                     "# What the program printed", "# For developers", "### Summary")]
    assert order == sorted(order), "the page is not in the fixed order"
    # One title: the tracks' own title blocks are dropped.
    assert "A plain title" not in page and "technical title" not in page
    # A '#' line inside a code block is a comment, not a heading, and is left alone.
    assert "\n# this line starts with a hash and is NOT a heading\n" in page


def test_an_opening_that_does_not_say_whether_to_bother_is_refused():
    opening = OPENING.replace("## Should you download this version?", "## Notes")
    findings = RP.check(RP.compose(opening, LAYMAN, DEVELOPER), LAYMAN, DEVELOPER)
    assert any("whether to download it" in f for f in findings)


def test_what_the_program_is_must_open_the_page():
    late = "# Product\n\n" + "filler line\n" * 60 + OPENING.split("\n", 1)[1]
    findings = RP.check(RP.compose(late, LAYMAN, DEVELOPER), LAYMAN, DEVELOPER)
    assert any("within the first" in f for f in findings)


def test_a_track_cut_short_is_not_the_track():
    page = RP.compose(OPENING, LAYMAN, DEVELOPER).replace("the shopkeeper does not write it by hand", "(see the notes)")
    assert any("plain-language track is not on the page in full" in f for f in RP.check(page, LAYMAN, DEVELOPER))


def test_relative_links_and_images_are_refused_and_absolute_ones_are_not():
    page = RP.compose(OPENING + "\n[guide](docs/GUIDE.md)\n\n![a picture](shots/a.png)\n"
                      "\n[site](https://example.org/x) [top](#install)\n", LAYMAN, DEVELOPER)
    findings = RP.check(page, LAYMAN, DEVELOPER)
    assert sum("is relative" in f for f in findings) == 2
    assert not any("example.org" in f or "#install" in f for f in findings)


def test_developer_part_before_plain_language_is_refused():
    page = RP.compose(OPENING, LAYMAN, DEVELOPER)
    a, b = page.index("# In plain language"), page.index("# For developers")
    swapped = page[:a] + page[b:] + "\n\n" + page[a:b]
    assert any("comes before" in f for f in RP.check(swapped))


def test_compose_command_writes_only_a_page_that_passes(tmp_path, capsys):
    files = {}
    for name, text in (("opening", OPENING), ("layman", LAYMAN), ("developer", DEVELOPER)):
        files[name] = tmp_path / f"{name}.md"
        files[name].write_text(text, encoding="utf-8")
    out = tmp_path / "page.md"
    args = PARSER.parse_args(["release-page", "compose", "--opening", str(files["opening"]),
                              "--layman", str(files["layman"]), "--developer", str(files["developer"]),
                              "--out", str(out), "--repo", str(tmp_path)])
    assert args.fn(args) == 0 and out.is_file()
    assert "NEXT:" in capsys.readouterr().out

    args = PARSER.parse_args(["release-page", "check", str(out), "--layman", str(files["layman"]),
                              "--developer", str(files["developer"]), "--json", "--repo", str(tmp_path)])
    assert args.fn(args) == 0                                  # checked as the page of the project it was made for
    assert json.loads(capsys.readouterr().out)["findings"] == []

    # A bad opening: nothing is written, every reason is printed, exit 3.
    files["opening"].write_text("# Product\n\nA changelog.\n", encoding="utf-8")
    bad = tmp_path / "bad.md"
    args = PARSER.parse_args(["release-page", "compose", "--opening", str(files["opening"]),
                              "--layman", str(files["layman"]), "--developer", str(files["developer"]),
                              "--out", str(bad), "--repo", str(tmp_path)])
    assert args.fn(args) == 3 and not bad.exists()
    printed = capsys.readouterr().out
    assert printed.count("REFUSED:") >= 3 and "NEXT:" in printed


def test_the_philosophy_ships_with_the_package_and_is_printed(capsys):
    assert RP.PHILOSOPHY == settings.ROOT / "fieldkit" / "gdocs" / "PHILOSOPHY.md"
    text = RP.philosophy_text()
    for line in ("Open source gave the world the recipe. It forgot to teach people how to cook.",
                 "Education is not optional. It is the product.",
                 "No one should have to trust a summary they cannot verify"):
        assert line in text
    args = PARSER.parse_args(["docs", "philosophy"])
    assert args.fn(args) == 0
    out = capsys.readouterr().out
    assert "Gorilla Open Source Philosophy" in out and "NEXT: fieldkit docs guide" in out


def test_the_opening_does_not_end_as_a_heading():
    """A horizontal rule directly under a line of text is setext syntax.

    Found 2026-10-13 on this project's own v0.3.0 page: the opening's last
    sentence, "It is free, and stays free.", rendered as an h2 on GitHub because
    compose() put '---' on the very next line. Markdown is rendered by someone
    else's parser, so the output has to be correct, not merely well intended.
    """
    page = RP.compose("# T\n\n## What this is\n\nx\n\n## Should you download it?\n\ny\n\n"
                      "## Why this matters\n\nThe last sentence.",
                      "# L\n\n## Lay\n\nbody", "# D\n\n## Dev\n\nbody")
    lines = page.split("\n")
    for i, line in enumerate(lines):
        if line.strip() in ("---", "***", "___") and i:
            assert not lines[i - 1].strip(), \
                f"line {i}: a rule directly under {lines[i-1]!r} makes that line a heading"


def test_the_tool_table_is_generated_from_the_cards_and_must_be_on_the_page(tmp_path):
    cards = tmp_path / "fieldkit" / "desk" / "tools.yaml"
    cards.parent.mkdir(parents=True)
    cards.write_text("tools:\n"
                     "- {id: ciaudit, title: 'How much CI ran the whole suite', entry: [python, -m, fieldkit, ciaudit],"
                     " platforms: [windows, linux]}\n"
                     "- {id: zeta, title: 'a | pipe', entry: [zeta.exe], platforms: [linux]}\n", encoding="utf-8")
    table = RP.tool_table(tmp_path)
    assert RP.TOOLS_BEGIN in table and "Every tool in this release (2)" in table
    assert "| `fieldkit ciaudit` | How much CI ran the whole suite | windows, linux |" in table
    assert "a \\| pipe" in table and table.index("ciaudit") < table.index("zeta")
    page = RP.compose(OPENING, LAYMAN, DEVELOPER, tools=table)
    assert RP.check(page, LAYMAN, DEVELOPER, tools=table) == []
    assert page.index(RP.LAYMAN_MARK) < page.index(RP.TOOLS_BEGIN) < page.index(RP.DEVELOPER_MARK)
    # a row removed by hand is refused
    cut = page.replace("| `fieldkit ciaudit` | How much CI ran the whole suite | windows, linux |\n", "")
    assert any("tool table" in f for f in RP.check(cut, LAYMAN, DEVELOPER, tools=table))
    assert RP.tool_table(tmp_path / "none") == ""


def test_the_compose_command_puts_this_repositorys_cards_on_the_page(tmp_path, monkeypatch):
    from fieldkit.integration import gate
    monkeypatch.setattr(gate, "guard", lambda *a, **k: {"ok": True})   # the gate has its own tests; this one is the table
    files = {}
    for name, text in (("opening", OPENING), ("layman", LAYMAN), ("developer", DEVELOPER)):
        files[name] = tmp_path / f"{name}.md"
        files[name].write_text(text, encoding="utf-8")
    cards = tmp_path / "fieldkit" / "desk" / "tools.yaml"
    cards.parent.mkdir(parents=True)
    cards.write_text("tools:\n- {id: sync, title: Keep level, entry: [python, -m, fieldkit, sync], platforms: [windows]}\n",
                     encoding="utf-8")
    out = tmp_path / "page.md"
    args = PARSER.parse_args(["release-page", "compose", "--opening", str(files["opening"]),
                              "--layman", str(files["layman"]), "--developer", str(files["developer"]),
                              "--out", str(out), "--repo", str(tmp_path)])
    assert args.fn(args) == 0
    assert "| `fieldkit sync` | Keep level | windows |" in out.read_text(encoding="utf-8")


def test_every_real_card_has_a_row_and_a_card_without_one_is_refused(tmp_path):
    import yaml
    root = Path(__file__).resolve().parent.parent
    cards = yaml.safe_load((root / RP.CARDS).read_text(encoding="utf-8"))["tools"]
    table = RP.tool_table(root)
    assert f"({len(cards)})" in table
    assert sum(1 for line in table.splitlines() if line.startswith("| `")) == len(cards)
    bad = tmp_path / "fieldkit" / "desk" / "tools.yaml"
    bad.parent.mkdir(parents=True)
    bad.write_text("tools:\n- {id: ok, title: t, platforms: [linux]}\n- {title: no id, platforms: [linux]}\n",
                   encoding="utf-8")
    with pytest.raises(ValueError):
        RP.tool_table(tmp_path)


def test_hand_written_tracks_without_dual_track_are_refused():
    hand_layman = "# v0.10.26, in plain language\n\n## Why this release exists\n\nShort hand-written summary.\n"
    hand_dev = "# v0.10.26, for developers\n\n## Summary\n\nShort hand-written dev summary.\n"
    page = RP.compose(OPENING, hand_layman, hand_dev)
    findings = RP.check(page, hand_layman, hand_dev)
    joined = "\n".join(findings)
    assert "plain-language track was not rendered by dual_track.py" in joined
    assert "lacks a 'How to install' section" in joined
    assert "developer track was not rendered by dual_track.py" in joined
    # Also caught when checking the composed page alone without --layman/--developer flags
    page_only = "\n".join(RP.check(page))
    assert "plain-language track was not rendered by dual_track.py" in page_only
    assert "developer track was not rendered by dual_track.py" in page_only


def test_release_pictures_must_be_embedded_current_and_clean():
    page = "## x\n![menu](https://example.com/v1.2.3-menu.png)\n"
    ok = "![menu](https://example.com/v1.2.3-menu.png)"
    assert RP.check_pictures(page, ok, "v1.2.3") == []
    assert any("no embedded picture" in f for f in RP.check_pictures("text only [l](https://x.y)", ok, "v1.2.3"))
    assert any("no picture from version" in f for f in RP.check_pictures(page, "![old](https://e.com/v1.2.2-a.png)", "v1.2.3"))
    bad = "![user%40host](https://e.com/v1.2.3-a.png)"
    assert any("email address" in f for f in RP.check_pictures(page, bad, "v1.2.3"))
    assert any("account" in f for f in RP.check_pictures(page, ok + "\n![x](https://e.com/v1.2.3-account.png)", "v1.2.3"))

def test_since_the_last_tag_only_new_or_changed_tools_keep_a_row_and_every_tool_is_still_named(tmp_path):
    import subprocess
    cards = tmp_path / "fieldkit" / "desk" / "tools.yaml"
    cards.parent.mkdir(parents=True)

    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True,
                       capture_output=True)
    cards.write_text("tools:\n- {id: keep, title: Same, entry: [python, -m, fieldkit, keep], platforms: [linux]}\n"
                     "- {id: edit, title: Old, entry: [python, -m, fieldkit, edit], platforms: [linux]}\n",
                     encoding="utf-8")
    git("init", "-q")
    git("add", "-A")
    git("commit", "-qm", "v1")
    git("tag", "v1")
    cards.write_text("tools:\n- {id: keep, title: Same, entry: [python, -m, fieldkit, keep], platforms: [linux]}\n"
                     "- {id: edit, title: New, entry: [python, -m, fieldkit, edit], platforms: [linux]}\n"
                     "- {id: born, title: Born, entry: [python, -m, fieldkit, born], platforms: [windows]}\n",
                     encoding="utf-8")
    table = RP.tool_table(tmp_path, since="v1")
    assert "Every tool in this release (3)" in table
    assert "| `fieldkit edit` | New | linux |" in table and "| `fieldkit born` | Born | windows |" in table
    assert "| `fieldkit keep`" not in table
    assert "## Unchanged since v1 (1)" in table and "`fieldkit keep`" in table
    assert RP.tool_table(tmp_path) .count("| `fieldkit") == 3      # without SINCE: every row, as before


def test_the_last_tag_is_the_last_version_not_a_data_pack_tagged_after_it(tmp_path):
    import subprocess
    from fieldkit.integration import gate

    def repo(name, *tags):
        d = tmp_path / name
        d.mkdir()

        def git(*a):
            subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True,
                           capture_output=True)
        git("init", "-q")
        for n, tag in enumerate(("",) + tags):
            (d / "a").write_text(str(n), encoding="utf-8")
            git("add", "-A")
            git("commit", "-qm", f"change {n}")
            if tag:
                git("tag", tag)
        return d
    assert gate.last_tag(repo("both", "v1.2.3", "lex-2026-12-26")) == "v1.2.3"   # the law pack is not a version
    assert gate.last_tag(repo("pack", "pack-1")) == "pack-1"      # a project with no version tag keeps its last tag
    assert gate.last_tag(repo("none")) is None


def test_a_page_over_githubs_body_limit_is_refused_before_the_tag():
    big = DEVELOPER + "\n" + ("x" * RP.GITHUB_BODY_MAX)
    page = RP.compose(OPENING, LAYMAN, big)
    assert any("GitHub's release body limit" in f for f in RP.check(page, LAYMAN, big))
    assert not any("GitHub's release body limit" in f for f in RP.check(RP.compose(OPENING, LAYMAN, DEVELOPER),
                                                                         LAYMAN, DEVELOPER))


def test_the_limit_is_read_from_the_github_corpus_not_written_in_the_code():
    from fieldkit.github import ghdocs
    assert RP.GITHUB_BODY_MAX == ghdocs.value("release_body_max_chars")
    with pytest.raises(KeyError):
        ghdocs.value("release_body_max_chars", data={"entries": [{"id": "x"}]})


def _cards_repo(tmp_path, n):
    cards = tmp_path / "fieldkit" / "desk" / "tools.yaml"
    cards.parent.mkdir(parents=True)
    cards.write_text("tools:\n" + "".join(
        f"- {{id: t{i:04d}, title: '{'w' * 200}', entry: [python, -m, fieldkit, t{i:04d}], platforms: [linux]}}\n"
        for i in range(n)), encoding="utf-8")
    return tmp_path


def test_compose_steps_the_tool_list_down_until_the_page_fits_and_never_cuts_a_track(tmp_path, monkeypatch):
    repo = _cards_repo(tmp_path, 40)
    at = lambda lv: RP.tool_table(repo, level=lv)
    page, tools, level = RP.fit(OPENING, LAYMAN, DEVELOPER, tools_at=at)
    assert level == "full" and len(page) <= RP.GITHUB_BODY_MAX
    monkeypatch.setattr(RP, "GITHUB_BODY_MAX", len(RP.compose(OPENING, LAYMAN, DEVELOPER, tools=at("names"))) + 10)
    page, tools, level = RP.fit(OPENING, LAYMAN, DEVELOPER, tools_at=at)
    assert level == "names" and "## Every tool by name (40)" in page and "`fieldkit t0039`" in page
    assert "shortened to fit GitHub's release page limit" in page
    assert RP.check(page, LAYMAN, DEVELOPER, tools=tools) == []
    monkeypatch.setattr(RP, "GITHUB_BODY_MAX", 100)
    with pytest.raises(ValueError, match="shorten the developer track"):
        RP.fit(OPENING, LAYMAN, DEVELOPER, tools_at=at)


def test_budget_warns_before_the_limit_and_fails_only_when_nothing_fits(tmp_path, monkeypatch):
    repo = _cards_repo(tmp_path, 40)
    b = RP.budget(repo)
    assert b["level"] == "full" and not b["warn"] and not b["fails"] and b["chars"] > 8000
    monkeypatch.setattr(RP, "GITHUB_BODY_MAX", int(b["chars"] / 0.9))
    b = RP.budget(repo)
    assert b["warn"] and not b["fails"]
    monkeypatch.setattr(RP, "GITHUB_BODY_MAX", 100)
    assert RP.budget(repo)["fails"]


def test_this_repositorys_next_release_page_fits_github():
    """The early warning, on every pull request: a tool or a reason that would push the next page past GitHub's limit
    fails here, weeks before a release, not after the tag (v0.11.0, 2026-12-19)."""
    from fieldkit.integration import gate
    root = Path(__file__).resolve().parent.parent
    b = RP.budget(root, since=gate.last_tag(root))
    assert not b["fails"], b


def test_composed_page_opens_with_headline_and_who_for():
    page = RP.compose("Opening text.", LAYMAN, DEVELOPER)
    assert page.startswith("# " + RP.HEADLINE)
    assert "ADHD" in page[:400]
    assert page.index(RP.HEADLINE) < page.index(RP.LAYMAN_MARK)


def test_check_flags_page_without_headline():
    page = RP.compose("Opening text.", LAYMAN, DEVELOPER).replace(RP.HEADLINE, "Something else")
    assert any("G16.3" in f for f in RP.check(page, LAYMAN, DEVELOPER))


def test_another_projects_page_does_not_carry_fieldkits_headline(tmp_path):
    # 2026-12-20: Fieldkit's tagline opened the public Gorilla OpenCode v0.1.190 page
    who = RP.who_block(tmp_path)                         # a project with no headline of its own
    assert who == ""
    page = RP.compose("Opening text.", LAYMAN, DEVELOPER, who=who)
    assert RP.HEADLINE not in page
    assert not any("headline" in f for f in RP.check(page, LAYMAN, DEVELOPER, who=who))
    stamped = RP.compose("Opening text.", LAYMAN, DEVELOPER)          # Fieldkit's block on another project's page
    assert any("not Fieldkit's page" in f for f in RP.check(stamped, LAYMAN, DEVELOPER, who=who))


def test_a_project_names_its_own_headline(tmp_path):
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "fieldkit-release.yaml").write_text(
        "headline: A coding agent for old laptops\nwho_for: Works offline.\n", encoding="utf-8")
    who = RP.who_block(tmp_path)
    page = RP.compose("Opening text.", LAYMAN, DEVELOPER, who=who)
    assert page.startswith("# A coding agent for old laptops") and RP.HEADLINE not in page
    assert not any("headline" in f for f in RP.check(page, LAYMAN, DEVELOPER, who=who))
    other = page.replace("A coding agent for old laptops", "Something else")
    assert any("project's headline" in f for f in RP.check(other, LAYMAN, DEVELOPER, who=who))


def test_fieldkits_own_repository_keeps_its_headline():
    root = Path(__file__).resolve().parent.parent
    assert RP.who_block(root) == RP.WHO_BLOCK


def test_commands_section_lists_every_alias_and_refuses_one_without_a_plain_line(tmp_path):
    """P131: the page names every short command in plain words; an alias with no `does` stops the compose."""
    import pytest
    from fieldkit.gdocs import releasepage as RP
    f = tmp_path / "fieldkit" / "desk" / "aliases.yaml"
    f.parent.mkdir(parents=True)
    f.write_text("aliases:\n  quiet: {run: 'voice off', does: 'stop the voice alerts'}\n"
                 "  mute: {run: 'voice mute {word}', does: 'keep one session silent'}\n", encoding="utf-8")
    page = RP.commands_section(tmp_path)
    assert "`fk quiet` - stop the voice alerts" in page and "`fk mute` - keep one session silent" in page
    f.write_text("aliases:\n  quiet: {run: 'voice off'}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="quiet"):
        RP.commands_section(tmp_path)
    assert RP.commands_section(tmp_path / "nowhere") == ""


def test_budget_measures_the_next_versions_tracks_and_the_sections_compose_adds(tmp_path):
    repo = Path(_cards_repo(tmp_path, 3))
    for v, size in (("v0.1.0", 10), ("v0.2.0", 5000)):
        d = repo / "releases" / "notes" / v
        d.mkdir(parents=True)
        (d / "opening.md").write_text("Open.", encoding="utf-8")
        (d / "layman.md").write_text("# L\n\n## Part\n\n" + "plain words. " * size, encoding="utf-8")
        (d / "developer.md").write_text("# D\n\n## Part\n\n" + "dev words. " * size, encoding="utf-8")
    al = repo / RP.ALIASES
    al.parent.mkdir(parents=True, exist_ok=True)
    al.write_text("aliases:\n  zz:\n    run: fieldkit zz\n    does: " + "long plain line " * 200 + "\n", encoding="utf-8")
    b = RP.budget(repo, since="v0.1.0")
    assert b["tracks_from"].replace("\\", "/").endswith("v0.2.0")
    assert b["chars"] > 5000 * 24 + 3000
