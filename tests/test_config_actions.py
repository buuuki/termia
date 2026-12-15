import json
import os
import stat
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from types import MethodType, SimpleNamespace
from unittest.mock import Mock, patch

from termia import config_io
from termia.config_actions import ConfigActionsMixin, Gio, GLib, Gtk
from termia.config_io import (
    atomic_write,
    read_connections_payload,
    write_connections_file,
)
from termia.dialog_actions import add_dialog_action_button
from termia.dialog_window import DialogWindow
from termia.i18n import translate_key
from termia.models import (
    LocalTerminalProfile,
    NoteCategory,
    Server,
    StoreData,
    TerminalAppearance,
)
from termia.notes_io import encode_notes_export, write_notes_file
from termia.profile_transaction import sync_directory
from termia.stores import ConnectionStore


class DataLocationsTests(unittest.TestCase):
    def test_all_locations_fit_without_scrolling_in_each_language(self):
        if not Gtk.init_check():
            self.skipTest("GTK display unavailable")
        paths = ConfigActionsMixin.data_location_paths(None)
        for language in ("en", "es", "ca"):
            for long_path in (False, True):
                with self.subTest(language=language, long_path=long_path):
                    host = Gtk.Window()
                    host.t = lambda key, lang=language: translate_key(key, lang)
                    locations = [(key, Path("/synthetic") / ("nested-directory/" * 5 if long_path else "")
                                  / path.name) for key, path in paths]
                    host.data_location_paths = lambda values=locations: values
                    host.add_dialog_action_button = add_dialog_action_button
                    dialog = None
                    try:
                        ConfigActionsMixin.on_data_locations(host)
                        dialog = next(window for window in Gtk.Window.list_toplevels()
                                      if window.get_transient_for() == host)
                        loop = GLib.MainLoop()
                        GLib.timeout_add(200, lambda active_loop=loop: (active_loop.quit(), False)[1])
                        loop.run()
                        content = dialog.get_content_area()
                        grid = content.get_first_child().get_next_sibling()
                        self.assertIsInstance(grid, Gtk.Grid)
                        for row, (_key, path) in enumerate(locations):
                            label, path_label, status = (grid.get_child_at(column, row)
                                                         for column in range(3))
                            self.assertEqual(path_label.get_text(), str(path))
                            self.assertTrue(path_label.get_selectable())
                            self.assertIn("monospace", path_label.get_attributes().to_string())
                            self.assertEqual(label.get_valign(), Gtk.Align.START)
                            self.assertEqual(status.get_valign(), Gtk.Align.START)
                            for widget in (label, path_label, status):
                                valid, bounds = widget.compute_bounds(dialog)
                                self.assertTrue(valid)
                                self.assertGreater(bounds.get_width(), 0)
                                self.assertGreaterEqual(bounds.get_y(), 0)
                                self.assertLessEqual(bounds.get_y() + bounds.get_height(), dialog.get_height())
                                self.assertLessEqual(bounds.get_x() + bounds.get_width(), dialog.get_width())
                        self.assertLess(dialog.get_height(), 760)
                        dialog.get_widget_for_response(Gtk.ResponseType.CLOSE).emit("clicked")
                        closing = GLib.MainLoop()
                        GLib.timeout_add(100, lambda active_loop=closing: (active_loop.quit(), False)[1])
                        closing.run()
                        self.assertNotIn(dialog, Gtk.Window.list_toplevels())
                    finally:
                        if dialog is not None:
                            dialog.destroy()
                        host.destroy()


class ConnectionExportTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.source = root / "connections.json"
        self.destination = root / "export.json"
        self.chooser = SimpleNamespace(save_finish=lambda _: Gio.File.new_for_path(str(self.destination)))

    def open_store(self):
        root = self.source.parent
        store = ConnectionStore(self.source, root / "settings.json", root / "statistics.json",
                                root / "lock", root / "history")
        self.addCleanup(store.close)
        return store

    def export(self, store):
        host = SimpleNamespace(store=store, t=lambda key: key, toast_label=Mock())
        ConfigActionsMixin.on_export_config_selected(host, self.chooser, None)
        return host.toast_label

    def assert_export_blocked(self, store):
        original = self.source.read_bytes()
        self.destination.write_bytes(b"previous backup")
        host = SimpleNamespace(store=store, t=lambda key: key, toast_label=Mock())
        with patch.object(Gtk, "FileDialog") as dialog:
            ConfigActionsMixin.on_export_config(host)
            dialog.assert_not_called()
        host.toast_label.set_error.assert_called_once_with("export_config_incomplete")
        toast = self.export(store)
        toast.set_error.assert_called_once_with("export_config_incomplete")
        toast.set_label.assert_not_called()
        self.assertEqual(self.destination.read_bytes(), b"previous backup")
        self.assertEqual(self.source.read_bytes(), original)

    def test_failed_recovery_blocks_export(self):
        server = Server("ssh", "Remote", "example.invalid", "demo")
        write_connections_file(self.source, [], [server], [], "plain")
        journal = self.source.with_name(".connections.json.configuration-change")
        journal.write_bytes(b"truncated")
        store = self.open_store()
        self.assertTrue(store.read_only)
        self.assertEqual(store.data.servers, [])
        self.assert_export_blocked(store)
        self.assertEqual(journal.read_bytes(), b"truncated")

    def test_pending_recovery_blocks_secondary_export(self):
        server = Server("ssh", "Remote", "example.invalid", "demo")
        write_connections_file(self.source, [], [server], [], "obfuscated")
        owner = self.open_store()
        owner.password_change.path.write_bytes(b"pending")
        reader = self.open_store()
        self.assertTrue(reader.read_only)
        self.assert_export_blocked(reader)

    def test_partial_connection_list_cannot_replace_backup(self):
        server = Server("ssh", "Remote", "example.invalid", "demo")
        self.source.write_text(json.dumps({"groups": [], "servers": [asdict(server), {}]}))
        store = self.open_store()
        self.assertEqual(store.data.servers, [server])
        self.assert_export_blocked(store)

    def test_failed_load_blocks_export_until_valid_replacement(self):
        self.source.write_bytes(b"{")
        with patch("termia.stores.backup_invalid_file", return_value=None):
            store = self.open_store()
        self.assert_export_blocked(store)
        server = Server("ssh", "Remote", "example.invalid", "demo")
        store.replace_configuration(StoreData(servers=[server]))
        self.export(store).set_label.assert_called_once_with("export_config_success")
        restored = config_io.load_store_data_from_json(self.destination, StoreData())
        self.assertEqual(restored.servers, [server])

    def test_unreadable_secondary_profile_cannot_replace_backup(self):
        self.open_store()
        self.source.write_bytes(b"{")
        self.assert_export_blocked(self.open_store())

    def test_export_rechecks_recovery_after_destination_selection(self):
        store = self.open_store()
        host = SimpleNamespace(store=store, toast_label=Mock(), t=lambda key: key)
        host.on_export_config_selected = MethodType(ConfigActionsMixin.on_export_config_selected, host)
        with patch.object(Gtk, "FileDialog") as dialog:
            ConfigActionsMixin.on_export_config(host)
            callback = dialog.return_value.save.call_args.args[-1]
        self.destination.write_bytes(b"previous backup")
        with patch.object(store, "_profile_recovery_blocked", True):
            callback(self.chooser, None)
        host.toast_label.set_error.assert_called_once_with("export_config_incomplete")
        host.toast_label.set_label.assert_not_called()
        self.assertEqual(self.destination.read_bytes(), b"previous backup")
        self.assertFalse(self.source.exists())

    def test_new_empty_profile_can_export(self):
        self.export(self.open_store()).set_label.assert_called_once_with("export_config_success")
        self.assertEqual(read_connections_payload(self.destination)["servers"], [])

    def test_failed_export_preserves_previous_backup_and_reports_error(self):
        write_connections_file(self.source, [], [], [], "plain")
        store = self.open_store()
        self.destination.write_bytes(b"previous backup")
        replace = config_io.os.replace

        def fail_destination(source, target):
            if Path(target) == self.destination.resolve():
                raise OSError("synthetic export failure")
            return replace(source, target)

        with patch.object(config_io.os, "replace", side_effect=fail_destination):
            toast = self.export(store)
        toast.set_error.assert_called_once()
        toast.set_label.assert_not_called()
        self.assertEqual(self.destination.read_bytes(), b"previous backup")
        self.assertFalse(list(self.destination.parent.glob(".export.json.*")))
        self.export(store).set_label.assert_called_once_with("export_config_success")
        self.assertEqual(self.destination.read_bytes(), self.source.read_bytes())
        self.assertEqual(self.destination.stat().st_mode & 0o777, 0o600)

    def test_export_rejects_a_symlink_loop(self):
        write_connections_file(self.source, [], [], [], "plain")
        self.destination.symlink_to(self.destination)
        for store in (self.open_store(), self.open_store()):
            toast = self.export(store)
            toast.set_error.assert_called_once()
            toast.set_label.assert_not_called()
            self.assertTrue(self.destination.is_symlink())

    def test_second_instance_exports_appearances_and_assignments(self):
        appearances = [TerminalAppearance("prod", "Production", font_size=20), TerminalAppearance("lab", "Lab")]
        server = Server("ssh", "Remote", "example.invalid", "demo", terminal_appearance_id="prod")
        local = LocalTerminalProfile("local", "Shell", terminal_appearance_id="prod")
        write_connections_file(self.source, [], [server], [local], "plain", terminal_appearances=appearances)
        self.open_store()
        reader = self.open_store()
        self.assertTrue(reader.read_only)
        original = self.source.read_bytes()

        toast = self.export(reader)

        toast.set_label.assert_called_once_with("export_config_success")
        toast.set_error.assert_not_called()
        restored = config_io.load_store_data_from_json(self.destination, StoreData())
        self.assertEqual(restored.terminal_appearances, appearances)
        self.assertEqual(restored.servers, [server])
        self.assertEqual(restored.local_terminals, [local])
        self.assertEqual(self.source.read_bytes(), original)

    def test_migration_growth_preserves_source_and_previous_export_in_both_instances(self):
        server = asdict(Server("ssh", "Remote", "example.invalid", "demo"))
        del server["terminal_appearance_id"]
        legacy = {
            "schema_version": 4,
            "groups": [],
            "servers": [server],
            "local_terminals": [],
            "workspaces": [],
            "snippets": [],
            "snippet_categories": [],
        }
        original = config_io.decoded_json_bytes(legacy)
        self.source.write_bytes(original)
        self.destination.write_bytes(b"previous export")

        # Schema 4 fits exactly. Adding the appearances collection exceeds the budget.
        with patch.object(config_io, "MAX_DECODED_BYTES", len(original)):
            primary = self.open_store()
            secondary = self.open_store()
            self.assertTrue(primary.connection_limit_error)
            self.assertFalse(secondary.connection_limit_error)
            for store in (primary, secondary):
                with self.subTest(migration_attempted=store is primary):
                    self.assertTrue(store.read_only)
                    self.assertEqual(store.data.servers[0].id, "ssh")
                    toast = self.export(store)
                    toast.set_error.assert_called_once_with("storage_limit_rejected")
                    toast.set_label.assert_not_called()
                    self.assertEqual(self.source.read_bytes(), original)
                    self.assertEqual(self.destination.read_bytes(), b"previous export")


class ClearConfigTests(unittest.TestCase):
    def test_confirmation_lists_appearance_profiles_and_snippet_categories(self):
        for language, profiles, categories in (
            ("en", "terminal appearance profiles", "categories"),
            ("es", "perfiles de apariencia de terminal", "categorías"),
            ("ca", "perfils d’aparença de terminal", "categories"),
        ):
            with self.subTest(language=language), patch("termia.config_actions.Gtk.AlertDialog") as alert:
                host = SimpleNamespace(t=lambda key, lang=language: translate_key(key, lang),
                                       on_clear_config_confirmed=Mock())
                ConfigActionsMixin.on_request_clear_config(host)
                detail = alert.call_args.kwargs["detail"]
                self.assertIn(profiles, detail)
                self.assertIn("snippets", detail)
                self.assertIn(categories, detail)
                alert.return_value.set_default_button.assert_called_once_with(0)
                alert.return_value.set_cancel_button.assert_called_once_with(0)


class ConnectionImportTests(unittest.TestCase):
    def setUp(self):
        if not Gtk.init_check() or Gtk.Settings.get_default() is None:
            self.skipTest("GTK widget integration requires a graphical display")
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.store = ConnectionStore(
            self.root / "connections.json", self.root / "settings.json",
            self.root / "statistics.json", self.root / "lock", self.root / "history",
        )
        self.store.add_server("Existing", "existing.test", "synthetic", 22, None)
        self.note = self.store.add_note("Synthetic note", "Keep this note")
        self.incoming = self.root / "import.json"
        write_connections_file(
            self.incoming, [], [Server("incoming", "Incoming", "example.test", "synthetic")],
            [], "encrypted", "synthetic-file-password",
        )
        self.host = Gtk.Window()
        self.host.store = self.store
        self.host.t = lambda key: key
        self.host.toast_label = SimpleNamespace(set_error=Mock(), set_label=Mock())
        self.host.ensure_writable = lambda: not (self.store.read_only or self.store.encryption_locked)
        self.host.apply_app_theme = Mock()
        self.host.refresh_list = Mock()
        self.host.refresh_pane_appearances = Mock()
        for name in (
            "on_import_config_selected", "import_connection_file",
            "present_connection_import_password", "on_connection_import_password_response",
        ):
            setattr(self.host, name, MethodType(getattr(ConfigActionsMixin, name), self.host))
        self.host.add_dialog_action_buttons = self.add_buttons
        self.original = self.store.path.read_bytes()

    @staticmethod
    def add_buttons(dialog, label):
        add_dialog_action_button(dialog, "Cancel", Gtk.ResponseType.CANCEL)
        add_dialog_action_button(dialog, label, Gtk.ResponseType.OK)

    def tearDown(self):
        for window in Gtk.Window.list_toplevels():
            if window.get_transient_for() == self.host:
                window.destroy()
        self.host.destroy()
        self.store.close()
        self.temporary.cleanup()

    def select(self):
        chooser = SimpleNamespace(open_finish=lambda _: Gio.File.new_for_path(str(self.incoming)))
        self.host.on_import_config_selected(chooser, None)

    def prompt(self):
        self.select()
        dialog = next(window for window in Gtk.Window.list_toplevels()
                      if isinstance(window, DialogWindow) and window.get_transient_for() == self.host)
        entry = dialog.get_content_area().get_first_child().get_next_sibling()
        return dialog, entry, entry.get_next_sibling()

    def test_unrelated_json_cannot_replace_connections(self):
        for payload in (
            {}, {"app": {}, "terminal": {}}, {"servers": []},
            {"format": "other", "servers": [], "groups": []},
            encode_notes_export([self.note], []),
            encode_notes_export([self.note], [], "synthetic-password"),
        ):
            with self.subTest(keys=tuple(payload)):
                self.host.toast_label.set_error.reset_mock()
                self.incoming.write_text(json.dumps(payload))
                self.select()
                self.host.toast_label.set_error.assert_called_once()
                self.host.toast_label.set_label.assert_not_called()
                self.assertEqual(self.store.data.servers[0].name, "Existing")
                self.assertEqual(self.store.path.read_bytes(), self.original)

    def review_connections(self):
        def checks(widget):
            if isinstance(widget, Gtk.CheckButton):
                yield widget
            child = widget.get_first_child()
            while child is not None:
                yield from checks(child)
                child = child.get_next_sibling()

        dialog = next(window for window in Gtk.Window.list_toplevels()
                      if isinstance(window, DialogWindow) and window.get_transient_for() == self.host
                      and window.get_visible())
        controls = list(checks(dialog.get_content_area()))
        confirm = dialog.get_widget_for_response(Gtk.ResponseType.OK)
        self.assertFalse(confirm.get_sensitive())
        self.assertTrue(controls[-2].get_active())
        controls[0].set_active(True)
        controls[-1].set_active(True)
        return dialog, confirm

    def replace_connections(self):
        _, confirm = self.review_connections()
        self.assertTrue(confirm.get_sensitive())
        confirm.emit("clicked")

    def test_legacy_connection_import_without_local_terminals(self):
        self.incoming.write_text(json.dumps({"groups": [], "servers": []}))
        self.store.add_local_terminal("Local", "", "/bin/sh", "", "", "")
        self.select()
        self.assertTrue(self.store.data.servers)
        self.replace_connections()
        self.assertEqual([p.name for p in self.store.data.local_terminals], ["Local"])
        self.host.toast_label.set_label.assert_called_once_with("import_config_success")
        self.assertEqual(self.store.data.servers, [])

    def test_wrong_password_can_retry_without_changing_data(self):
        dialog, entry, error = self.prompt()
        entry.set_text("synthetic-wrong")
        dialog.response(Gtk.ResponseType.OK)
        self.assertEqual(error.get_label(), "import_config_unlock_wrong")
        self.assertEqual(entry.get_text(), "")
        self.assertTrue(dialog.get_visible())
        self.assertEqual(self.store.path.read_bytes(), self.original)
        entry.set_text("synthetic-file-password")
        dialog.get_widget_for_response(Gtk.ResponseType.OK).emit("clicked")
        self.assertEqual(self.store.path.read_bytes(), self.original)
        self.replace_connections()
        self.assertEqual(self.store.data.servers[0].id, "incoming")
        self.assertEqual(self.store.data.notes, [self.note])
        self.assertIsNone(self.store.master_password)
        self.host.refresh_pane_appearances.assert_called_once_with()
        self.host.toast_label.set_label.assert_called_with("import_config_success")

    def test_import_retains_current_profile_encryption_password(self):
        self.store.update_connection_storage_mode("encrypted", "synthetic-profile-password")
        dialog, entry, _ = self.prompt()
        entry.set_text("synthetic-file-password")
        dialog.response(Gtk.ResponseType.OK)
        self.assertEqual(self.store.data.servers[0].name, "Existing")
        self.replace_connections()
        self.assertEqual(self.store.master_password, "synthetic-profile-password")
        self.assertEqual(read_connections_payload(self.store.path, "synthetic-profile-password")
                         ["servers"][0]["id"], "incoming")
        self.assertEqual(self.store.data.notes, [self.note])

    def test_cancel_preserves_data_and_clears_entry(self):
        dialog, entry, _ = self.prompt()
        entry.set_text("synthetic-file-password")
        dialog.get_widget_for_response(Gtk.ResponseType.CANCEL).emit("clicked")
        self.assertEqual(entry.get_text(), "")
        self.assertEqual(self.store.path.read_bytes(), self.original)
        self.assertEqual(self.store.data.servers[0].name, "Existing")

    def test_empty_password_keeps_prompt_open(self):
        dialog, _entry, error = self.prompt()
        dialog.response(Gtk.ResponseType.OK)
        self.assertTrue(dialog.get_visible())
        self.assertEqual(error.get_label(), "import_config_unlock_required")
        self.assertEqual(self.store.path.read_bytes(), self.original)

    def test_write_lock_changed_while_prompt_open_preserves_data(self):
        dialog, entry, _ = self.prompt()
        entry.set_text("synthetic-file-password")
        self.store.read_only = True
        dialog.response(Gtk.ResponseType.OK)
        self.assertEqual(entry.get_text(), "")
        self.assertEqual(self.store.path.read_bytes(), self.original)

    def test_read_only_import_never_prompts(self):
        self.store.read_only = True
        with patch.object(self.host, "present_connection_import_password") as prompt:
            self.select()
            prompt.assert_not_called()
        self.assertEqual(self.store.path.read_bytes(), self.original)

    def test_resource_budget_rejected_before_prompt(self):
        self.incoming.write_text(json.dumps({
            "format": config_io.ENCRYPTED_CONNECTIONS_FORMAT,
            "iterations": config_io.MAX_KDF_ITERATIONS + 1,
        }))
        with patch.object(self.host, "present_connection_import_password") as prompt:
            self.select()
            prompt.assert_not_called()
        self.host.toast_label.set_error.assert_called_once()
        self.assertEqual(self.store.path.read_bytes(), self.original)

    def test_file_is_revalidated_after_password_prompt(self):
        dialog, entry, _ = self.prompt()
        self.incoming.write_bytes(b" " * 65)
        entry.set_text("synthetic-file-password")
        with patch.object(config_io, "MAX_STORAGE_BYTES", 64):
            dialog.response(Gtk.ResponseType.OK)
        self.host.toast_label.set_error.assert_called_once()
        self.assertEqual(self.store.path.read_bytes(), self.original)

    def test_destination_change_during_password_prompt_cancels_import(self):
        dialog, entry, _ = self.prompt()
        write_connections_file(self.store.path, [], [], [], "plain")
        changed = self.store.path.read_bytes()
        entry.set_text("synthetic-file-password")
        dialog.response(Gtk.ResponseType.OK)
        self.host.toast_label.set_error.assert_called_once_with("import_changed")
        self.assertEqual(self.store.path.read_bytes(), changed)
        self.assertFalse(dialog.get_visible())

    def test_duplicate_keys_cannot_be_mistaken_for_an_empty_category(self):
        self.incoming.write_text('{"groups": [], "servers": [{}], "servers": []}')
        self.select()
        self.host.toast_label.set_error.assert_called_once()
        self.assertEqual(self.store.path.read_bytes(), self.original)

    def test_invalid_unselected_destination_data_is_not_overwritten(self):
        self.store.save_settings()
        broken = json.loads(self.original)
        broken["workspaces"] = [{"id": "w", "name": "Saved", "tabs": [{"layout": {"type": "broken"}}]}]
        self.store.path.write_text(json.dumps(broken))
        before = self.store.path.read_bytes()
        self.store.load()
        self.assertEqual(self.store.path.read_bytes(), before)
        self.assertFalse(self.store.data.workspaces[0].tabs)
        write_connections_file(self.incoming, [], [], [], "plain")
        self.select()
        self.replace_connections()
        self.host.toast_label.set_error.assert_called_once_with("import_changed")
        self.assertEqual(self.store.path.read_bytes(), before)

    def test_omitted_defaults_allow_import_and_preserve_unselected_profiles(self):
        self.store.save_settings()
        stored = json.loads(self.original)
        del stored["servers"][0]["terminal_appearance_id"]
        del stored["workspaces"]
        stored["local_terminals"] = [{"id": "shell", "name": "Shell", "password": ""}]
        self.store.path.write_text(json.dumps(stored))
        self.store.load()
        write_connections_file(self.incoming, [], [], [], "plain")
        self.select()
        self.replace_connections()
        self.host.toast_label.set_label.assert_called_once_with("import_config_success")
        self.store.load()
        self.assertFalse(self.store.data.servers)
        self.assertEqual(self.store.data.local_terminals, [LocalTerminalProfile("shell", "Shell")])

    def test_workspace_defaults_survive_an_unrelated_import(self):
        self.store.save_settings()
        stored = json.loads(self.original)
        pane = {"type": "pane", "connection_type": "local", "connection_id": ""}
        split = {"type": "split", "orientation": "horizontal", "start": pane, "end": pane}
        stored["workspaces"] = [
            {"id": "empty", "name": "Empty"},
            {"id": "split", "name": "Split", "tabs": [{"layout": split}]},
        ]
        self.store.path.write_text(json.dumps(stored))
        self.store.load()
        write_connections_file(self.incoming, [], [], [], "plain")
        self.select()
        self.replace_connections()
        self.host.toast_label.set_label.assert_called_once_with("import_config_success")
        self.store.load()
        empty, workspace = self.store.data.workspaces
        self.assertEqual(empty.tabs, [])
        self.assertEqual(workspace.tabs[0]["layout"], {**split, "position": 0.5})

    def test_external_notes_cannot_be_reassigned_to_a_replacement_server(self):
        server = self.store.data.servers[0]
        replacement = Server(server.id, "Replacement", "replacement.test", "synthetic")
        write_connections_file(self.incoming, [], [replacement], [], "plain")
        notes = self.store.notes_file_store.path
        self.select()
        _, confirm = self.review_connections()
        self.assertTrue(confirm.get_sensitive())
        write_notes_file(notes, [], [NoteCategory("Attached", server.id)], "plain")
        restored = notes.read_bytes()
        confirm.emit("clicked")
        # A second review must still detect the change made since loading.
        self.select()
        self.replace_connections()
        self.assertEqual(self.host.toast_label.set_error.call_count, 2)
        self.host.toast_label.set_error.assert_called_with("import_changed")
        self.assertEqual(self.store.path.read_bytes(), self.original)
        self.assertEqual(notes.read_bytes(), restored)
        self.store.load()
        self.assertEqual(self.store.data.servers[0], server)
        self.assertEqual(self.store.data.note_categories, [NoteCategory("Attached", server.id)])

    def test_external_write_after_journal_sync_survives_reopen(self):
        write_connections_file(self.incoming, [], [], [], "plain")
        self.select()
        journal = self.store.configuration_change.path
        changed = []

        def sync(directory):
            sync_directory(directory)
            if journal.exists() and not changed:
                write_connections_file(self.store.path, [], [], [LocalTerminalProfile("shell", "Shell")], "plain")
                changed.append(self.store.path.read_bytes())

        with patch("termia.profile_transaction.sync_directory", side_effect=sync):
            self.replace_connections()
        self.host.toast_label.set_error.assert_called_once_with("import_changed")
        self.assertFalse(journal.exists())
        self.assertEqual(self.store.data.servers[0].name, "Existing")
        self.store.close()
        self.store = ConnectionStore(
            self.root / "connections.json", self.root / "settings.json",
            self.root / "statistics.json", self.root / "lock", self.root / "history",
        )
        self.assertEqual(changed, [self.store.path.read_bytes()])
        self.assertEqual(self.store.data.local_terminals[0].id, "shell")

    def test_external_note_change_while_staging_destination_cancels_import(self):
        write_connections_file(self.incoming, [], [], [], "plain")
        self.select()
        notes = self.store.notes_file_store.path
        restored = []
        original_sync = os.fsync

        def sync(descriptor):
            original_sync(descriptor)
            if self.store.configuration_change.path.exists() and stat.S_ISREG(os.fstat(descriptor).st_mode):
                notes.write_bytes(b'{"notes": []}')
                restored.append(notes.read_bytes())

        with patch("termia.config_io.os.fsync", side_effect=sync):
            self.replace_connections()
        self.assertEqual(restored, [notes.read_bytes()])
        self.host.toast_label.set_error.assert_called_once_with("import_changed")
        self.assertEqual(self.store.path.read_bytes(), self.original)
        self.assertEqual(list(self.root.glob(".connections.json.*")), [])

    def test_change_during_recovery_snapshot_does_not_replace_the_new_file(self):
        write_connections_file(self.incoming, [], [], [], "plain")
        self.select()
        changed = []

        def read(path):
            snapshot = config_io.read_storage_bytes(path)
            if path == self.store.path:
                write_connections_file(path, [], [], [], "obfuscated")
                changed.append(path.read_bytes())
            return snapshot

        with patch("termia.profile_transaction.read_storage_bytes", side_effect=read):
            self.replace_connections()
        self.assertEqual(changed, [self.store.path.read_bytes()])
        self.assertFalse(self.store.configuration_change.path.exists())
        self.host.toast_label.set_error.assert_called_once_with("import_changed")

    def test_selective_import_write_failure_keeps_profile(self):
        write_connections_file(self.incoming, [], [], [], "plain")
        self.select()
        attempted = []

        def write(path, *contents, **kwargs):
            if path == self.store.path and not attempted:
                attempted.append(path)
                raise OSError("synthetic write failure")
            return atomic_write(path, *contents, **kwargs)

        with patch("termia.profile_transaction.atomic_write", side_effect=write):
            self.replace_connections()
        self.assertEqual(attempted, [self.store.path])
        self.assertEqual(self.store.path.read_bytes(), self.original)
        self.assertEqual(self.store.data.servers[0].name, "Existing")
        self.assertFalse(self.store.configuration_change.path.exists())
        self.host.toast_label.set_error.assert_called_once_with("import_write_failed")

    def test_selective_import_sync_failure_after_replacement_rolls_back(self):
        write_connections_file(self.incoming, [], [], [], "plain")
        self.select()
        replaced = []

        def sync(directory):
            if not replaced and self.store.path.read_bytes() != self.original:
                replaced.append(self.store.path.read_bytes())
                raise OSError("synthetic directory sync failure")
            sync_directory(directory)

        with patch("termia.profile_transaction.sync_directory", side_effect=sync):
            self.replace_connections()
        self.assertEqual(len(replaced), 1)
        self.assertEqual(self.store.path.read_bytes(), self.original)
        self.assertEqual(self.store.data.servers[0].name, "Existing")
        self.assertFalse(self.store.configuration_change.path.exists())
        self.host.toast_label.set_error.assert_called_once_with("import_write_failed")

    def test_profile_replacement_restores_notes_links_and_shortcuts_on_failure(self):
        server_id = self.store.data.servers[0].id
        self.store.add_note_category("Attached", server_id)
        self.store.add_note("Attached note", "Synthetic", "Attached", server_id=server_id)
        self.store.data.app.keybindings["snippet:previous"] = "Ctrl+Alt+F"
        self.store.save_settings()
        paths = tuple(self.root / name for name in ("connections.json", "notes.json", "settings.json"))
        previous = self.store.data
        file_contents = [path.read_bytes() for path in paths]
        write_connections_file(self.incoming, [], [], [], "plain")

        self.select()
        dialog, confirm = self.review_connections()
        self.assertFalse(confirm.get_sensitive())
        dialog.response(Gtk.ResponseType.CANCEL)
        self.assertEqual([path.read_bytes() for path in paths], file_contents)

        def replace_all():
            self.store.replace_configuration(config_io.load_store_data_from_json(self.incoming, self.store.data))

        for mode, replace_configuration in (
            ("replace", replace_all),
            ("clear", self.store.clear_configuration),
        ):
            for failed_path in paths:
                with self.subTest(mode=mode, path=failed_path.name):
                    failures = []

                    def save(path, *contents, failure=failed_path, original=previous, seen=failures):
                        self.assertIs(self.store.data, original)
                        if path == failure and not seen:
                            seen.append(path)
                            raise OSError("synthetic write failure")
                        return atomic_write(path, *contents)

                    with (
                        patch("termia.profile_transaction.atomic_write", side_effect=save),
                        self.assertRaisesRegex(OSError, "synthetic write failure"),
                    ):
                        replace_configuration()

                    self.assertIs(self.store.data, previous)
                    self.assertEqual(self.store.data.notes[-1].server_id, server_id)
                    self.assertIn(NoteCategory("Attached", server_id), self.store.data.note_categories)
                    self.assertIn("snippet:previous", self.store.data.app.keybindings)
                    self.assertEqual([path.read_bytes() for path in paths], file_contents)
                    self.assertFalse(self.store.configuration_change.path.exists())

        replace_all()
        self.assertEqual(self.store.data.servers, [])
        self.assertIsNone(self.store.data.notes[-1].server_id)
        self.assertIn(NoteCategory("Attached"), self.store.data.note_categories)
        self.assertNotIn("snippet:previous", self.store.data.app.keybindings)

    def test_plain_import_does_not_prompt(self):
        write_connections_file(self.incoming, [], [], [], "plain")
        with patch.object(self.host, "present_connection_import_password") as prompt:
            self.select()
            prompt.assert_not_called()
        self.assertEqual(self.store.path.read_bytes(), self.original)
        self.replace_connections()
        self.assertEqual(self.store.data.servers, [])
        self.assertEqual(self.store.data.notes, [self.note])
