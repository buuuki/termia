# SPDX-License-Identifier: GPL-3.0-or-later
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from termia.app import TermiaApp, TermiaWindow
from termia.config_actions import ConfigActionsMixin, Gtk
from termia.dialog_window import DialogWindow
from termia.models import Note, NoteCategory, StoreData
from termia.notes_io import encode_notes_export


class NotesTransferTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "notes-export.json"
        payload = encode_notes_export([Note("one", "Example", "Text", "Group")], [NoteCategory("Group")])
        self.path.write_text(json.dumps(payload), encoding="utf-8")
        self.store = SimpleNamespace(
            connection_data_incomplete=False, encryption_locked=False, data=StoreData(),
            import_revision=Mock(return_value=()), verified_profile_revision=Mock(return_value=()),
            import_connections=Mock(),
        )

    def window(self):
        if not Gtk.init_check() or Gtk.Settings.get_default() is None:
            self.skipTest("GTK display unavailable")
        host = Gtk.Window()
        self.addCleanup(host.destroy)
        host.store = self.store
        host.t = str
        host.ensure_writable = lambda: True
        return host

    def controls(self, host):
        def walk(widget):
            yield widget
            child = widget.get_first_child()
            while child is not None:
                yield from walk(child)
                child = child.get_next_sibling()

        dialog = next(window for window in Gtk.Window.list_toplevels()
                      if isinstance(window, DialogWindow) and window.get_transient_for() == host)
        self.addCleanup(dialog.destroy)
        widgets = list(walk(dialog.get_content_area()))
        checks = {widget.get_label().partition("   (")[0]: widget for widget in widgets
                  if isinstance(widget, Gtk.CheckButton)}
        labels = [widget for widget in widgets if isinstance(widget, Gtk.Label)]
        return dialog, checks, labels

    def test_export_depends_on_installation_not_activation(self):
        for state in ("absent", "missing", "disabled", "enabled"):
            with self.subTest(state=state):
                host = self.window()
                plugin = SimpleNamespace(
                    capabilities=("notes_data",), problem="addon_missing" if state == "missing" else "",
                    requested_enabled=state == "enabled", instance=Mock() if state == "enabled" else None,
                )
                runtime = SimpleNamespace(plugins={} if state == "absent" else {"notes": plugin})
                window = SimpleNamespace(get_application=lambda plugins=runtime: SimpleNamespace(plugins=plugins))
                host.notes_installed = TermiaWindow.notes_installed.fget(window)
                ConfigActionsMixin.on_export_config(host)
                dialog, checks, labels = self.controls(host)
                installed = state in ("enabled", "disabled")
                self.assertEqual(len(checks), 7 if installed else 6)
                self.assertEqual("transfer_notes" in checks, installed)
                if installed:
                    self.assertFalse(checks["transfer_notes"].get_active())
                    checks["transfer_notes"].set_active(True)
                    self.assertIn("export_notes_target", [label.get_text() for label in labels])
                    self.assertTrue(dialog.get_widget_for_response(Gtk.ResponseType.OK).get_sensitive())
                dialog.response(Gtk.ResponseType.CANCEL)

    def test_standalone_notes_import_is_visible_without_an_editor(self):
        host = self.window()
        ConfigActionsMixin.import_connection_file(host, self.path)
        dialog, checks, labels = self.controls(host)
        self.assertEqual(set(checks), {"transfer_notes"})
        self.assertTrue(checks["transfer_notes"].get_active())
        self.assertIn("notes_title 0 → 1, import_categories 0 → 1", checks["transfer_notes"].get_label())
        self.assertIn("import_notes_without_editor", [label.get_text() for label in labels])
        checks["transfer_notes"].set_active(False)
        self.assertNotIn("import_notes_without_editor", [label.get_text() for label in labels])
        self.assertFalse(dialog.get_widget_for_response(Gtk.ResponseType.OK).get_sensitive())
        dialog.response(Gtk.ResponseType.CANCEL)
        self.store.import_connections.assert_not_called()

    def test_editor_must_release_notes_before_replacing_them(self):
        editor = Mock()
        plugin = SimpleNamespace(instance=editor, problem="", capabilities=("notes_data",))
        app = SimpleNamespace(plugins=SimpleNamespace(plugins={"notes": plugin}), editor_server_ids={"linked"})
        app._notes_editors = lambda: TermiaApp._notes_editors(app)
        app.prepare_notes_transfer = lambda: TermiaApp.prepare_notes_transfer(app)
        app.close_notes_editors = lambda: TermiaApp.close_notes_editors(app)
        host = SimpleNamespace(
            get_application=lambda: app, ensure_writable=lambda: True, notes_installed=True,
            store=self.store, t=str, toast_label=Mock(), refresh_list=Mock(),
        )
        with patch("termia.config_actions.present_sections_dialog") as present:
            ConfigActionsMixin.import_connection_file(host, self.path)
        apply = present.call_args.args[3]
        editor.prepare_close.assert_not_called()
        editor.prepare_close.return_value = False
        apply({"notes"})
        editor.close.assert_not_called()
        self.store.import_connections.assert_not_called()
        self.assertEqual(app.editor_server_ids, {"linked"})
        host.toast_label.set_error.assert_called_once_with("import_notes_in_use")

        editor.prepare_close.return_value = True
        apply({"notes"})
        editor.close.assert_called_once_with()
        self.assertEqual(app.editor_server_ids, set())
        self.store.import_connections.assert_called_once_with(present.call_args.kwargs["review"])
