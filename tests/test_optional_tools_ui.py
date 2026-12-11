import os
import unittest
from datetime import datetime, timezone
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk

from termia.addon_catalog import CatalogEntry, CatalogSnapshot, VerifiedCatalog
from termia.dialog_window import DialogWindow
from termia.i18n import translate_key
from termia.main_menu import MainMenuMixin
from termia.optional_tools_dialog import CatalogActions, OptionalToolsDialog


def descendants(widget):
    child = widget.get_first_child()
    while child is not None:
        yield child
        yield from descendants(child)
        child = child.get_next_sibling()


@unittest.skipUnless(
    (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")) and Gtk.init_check(),
    "GTK display unavailable",
)
class OptionalToolsUITests(unittest.TestCase):
    def test_addons_window_is_resizable_nonmodal_and_reused(self) -> None:
        parent = Gtk.Window()
        self.addCleanup(parent.destroy)
        store = SimpleNamespace(read_only=False, encryption_locked=False)
        controller = OptionalToolsDialog(parent, store, lambda key: key, Mock())
        controller.show()
        dialog = controller.window
        self.addCleanup(dialog.destroy)

        self.assertFalse(dialog.get_modal())
        self.assertTrue(dialog.get_resizable())
        controller.show()
        self.assertIs(controller.window, dialog)
        dialog.response(Gtk.ResponseType.CANCEL)
        self.assertIsNone(controller.window)

    def test_dns_lookup_is_installable_in_a_clean_profile(self) -> None:
        parent = Gtk.Window()
        self.addCleanup(parent.destroy)
        store = SimpleNamespace(read_only=False, encryption_locked=False)
        installer = Mock()
        installer.replacement_pending.return_value = False
        installer.removal_pending.return_value = False
        controller = OptionalToolsDialog(
            parent, store, lambda key: translate_key(key, "en"), Mock(), installer=installer,
        )
        controller.show()
        dialog = controller.window
        self.addCleanup(dialog.destroy)

        titles = [
            child for child in descendants(dialog.get_content_area())
            if isinstance(child, Gtk.Label) and child.get_text() == "DNS Lookup"
        ]
        self.assertEqual(len(titles), 1)
        button = titles[0].get_mnemonic_widget()
        self.assertIsInstance(button, Gtk.Button)
        self.assertEqual(button.get_label(), "Download and install")
        self.assertTrue(button.get_sensitive())

    def test_only_installed_addons_offer_uninstall_and_confirm_restart(self):
        parent = Gtk.Window()
        self.addCleanup(parent.destroy)
        store = SimpleNamespace(read_only=False, encryption_locked=False)
        installer = Mock()
        installer.has_destination.side_effect = lambda identifier: identifier == "diagnostics"
        installer.replacement_pending.return_value = False
        installer.removal_pending.side_effect = lambda identifier: (
            installer.schedule_removal.call_count > 0 and identifier == "diagnostics"
        )
        installer.removal_failures = set()
        controller = OptionalToolsDialog(
            parent, store, lambda key: translate_key(key, "en"), Mock(), installer=installer,
            external_options=lambda: [("diagnostics", "Diagnostics", "", True, True)],
        )
        controller.show()
        dialog = controller.window
        self.addCleanup(dialog.destroy)

        def trash_buttons():
            return [child for child in descendants(dialog.get_content_area())
                    if isinstance(child, Gtk.Button) and child.get_icon_name() == "user-trash-symbolic"]

        trash, = trash_buttons()
        self.assertIsInstance(trash.get_ancestor(Gtk.Frame), Gtk.Frame)
        with patch("termia.optional_tools_dialog.Gtk.AlertDialog") as alert:
            prompt = alert.return_value
            prompt.choose_finish.return_value = 1
            trash.emit("clicked")
            self.assertIn("continue using Termia", alert.call_args.kwargs["detail"])
            prompt.choose.call_args.args[2](prompt, None)

        installer.schedule_removal.assert_called_once_with("diagnostics")
        self.assertFalse(trash_buttons()[0].get_sensitive())
        self.assertTrue(any(
            isinstance(child, Gtk.Label) and child.get_visible()
            and "Pending uninstall" in child.get_text()
            for child in descendants(dialog.get_content_area())
        ))

    def wait_for(self, condition):
        context = GLib.MainContext.default()
        deadline = monotonic() + 3
        while monotonic() < deadline:
            if value := condition():
                return value
            context.iteration(False)
            sleep(0.01)
        self.fail("Timed out waiting for the add-on catalog")

    @staticmethod
    def catalog_entry(identifier, title, api_version=2):
        return CatalogEntry(identifier, "0.1.0", api_version, "", "a" * 64, {"en": title}, {})

    def test_delayed_catalog_fits_rows_and_retains_builtin_descriptions(self):
        names = {
            "diagnostics": "Diagnostics", "statistics": "Statistics", "scp": "SCP",
            "sftp": "SFTP", "dns": "DNS Lookup", "notes": "Notes",
        }
        entries = tuple(self.catalog_entry(key, title) for key, title in names.items())
        snapshot = CatalogSnapshot(VerifiedCatalog(2, entries), datetime.now(timezone.utc), stale=False)
        release_refresh = Event()
        self.addCleanup(release_refresh.set)

        def refresh(cancel):
            release_refresh.wait(2)
            return snapshot

        parent = Gtk.Window()
        self.addCleanup(parent.destroy)
        store = SimpleNamespace(
            read_only=False, encryption_locked=False, data=SimpleNamespace(app=SimpleNamespace(language="en")),
        )
        installer = Mock()
        installer.replacement_pending.return_value = False
        installer.removal_pending.return_value = False
        controller = OptionalToolsDialog(
            parent, store, lambda key: translate_key(key, "en"), Mock(),
            installer=installer, catalog=CatalogActions(2, lambda: None, refresh, Mock()),
        )
        controller.show()
        dialog = controller.window
        self.addCleanup(dialog.destroy)
        self.wait_for(lambda: dialog.get_height() > 0)

        self.assertGreaterEqual(dialog.get_height(), 400)
        release_refresh.set()

        def catalog_fits():
            scroller = dialog.get_content_area().get_first_child()
            rows = scroller.get_child().get_child()
            adjustment = scroller.get_vadjustment()
            return (
                any(isinstance(widget, Gtk.Label) and widget.get_text() == "Notes"
                    for widget in descendants(rows))
                and adjustment.get_page_size() >= rows.measure(Gtk.Orientation.VERTICAL, rows.get_width()).natural
            )

        self.wait_for(catalog_fits)
        description = translate_key("addon_catalog_diagnostics_description", "en")
        self.assertTrue(any(
            isinstance(widget, Gtk.Label) and widget.get_text() == description
            for widget in descendants(dialog.get_content_area())
        ))
        dialog.response(Gtk.ResponseType.CANCEL)

    def test_signed_catalog_refresh_preserves_focus_and_unsaved_activation(self):
        older = self.catalog_entry("cached", "Cached add-on")
        newer = self.catalog_entry("new", "New official add-on")
        incompatible = self.catalog_entry("future", "Future add-on", api_version=3)
        date = datetime(2026, 12, 1, tzinfo=timezone.utc)
        release_refresh = Event()
        self.addCleanup(release_refresh.set)

        def refresh(cancel):
            release_refresh.wait()
            return CatalogSnapshot(VerifiedCatalog(2, (newer, incompatible)), date, stale=False)

        state = {"local": ("Local add-on", True)}
        def installed():
            return [(key, title, "", enabled, True) for key, (title, enabled) in state.items()]

        def register(identifier):
            state[identifier] = ("New official add-on", False)

        download = Mock()
        apply = Mock()
        catalog = CatalogActions(
            api_version=2, load=lambda: CatalogSnapshot(VerifiedCatalog(1, (older,)), date, stale=True),
            refresh=refresh, install=download,
        )
        parent = Gtk.Window()
        self.addCleanup(parent.destroy)
        store = SimpleNamespace(
            read_only=False, encryption_locked=False, data=SimpleNamespace(app=SimpleNamespace(language="en")),
        )
        installer = Mock()
        installer.replacement_pending.return_value = False
        installer.removal_pending.return_value = False
        installer.has_destination.return_value = False
        controller = OptionalToolsDialog(
            parent, store, lambda key: translate_key(key, "en"), Mock(),
            external_options=installed, external_apply=apply, installer=installer,
            register_installed=register, catalog=catalog,
        )
        controller.show()
        dialog = controller.window
        self.addCleanup(dialog.destroy)

        def label(value):
            return next((child for child in descendants(dialog.get_content_area())
                         if isinstance(child, Gtk.Label) and child.get_text() == value), None)

        self.wait_for(lambda: label("Cached add-on"))
        self.assertFalse(label("Cached add-on").get_mnemonic_widget().get_sensitive())
        local_switch = label("Local add-on").get_mnemonic_widget()
        self.assertTrue(local_switch.grab_focus())
        local_switch.set_active(False)
        release_refresh.set()

        title = self.wait_for(lambda: label("New official add-on"))
        self.assertIsNone(label("Future add-on"))
        self.assertIsNone(label("Cached add-on"))
        refreshed_switch = label("Local add-on").get_mnemonic_widget()
        self.assertIs(dialog.get_focus(), refreshed_switch)
        self.assertFalse(refreshed_switch.get_active())
        self.assertTrue(title.get_mnemonic_widget().get_sensitive())
        title.get_mnemonic_widget().emit("clicked")
        self.wait_for(lambda: isinstance(label("New official add-on").get_mnemonic_widget(), Gtk.Switch))
        self.assertIs(download.call_args.args[0], newer)
        self.assertFalse(download.call_args.args[2])
        dialog.response(Gtk.ResponseType.OK)
        apply.assert_called_once_with("local", False)

    def test_signed_catalog_offline_shows_uninstalled_addons_and_refresh_date(self):
        entry = self.catalog_entry("cached", "Cached add-on")
        date = datetime(2026, 12, 1, tzinfo=timezone.utc)
        snapshot = CatalogSnapshot(VerifiedCatalog(1, (entry,)), date, stale=True)
        catalog = CatalogActions(2, lambda: snapshot, lambda cancel: snapshot, Mock())
        parent = Gtk.Window()
        self.addCleanup(parent.destroy)
        store = SimpleNamespace(
            read_only=False, encryption_locked=False, data=SimpleNamespace(app=SimpleNamespace(language="en")),
        )
        installer = Mock()
        installer.replacement_pending.return_value = False
        installer.removal_pending.return_value = False
        controller = OptionalToolsDialog(
            parent, store, lambda key: translate_key(key, "en"), Mock(), installer=installer, catalog=catalog,
        )
        controller.show()
        dialog = controller.window
        self.addCleanup(dialog.destroy)
        message = translate_key("addon_catalog_stale", "en").format(date=date.astimezone().strftime("%x %X"))

        def labels():
            return [child for child in descendants(dialog.get_content_area()) if isinstance(child, Gtk.Label)]

        self.wait_for(lambda: any(label.get_text() == message for label in labels()))
        title = next(label for label in labels() if label.get_text() == "Cached add-on")
        self.assertTrue(title.get_mnemonic_widget().get_sensitive())

    def test_main_menu_only_shows_statistics_when_enabled(self) -> None:
        class Host(MainMenuMixin):
            t = staticmethod(lambda key: key)

        host = Host()
        actions = SimpleNamespace(**{
            key: Mock()
            for key in (
                "general_preferences", "terminal_settings", "keybinding_settings",
                "security_settings", "optional_tools", "manage_snippets", "manage_notes",
                "statistics", "connection_history", "data_locations", "export_config",
                "import_config", "import_asbru_config", "clear_config", "help", "about",
            )
        })
        def labels() -> list[str]:
            popover = host.build_main_menu(actions, write_allowed=True)
            model = popover.get_menu_model()
            result = []
            for index in range(model.get_n_items()):
                section = model.get_item_link(index, Gio.MENU_LINK_SECTION)
                result.extend(
                    section.get_item_attribute_value(item, "label", None).unpack()
                    for item in range(section.get_n_items())
                )
            return result

        self.assertIn("optional_tools", labels())
        self.assertIn("statistics", labels())
        actions.statistics = None
        self.assertNotIn("statistics", labels())

    def test_read_only_instance_cannot_save_tool_changes(self) -> None:
        parent = Gtk.Window()
        store = SimpleNamespace(
            read_only=True,
            encryption_locked=False,
            data=SimpleNamespace(app=SimpleNamespace(statistics_enabled=False, sftp_enabled=True)),
            update_optional_tools=Mock(),
        )
        OptionalToolsDialog(parent, store, lambda key: key, Mock()).show()
        dialog = next(
            window for window in Gtk.Window.list_toplevels()
            if isinstance(window, DialogWindow) and window.get_title() == "optional_tools"
        )
        self.addCleanup(parent.destroy)
        self.addCleanup(dialog.destroy)

        self.assertFalse(dialog.get_widget_for_response(Gtk.ResponseType.OK).get_sensitive())
        store.update_optional_tools.assert_not_called()


@unittest.skipUnless(
    (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")) and Gtk.init_check(),
    "GTK display unavailable",
)
class ExternalToolsDialogTests(unittest.TestCase):
    def open_dialog(self, *, enabled=False, read_only=False, locked=False):
        parent = Gtk.Window()
        self.addCleanup(parent.destroy)
        store = SimpleNamespace(
            read_only=read_only,
            encryption_locked=locked,
            data=SimpleNamespace(app=SimpleNamespace(statistics_enabled=False, sftp_enabled=True)),
            update_optional_tools=Mock(),
        )
        state = {"alpha": enabled, "beta": False}
        titles = {"alpha": "Alpha", "beta": "Beta"}

        def options():
            return [(key, titles[key], "", active, True) for key, active in state.items()]

        def apply(identifier, active):
            state[identifier] = active

        callback = Mock(side_effect=apply)
        notifier = Mock()
        messages = {
            "addon_external_pending": "Pending: {addons}",
            "addon_external_applied": "Applied: {addons}",
            "addon_external_failed": "Failed: {name}",
        }
        previous = set(Gtk.Window.list_toplevels())
        OptionalToolsDialog(
            parent, store, lambda key: messages.get(key, key), notifier,
            external_options=options, external_apply=callback,
        ).show()
        dialog = next(window for window in Gtk.Window.list_toplevels()
                      if window not in previous and isinstance(window, DialogWindow))
        self.addCleanup(dialog.destroy)
        switches = {}
        for child in descendants(dialog.get_content_area()):
            if isinstance(child, Gtk.Switch):
                switches[child.get_tooltip_text()] = child
        return SimpleNamespace(
            dialog=dialog, store=store, state=state, apply=callback, notify=notifier,
            alpha=switches["Alpha"], beta=switches["Beta"],
        )

    def test_external_changes_apply_only_on_save(self):
        for initial in (False, True):
            with self.subTest(initial=initial):
                ui = self.open_dialog(enabled=initial)
                ui.alpha.set_active(not initial)
                self.assertEqual(ui.state["alpha"], initial)
                ui.apply.assert_not_called()
                ui.dialog.response(Gtk.ResponseType.OK)
                ui.apply.assert_called_once_with("alpha", not initial)
                self.assertEqual(ui.state["alpha"], not initial)
                ui.store.update_optional_tools.assert_not_called()
                ui.notify.assert_called_once_with("Applied: Alpha")
                self.assertNotIn(ui.dialog, Gtk.Window.list_toplevels())

    def test_cancel_and_close_discard_external_changes(self):
        for response in (Gtk.ResponseType.CANCEL, Gtk.ResponseType.DELETE_EVENT):
            with self.subTest(response=response):
                ui = self.open_dialog()
                ui.alpha.set_active(True)
                ui.dialog.response(response)
                ui.apply.assert_not_called()
                ui.store.update_optional_tools.assert_not_called()
                ui.notify.assert_not_called()
                self.assertFalse(ui.state["alpha"])
                self.assertNotIn(ui.dialog, Gtk.Window.list_toplevels())

    def test_save_without_changes_does_not_apply_plugins(self):
        ui = self.open_dialog()
        ui.dialog.response(Gtk.ResponseType.OK)
        ui.apply.assert_not_called()
        ui.store.update_optional_tools.assert_not_called()
        ui.notify.assert_not_called()
        self.assertNotIn(ui.dialog, Gtk.Window.list_toplevels())

    def test_locked_profiles_disable_external_controls(self):
        for field in ("read_only", "encryption_locked"):
            with self.subTest(field=field):
                ui = self.open_dialog(read_only=field == "read_only",
                                      locked=field == "encryption_locked")
                self.assertFalse(ui.alpha.get_sensitive())
                self.assertFalse(ui.beta.get_sensitive())
                self.assertFalse(ui.dialog.get_widget_for_response(Gtk.ResponseType.OK).get_sensitive())
                ui.alpha.set_active(True)
                ui.dialog.response(Gtk.ResponseType.OK)
                ui.apply.assert_not_called()
                ui.store.update_optional_tools.assert_not_called()
                self.assertFalse(ui.state["alpha"])

    def test_profile_lock_after_selection_prevents_save(self):
        for field in ("read_only", "encryption_locked"):
            with self.subTest(field=field):
                ui = self.open_dialog()
                ui.alpha.set_active(True)
                setattr(ui.store, field, True)
                ui.dialog.response(Gtk.ResponseType.OK)
                ui.apply.assert_not_called()
                ui.store.update_optional_tools.assert_not_called()
                self.assertFalse(ui.state["alpha"])
                ui.notify.assert_called_once_with("read_only_mode_enabled")
                self.assertIn(ui.dialog, Gtk.Window.list_toplevels())
                ui.dialog.destroy()

    def test_partial_failure_keeps_success_and_retry_does_not_repeat_it(self):
        ui = self.open_dialog()

        def fail_second(identifier, active):
            if identifier == "beta":
                raise OSError("synthetic preference write failure")
            ui.state[identifier] = active

        ui.apply.side_effect = fail_second
        ui.alpha.set_active(True)
        ui.beta.set_active(True)
        with self.assertLogs("termia.optional_tools_dialog", level="ERROR"):
            ui.dialog.response(Gtk.ResponseType.OK)
        self.assertEqual(ui.apply.call_args_list, [call("alpha", True), call("beta", True)])
        self.assertEqual(ui.state, {"alpha": True, "beta": False})
        self.assertTrue(ui.alpha.get_active())
        self.assertFalse(ui.beta.get_active())
        self.assertIn(ui.dialog, Gtk.Window.list_toplevels())
        ui.notify.assert_called_once_with("Applied: Alpha\nFailed: Beta")
        labels = []
        for child in descendants(ui.dialog.get_content_area()):
            if isinstance(child, Gtk.Label) and child.get_visible():
                labels.append(child.get_text())
        self.assertIn("Failed: Beta", labels)
        ui.apply.reset_mock()
        ui.notify.reset_mock()
        ui.apply.side_effect = lambda identifier, active: ui.state.__setitem__(identifier, active)
        ui.beta.set_active(True)
        ui.dialog.response(Gtk.ResponseType.OK)
        ui.apply.assert_called_once_with("beta", True)
        self.assertEqual(ui.state, {"alpha": True, "beta": True})
        ui.notify.assert_called_once_with("Applied: Beta")
        ui.store.update_optional_tools.assert_not_called()
        self.assertNotIn(ui.dialog, Gtk.Window.list_toplevels())


if __name__ == "__main__":
    unittest.main()
