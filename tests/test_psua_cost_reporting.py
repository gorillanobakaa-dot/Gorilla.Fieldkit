"""Regression tests for usage attribution, period controls, and exports."""

import csv
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from fieldkit.psua import cli, ui
from fieldkit.psua.analytics import compute_analytics, save_report, summarize_report
from fieldkit.psua.discovery import DiscoveredItem, ScanAborted


def _write_log(root, path, rows):
    log = root / path
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")


class CostReportTests(unittest.TestCase):
    def test_counts_unique_recorded_usage_and_only_prices_known_models(self):
        now = datetime.now(timezone.utc)
        ts = (now - timedelta(hours=1)).isoformat()
        future = (now + timedelta(hours=1)).isoformat()

        def claude(model, event_id, output, timestamp=ts):
            return {
                "timestamp": timestamp,
                "message": {
                    "id": event_id, "model": model,
                    "usage": {"input_tokens": 1_000_000, "output_tokens": output},
                },
            }

        def codex(cached, timestamp=ts):
            return {
                "type": "event_msg", "timestamp": timestamp,
                "payload": {
                    "type": "token_count",
                    "info": {
                        "last_token_usage": {"input_tokens": 1_000_000, "cached_input_tokens": cached},
                        "total_token_usage": {"input_tokens": 1_000_000, "cached_input_tokens": cached},
                    },
                },
            }

        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            _write_log(home, ".claude/projects/one.jsonl", [
                claude("claude-sonnet-4-6", "known", 0),
                claude("claude-sonnet-4-6", "known", 100_000),
                claude("unknown-sonnet", "unknown", 100),
                claude("claude-sonnet-4-6", "future", 100_000, future),
            ])
            _write_log(home, ".claude/projects/two.jsonl", [claude("claude-sonnet-4-6", "known", 0)])

            usage = codex(100_000)
            unrelated = codex(200_000)
            unrelated["payload"]["type"] = "other_event"
            codex_rows = [
                {"type": "session_meta", "payload": {"id": "session"}},
                {"type": "turn_context", "payload": {"model": "gpt-5.3-codex"}},
                usage, usage, codex(500_000), unrelated,
            ]
            _write_log(home, ".codex/sessions/copy-a.jsonl", codex_rows)
            _write_log(home, ".codex/sessions/copy-b.jsonl", codex_rows)
            _write_log(home, ".codex/sessions/other.jsonl", [codex(100_000)])
            report = compute_analytics([], "7d", sandbox=home, include_ladder=True)

        primary = report["windows"][0]
        self.assertEqual((primary["measured_calls"], primary["priced_calls"], primary["unpriced_calls"]), (5, 3, 2))
        self.assertAlmostEqual(primary["by_agent"]["claude-code"]["cost_usd"], 4.50)
        self.assertAlmostEqual(primary["by_agent"]["codex"]["cost_usd"], 2.555)
        self.assertAlmostEqual(primary["measured_cost_usd"], 7.055)
        self.assertIsNone(report["billing"]["actual_paid_usd"])
        self.assertEqual(len({row["seconds"] for row in report["windows"]}), len(report["windows"]))

    def test_picker_can_move_back_to_current_period(self):
        with (
            patch.object(ui, "_flush_frame") as draw,
            patch.object(ui, "_read_key", side_effect=["DOWN", "UP", "ENTER"]),
        ):
            self.assertEqual(ui._choose_cost_period("24h", True), "24h")
        self.assertTrue(any("Last 3 days" in line and ui.style(ui.STYLE_FOCUS) in line for line in draw.call_args_list[1].args[0]))
        self.assertIsNone(ui._adjacent_cost_period("10m", "b"))
        self.assertIsNone(ui._adjacent_cost_period("10y", "w"))
        self.assertEqual(ui._adjacent_cost_period("2d", "b"), "24h")

    def test_cost_screen_export_keeps_period_after_aborted_refresh(self):
        with tempfile.TemporaryDirectory() as temp:
            sandbox = Path(temp)
            frames = []
            keys = ["3", "w", "w", "b", "b", "/", "w", "l", "e", "ENTER", "q"]

            def refresh(items, window_spec, include_ladder, **_):
                if window_spec == "3d" and frames and any("Report period   Last 2 days" in row for row in frames[-1]):
                    raise ScanAborted()
                return compute_analytics(items, window_spec, sandbox=sandbox, include_ladder=include_ladder)

            with (
                patch.object(ui, "discover_all", return_value=[]),
                patch.object(ui, "compute_analytics", side_effect=refresh),
                patch.object(ui, "run_slash_command_palette", return_value="/analytics 2d"),
                patch.object(ui, "ask_report_dir_interactive", return_value=sandbox),
                patch.object(ui.shutil, "get_terminal_size", return_value=os.terminal_size((60, 20))),
                patch.object(ui, "_read_key", side_effect=keys),
                patch.object(ui, "_flush_frame", side_effect=lambda lines, **_: frames.append(lines)),
            ):
                self.assertEqual(ui._run_tui_loop(sandbox, None, False), 0)
            result = next(sandbox.glob("psua_analytics_*.md")).read_text(encoding="utf-8")

        visible_periods = [
            row.strip().split("Last ", 1)[1].split("   ", 1)[0]
            for frame in frames for row in frame if row.strip().startswith("Report period   Last ")
        ]
        self.assertEqual(visible_periods[:6], ["24 hours", "3 days", "7 days", "3 days", "24 hours", "2 days"])
        self.assertEqual(visible_periods[-3:], ["2 days", "2 days", "2 days"])
        self.assertIn("Periods overlap", "\n".join(frames[-1]))
        self.assertIn("[E] EXPORT REPORT", "\n".join(frames[-1]))
        self.assertTrue(any("Spreadsheet (.csv)" in line for frame in frames for line in frame))
        self.assertLessEqual(len(frames[-1]), 19)
        self.assertIn("**Period** — Last 2 days", result)
        self.assertIn("**Actual amount paid** — Unavailable", result)
        self.assertIn("**Estimated API value** — Unavailable", result)
        self.assertIn("## Compare periods", result)


    def test_export_focus_is_visible_and_keyboard_operable_at_compact_width(self):
        for use_color in (True, False):
            with self.subTest(use_color=use_color):
                keys = ["3", "TAB", "SHIFT_TAB", "ENTER", "ESC", "q"]
                frames = []

                def draw(lines, **_):
                    frames.append([ui._fit_line(line, 59) for line in lines])

                with (
                    patch.object(ui, "discover_all", return_value=[]),
                    patch.object(ui, "compute_analytics", return_value={"primary_window": "24h"}),
                    patch.object(ui.shutil, "get_terminal_size", return_value=os.terminal_size((60, 20))),
                    patch.object(ui, "_read_key", side_effect=keys),
                    patch.object(ui, "_flush_frame", side_effect=draw),
                ):
                    self.assertEqual(ui._run_tui_loop(None, None, use_color), 0)

                initial, tabbed, returned, reopened = [frame for frame in frames if any(
                    "Report period   " in line for line in frame
                )]
                self.assertEqual(initial[5], returned[5])
                self.assertEqual(initial[5], reopened[5])
                self.assertIn("> [E] EXPORT REPORT", initial[5])
                self.assertIn("> [P] Choose period", tabbed[6])
                self.assertNotIn("> [E]", tabbed[5])
                self.assertIn("[q] Quit", " ".join(ui._screen_text(initial)))
                self.assertIn("Enter: Open", initial[5])
                if use_color:
                    self.assertIn(ui.style(ui.STYLE_EXPORT_FOCUSED), initial[5])
                    self.assertIn(ui.style(ui.STYLE_EXPORT), tabbed[5])
                    self.assertIn(ui.style(ui.STYLE_REPORT_FOCUSED), tabbed[6])
                format_frame = next(frame for frame in frames if any(ui._screen_text([line])[0].strip() == "Export report" for line in frame))
                picked = next(line for line in format_frame if "> Markdown" in line)
                self.assertEqual(ui._vis_len(picked), 59)
                if use_color:
                    self.assertIn(ui.style(ui.STYLE_FOCUS), picked)


    def test_all_formats_export_usage_inventory_and_periods(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            item = DiscoveredItem("fixture", "skill", "codex", "=sample, șablon", "enabled", str(folder / "sample"))
            report = compute_analytics([item], "7d", sandbox=folder, include_ladder=True)
            window_count = len(report["windows"])
            results = {ext: save_report(report, folder, ext) for ext in ("txt", "md", "csv", "json")}
            self.assertEqual(json.loads(results["json"].read_text(encoding="utf-8")), report)
            plain = results["txt"].read_text(encoding="utf-8")
            self.assertIn("Period — Last 7 days", plain)
            self.assertIn("Usage by AI app", plain)
            self.assertIn("Compare periods", plain)
            self.assertIn(item.name, plain)
            self.assertNotIn("**Period**", plain)
            markdown = results["md"].read_text(encoding="utf-8")
            self.assertIn("**Period** — Last 7 days", markdown)
            self.assertIn(item.name, markdown)
            with results["csv"].open(encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            totals = [row for row in rows if row["record_type"] == "window_total"]
            usage = [row for row in rows if row["record_type"] == "app_usage"]
            inventory = [row for row in rows if row["record_type"] == "inventory_item"]
            self.assertEqual(len(totals), window_count)
            self.assertEqual(len(usage), window_count * len(report["providers"]))
            self.assertEqual({row["selected_window"] for row in rows}, {"7d"})
            self.assertEqual({row["actual_paid_usd"] for row in rows}, {""})
            self.assertEqual(totals[0]["api_value_usd"], "")
            self.assertEqual(inventory[0]["name"], "'" + item.name)
            self.assertTrue(any(row["price_source"].startswith("https://") for row in rows))
            self.assertEqual(sorted(path.suffix for path in folder.iterdir()), [".csv", ".json", ".md", ".txt"])
            with self.assertRaisesRegex(ValueError, "Unknown report format"):
                save_report(report, folder, "unsupported")


    def test_headless_summary_can_be_read_or_exported_without_a_prompt(self):
        with tempfile.TemporaryDirectory() as temp:
            output = io.StringIO()
            sandbox = Path(temp)
            with redirect_stdout(output):
                self.assertEqual(cli.main(["show", "analytics", "7d", "--json", "--summary", "--sandbox", temp]), 0)
            displayed = json.loads(output.getvalue())
            self.assertEqual(displayed["scope"], "usage_summary")
            self.assertEqual(displayed["primary_period"], "7d")
            self.assertEqual(len(displayed["windows"]), 1)
            self.assertIsNone(displayed["actual_paid_usd"])
            self.assertIsNone(displayed["windows"][0]["api_value_usd"])
            self.assertIn("codex", displayed["windows"][0]["by_app"])
            self.assertNotIn("items", displayed)
            self.assertEqual(len(output.getvalue().splitlines()), 1)
            output = io.StringIO()
            with redirect_stdout(output), patch.object(cli, "ask_report_dir_interactive") as prompt:
                self.assertEqual(cli.main([
                    "export", "report", "7d", "--summary", "--json", "--sandbox", temp,
                    "--out", str(sandbox / "reports"),
                ]), 0)
            prompt.assert_not_called()
            export_path = Path(json.loads(output.getvalue())["saved_to"])
            compact = export_path.read_text(encoding="utf-8")
            self.assertEqual(export_path.suffix, ".json")
            self.assertEqual(len(compact.splitlines()), 1)
            full = compute_analytics([], "7d", sandbox=sandbox)
            exported_summary = json.loads(compact)
            self.assertEqual(exported_summary["windows"], summarize_report(full)["windows"])
            self.assertLess(len(compact.encode("utf-8")), len(json.dumps(full).encode("utf-8")))


if __name__ == "__main__":
    unittest.main()
