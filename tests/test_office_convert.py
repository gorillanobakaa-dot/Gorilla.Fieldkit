"""`fieldkit office convert`: stdlib formats, line slices, summary-only, and the Gorilla OpenCode JSON
session export (thought signatures stripped, tool calls paired with results)."""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

from fieldkit import cli
from fieldkit.office import convert


def test_convert_stdlib_formats_and_token_economy(tmp_path, monkeypatch):
    monkeypatch.setenv("GORILLA_OPENCODE_HOME", str(tmp_path / "go-home"))

    # 1. Plain text + line slicing + summary-only
    txt = tmp_path / "notes.txt"
    txt.write_text("\n".join(f"Line {i}" for i in range(1, 31)) + "\n", encoding="utf-8")
    rep_slice = convert.convert_file(txt, lines_spec="5:8")
    assert rep_slice["ok"] is True
    assert rep_slice["total_lines"] == 30
    assert rep_slice["line_range"] == "5:8"
    assert rep_slice["text"].splitlines() == ["Line 5", "Line 6", "Line 7", "Line 8"]
    assert Path(rep_slice["output_path"]).is_file()

    rep_sum = convert.convert_file(txt, summary_only=True)
    assert "text" not in rep_sum
    assert "Line 1" in rep_sum["preview"]

    # 2. CSV -> Markdown table
    csv_f = tmp_path / "metrics.csv"
    csv_f.write_text("model,tokens,ok\ngemini,1200,true\nclaude,900,true\n", encoding="utf-8")
    md_csv, _ = convert.convert_to_markdown(csv_f)
    assert "| model | tokens | ok |" in md_csv
    assert "| gemini | 1200 | true |" in md_csv

    # 3. HTML -> Markdown (strips <script> & <style>)
    html_f = tmp_path / "page.html"
    html_f.write_text(
        "<html><head><style>body{color:red}</style><script>alert(1)</script></head>"
        "<body><h1>Report</h1><p>Visit <a href='https://example.com'>Example</a>.</p></body></html>",
        encoding="utf-8",
    )
    md_html, _ = convert.convert_to_markdown(html_f)
    assert "# Report" in md_html
    assert "[Example](https://example.com)" in md_html
    assert "alert(1)" not in md_html

    # 4. Jupyter Notebook (.ipynb)
    nb_f = tmp_path / "demo.ipynb"
    nb_f.write_text(
        json.dumps({
            "metadata": {"kernelspec": {"language": "python"}},
            "cells": [
                {"cell_type": "markdown", "source": ["## Intro\n", "Hello world"]},
                {"cell_type": "code", "source": ["print(42)"], "outputs": [{"output_type": "stream", "text": ["42\n"]}]},
            ],
        }),
        encoding="utf-8",
    )
    md_nb, _ = convert.convert_to_markdown(nb_f)
    assert "## Intro" in md_nb
    assert "```python\nprint(42)\n```" in md_nb
    assert "42" in md_nb

    # 5. ZIP recursive archive conversion
    zf_path = tmp_path / "bundle.zip"
    with zipfile.ZipFile(zf_path, "w") as zf:
        zf.writestr("readme.txt", "Archive hello")
        zf.writestr("table.csv", "a,b\n1,2\n")
    md_zip, _ = convert.convert_to_markdown(zf_path)
    assert "Archive hello" in md_zip
    assert "| a | b |" in md_zip


def test_convert_gorilla_opencode_json_strips_thought_signature_and_pairs_tools(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GORILLA_OPENCODE_HOME", str(tmp_path / "go-home"))
    export_json = tmp_path / "session-export.json"
    payload = {
        "session": {"id": "sess-gorilla-1", "title": "Wave Audit", "started_in": str(tmp_path)},
        "messages": [
            {
                "role": "user",
                "created_at": 1760000001,
                "parts": [{"type": "text", "data": {"text": "Read the report"}}],
            },
            {
                "role": "assistant",
                "model": "gemini-4-carbon-medium",
                "created_at": 1760000005,
                "parts": [
                    {
                        "type": "reasoning",
                        "data": {"thinking": "Checking file", "thought_signature": "OPAQUE_SIG_BLOB_99999"},
                        "thoughtSignature": "OPAQUE_SIG_BLOB_88888",
                    },
                    {"type": "tool_call", "data": {"id": "tc-1", "name": "view", "input": {"file_path": "report.txt"}}},
                ],
            },
            {
                "role": "tool",
                "created_at": 1760000006,
                "parts": [
                    {"type": "tool_result", "data": {"tool_call_id": "tc-1", "name": "view", "content": "OK line 1", "is_error": False}}
                ],
            },
        ],
    }
    export_json.write_text(json.dumps(payload), encoding="utf-8")

    rc = cli.main(["office", "convert", str(export_json), "--json"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["messages_count"] == 3
    assert out["tool_calls_count"] == 1
    assert out["tool_results_count"] == 1
    assert out["tool_pairs_count"] == 1
    assert out["unmatched_tool_calls"] == []
    saved_md = Path(out["output_path"]).read_text(encoding="utf-8")
    assert "OPAQUE_SIG_BLOB" not in saved_md
    assert "tc-1" in saved_md
    assert "OK line 1" in saved_md
