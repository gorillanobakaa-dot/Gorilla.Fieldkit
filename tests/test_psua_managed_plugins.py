"""Exercise actual provider uninstall commands against disposable profiles."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from fieldkit.psua import ui
from fieldkit.psua.actions import apply_action, list_undo
from fieldkit.psua.discovery import discover_all

ROOT = Path(__file__).resolve().parents[1]


def write(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")


class ManagedPluginTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory(prefix="psua-managed-")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.slug = "psua-fixture-" + uuid.uuid4().hex[:10]
        self.plugin_id = f"{self.slug}@psua-fixtures"

    def codex_fixture(self) -> tuple[Path, Path]:
        config = self.home / ".codex/config.toml"
        cache = self.home / ".codex/plugins/cache/psua-fixtures" / self.slug / "local"
        write(config, f'[plugins."{self.plugin_id}"]\nenabled = true\n')
        write(cache / ".codex-plugin/plugin.json", {"name": self.slug, "version": "1.0.0"})
        return config, cache

    def remove_via_cli(self, agent: str, name: str, tool: str) -> dict:
        item = next(item for item in discover_all(sandbox=self.home) if item.agent == agent and item.name == name)
        self.assertEqual(item.item_type, "native_plugin")
        self.assertTrue(item.removable)
        run = subprocess.run(
            [sys.executable, "-B", "-m", "fieldkit", "psua", "remove", item.id, "--yes", "--json",
             "--sandbox", str(self.home)],
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
        )
        result = json.loads(run.stdout)
        self.assertEqual(run.returncode, 0, result)
        self.assertEqual(result["results"][0]["native_provider"], tool)
        self.assertFalse(result["results"][0]["undo_available"])
        self.assertFalse(any(current.id == item.id for current in discover_all(sandbox=self.home)))
        self.assertFalse(list_undo(self.home))
        return result

    @unittest.skipUnless(shutil.which("codex") and sys.version_info >= (3, 11), "requires Codex CLI and TOML")
    def test_codex_removes_registration_and_cache(self) -> None:
        config, cache = self.codex_fixture()
        self.remove_via_cli("codex", self.plugin_id, "codex")
        self.assertNotIn(self.plugin_id, config.read_text(encoding="utf-8"))
        self.assertFalse(cache.exists())

    @unittest.skipUnless(shutil.which("codex") and sys.version_info >= (3, 11), "requires Codex CLI and TOML")
    def test_codex_removes_an_mcp_registration_with_its_native_command(self) -> None:
        config = self.home / ".codex/config.toml"
        write(config, f'[mcp_servers."{self.slug}"]\ncommand = "psua-fixture-never-executed"\n')
        self.remove_via_cli("codex", f"mcp:{self.slug}", "codex")
        self.assertNotIn(self.slug, config.read_text(encoding="utf-8"))

    @unittest.skipUnless(shutil.which("claude"), "requires Claude Code CLI")
    def test_claude_removes_user_registration_but_keeps_plugin_data(self) -> None:
        claude = self.home / ".claude"
        cache = claude / "plugins/cache/psua-fixtures" / self.slug / "1.0.0"
        registry = claude / "plugins/installed_plugins.json"
        data_file = claude / "plugins/data" / self.plugin_id / "fixture.txt"
        write(cache / ".claude-plugin/plugin.json", {"name": self.slug, "version": "1.0.0"})
        write(data_file, "preserve")
        write(claude / "settings.json", {"enabledPlugins": {self.plugin_id: True}})
        write(registry, {"version": 2, "plugins": {self.plugin_id: [
            {"scope": "user", "installPath": str(cache), "version": "1.0.0"},
        ]}})
        self.remove_via_cli("claude-code", self.plugin_id, "claude")
        self.assertNotIn(self.plugin_id, json.loads(registry.read_text(encoding="utf-8"))["plugins"])
        self.assertEqual(data_file.read_text(encoding="utf-8"), "preserve")

    @unittest.skipUnless(shutil.which("agy"), "requires Antigravity CLI")
    def test_antigravity_removes_the_shared_profile_plugin(self) -> None:
        plugin = self.home / ".gemini/config/plugins" / self.slug
        write(plugin / "plugin.json", {"name": self.slug, "version": "1.0.0", "description": "Uninstall test fixture"})
        self.remove_via_cli("antigravity-ide", self.slug, "agy")
        self.assertFalse(plugin.exists())

    @unittest.skipUnless(shutil.which("codex") and sys.version_info >= (3, 11), "requires Codex CLI and TOML")
    def test_tui_cancel_then_native_uninstall(self) -> None:
        config, cache = self.codex_fixture()
        frames = []
        keys = iter(("RIGHT", "TAB", "r", "ENTER", "r", "y", "q"))

        def next_key() -> str:
            key = next(keys)
            if key == "y":
                self.assertTrue(cache.exists())
                self.assertIn(self.plugin_id, config.read_text(encoding="utf-8"))
            return key

        with (
            patch.object(ui, "_read_key", side_effect=next_key),
            patch.object(ui, "_flush_frame", side_effect=lambda lines, **_: frames.append(" ".join(lines))),
            patch.object(ui, "render_abortable_progress", return_value=True),
            patch.object(ui.shutil, "get_terminal_size", return_value=ui.os.terminal_size((132, 34))),
        ):
            self.assertEqual(ui._run_tui_loop(self.home, None, False), 0)
        self.assertTrue(any("Cancelled. No items changed." in frame for frame in frames))
        self.assertTrue(any("Provider uninstall verified." in frame for frame in frames))
        self.assertFalse(cache.exists())

    @unittest.skipUnless(sys.version_info >= (3, 11), "requires TOML")
    def test_codex_does_not_report_success_when_registration_survives(self) -> None:
        self.codex_fixture()
        item = next(item for item in discover_all(sandbox=self.home) if item.name == self.plugin_id)
        with patch("fieldkit.psua.managed_plugins._run", return_value=json.dumps({"pluginId": self.plugin_id})):
            result = apply_action([item], "remove", state_dir=self.home)
        self.assertFalse(result["ok"])
        self.assertIsNone(result["op_id"])
