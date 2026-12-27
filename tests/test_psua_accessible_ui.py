"""Regression coverage for the visible keyboard and clipboard workflows."""

import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fieldkit.psua import ui
from fieldkit.psua import desktop_launcher
from fieldkit.psua.discovery import DiscoveredItem
from fieldkit.psua.tui_theme import DEFAULT_THEME, THEMES, load_theme, save_theme, style


class AccessibleUiTests(unittest.TestCase):
    def test_keyboard_text_selection_and_copy_strip_styles(self) -> None:
        with (
            patch.object(ui, "_read_key", side_effect=["DOWN", "COPY_TEXT"]),
            patch.object(ui, "_flush_frame"),
            patch.object(ui, "copy_text", return_value=True) as copy,
        ):
            self.assertIn("Text copied", ui._copy_screen(["\x1b[36mFirst\x1b[0m", "Second"], False))
        copy.assert_called_once_with("First")

    def test_copy_all_leaves_plugin_marks_unchanged(self) -> None:
        with (
            patch.object(ui, "_read_key", side_effect=["DOWN", "SELECT_TEXT", "ENTER"]),
            patch.object(ui, "_flush_frame"),
            patch.object(ui, "copy_text", return_value=True) as copy,
        ):
            self.assertIn("Text copied", ui._copy_screen(["[x] Example", "[ ] Sample"], False))
        copy.assert_called_once_with("[x] Example\n[ ] Sample")

    def test_report_picker_preserves_font_and_allows_zoom(self) -> None:
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.object(ui, "_read_key", side_effect=["ZOOM_IN", "ESC"]),
            patch.object(ui, "_flush_frame") as draw,
            patch.object(ui, "set_console_font_size", return_value=26) as font,
            patch.object(ui, "enable_ansi_and_utf8") as configure,
            patch.object(ui, "resolve_desktop_dir", return_value=Path(temp)),
            patch.object(ui, "load_preferred_report_dir", return_value=None),
            patch.object(ui, "_CURRENT_FONT_PX", 24),
        ):
            self.assertIsNone(ui.ask_report_dir_interactive(Path(temp), use_color=False))
        configure.assert_not_called()
        font.assert_called_once_with(26)
        self.assertTrue(any("Where would you like to save" in call.args[0][0] for call in draw.call_args_list))

    @unittest.skipUnless(sys.platform == "win32", "Windows shell folders")
    def test_windows_desktop_lookup_preserves_profile_boundary(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp).resolve()
            with patch.object(desktop_launcher, "_windows_desktop") as system_desktop:
                self.assertEqual(desktop_launcher.resolve_desktop_dir(fixture), fixture / "Desktop")
            system_desktop.assert_not_called()
            # the person's own profile: the system is asked and its answer is taken. (The original asked for the real
            # Desktop of this computer; a test runner has a made-up home with no Desktop in it.)
            with patch.object(desktop_launcher, "_windows_desktop", return_value=fixture) as system_desktop:
                self.assertEqual(desktop_launcher.resolve_desktop_dir(), fixture)
            system_desktop.assert_called_once()

    def test_mark_all_is_idempotent_and_skips_protected_items(self) -> None:
        items = [
            DiscoveredItem("codex:plugin:one", "plugin", "codex", "one", "enabled", "one"),
            DiscoveredItem("codex:plugin:two", "plugin", "codex", "two", "enabled", "two"),
            DiscoveredItem("codex:plugin:system", "plugin", "codex", "system", "builtin", "system", removable=False),
        ]
        frames = []
        with (
            patch.object(ui, "discover_all", return_value=items),
            patch.object(ui, "compute_analytics", return_value={}),
            patch.object(ui.shutil, "get_terminal_size", return_value=os.terminal_size((140, 32))),
            patch.object(ui, "_read_key", side_effect=["RIGHT", "TAB", "SPACE", "a", "MARK_ALL", "n", "q"]),
            patch.object(ui, "_flush_frame", side_effect=lambda lines, **_: frames.append(" ".join(lines))),
        ):
            self.assertEqual(ui._run_tui_loop(None, None, False), 0)
        self.assertTrue(any("Marked: 1" in frame for frame in frames))
        self.assertGreaterEqual(sum("Marked: 2" in frame for frame in frames), 2)
        self.assertIn("Marked: 0", frames[-1])
        self.assertNotIn("[x] [BUILTIN", " ".join(frames))

    def test_undo_pages_and_restores_marked_changes(self) -> None:
        entries = [{"op_id": str(i), "action": "disable", "item_names": [f"fixture-{i}"]} for i in range(15)]
        frames = []
        keys = ["u", *["DOWN"] * 11, "SPACE", "DOWN", "SPACE", "ENTER", "q"]
        with (
            patch.object(ui, "discover_all", return_value=[]),
            patch.object(ui, "compute_analytics", return_value={}),
            patch.object(ui, "list_undo", return_value=entries),
            patch.object(ui, "undo_operation", return_value={"ok": True, "restored": [{"name": "fixture"}]}) as undo,
            patch.object(ui.shutil, "get_terminal_size", return_value=os.terminal_size((120, 29))),
            patch.object(ui, "_read_key", side_effect=keys),
            patch.object(ui, "_flush_frame", side_effect=lambda lines, **_: frames.append(" ".join(lines))),
        ):
            self.assertEqual(ui._run_tui_loop(None, None, False), 0)
        self.assertTrue(any("Change 13 of 15" in frame and "fixture-12" in frame for frame in frames))
        self.assertEqual([call.kwargs["op_id"] for call in undo.call_args_list], ["11", "12"])

    def test_commands_precede_data_and_lists_share_their_focus_band(self) -> None:
        items = [
            DiscoveredItem("fixture-plugin", "plugin", "codex", "Example plugin", "enabled", "plugin"),
            DiscoveredItem("fixture-skill", "skill", "codex", "Example skill", "enabled", "skill"),
        ]
        entries = [{"op_id": "fixture", "action": "disable", "item_names": ["Earlier change"]}]
        for use_color in (True, False):
            with self.subTest(use_color=use_color):
                frames = []
                with (
                    patch.object(ui, "discover_all", return_value=items),
                    patch.object(ui, "compute_analytics", return_value={}),
                    patch.object(ui, "list_undo", return_value=entries),
                    patch.object(ui.shutil, "get_terminal_size", return_value=os.terminal_size((60, 20))),
                    patch.object(ui, "_read_key", side_effect=[*["RIGHT"] * 5, "q"]),
                    patch.object(ui, "_flush_frame", side_effect=lambda lines, **_: frames.append(lines)),
                ):
                    self.assertEqual(ui._run_tui_loop(None, None, use_color), 0)

                home, plugins, skills, costs, undo, guide = frames
                pairs = [
                    (home, "[Enter]", "1. Plugins"),
                    (plugins, "Details", "Example plugin"),
                    (skills, "Details", "Example skill"),
                    (undo, "Restore marked", "Earlier change"),
                ]
                for frame, control, item in pairs:
                    action_index = next(i for i, line in enumerate(frame) if control in line and i >= 4)
                    item_index = next(i for i, line in enumerate(frame) if item in line and i >= 4)
                    focus_row = frame[item_index]
                    self.assertLess(action_index, item_index)
                    self.assertIn(">", focus_row)
                    self.assertEqual(ui._vis_len(focus_row), 57)
                    if use_color:
                        self.assertIn(ui.style(ui.STYLE_FOCUS), focus_row)
                        self.assertIn(ui.style(ui.STYLE_TAB_ACTIVE), frame[action_index])
                    else:
                        self.assertNotIn("\x1b[", focus_row)
                self.assertTrue(any("EXPORT REPORT" in line for line in costs))
                self.assertTrue(any("Change topic" in line for line in guide))

    def test_keyboard_theme_choice_is_profile_local_and_saved(self) -> None:
        keys = ["t", *["DOWN"] * 5, "ENTER", "q"]
        frames = []
        with tempfile.TemporaryDirectory() as folder:
            sandbox = Path(folder)
            path = ui._theme_path(sandbox, None)
            self.assertEqual(load_theme(path), DEFAULT_THEME)
            with (
                patch.object(ui, "_ACTIVE_THEME", DEFAULT_THEME),
                patch.object(ui, "discover_all", return_value=[]),
                patch.object(ui, "compute_analytics", return_value={}),
                patch.object(ui, "_read_key", side_effect=keys),
                patch.object(ui, "_flush_frame", side_effect=lambda lines, **_: frames.append(lines)),
            ):
                self.assertEqual(ui._run_tui_loop(sandbox, None, True), 0)
            self.assertEqual(load_theme(path), "warm-archival")
            self.assertEqual(len(THEMES), 9)
            self.assertIn("[T] Theme", " ".join(frames[0]))
            self.assertIn("Theme saved: Warm Archival", " ".join(frames[-1]))
            self.assertIn(style("masthead", "warm-archival"), " ".join(frames[-1][:2]))

            with (
                patch.object(ui, "_read_key", side_effect=["UP", "ESC"]),
                patch.object(ui, "_flush_frame"),
            ):
                self.assertIsNone(ui._choose_theme("warm-archival", False))
            self.assertEqual(load_theme(path), "warm-archival")
            path.write_text('{ "theme": "paper-and-ink" }', encoding="utf-8")
            self.assertEqual(load_theme(path), DEFAULT_THEME)
            path.write_text("invalid JSON", encoding="utf-8")
            self.assertEqual(load_theme(path), DEFAULT_THEME)
            save_theme(path, "midnight-mint")
            self.assertEqual(load_theme(path), "midnight-mint")

    def test_theme_surface_repaints_unstyled_text_on_change(self) -> None:
        output = io.StringIO()
        with (
            patch.object(output, "isatty", return_value=True),
            patch.object(ui.sys, "stdout", output),
            patch.object(ui.shutil, "get_terminal_size", return_value=os.terminal_size((60, 8))),
            patch.object(ui, "_ACTIVE_THEME", DEFAULT_THEME),
            patch.object(ui, "_PAINT_SURFACE", True),
            patch.object(ui, "_LAST_SURFACE", ""),
            patch.object(ui, "_LAST_FRAME", None),
        ):
            ui._flush_frame([ui._c("Result", ui.STYLE_TAB_ACTIVE, True) + " Plain"])
            with patch.object(ui, "_ACTIVE_THEME", "warm-archival"):
                ui._flush_frame(["Plain"])
        light = f"\033[{style('body', 'warm-archival')}m"
        self.assertIn(light + "Plain" + light, output.getvalue())
        self.assertIn("\033[7;1H" + light, output.getvalue())

    def test_matte_theme_has_explicit_background_in_every_zone_and_docked_footer(self) -> None:
        import re

        for theme in ("warm-archival", "sage-ledger", "matte-e-ink", "dusk-sepia"):
            with self.subTest(theme=theme):
                output = io.StringIO()
                with (
                    patch.object(output, "isatty", return_value=True),
                    patch.object(ui.sys, "stdout", output),
                    patch.object(ui.shutil, "get_terminal_size", return_value=os.terminal_size((80, 28))),
                    patch.object(ui, "_ACTIVE_THEME", theme),
                    patch.object(ui, "_PAINT_SURFACE", True),
                    patch.object(ui, "_LAST_SURFACE", ""),
                    patch.object(ui, "_LAST_FRAME", None),
                ):
                    lines = [
                        *ui._build_top_lines("home", 80, True),
                        ui._c("Usage records by app", "body_bold", True),
                        *ui._home_usage_rows({}, True),
                        ui._hairline(80, True),
                        ui._footer_surface("Theme saved", 80, True, success=True),
                        ui._navigation_footer(80, True),
                        ui._footer_surface("F2: Copy text", 80, True),
                    ]
                    ui._flush_frame(lines, footer_rows=4, dock_footer=True)
                frame = output.getvalue()
                sequences = re.findall(r"\x1b\[([0-9;]+)m", frame)
                self.assertTrue(sequences)
                self.assertTrue(all(";38;2;" in code and ";48;2;" in code for code in sequences))
                self.assertIn("\033[26;1H", frame)
                footer = frame.split("\033[26;1H", 1)[1].split("\033[27;1H", 1)[0]
                self.assertIn("[q]", footer)
                key_styles = re.findall(r"\x1b\[([0-9;]+)m\[[^\]]+\]", footer)
                self.assertTrue(key_styles)
                self.assertEqual(set(key_styles), {style("command", theme)})
                self.assertNotIn("||", frame)


    @unittest.skipUnless(sys.platform == "win32", "Windows console records")
    def test_windows_distinguishes_copy_shortcuts_from_mark_all(self) -> None:
        from fieldkit.psua.win_console import _Record, decode

        record = _Record()
        record.type = 1
        record.data.key.down = 1
        record.data.key.vk = 0x41
        record.data.key.modifiers = 0x08
        self.assertEqual(decode(record), "MARK_ALL")
        record.data.key.modifiers |= 0x10
        self.assertEqual(decode(record), "SELECT_TEXT")
        record.data.key.vk = 0x43
        record.data.key.char = "\x03"
        self.assertEqual(decode(record), "COPY_TEXT")
