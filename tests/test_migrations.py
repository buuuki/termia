import json
import tempfile
import unittest
from pathlib import Path

from termia.config_io import load_store_data_from_json
from termia.constants import DEFAULT_TERMINAL_BACKGROUND, DEFAULT_TERMINAL_FOREGROUND
from termia.migrations import (
    CURRENT_CONNECTIONS_SCHEMA_VERSION,
    CURRENT_SCHEMA_VERSION,
    migrate_app_settings_payload,
    migrate_connections_payload,
    migrate_settings_payload,
)
from termia.models import AppSettings, StoreData
from termia.stores import ConnectionStore, SettingsStore


class MigrationTests(unittest.TestCase):
    def test_split_focus_legacy_defaults_migrate_once_and_survive_restart(self):
        old = {f"focus_split_{direction}": f"Ctrl+{direction.title()}"
               for direction in ("left", "right", "up", "down")}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            original = json.dumps({"app": {"keybindings": old}})
            path.write_text(original, encoding="utf-8")
            store = SettingsStore(path)
            for direction in ("left", "right", "up", "down"):
                self.assertEqual(store.app.keybindings[f"focus_split_{direction}"],
                                 f"Ctrl+Shift+{direction.title()}")
            self.assertEqual(path.read_text(encoding="utf-8"), original)
            store.save()
            self.assertEqual(SettingsStore(path).app.split_focus_shortcuts_version, 1)
            store.app.keybindings["focus_split_left"] = "Ctrl+Left"
            store.save()
            self.assertEqual(SettingsStore(path).app.keybindings["focus_split_left"], "Ctrl+Left")

    def test_split_focus_migration_preserves_custom_disabled_and_occupied_bindings(self):
        old = {"focus_split_left": "<Control>KP_Left", "focus_split_right": "Ctrl+Right",
               "focus_split_up": "", "focus_split_down": "Alt+Down",
               "snippet:example": "<Shift><Control>Right"}
        payload = {"keybindings": old}
        migrated, changed = migrate_app_settings_payload(payload)
        self.assertTrue(changed)
        bindings = migrated["keybindings"]
        self.assertEqual(bindings["focus_split_left"], "Ctrl+Shift+Left")
        for action in ("focus_split_right", "focus_split_up", "focus_split_down", "snippet:example"):
            self.assertEqual(bindings[action], old[action])
        self.assertEqual(old["focus_split_left"], "<Control>KP_Left")
        self.assertNotIn("split_focus_shortcuts_version", payload)
        self.assertEqual(migrate_app_settings_payload(migrated), (migrated, False))

    def test_missing_split_focus_default_does_not_override_an_occupied_shortcut(self):
        payload = {"keybindings": {"snippet:example": "Ctrl+Shift+Up"}}
        migrated, _changed = migrate_app_settings_payload(payload)
        self.assertEqual(migrated["keybindings"]["focus_split_up"], "")
        self.assertEqual(migrated["keybindings"]["snippet:example"], "Ctrl+Shift+Up")

    def test_split_focus_migration_never_writes_read_only_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            original = json.dumps({"app": {"keybindings": {"focus_split_left": "Ctrl+Left"}}})
            path.write_text(original, encoding="utf-8")
            store = SettingsStore(path, read_only=True)
            self.assertEqual(store.app.keybindings["focus_split_left"], "Ctrl+Shift+Left")
            store.save()
            self.assertEqual(path.read_text(encoding="utf-8"), original)

    def test_new_settings_store_initializes_notes_editor_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            values = SettingsStore(path).app.notes_editor

            self.assertEqual(values["foreground"], "#ffffff")
            self.assertEqual(values["background"], "#001b33")
            self.assertTrue(values["line_numbers"])
            self.assertFalse(path.exists())

    def test_notes_editor_preferences_survive_general_preferences_and_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = ConnectionStore(root / "connections.json", root / "settings.json",
                                    root / "statistics.json", root / "instance.lock",
                                    history_path=root / "history.jsonl")
            try:
                expected = {
                    "font": "Monospace", "size": 18,
                    "foreground": "#123456", "background": "#abcdef",
                    "visible": False, "line_numbers": False,
                }
                store.update_notes_editor(expected.copy())
                self.assertEqual(store.data.app.notes_editor, expected)
                store.update_app_settings(AppSettings(language="es"))
                self.assertEqual(store.data.app.notes_editor, expected)
                self.assertEqual(SettingsStore(root / "settings.json").app.notes_editor, expected)
            finally:
                store.close()

    def test_notes_editor_invalid_preferences_fall_back_safely(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            path.write_text(json.dumps({"app": {"notes_editor": {
                "font": 42, "size": "huge", "foreground": "invalid", "visible": "false",
                "visual": False, "line_numbers": "false",
            }}}), encoding="utf-8")
            values = SettingsStore(path).app.notes_editor
            self.assertEqual(values, {
                "font": "", "size": 12, "foreground": "#ffffff",
                "background": "#001b33", "visible": True, "line_numbers": True,
            })

    def test_legacy_password_shortcut_names_are_migrated(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            path.write_text(
                json.dumps({"app": {"sudo_password_shortcut": True, "sudo_password_enter": True}}),
                encoding="utf-8",
            )

            store = SettingsStore(path)

        self.assertTrue(store.app.send_password_shortcut)
        self.assertTrue(store.app.send_password_enter)
        store.save()
        saved_app = json.loads(path.read_text(encoding="utf-8"))["app"]
        self.assertNotIn("sudo_password_shortcut", saved_app)
        self.assertNotIn("sudo_password_enter", saved_app)
        self.assertTrue(saved_app["send_password_shortcut"])

    def test_future_schema_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            migrate_settings_payload({"schema_version": CURRENT_SCHEMA_VERSION + 1})

    def test_settings_migrate_legacy_terminal_palette_and_colors(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            path.write_text(
                json.dumps(
                    {
                        "app": {"keybindings": {"copy": "<Control><Shift>c"}},
                        "terminal": {
                            "font_family": "Ubuntu Mono",
                            "font_size": 13,
                            "foreground": "#839496",
                            "background": "#002b36",
                            "split_separator_thickness": 999,
                            "split_separator_color": "not-a-color",
                        },
                    }
                ),
                encoding="utf-8",
            )

            store = SettingsStore(path)

        self.assertEqual(store.app.keybindings["copy"], "Ctrl+Shift+C")
        self.assertEqual(store.terminal.foreground, DEFAULT_TERMINAL_FOREGROUND)
        self.assertEqual(store.terminal.background, DEFAULT_TERMINAL_BACKGROUND)
        self.assertEqual(store.terminal.split_separator_thickness, 32)
        self.assertEqual(store.terminal.split_separator_color, "#535860")

        store.save()
        saved = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(saved["schema_version"], CURRENT_SCHEMA_VERSION)

    def test_statistics_and_connections_get_schema_versions(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            connections_path = root / "connections.json"
            settings_path = root / "settings.json"
            statistics_path = root / "statistics.json"
            lock_path = root / "instance.lock"
            store = ConnectionStore(connections_path, settings_path, statistics_path, lock_path,
                                    history_path=root / "history.jsonl")
            try:
                store.data.app.debug_enabled = True
                store.save()
                store.save_statistics()
            finally:
                store.close()

            self.assertEqual(
                json.loads(connections_path.read_text())["schema_version"],
                CURRENT_CONNECTIONS_SCHEMA_VERSION,
            )
            self.assertEqual(json.loads(settings_path.read_text())["schema_version"], CURRENT_SCHEMA_VERSION)
            self.assertEqual(json.loads(statistics_path.read_text())["schema_version"], CURRENT_SCHEMA_VERSION)
            self.assertTrue(SettingsStore(settings_path).app.debug_enabled)

    def test_connections_schema_adds_empty_snippets_collection(self) -> None:
        migrated, changed = migrate_connections_payload(
            {
                "schema_version": 1,
                "groups": [],
                "servers": [{"id": "legacy", "name": "Legacy", "host": "legacy.test", "user": "user"}],
                "local_terminals": [],
                "workspaces": [],
            }
        )

        self.assertTrue(changed)
        self.assertEqual(migrated["schema_version"], CURRENT_CONNECTIONS_SCHEMA_VERSION)
        self.assertEqual(migrated["snippets"], [])
        self.assertEqual(migrated["snippet_categories"], [])
        self.assertEqual(migrated["servers"][0]["command_on_start"], "")

    def test_schema_four_uses_default_terminal_appearance_for_existing_records(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "connections.json"
            path.write_text(json.dumps({
                "schema_version": 4,
                "servers": [{"id": "ssh", "name": "SSH", "host": "example.invalid", "user": "synthetic"}],
                "local_terminals": [{"id": "local", "name": "Shell"}],
            }))
            imported = load_store_data_from_json(path, StoreData())
            self.assertEqual(imported.terminal_appearances, [])
            self.assertIsNone(imported.servers[0].terminal_appearance_id)
            self.assertIsNone(imported.local_terminals[0].terminal_appearance_id)
            self.assertEqual(json.loads(path.read_text())["schema_version"], 4)

    def test_existing_schema_two_snippets_gain_categories_and_startup_field(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "connections.json"
            path.write_text(
                json.dumps({
                    "schema_version": 2,
                    "groups": [],
                    "servers": [{"id": "legacy", "name": "Legacy", "host": "legacy.test", "user": "user"}],
                    "local_terminals": [], "workspaces": [],
                    "snippets": [{
                        "id": "old", "name": "Deploy", "content": "true",
                        "category": "Release", "scope": "global", "target_id": "",
                    }],
                }),
                encoding="utf-8",
            )
            store = ConnectionStore(
                path, root / "settings.json", root / "statistics.json",
                root / "lock", root / "history",
            )
            try:
                self.assertEqual(store.data.snippet_categories, ["Release"])
            finally:
                store.close()
            saved = json.loads(path.read_text(encoding="utf-8"))

        self.assertEqual(saved["schema_version"], CURRENT_CONNECTIONS_SCHEMA_VERSION)
        self.assertEqual(saved["snippet_categories"], ["Release"])
        self.assertEqual(saved["servers"][0]["command_on_start"], "")

    def test_connection_store_migrates_embedded_settings(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            connections_path = root / "connections.json"
            settings_path = root / "settings.json"
            statistics_path = root / "statistics.json"
            lock_path = root / "instance.lock"
            connections_path.write_text(
                json.dumps(
                    {
                        "groups": [{"id": "g", "name": "Legacy"}],
                        "servers": [],
                        "local_terminals": [],
                        "app": {"theme": "light"},
                        "terminal": {"font_size": 18},
                    }
                ),
                encoding="utf-8",
            )

            store = ConnectionStore(connections_path, settings_path, statistics_path, lock_path,
                                    history_path=root / "history.jsonl")
            try:
                self.assertEqual(store.data.app.theme, "light")
                self.assertEqual(store.data.terminal.font_size, 18)
                self.assertTrue(settings_path.exists())
            finally:
                store.close()

    def test_invalid_settings_are_backed_up_with_recovery_message(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            path.write_text("not json", encoding="utf-8")

            store = SettingsStore(path)

            backups = list(path.parent.glob("settings.json.invalid-*"))

        self.assertEqual(len(store.recovery_messages), 1)
        self.assertEqual(len(backups), 1)
