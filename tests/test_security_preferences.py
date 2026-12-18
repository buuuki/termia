import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from termia.choice_widgets import choice_id, choice_text, clear_choices, select_choice
from termia.config_io import (
    CONNECTION_STORAGE_ENCRYPTED,
    CONNECTION_STORAGE_OBFUSCATED,
    CONNECTION_STORAGE_PLAIN,
    InvalidMasterPasswordError,
)
from termia.dialog_actions import add_dialog_action_button
from termia.dialog_window import DialogWindow
from termia.i18n import translate_key
from termia.profile_transaction import ImportTargetChanged, ProfileRecoveryError
from termia.security_preferences import SecurityPreferencesMixin
from termia.stores import (
    MasterPasswordRollbackError,
    ReadOnlyStoreError,
    UnchangedMasterPasswordError,
)


class SecurityPreferencesTests(unittest.TestCase):
    def response(
        self,
        result,
        *,
        current="old master",
        new="new master",
        confirm="new master",
        store_error=None,
        recovery=False,
    ):
        dialog = Mock()
        entries = [Mock() for _ in range(3)]
        for entry, value in zip(entries, (current, new, confirm)):
            entry.get_text.return_value = value
        error = Mock()
        store = Mock()
        store.change_master_password.side_effect = store_error
        store.recovery_pending = recovery
        toast = Mock()
        host = SimpleNamespace(
            store=store,
            toast_label=toast,
            t=lambda key: key,
            refresh_translated_chrome=Mock(),
        )

        SecurityPreferencesMixin.on_change_master_password_response(
            host, dialog, result, *entries, error,
        )
        return store, toast, dialog, entries, error

    def test_cancelling_password_change_does_not_call_store(self):
        store, _toast, dialog, entries, _error = self.response(Gtk.ResponseType.CANCEL)

        store.change_master_password.assert_not_called()
        dialog.destroy.assert_called_once()
        for entry in entries:
            entry.set_text.assert_called_once_with("")

    def test_blocked_password_change_clears_and_closes_the_form(self):
        for failure, recovery, message in (
            (ImportTargetChanged(), False, "profile_changed_on_disk"),
            (MasterPasswordRollbackError(), False, "profile_changed_on_disk"),
            (MasterPasswordRollbackError(), True, "profile_recovery_failed"),
        ):
            with self.subTest(message=message, failure=type(failure)):
                _, toast, dialog, entries, _ = self.response(
                    Gtk.ResponseType.OK, store_error=failure, recovery=recovery,
                )
                dialog.destroy.assert_called_once()
                for entry in entries:
                    entry.set_text.assert_called_once_with("")
                toast.set_error.assert_called_once_with(message)

    def test_storage_change_refreshes_write_actions_and_reports_the_cause(self):
        for failure, message in (
            (ImportTargetChanged(), "profile_changed_on_disk"),
            (ProfileRecoveryError(), "profile_recovery_failed"),
        ):
            with self.subTest(message=message):
                host = SimpleNamespace(
                    store=SimpleNamespace(update_connection_storage_mode=Mock(side_effect=failure)),
                    toast_label=Mock(), t=str, refresh_translated_chrome=Mock(),
                )
                SecurityPreferencesMixin._save_storage_mode(host, CONNECTION_STORAGE_PLAIN)
                host.refresh_translated_chrome.assert_called_once_with()
                host.toast_label.set_error.assert_called_once_with(message)

    def test_wrong_current_password_is_reported_and_fields_are_cleared(self):
        store, _toast, dialog, entries, error = self.response(
            Gtk.ResponseType.OK, store_error=InvalidMasterPasswordError(),
        )

        error.set_label.assert_called_once_with("change_master_credential_wrong_current")
        for entry in entries:
            entry.set_text.assert_called_with("")
        dialog.destroy.assert_not_called()

    def test_success_changes_password_and_closes_dialog(self):
        store, toast, dialog, _entries, _error = self.response(Gtk.ResponseType.OK)

        store.change_master_password.assert_called_once_with("old master", "new master")
        dialog.destroy.assert_called_once()
        toast.set_label.assert_called_once_with("security_settings_saved")

    def test_new_password_must_differ_from_current(self):
        store, _toast, dialog, entries, error = self.response(
            Gtk.ResponseType.OK, current="same password", new="same password",
            confirm="same password", store_error=UnchangedMasterPasswordError(),
        )

        error.set_label.assert_called_once_with("change_master_credential_same")
        entries[0].set_text.assert_not_called()
        entries[1].set_text.assert_called_once_with("")
        entries[2].set_text.assert_called_once_with("")
        dialog.destroy.assert_not_called()

    def test_read_only_error_is_reported_and_dialog_closes(self):
        _store, toast, dialog, _entries, _error = self.response(
            Gtk.ResponseType.OK, store_error=ReadOnlyStoreError(),
        )

        toast.set_label.assert_called_once_with("read_only_mode_enabled")
        dialog.destroy.assert_called_once()


@unittest.skipUnless(
    (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")) and Gtk.init_check(),
    "GTK display unavailable",
)
class SecurityPreferencesUITests(unittest.TestCase):
    class Host(Gtk.Window, SecurityPreferencesMixin):
        def __init__(self, storage_mode):
            super().__init__()
            self.store = SimpleNamespace(
                read_only=False,
                encryption_locked=False,
                update_connection_storage_mode=Mock(),
                data=SimpleNamespace(app=SimpleNamespace(connection_storage_mode=storage_mode)),
            )
            self.toast_label = Mock()

        def t(self, key):
            return translate_key(key, "en")

        def ensure_writable(self):
            return True

        def add_dialog_action_buttons(self, dialog, save_label):
            add_dialog_action_button(dialog, self.t("cancel"), Gtk.ResponseType.CANCEL)
            add_dialog_action_button(dialog, save_label, Gtk.ResponseType.OK)

    def widgets(self, root):
        child = root.get_first_child()
        while child is not None:
            yield child
            yield from self.widgets(child)
            child = child.get_next_sibling()

    def security_dialog(self, host):
        host.on_security_settings(None)
        dialog = next(
            window for window in Gtk.Window.list_toplevels()
            if isinstance(window, DialogWindow) and window.get_transient_for() == host
            and window.get_title() == host.t("security")
        )
        self.addCleanup(dialog.destroy)
        return dialog

    def storage_dialog(self, mode):
        host = self.Host(mode)
        self.addCleanup(host.destroy)
        dialog = self.security_dialog(host)
        selector = next(widget for widget in self.widgets(dialog) if isinstance(widget, Gtk.DropDown))
        return host, dialog, selector

    def test_obfuscation_is_only_offered_for_existing_obfuscated_profiles(self):
        modes = (CONNECTION_STORAGE_PLAIN, CONNECTION_STORAGE_ENCRYPTED)
        for current in (*modes, CONNECTION_STORAGE_OBFUSCATED):
            with self.subTest(current=current):
                host, dialog, selector = self.storage_dialog(current)
                self.assertEqual(choice_id(selector), current)
                expected = list(modes)
                if current == CONNECTION_STORAGE_OBFUSCATED:
                    expected.append(current)
                    self.assertEqual(choice_text(selector), "Obfuscated (legacy)")
                self.assertEqual(selector.get_model().get_n_items(), len(expected))
                for mode in expected:
                    self.assertTrue(select_choice(selector, mode))
                    self.assertEqual(choice_id(selector), mode)
                dialog.response(Gtk.ResponseType.CANCEL)
                host.store.update_connection_storage_mode.assert_not_called()

    def test_cancelling_migration_keeps_obfuscation(self):
        host, dialog, selector = self.storage_dialog(CONNECTION_STORAGE_OBFUSCATED)
        self.assertTrue(select_choice(selector, CONNECTION_STORAGE_PLAIN))

        dialog.response(Gtk.ResponseType.CANCEL)

        host.store.update_connection_storage_mode.assert_not_called()
        host.toast_label.set_label.assert_not_called()
        host.toast_label.set_error.assert_not_called()

    def test_missing_selection_does_not_downgrade_encrypted_storage(self):
        host, dialog, selector = self.storage_dialog(CONNECTION_STORAGE_ENCRYPTED)
        clear_choices(selector)
        self.assertIsNone(choice_id(selector))

        dialog.response(Gtk.ResponseType.OK)

        host.store.update_connection_storage_mode.assert_not_called()
        host.toast_label.set_label.assert_not_called()

    def test_storage_write_failure_does_not_report_success(self):
        host, dialog, selector = self.storage_dialog(CONNECTION_STORAGE_OBFUSCATED)
        self.assertTrue(select_choice(selector, CONNECTION_STORAGE_PLAIN))
        host.store.update_connection_storage_mode.side_effect = OSError()

        host.on_security_settings_response(dialog, Gtk.ResponseType.OK, selector)

        host.store.update_connection_storage_mode.assert_called_once_with(CONNECTION_STORAGE_PLAIN, None)
        host.toast_label.set_error.assert_called_once_with(host.t("security_settings_failed"))
        host.toast_label.set_label.assert_not_called()

    def test_encrypted_storage_offers_change_password_flow(self):
        host = self.Host(CONNECTION_STORAGE_ENCRYPTED)
        self.addCleanup(host.destroy)
        settings_dialog = self.security_dialog(host)
        button = next(
            widget for widget in self.widgets(settings_dialog)
            if isinstance(widget, Gtk.Button)
            and widget.get_label() == host.t("change_master_credential")
        )

        button.emit("clicked")

        dialog = next(
            window for window in Gtk.Window.list_toplevels()
            if isinstance(window, DialogWindow)
            and window.get_title() == host.t("change_master_credential_title")
        )
        self.addCleanup(dialog.destroy)
        entries = [widget for widget in self.widgets(dialog) if isinstance(widget, Gtk.PasswordEntry)]
        self.assertEqual(len(entries), 3)

    def test_unencrypted_storage_does_not_offer_password_change(self):
        host = self.Host("plain")
        self.addCleanup(host.destroy)
        dialog = self.security_dialog(host)

        self.assertFalse(any(
            isinstance(widget, Gtk.Button)
            and widget.get_label() == host.t("change_master_credential")
            for widget in self.widgets(dialog)
        ))
