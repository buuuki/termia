# SPDX-License-Identifier: GPL-3.0-or-later
import shutil
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

from gi.repository import Gio, GLib

from termia.app import TermiaApp, TermiaWindow
from termia.config_io import write_connections_file
from termia.models import Note, Server
from termia.notes_io import export_notes_file, read_notes_file, write_notes_file
from termia.stores import ConnectionStore
from tests.notes_plugin_support import notes_source, notes_source_available


class StartupSidebarTests(unittest.TestCase):
    @contextmanager
    def window(self, startup_visible=True, theme="dark", *, with_notes=False):
        app = TermiaApp()
        app.set_application_id(f"local.termia.SidebarTests.t{uuid4().hex}")
        self.assertTrue(app.register(None))
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            store = ConnectionStore(root / "connections.json", root / "settings.json",
                                    root / "statistics.json", root / "lock", root / "history")
            store.data.app.open_local_terminal_on_startup = False
            store.data.app.restore_sessions_on_startup = False
            store.data.app.show_sidebar_on_startup = startup_visible
            store.data.app.theme = theme
            plugins = root / "plugins"
            plugin_settings = root / "plugin-settings"
            if with_notes:
                shutil.copytree(notes_source, plugins / "notes")
            with (patch("termia.app.ConnectionStore", return_value=store),
                  patch("termia.app.PLUGINS_DIR", plugins),
                  patch("termia.app.PLUGIN_SETTINGS_DIR", plugin_settings),
                  patch("termia.app.RETRON_PROFILE_FILE", root / "retron.json"),
                  patch("termia.app.SESSION_SNAPSHOT_FILE", root / "session.json")):
                window = TermiaWindow(app)
            try:
                yield window
            finally:
                window.shutdown_in_progress = True
                window.prepare_terminal_sessions_for_shutdown()
                window.snippet_dialogs.shutdown()
                window.retron_runtime.close()
                window.destroy()
                store.close()
                app._window_theme_scope.close()
                app.quit()
                for module in tuple(sys.modules):
                    if module == "termia_plugin_notes" or module.startswith("termia_plugin_notes."):
                        del sys.modules[module]

    def test_blocking_a_live_profile_refreshes_badge_and_write_actions(self):
        for recovery, message in ((False, "profile_changed_on_disk"), (True, "profile_recovery_failed")):
            with self.subTest(recovery=recovery), self.window() as window:
                self.assertFalse(window.read_only_badge.get_visible())
                window.store.block_stale_profile(recovery=recovery)
                window.refresh_translated_chrome()
                self.assertTrue(window.read_only_badge.get_visible())
                self.assertFalse(window.add_server_button.get_sensitive())
                self.assertEqual(window.add_server_button.get_tooltip_text(), window.t(message))
                with patch.object(window.toast_label, "set_error") as notify:
                    self.assertFalse(window.ensure_writable())
                    notify.assert_called_once_with(window.t(message))

    def test_connections_start_hidden_before_mapping_and_can_be_revealed(self):
        for legacy_value in (False, True):
            with self.subTest(legacy_value=legacy_value), self.window(legacy_value) as window:
                self.assertFalse(window.get_mapped())
                self.assertFalse(window.sidebar_visible)
                self.assertFalse(window.sidebar.get_visible())
                self.assertEqual(window.toggle_sidebar_button.get_icon_name(), "sidebar-show-symbolic")
                window.on_toggle_sidebar(None)
                self.assertTrue(window.sidebar_visible)
                self.assertTrue(window.sidebar.get_visible())
                window.on_toggle_sidebar(None)
                window.on_toggle_sidebar(None)
                self.assertEqual(window.body.get_position(), 280)
                self.assertEqual(window.store.data.app.show_sidebar_on_startup, legacy_value)

    def test_mapped_sidebar_bounds_controls_and_preferred_width(self):
        def wait_for(predicate):
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                while GLib.MainContext.default().pending():
                    GLib.MainContext.default().iteration(False)
                if predicate():
                    return
                time.sleep(0.01)
            self.fail("Sidebar layout did not settle")

        for theme in ("system", "light", "dark", "dark_glow"):
            with self.subTest(theme=theme), self.window(theme=theme) as window:
                window.set_default_size(1200, 700)
                window.present()
                window.on_toggle_sidebar(None)
                wait_for(lambda: window.body.get_width() >= 1100
                         and window.body.get_property("max-position") > 0)
                self.assertTrue(window.body.get_shrink_start_child())
                self.assertTrue(window.body.get_shrink_end_child())
                self.assertEqual(window.body.get_property("min-position"), 0)
                preferred = window.body.get_property("max-position") - 20
                self.assertGreater(preferred, window.body.get_width() // 4)
                window.body.set_position(preferred)
                wait_for(lambda preferred=preferred: window.sidebar_width == preferred)
                window.on_toggle_sidebar(None)
                self.assertEqual(window.store.settings_store.app.connection_sidebar_width, preferred)
                window.on_toggle_sidebar(None)
                wait_for(lambda preferred=preferred: window.body.get_position() == preferred)
                window.set_default_size(900, 700)
                wait_for(lambda preferred=preferred: window.body.get_width() < 1000
                         and window.body.get_position() < preferred)
                self.assertEqual(window.sidebar_width, preferred)
                window.set_default_size(1200, 700)
                wait_for(lambda preferred=preferred: window.body.get_position() == preferred)
                for language in ("en", "es", "ca"):
                    window.store.data.app.language = language
                    window.refresh_translated_chrome()
                    window.body.set_position(0)
                    wait_for(lambda: window.body.get_position()
                             == window.body.get_property("min-position"))
                    wait_for(lambda: window.sidebar_width == 0)
                    window.body.set_position(preferred)
                    wait_for(lambda preferred=preferred: window.body.get_position() == preferred)
                    for button in (window.add_group_button, window.add_server_button,
                                   window.add_local_terminal_button, window.save_workspace_button,
                                   window.expand_all_button, window.collapse_all_button):
                        self.assertGreater(button.get_width(), 0)
                        # measure() includes the CSS box and widget margins;
                        # get_width() reports only the content area.
                        style = button.get_style_context()
                        horizontal_insets = sum(
                            box.left + box.right
                            for box in (style.get_padding(), style.get_border(), style.get_margin())
                        )
                        allocated_width = (
                            button.get_width() + horizontal_insets
                            + button.get_margin_start() + button.get_margin_end()
                        )
                        self.assertGreaterEqual(allocated_width, button.measure(0, -1)[0])
                    window.body.set_position(100000)
                    wait_for(lambda: window.body.get_position()
                             == window.body.get_property("max-position"))

    @contextmanager
    def pending_notes_transfer(self):
        with self.window(with_notes=True) as window:
            runtime = window.get_application().plugins
            runtime.set_enabled("notes", True)
            window.store.save()
            window.show_notes()
            controller = runtime.plugins["notes"].instance
            editor = controller._editor
            editor.text_view.get_buffer().set_text("Pending draft")
            editor.cancel_autosave()
            incoming = window.store.path.with_name("transfer.json")
            export_notes_file(incoming, [Note("incoming", "Sample", "Imported")], [])
            try:
                yield window, controller, incoming
            finally:
                controller.close()

    @staticmethod
    def confirm_notes_transfer(window, incoming):
        with patch("termia.config_actions.present_sections_dialog") as present:
            window.import_connection_file(incoming)
        present.call_args.args[3]({"notes"})

    @unittest.skipUnless(notes_source_available, "requires external Notes source")
    def test_external_notes_survive_pending_draft_before_review(self):
        with self.pending_notes_transfer() as (window, controller, incoming):
            path = window.store.notes_file_store.path
            original = write_notes_file(path, [Note("external", "Changed", "External edit")], [], "plain")
            self.confirm_notes_transfer(window, incoming)
            self.assertTrue(window.store.read_only)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(controller._editor.editor_content(), "Pending draft")
            self.assertTrue(controller._editor.editor_dirty)

    @unittest.skipUnless(notes_source_available, "requires external Notes source")
    def test_autosave_during_import_review_preserves_external_notes(self):
        with self.pending_notes_transfer() as (window, controller, incoming):
            path = window.store.notes_file_store.path
            with patch("termia.config_actions.present_sections_dialog") as present:
                window.import_connection_file(incoming)
            original = write_notes_file(path, [Note("external", "Changed", "External edit")], [], "plain")
            controller._editor.on_autosave_timeout()
            self.assertTrue(window.read_only_badge.get_visible())
            self.assertTrue(controller._editor.editor_dirty)
            present.call_args.args[3]({"notes"})
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(controller._editor.editor_content(), "Pending draft")

    @unittest.skipUnless(notes_source_available, "requires external Notes source")
    def test_editor_save_requires_new_review_without_locking_profile(self):
        with self.pending_notes_transfer() as (window, controller, incoming):
            path = window.store.notes_file_store.path
            with patch.object(window.toast_label, "set_error") as notify:
                self.confirm_notes_transfer(window, incoming)
                notify.assert_called_once_with(window.t("import_review_again"))
            self.assertFalse(window.store.read_only)
            self.assertTrue(controller._editor.window.get_visible())
            self.assertEqual(read_notes_file(path)[0][0].content, "Pending draft")
            original = path.read_bytes()
            self.confirm_notes_transfer(window, incoming)
            self.assertIsNone(controller._editor)
            self.assertEqual(read_notes_file(path)[0][0].content, "Imported")
            self.assertEqual(next(path.parent.glob("notes.json.backup-*")).read_bytes(), original)

    @unittest.skipUnless(notes_source_available, "requires external Notes source")
    def test_failed_notes_save_preserves_export_and_editor_until_retry(self):
        with self.pending_notes_transfer() as (window, controller, destination):
            picker = Mock()
            picker.save_finish.return_value = Gio.File.new_for_path(str(destination))
            mode = window.store.data.app.connection_storage_mode
            original = destination.read_bytes()
            with patch.object(window.store.notes_file_store, "save", side_effect=OSError):
                self.assertFalse(controller._editor.save_editor())
                window.on_export_config_selected(picker, None, {"notes"}, mode)
            self.assertEqual(destination.read_bytes(), original)
            self.assertTrue(controller._editor.editor_dirty)
            window.on_export_config_selected(picker, None, {"notes"}, mode)
            self.assertIn(b"Pending draft", destination.read_bytes())
            self.assertTrue(controller._editor.window.get_visible())

    @unittest.skipUnless(notes_source_available, "requires external Notes source")
    def test_notes_tool_labels_availability_and_window_reuse_across_themes(self):
        for theme in ("system", "light", "dark", "dark_glow"):
            with self.subTest(theme=theme), self.window(theme=theme, with_notes=True) as window:
                runtime = window.get_application().plugins
                self.assertIsNone(window.main_menu_actions.manage_notes)
                self.assertNotIn("external:notes", window.tool_launcher.buttons)
                runtime.set_enabled("notes", True)
                self.assertIsNotNone(window.main_menu_actions.manage_notes)
                for language in ("en", "es", "ca"):
                    window.store.data.app.language = language
                    window.refresh_translated_chrome()
                    button = window.tool_launcher.buttons["external:notes"]
                    self.assertEqual(button.get_tooltip_text(), runtime.plugins["notes"].name(language))
                window.tool_registry.activate("external:notes")
                notes = runtime.plugins["notes"].instance._editor
                self.assertTrue(notes.notes_list_paned.get_shrink_start_child())
                self.assertTrue(notes.notes_list_paned.get_shrink_end_child())
                original_window = notes.window
                original_tabs = tuple(notes.editor_tabs)
                self.assertFalse(notes.notes_list_visible)
                self.assertIsNone(notes.notes_list_paned.get_start_child())
                notes.toggle_notes_list()
                notes.notes_list_paned.set_position(340)
                window.tool_registry.activate("external:notes")
                self.assertIs(notes.window, original_window)
                self.assertEqual(tuple(notes.editor_tabs), original_tabs)
                self.assertFalse(notes.notes_list_visible)
                notes.toggle_notes_list()
                self.assertEqual(notes.notes_list_paned.get_position(), 340)
                notes.on_notes_window_active(notes.window)
                self.assertTrue(notes.notes_list_visible)
                window.store.encryption_locked = True
                window.tool_launcher.refresh()
                self.assertNotIn("external:notes", window.tool_launcher.buttons)
                window.store.encryption_locked = False
                runtime.set_enabled("notes", False)
                self.assertIsNone(window.main_menu_actions.manage_notes)
                self.assertNotIn("external:notes", window.tool_launcher.buttons)

    def test_snippet_manager_blocks_import_before_review_and_at_confirmation(self):
        with self.window() as window:
            snippet = window.store.add_snippet("Saved", "echo synthetic")
            incoming = window.store.path.with_name("import.json")
            write_connections_file(incoming, [], [], [], "plain")
            with patch("termia.config_actions.present_sections_dialog") as present:
                window.import_connection_file(incoming)
                apply = present.call_args.args[3]
                state = window.snippet_dialogs.show_manager()
                window.snippet_dialogs.show_editor(state, snippet.id, False)
                apply({"snippets"})
                self.assertEqual(window.store.data.snippets, [snippet])
                window.import_connection_file(incoming)
                present.assert_called_once()

    @unittest.skipUnless(notes_source_available, "requires external Notes source")
    def test_hidden_draft_protects_server_until_notes_really_closes(self):
        with self.window(with_notes=True) as window:
            runtime = window.get_application().plugins
            runtime.set_enabled("notes", True)
            server = window.store.add_server("Before", "before.invalid", "tester", 22, None)
            incoming = window.store.path.with_name("import.json")
            replacement = Server(server.id, "After", "after.invalid", "tester")
            write_connections_file(incoming, [], [replacement], [], "plain")

            def problem():
                with patch("termia.config_actions.present_sections_dialog") as present:
                    window.import_connection_file(incoming)
                return present.call_args.kwargs["review"].problem

            window.show_server_notes(server.id)
            editor = runtime.plugins["notes"].instance._editor
            self.assertFalse(window.store.data.notes)
            self.assertEqual(problem(), "import_in_use")
            editor.window.close()
            self.assertFalse(editor.window.get_visible())
            self.assertEqual(problem(), "import_in_use")
            runtime.set_enabled("notes", False)
            self.assertIsNone(problem())

    @unittest.skipUnless(notes_source_available, "requires external Notes source")
    def test_notes_routes_scopes_and_blocks_disable_until_the_draft_saves(self):
        with self.window(with_notes=True) as window:
            runtime = window.get_application().plugins
            runtime.set_enabled("notes", True)
            server = Server("test-server", "Fixture", "example.test", "tester")
            window.store.data.servers.append(server)
            window.main_menu_actions.manage_notes()
            notes = runtime.plugins["notes"].instance._editor
            self.assertEqual(notes.scope_mode, "personal")

            window.show_server_notes(server.id)
            self.assertEqual(notes.scope_mode, "server")
            self.assertEqual(notes.server_filter_id, server.id)
            notes.create_note()
            notes.text_view.get_buffer().set_text("Synthetic saved draft")
            with patch.object(window.store, "add_note", side_effect=OSError("test write error")):
                with self.assertRaises(RuntimeError):
                    runtime.set_enabled("notes", False)
                window.begin_main_window_shutdown()
                self.assertFalse(window.shutdown_in_progress)
                self.assertTrue(runtime.plugins["notes"].requested_enabled)
                self.assertEqual(notes.editor_content(), "Synthetic saved draft")
                self.assertIn(server.id, window.get_application().editor_server_ids)

            runtime.set_enabled("notes", False)
            self.assertIsNone(runtime.plugins["notes"].instance)
            self.assertEqual(
                [(note.server_id, note.content) for note in window.store.data.notes],
                [(server.id, "Synthetic saved draft")],
            )

    @unittest.skipUnless(notes_source_available, "requires external Notes source")
    def test_notes_hide_before_present_in_read_only_and_failed_save_paths(self):
        with self.window(with_notes=True) as window:
            runtime = window.get_application().plugins
            runtime.set_enabled("notes", True)
            window.store.read_only = True
            window.show_notes()
            notes = runtime.plugins["notes"].instance._editor
            for allowed in (True, False):
                with self.subTest(scope_change_allowed=allowed):
                    if not notes.notes_list_visible:
                        notes.toggle_notes_list()
                    with (patch.object(notes, "set_notes_scope", return_value=allowed),
                          patch.object(notes.window, "present") as present):
                        present.side_effect = lambda: self.assertFalse(notes.notes_list_visible)
                        notes.show_manager()
                        present.assert_called_once_with()
                    self.assertIsNone(notes.notes_list_paned.get_start_child())
