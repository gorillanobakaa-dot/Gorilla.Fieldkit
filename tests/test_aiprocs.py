"""fieldkit sessions procs: every AI process here, per provider, headless or not (G14.109)."""
from fieldkit.lifecycle import aiprocs

NOW = 2_000_000_000.0


def _p(pid, name, parent, terminal=False, rss=200 * 1048576):
    return {"pid": pid, "name": name, "cmdline": [name, "-p"], "terminal": terminal, "parent": parent,
            "created": NOW - 7300, "rss": rss}


def test_rows_are_grouped_by_provider_and_kind():
    procs = [_p(1, "claude.exe", "python.exe"), _p(2, "codex", "tmux"), _p(3, "gemini", "foo", True),
             _p(4, "notepad.exe", "explorer.exe")]
    rows = aiprocs.scan(now=NOW, lister=lambda: procs)
    assert [(r["pid"], r["provider"], r["kind"]) for r in rows] == [
        (1, "Anthropic", "headless"), (3, "Google", "visible"), (2, "OpenAI", "background")]
    assert rows[0]["age_s"] == 7300 and rows[0]["rss_mb"] == 200 and rows[0]["started_by"] == "python.exe"


def test_render_names_counts_and_spend():
    rows = aiprocs.scan(now=NOW, lister=lambda: [_p(1, "claude.exe", "python.exe")])
    text = "\n".join(aiprocs.render(rows, {"Anthropic": 1.5}, 24))
    assert "Anthropic: 1 running (1 headless, 0 background, 0 visible), spend $1.50" in text
    assert "started by python.exe" in text


def test_nothing_running_says_so():
    assert "No AI agent process" in aiprocs.render([], {}, 24)[0]
