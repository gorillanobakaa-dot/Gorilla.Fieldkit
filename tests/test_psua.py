"""Comprehensive unittest suite for PSUA (cross-OS, icons, launchers, analytics, actions, headless CLI)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parent.parent

from fieldkit.psua.actions import apply_action, list_undo, undo_operation
from fieldkit.psua.analytics import compute_analytics, save_report
from fieldkit.psua.desktop_launcher import write_portable_launchers
from fieldkit.psua.discovery import build_agent_roots, discover_all
from fieldkit.psua.icon_gen import generate_all_icons
from fieldkit.psua.practice import setup_practice_sandbox
from fieldkit.lifecycle import scorecard_cost
from fieldkit.psua.pricing import OVERHEAD_MODEL, estimate_api_value_usd, estimate_plugin_overhead_usd
from fieldkit.psua.timeparse import build_horizon_ladder, parse_window
from fieldkit.psua import ui


class TestPSUA(unittest.TestCase):
    def test_tui_preserves_footer_and_skips_unchanged_frames(self) -> None:
        output = Mock()
        output.isatty.return_value = True
        lines = ["Heading", "\033[1;97;44m" + "x" * 30, "Extra content", "Navigation"]
        with (
            patch.object(ui.sys, "stdout", output),
            patch.object(ui.shutil, "get_terminal_size", return_value=ui.os.terminal_size((12, 4))),
            patch.object(ui, "_LAST_FRAME", None),
        ):
            ui._flush_frame(lines, footer_rows=1)
            ui._flush_frame(lines, footer_rows=1)
        output.write.assert_called_once()
        frame = output.write.call_args.args[0]
        self.assertIn("\033[1;97;44mxxxxxxxxxx…\033[0m", frame)
        self.assertIn("Navigation", frame)
        self.assertNotIn("Extra content", frame)

    def test_windows_arrow_does_not_discard_the_following_command(self) -> None:
        keyboard = Mock()
        keyboard.getwch.side_effect = ["\xe0", "P", "c"]
        keyboard.kbhit.return_value = True
        with patch.object(ui.sys, "platform", "win32"), patch.dict(ui.sys.modules, msvcrt=keyboard):
            self.assertEqual(ui._read_key(), "DOWN")
            self.assertEqual(ui._read_key(), "c")

    @unittest.skipUnless(sys.platform == "win32", "Win32 console input records")
    def test_windows_ctrl_wheel_and_resize_events(self) -> None:
        import ctypes
        from fieldkit.psua.win_console import _Record, decode

        event = _Record()
        self.assertEqual(ctypes.sizeof(event), 20)
        event.type = 2
        event.data.mouse.flags = 4
        event.data.mouse.buttons = 120 << 16
        self.assertEqual(decode(event), "")
        event.data.mouse.modifiers = 8
        self.assertEqual(decode(event), "ZOOM_IN")
        event.data.mouse.buttons = (65536 - 120) << 16
        self.assertEqual(decode(event), "ZOOM_OUT")
        event.type = 4
        self.assertEqual(decode(event), "RESIZE")
        event.type = 1
        event.data.key.down = 1
        event.data.key.modifiers = 8
        for vk, expected in ((0xBB, "ZOOM_IN"), (0x6B, "ZOOM_IN"), (0xBD, "ZOOM_OUT"), (0x6D, "ZOOM_OUT")):
            event.data.key.vk = vk
            self.assertEqual(decode(event), expected)

    def test_provider_focus_spans_row_and_preserves_mark_with_no_color(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sandbox = Path(tmp)
            setup_practice_sandbox(sandbox)
            item = next(item for item in discover_all(sandbox=sandbox) if item.agent == "antigravity-ide")
            color = ui._render_provider_pane_lines(item.agent, [item], True, 0, {item.id}, 70, 3, True)
            plain = ui._render_provider_pane_lines(item.agent, [item], True, 0, {item.id}, 70, 3, False)
            self.assertTrue(color[2].startswith("\033[" + ui.style(ui.STYLE_FOCUS) + "m"))
            self.assertEqual(ui._vis_len(color[2]), 70)
            self.assertNotIn("\033", "".join(plain))
            self.assertIn(">> [x]", plain[2])
            self.assertIn("1 marked", plain[0])

    def test_tui_redraw_writes_only_the_changed_line(self) -> None:
        output = Mock()
        output.isatty.return_value = True
        with (
            patch.object(ui.sys, "stdout", output),
            patch.object(ui.shutil, "get_terminal_size", return_value=ui.os.terminal_size((40, 8))),
            patch.object(ui, "_LAST_FRAME", None),
        ):
            ui._flush_frame(["Header", "First", "Footer"])
            output.reset_mock()
            ui._flush_frame(["Header", "Second", "Footer"])
        output.write.assert_called_once_with("\033[2;1HSecond\033[K")

    def test_local_provider_removal_and_managed_items(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sandbox = root / "profile"
            setup_practice_sandbox(sandbox)
            codex_cache = sandbox / ".codex" / "plugins" / "cache" / "official" / "cache-only"
            codex_cache.mkdir(parents=True)
            claude_code_registry = sandbox / ".claude" / "plugins" / "installed_plugins.json"
            claude_code_registry.write_text(
                '{"version":2,"plugins":{"fixture@market":[{"scope":"user"}]}}', encoding="utf-8",
            )
            codex_config = sandbox / ".codex" / "config.toml"
            codex_config.write_text('[apps.connector_fixture]\nenabled=true\n', encoding="utf-8")
            desktop_config = sandbox / ".claude-desktop" / "claude_desktop_config.json"
            desktop_config.write_text('{"mcpServers":{"local-fixture":{"command":"fixture"}}}', encoding="utf-8")
            items = discover_all(sandbox=sandbox)
            by_name = {item.name: item for item in items}
            self.assertFalse(by_name["cache-only"].removable)
            self.assertFalse(by_name["fixture@market"].removable)
            self.assertFalse(by_name["app-fixture"].removable)
            names = {
                "ag-firebase-helper", "codex-refactor-bot", "claude-code-sql-audit",
                "claude-desktop-notion-bridge", "mcp:local-fixture",
            }
            selected = [item for item in items if item.name in names]
            self.assertEqual({item.name for item in selected}, names)
            result = apply_action(selected, "remove", state_dir=sandbox, backup_root=root / "backup")
            self.assertTrue(result["ok"], result["results"])
            self.assertTrue(names.isdisjoint({item.name for item in discover_all(sandbox=sandbox)}))
            self.assertTrue(undo_operation(result["op_id"], state_dir=sandbox)["ok"])
            self.assertTrue(names <= {item.name for item in discover_all(sandbox=sandbox)})

    def test_piped_tui_and_unconfirmed_remove_return_structured_errors(self) -> None:
        for args, code in (("tui", "TTY_REQUIRED"), ("remove", "CONFIRMATION_REQUIRED")):
            result = subprocess.run(
                [sys.executable, "-B", "-m", "fieldkit", "psua", args, "--json"], cwd=ROOT,
                capture_output=True, text=True, timeout=120,
            )
            self.assertEqual(result.returncode, 3)
            self.assertNotIn("\033", result.stdout)
            self.assertEqual(json.loads(result.stdout)["code"], code)

    def test_disable_preserves_existing_saved_copy_and_reports_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sandbox = Path(tmp)
            setup_practice_sandbox(sandbox)
            name = "ag-firebase-helper"
            item = next(item for item in discover_all(sandbox=sandbox) if item.name == name)
            original = Path(item.path)
            saved_copy = original.parent.parent / ".psua_disabled" / "plugins" / name
            saved_copy.mkdir(parents=True)
            sentinel = saved_copy / "original-backup.txt"
            sentinel.write_text("keep this saved copy", encoding="utf-8")
            run = subprocess.run(
                [sys.executable, "-B", "-m", "fieldkit", "psua", "disable", name,
                 "--sandbox", str(sandbox), "--json"],
                capture_output=True,
                text=True,
                cwd=ROOT,
            )

            result = json.loads(run.stdout)
            self.assertEqual(run.returncode, 1)
            self.assertFalse(result["ok"])
            self.assertTrue(original.is_dir())
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep this saved copy")
            self.assertEqual(list_undo(state_dir=sandbox), [])

    def test_undo_keeps_backup_when_plugin_has_been_reinstalled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sandbox = Path(tmp)
            setup_practice_sandbox(sandbox)
            item = next(item for item in discover_all(sandbox=sandbox) if item.name == "ag-firebase-helper")
            original = Path(item.path)
            config = (original / "plugin.json").read_bytes()
            result = apply_action([item], "disable", state_dir=sandbox)
            self.assertTrue(result["ok"])
            original.mkdir()
            (original / "plugin.json").write_text('{"new": true}', encoding="utf-8")

            blocked = undo_operation(state_dir=sandbox)
            self.assertFalse(blocked["ok"])
            self.assertEqual(blocked["pending"], [item.name])
            self.assertEqual((original / "plugin.json").read_text(encoding="utf-8"), '{"new": true}')
            self.assertEqual(list_undo(state_dir=sandbox)[0]["op_id"], result["op_id"])

            original.rename(sandbox / "reinstalled")
            self.assertTrue(undo_operation(state_dir=sandbox)["ok"])
            self.assertEqual((original / "plugin.json").read_bytes(), config)

    def test_time_parser_and_ladder(self) -> None:
        self.assertEqual(parse_window("last 10 minutes").seconds, 600)
        self.assertEqual(parse_window("24h").seconds, 86400)
        self.assertEqual(parse_window("last 7 days").seconds, 7 * 86400)
        self.assertEqual(parse_window("last 10 years").seconds, 10 * 365 * 86400)
        ladder = build_horizon_ladder()
        self.assertGreaterEqual(len(ladder), 50)
        self.assertEqual(ladder[0].label, "10m")
        self.assertEqual(ladder[-1].label, "10y")

    def test_cross_os_roots(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "portable_user"
            fake_home.mkdir()
            for plat in ("win32", "darwin", "linux"):
                roots = build_agent_roots(user_home=fake_home, platform_name=plat)
                self.assertGreaterEqual(len(roots), 8)

    def test_icons_and_portable_launchers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            icons = generate_all_icons(tdir / "assets")
            for k in ("ico", "png", "svg", "icns"):
                self.assertTrue(Path(icons[k]).exists())
                self.assertGreater(Path(icons[k]).stat().st_size, 100)
            artwork = Path(icons["ico"]).read_bytes()
            bundle = write_portable_launchers(tdir)
            self.assertEqual(Path(bundle["assets"]["ico"]).read_bytes(), artwork)
            self.assertEqual(int.from_bytes(artwork[4:6], "little"), 7)
            self.assertTrue(Path(bundle["windows_launcher"]).exists())
            self.assertTrue(Path(bundle["macos_command"]).exists())
            self.assertTrue((Path(bundle["macos_app"]) / "Contents" / "Info.plist").exists())
            self.assertTrue(Path(bundle["linux_launcher"]).exists())

    def test_pricing_math(self) -> None:
        table = scorecard_cost.prices()
        want = table["claude-sonnet-4-6"][0]["input"]
        self.assertAlmostEqual(estimate_api_value_usd("claude-sonnet-4-6", (1_000_000, 0, 0, 0)), want, places=4)
        # the same model through the cost tool's own door gives the same figure
        tok = {"input": 1_000_000, "output": 0, "cache_read": 0, "cache_write_5m": 0, "cache_write_1h": 0}
        self.assertAlmostEqual(scorecard_cost.dollars(tok, scorecard_cost.price_of(table, "claude-sonnet-4-6")), want, places=4)
        # a model the table lacks is unpriced, never a guess
        self.assertIsNone(estimate_api_value_usd("no-such-model-1", (1_000_000, 0, 0, 0)))
        self.assertIn(OVERHEAD_MODEL, table)
        self.assertGreater(estimate_plugin_overhead_usd(1000, 100), 0.0)

    def test_practice_sandbox_discovery_analytics_actions_undo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sb = Path(tmp) / "sandbox"
            res = setup_practice_sandbox(sb)
            self.assertEqual(res["count"], 10)

            items = discover_all(sandbox=sb)
            self.assertEqual(len(items), 10)

            rep = compute_analytics(items, window_spec="10y", sandbox=sb, include_ladder=True)
            self.assertEqual(rep["summary"]["total_items"], 10)
            self.assertGreater(rep["windows"][0]["measured_calls"], 0)
            self.assertGreater(rep["windows"][0]["measured_cost_usd"], 0.0)

            out_md = save_report(rep, Path(tmp) / "reports", fmt="md")
            self.assertTrue(out_md.exists())

            b_res = apply_action(items[:2], "backup", backup_root=Path(tmp) / "backups", state_dir=sb)
            self.assertTrue(b_res["ok"])
            self.assertTrue(Path(b_res["markdown_bundle"]).exists())

            d_res = apply_action([items[0]], "disable", state_dir=sb)
            self.assertTrue(d_res["ok"])
            after_disable = [i for i in discover_all(sandbox=sb) if i.name == items[0].name][0]
            self.assertEqual(after_disable.status, "disabled")

            u_res = undo_operation(state_dir=sb)
            self.assertTrue(u_res["ok"])
            after_undo = [i for i in discover_all(sandbox=sb) if i.name == items[0].name][0]
            self.assertEqual(after_undo.status, "enabled")

    def test_headless_json_cli(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-m", "fieldkit", "psua", "self-check", "--json"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0)
        data = json.loads(proc.stdout)
        self.assertTrue(data["ok"])


class TestPsuaInsideFieldkit(unittest.TestCase):
    def test_journal_and_prefs_live_in_the_fieldkit_home_not_beside_the_code(self) -> None:
        from fieldkit.psua import actions
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {"FIELDKIT_HOME": tmp}):
            self.assertEqual(actions._app_root(), Path(tmp) / "psua")
            self.assertEqual(ui._prefs_path(), Path(tmp) / "psua" / "psua_prefs.json")
        with patch.dict("os.environ", {}, clear=False) as env:
            env.pop("FIELDKIT_HOME", None)
            root = actions._app_root()
            self.assertEqual(root, Path.home() / ".fieldkit" / "psua")
            self.assertNotIn(Path(actions.__file__).parent, root.parents)

    def test_the_colours_come_from_the_one_fieldkit_palette(self) -> None:
        from fieldkit.psua.tui_theme import DEFAULT_THEME, THEMES
        from fieldkit.ui import theme
        self.assertIn(DEFAULT_THEME, THEMES)
        self.assertTrue(set(THEMES) <= set(theme.themes()))
        self.assertFalse((Path(__file__).resolve().parent.parent / "fieldkit" / "psua" / "palette_proposals.json").exists())

    def test_help_at_any_depth_runs_nothing(self) -> None:
        from fieldkit.psua import cli
        for line in (["undo", "--help"], ["undo", "-h"], ["list", "--help"]):
            with patch.object(cli, "undo_operation") as undo, patch("builtins.print"):
                self.assertEqual(cli.main(line), 0)
            undo.assert_not_called()


if __name__ == "__main__":
    unittest.main()
